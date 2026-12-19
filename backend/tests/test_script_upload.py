"""浏览器上传剧本（r27）：multipart 解析 + 临时文件解析 + 用完删除。

只测不用原生文件框的部分：解析、扩展名、大小上限、临时文件清理；
服务端原生选框（/api/script/pick）和桌面上的目录框不在这里测。
"""
import io
import zipfile

import pytest

from production_api import POST_PATHS, ProductionAPI, parse_multipart_file, import_uploaded_script
from sprite_library import SpriteLibrary


def multipart_body(boundary, parts):
    """parts: [(name, filename, content_bytes)]，拼一个 multipart/form-data 体。"""
    out = io.BytesIO()
    for name, filename, content in parts:
        out.write(f'--{boundary}\r\n'.encode())
        out.write(f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode())
        out.write(b'Content-Type: application/octet-stream\r\n\r\n')
        out.write(content)
        out.write(b'\r\n')
    out.write(f'--{boundary}--\r\n'.encode())
    return out.getvalue()


def docx_bytes(lines):
    xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    for line in lines:
        xml += f'<w:p><w:r><w:t>{line}</w:t></w:r></w:p>'
    xml += '</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('word/document.xml', xml)
    return buf.getvalue()


@pytest.fixture()
def api(tmp_path):
    data_dir = tmp_path / 'data'
    out_root = tmp_path / 'out'
    out_root.mkdir()
    service = ProductionAPI(data_dir, out_root, SpriteLibrary(out_root / 'Sprites'))
    return service, data_dir


def test_route_registered():
    assert '/api/script/upload' in POST_PATHS


def test_parse_multipart_file_txt_and_skips_other_fields():
    body = multipart_body('----test', [
        ('note', '', b'ignore me'),
        ('file', '文案.txt', '旁白：你好\n'.encode('utf-8')),
    ])
    name, content = parse_multipart_file(body, 'multipart/form-data; boundary=----test')
    assert name == '文案.txt'
    assert content == '旁白：你好\n'.encode('utf-8')


def test_parse_multipart_file_chinese_filename():
    body = multipart_body('----test', [('file', '剧本-第一稿.txt', b'x')])
    name, _ = parse_multipart_file(body, 'multipart/form-data; boundary=----test')
    assert name == '剧本-第一稿.txt'


def test_parse_multipart_file_errors():
    body = multipart_body('----test', [('file', '文案.txt', b'x')])
    with pytest.raises(ValueError, match='表单'):
        parse_multipart_file(body, 'application/json')
    with pytest.raises(ValueError, match='没有收到文件'):
        parse_multipart_file(multipart_body('----test', [('note', '', b'x')]),
                             'multipart/form-data; boundary=----test')
    with pytest.raises(ValueError, match='请选择要上传的文件'):
        parse_multipart_file(multipart_body('----test', [('file', '', b'x')]),
                             'multipart/form-data; boundary=----test')


def test_upload_txt_uses_existing_import(api):
    service, data_dir = api
    body = multipart_body('----up', [('file', '文案.txt', '【旁白】放学了。\n'.encode('utf-8'))])
    result = service.script_upload('multipart/form-data; boundary=----up', body)
    assert len(result['rows']) == 1
    assert result['rows'][0]['text'] == '放学了。'
    assert not list((data_dir / 'ScriptVoice' / 'uploads').glob('*'))  # 临时文件用完删除


def test_upload_docx(api):
    service, data_dir = api
    body = multipart_body('----up', [('file', '文案.docx', docx_bytes(['【旁白】放学了。', '【对话】【莉莉子】你好。']))])
    result = service.script_upload('multipart/form-data; boundary=----up', body)
    assert [r['text'] for r in result['rows']] == ['放学了。', '你好。']
    assert not list((data_dir / 'ScriptVoice' / 'uploads').glob('*'))


def test_upload_rejects_other_extension(api):
    service, _ = api
    body = multipart_body('----up', [('file', '文案.pdf', b'%PDF')])
    with pytest.raises(ValueError, match='只支持 TXT 或 DOCX'):
        service.script_upload('multipart/form-data; boundary=----up', body)


def test_upload_rejects_oversize(api):
    service, _ = api
    body = multipart_body('----up', [('file', '大.docx', b'x' * (10_000_001))])
    with pytest.raises(ValueError, match='10 MB'):
        service.script_upload('multipart/form-data; boundary=----up', body)


def test_upload_bad_docx_still_cleans_up(api):
    service, data_dir = api
    body = multipart_body('----up', [('file', '坏.docx', b'not a zip')])
    with pytest.raises(ValueError):
        service.script_upload('multipart/form-data; boundary=----up', body)
    assert not list((data_dir / 'ScriptVoice' / 'uploads').glob('*'))


def test_story_text_upload_txt(api):
    """表情包讲故事的稿子上传：只取纯文本，不拆角色行。"""
    service, data_dir = api
    story = '故事是假的，情绪是真的。\n你盯着黑掉的屏幕。'
    body = multipart_body('----up', [('file', '故事.txt', story.encode('utf-8'))])
    result = service.story_text_upload('multipart/form-data; boundary=----up', body)
    assert result['name'] == '故事.txt'
    assert result['text'] == story
    assert result['chars'] == len(story)
    assert not list((data_dir / 'EmojiStory' / 'imported-text').glob('*'))


def test_story_text_upload_docx(api):
    service, data_dir = api
    body = multipart_body('----up', [('file', '故事.docx', docx_bytes(['第一段。', '第二段。']))])
    result = service.story_text_upload('multipart/form-data; boundary=----up', body)
    assert result['text'] == '第一段。\n第二段。'
    assert not list((data_dir / 'EmojiStory' / 'imported-text').glob('*'))


def test_story_text_upload_rejects_word_and_empty(api):
    service, _ = api
    with pytest.raises(ValueError, match='TXT 或 DOCX'):
        service.story_text_upload('multipart/form-data; boundary=----up',
                                  multipart_body('----up', [('file', '故事.pdf', b'%PDF')]))
    with pytest.raises(ValueError, match='没有字'):
        service.story_text_upload('multipart/form-data; boundary=----up',
                                  multipart_body('----up', [('file', '空.txt', b'  \n\n')]))
