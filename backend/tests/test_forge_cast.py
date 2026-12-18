"""立绘库索引：四种命名风格都要能认，垃圾目录要跳过。"""
from pathlib import Path

import pytest
from forge_cast import (archive_key, expressions, parse_name, recommend_expression,
                        rebuild_index, rename_portrait, resolve, verify_key, works)


def touch(path, name):
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_bytes(b'\x89PNG\r\n\x1a\n')
    return path


@pytest.mark.parametrize('name,expected', [
    ('天音_姿势A_YES服_差分1_害羞.png', ('姿势A_YES服_差分1', '害羞')),
    ('天音_姿势A_YES服_差分1_害羞_22h.png', ('姿势A_YES服_差分1', '害羞')),
    ('华乃_姿势A_kan_a0200_害羞_a0006h.png', ('姿势A_kan_a0200', '害羞')),
    ('恵凪_恵凪a_アウター_動作1_害羞.png', ('恵凪a_アウター_動作1', '害羞')),
    ('白羽_侧身_011101_001.png', ('侧身', '011101')),
])
def test_parse_name_styles(name, expected):
    assert parse_name(name) == expected


def test_parse_rejects_single_token():
    assert parse_name('随便一张图.png') is None


def test_works_skips_junk_and_empty(tmp_path):
    base = tmp_path / 'lib'
    touch(base / '作品甲' / '角色甲', '角色甲_姿势A_衣服_差分1_害羞.png')
    (base / '作品甲' / '_').mkdir(parents=True)
    touch(base / '作品甲' / '_' / '角色乙', '角色乙_姿势A_衣服_差分1_平静.png')
    (base / '作品乙').mkdir(parents=True)          # 空作品
    result = works(base)
    names = [item['work'] for item in result['items']]
    assert names == ['作品甲']
    assert result['items'][0]['roles'] == ['角色甲']   # 下划线目录不当角色


def test_expressions_and_resolve(tmp_path):
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    touch(folder, '角色甲_姿势A_衣服_差分1_害羞.png')
    touch(folder, '角色甲_姿势A_衣服_差分1_平静.png')
    touch(folder, '角色甲_姿势B_衣服_差分1_害羞_01.png')

    data = expressions('作品甲', '角色甲', base)
    assert data['count'] == 3
    assert set(data['groups']) == {'姿势A_衣服_差分1', '姿势B_衣服_差分1'}
    assert '害羞' in data['grid']['姿势A_衣服_差分1']

    exact = resolve('作品甲', '角色甲', '姿势A_衣服_差分1', '害羞', base)
    assert exact['name'].endswith('害羞.png')

    # 组里有表情缺失 → 退到同组任意一张
    fallback = resolve('作品甲', '角色甲', '姿势B_衣服_差分1', '平静', base)
    assert fallback['path']

    # 组都不存在 → 仍要给一张，不许抛
    other = resolve('作品甲', '角色甲', '不存在的组', '害羞', base)
    assert other['path']


def test_recommend_expression_maps_and_falls_back():
    assert recommend_expression('生气', ['生气', '平静']) == '生气'
    assert recommend_expression('得意', ['微笑', '平静']) == '微笑'
    assert recommend_expression('没见过的情绪', ['害羞', '平静']) == '平静'
    assert recommend_expression('生气', ['害羞', '微笑']) == '害羞'


def test_missing_folder_raises(tmp_path):
    with pytest.raises(ValueError):
        expressions('没有这个作品', '没有这个角色', tmp_path)


def test_rename_expression_changes_file_and_group(tmp_path):
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    folder.mkdir(parents=True)
    source = folder / '角色甲_姿势A_衣服_害羞.png'
    source.write_bytes(b'png')
    (folder / '角色甲_姿势A_衣服_害羞_22h.png').write_bytes(b'png')

    result = rename_portrait(source, '惊讶', base)
    assert result['renamed'] is True
    assert result['name'] == '角色甲_姿势A_衣服_惊讶.png'
    assert Path(result['path']).is_file()
    assert not source.exists()
    # 变体文件不受影响
    assert (folder / '角色甲_姿势A_衣服_害羞_22h.png').exists()
    # 重新扫描后表情清单变了（变体文件还叫害羞，所以害羞不会消失）
    data = expressions('作品甲', '角色甲', base)
    assert '惊讶' in data['grid']['姿势A_衣服']
    renamed = resolve('作品甲', '角色甲', '姿势A_衣服', '惊讶', base)
    assert renamed['name'] == '角色甲_姿势A_衣服_惊讶.png'


def test_rename_avoids_overwrite(tmp_path):
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    folder.mkdir(parents=True)
    (folder / '角色甲_姿势A_衣服_害羞.png').write_bytes(b'a')
    (folder / '角色甲_姿势A_衣服_惊讶.png').write_bytes(b'b')
    result = rename_portrait(folder / '角色甲_姿势A_衣服_害羞.png', '惊讶', base)
    assert result['name'] == '角色甲_姿势A_衣服_惊讶_2.png'
    assert (folder / '角色甲_姿势A_衣服_惊讶.png').read_bytes() == b'b'


def test_rename_rejects_bad_input(tmp_path):
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    folder.mkdir(parents=True)
    source = folder / '角色甲_姿势A_衣服_害羞.png'
    source.write_bytes(b'png')
    with pytest.raises(ValueError):
        rename_portrait(source, '', base)             # 空名字
    with pytest.raises(ValueError):
        rename_portrait(source, 'a_b', base)          # 带下划线
    with pytest.raises(ValueError):
        rename_portrait(tmp_path / '外面.png', '惊讶', base)   # 库外的文件
    with pytest.raises(ValueError):
        rename_portrait(folder / '没有这个文件.png', '惊讶', base)


def test_rebuild_index_writes_snapshot(tmp_path):
    import json
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    folder.mkdir(parents=True)
    for name in ('角色甲_姿势A_衣服_害羞.png', '角色甲_姿势A_衣服_平静.png'):
        (folder / name).write_bytes(b'png')
    result = rebuild_index(base, tmp_path / '索引', now='2026-01-01 00:00:00')
    payload = json.loads(Path(result['json']).read_text(encoding='utf-8'))
    assert payload['总计'] == {'作品数': 1, '角色数': 1, '立绘张数': 2}
    assert payload['角色列表'][0]['角色'] == '角色甲'
    assert payload['角色列表'][0]['表情'] == ['害羞', '平静']
    assert payload['生成时间'] == '2026-01-01 00:00:00'
    markdown = Path(result['md']).read_text(encoding='utf-8')
    assert '角色甲' in markdown and '以软件内的实时扫描为准' in markdown


def test_rebuild_index_defaults_away_from_asset_library(tmp_path, monkeypatch):
    """默认不能覆盖 F:\\Assets 里那份人工整理过的文档。"""
    base = tmp_path / 'lib'
    (base / '作品甲' / '角色甲').mkdir(parents=True)
    (base / '作品甲' / '角色甲' / '角色甲_姿势A_衣服_平静.png').write_bytes(b'png')
    result = rebuild_index(base, now='2026-01-01 00:00:00')
    assert '工作数据' in result['json']
    assert not (base / 'Galgame角色索引.json').exists()


def test_expressions_exposes_filenames_for_archive(tmp_path):
    """收藏按文件名记：表情名是人工改的会变，文件名不会。"""
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    folder.mkdir(parents=True)
    (folder / '角色甲_姿势A_衣服_害羞.png').write_bytes(b'png')
    (folder / '角色甲_姿势A_衣服_平静.png').write_bytes(b'png')
    data = expressions('作品甲', '角色甲', base)
    assert data['grid'] == {'姿势A_衣服': ['害羞', '平静']}
    files = data['files']['姿势A_衣服']
    assert files['害羞'] == '角色甲_姿势A_衣服_害羞.png'
    assert set(files) == set(data['grid']['姿势A_衣服'])   # 两个视图必须对齐


def test_archive_key_shape_and_rejects_blanks():
    assert archive_key('作品甲', '角色甲', 'a.png') == '作品甲/角色甲/a.png'
    assert archive_key(' 作品甲 ', '角色甲\\', 'a.png') == '作品甲/角色甲/a.png'
    for bad in (('', '角色甲', 'a.png'), ('作品甲', '', 'a.png'), ('作品甲', '角色甲', '')):
        with pytest.raises(ValueError):
            archive_key(*bad)


def test_verify_key_resolves_and_blocks_escape(tmp_path):
    base = tmp_path / 'lib'
    folder = base / '作品甲' / '角色甲'
    folder.mkdir(parents=True)
    (folder / '角色甲_姿势A_衣服_害羞.png').write_bytes(b'png')
    assert verify_key('作品甲/角色甲/角色甲_姿势A_衣服_害羞.png', base).name == '角色甲_姿势A_衣服_害羞.png'
    for bad in ('作品甲/角色甲/不存在.png', '../../etc/passwd', '../作品甲/a.png',
                '只有两段/角色甲', '作品甲/角色甲/a/b.png', ''):
        with pytest.raises(ValueError):
            verify_key(bad, base)
