from pathlib import Path

import pytest
from PIL import Image

from emoji_story import EMOJI_BOTTOM, EMOJI_TOP, SUBTITLE_GAP, SUBTITLE_SAFE_TOP, EmojiStory
from forge_export import collect_props


def make_library(tmp_path):
    root = tmp_path / 'library'
    (root / 'galgame表情包').mkdir(parents=True)
    (root / '不属于galgame的表情包').mkdir()
    Image.new('RGBA', (240, 180), (255, 255, 255, 0)).save(root / 'galgame表情包' / 'b.png')
    Image.new('RGB', (320, 200), (20, 30, 40)).save(root / 'galgame表情包' / 'a.webp')
    Image.new('RGB', (100, 100), (200, 30, 40)).save(root / '不属于galgame的表情包' / 'c.png')
    (root / 'galgame表情包' / 'ignore.txt').write_text('not image', encoding='utf-8')
    return root


def test_scan_is_read_only_and_galgame_first(tmp_path):
    root = make_library(tmp_path)
    before = sorted(path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_file())
    story = EmojiStory(tmp_path / 'data', root)
    result = story.scan()
    assert result['total'] == 3
    assert result['galgame'] == 2
    assert result['other'] == 1
    assert [item['category'] for item in result['items']] == ['galgame', 'galgame', 'other']
    assert all(item['hasText'] is None for item in result['items'])
    after = sorted(path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_file())
    assert after == before


def test_scan_pages_filters_and_exposes_thumb_url(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    first = story.scan(offset=0, limit=2)
    assert [item['id'] for item in first['items']] == ['galgame表情包/a.webp', 'galgame表情包/b.png']
    assert first['hasMore'] is True
    assert first['allTotal'] == 3
    assert all('/api/emoji-story/thumb?id=' in item['thumbUrl'] for item in first['items'])
    second = story.scan(offset=2, limit=2)
    assert [item['category'] for item in second['items']] == ['other']
    assert second['hasMore'] is False
    assert story.scan(search='猫')['total'] == 0
    assert story.scan(category='other')['total'] == 1
    assert story.scan(category='other', search='c')['items'][0]['id'] == '不属于galgame的表情包/c.png'


def test_scan_cache_reuses_snapshot_until_refresh_or_change(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    assert story.scan(limit=2)['total'] == 3
    Image.new('RGB', (50, 50), (0, 0, 0)).save(root / 'galgame表情包' / 'd.png')
    assert story.scan(limit=2)['total'] == 3
    assert story.scan(limit=2, refresh=True)['total'] == 4
    story.favorite('galgame表情包/d.png', True)
    assert story.scan(favorite=True, limit=2)['total'] == 1


def test_scan_can_fetch_selected_ids_without_reading_whole_library(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    result = story.scan(ids=['galgame表情包/b.png', '不存在.png'])
    assert result['total'] == 1
    assert result['items'][0]['id'] == 'galgame表情包/b.png'


def test_thumb_is_small_and_cached_outside_library(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    target = story.thumb('galgame表情包/a.webp', 120)
    assert target.is_file()
    assert target.is_relative_to(tmp_path / 'data')
    with Image.open(target) as image:
        assert max(image.size) <= 120
    stat = target.stat()
    assert story.thumb('galgame表情包/a.webp', 120) == target
    assert target.stat().st_mtime_ns == stat.st_mtime_ns


def test_favorite_persists_and_path_traversal_is_rejected(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    assert story.favorite('galgame表情包/b.png', True)['favorite'] is True
    assert EmojiStory(tmp_path / 'data', root).scan()['items'][0]['id'] == 'galgame表情包/b.png'
    with pytest.raises(ValueError, match='路径不正确'):
        story.resolve('../outside.png')
    with pytest.raises(ValueError, match='路径不正确'):
        story.resolve('galgame表情包\\b.png')


def test_canvas_scales_to_safe_area_and_cached(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    canvas = story.canvas('galgame表情包/a.webp')
    with Image.open(canvas) as image:
        assert image.size == (1920, 1080)
        assert image.mode == 'RGBA'
        assert image.getpixel((0, 0)) == (0, 0, 0, 0)
        left, top, right, bottom = image.getbbox()
        assert (right - left, bottom - top) == (460, 288)  # 320×200 等比放进 460×465
        assert top >= EMOJI_TOP
        assert bottom <= EMOJI_BOTTOM
        assert SUBTITLE_SAFE_TOP - bottom >= SUBTITLE_GAP
    assert canvas.name.startswith('表情_')
    assert 'galgame' not in canvas.name
    assert story.canvas('galgame表情包/a.webp') == canvas
    with Image.open(story.canvas('不属于galgame的表情包/c.png')) as small:
        left, top, right, bottom = small.getbbox()
        assert (right - left, bottom - top) == (460, 460)  # 100×100 小图也会放大
    with Image.open(story.black_background()) as background:
        assert background.size == (1920, 1080)
        assert background.getpixel((0, 0)) == (0, 0, 0)


def test_hash_and_sticker_names_are_not_exposed(tmp_path):
    root = make_library(tmp_path)
    hash_name = '23aafbc0a05dc51318dd28f6665657db6d85013c'
    Image.new('RGB', (120, 120), (20, 30, 40)).save(root / 'galgame表情包' / f'{hash_name}.png')
    Image.new('RGB', (120, 120), (20, 30, 40)).save(root / '不属于galgame的表情包' / 'sticker_123456789.webp')
    story = EmojiStory(tmp_path / 'data', root)
    names = {item['id']: item['name'] for item in story.scan()['items']}
    assert names[f'galgame表情包/{hash_name}.png'] == 'Galgame表情013c'
    assert names['不属于galgame的表情包/sticker_123456789.webp'] == '其他角色表情6789'
    canvas = story.canvas(f'galgame表情包/{hash_name}.png')
    assert canvas.name.startswith('表情_Galgame013c_')
    assert hash_name not in canvas.name


def test_project_reuses_audio_cues_and_row_meme(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    project = story.project([{
        'text': '第一句话', 'takeId': 'a' * 32, 'duration': 2.5,
        'imageId': 'galgame表情包/a.webp',
        'cues': [{'start': 0.2, 'end': 2.4, 'text': '第一句话'}],
    }])
    row = project['script']['rows'][0]
    assert row['audio'] == {'takeId': 'a' * 32, 'duration': 2.5}
    assert row['cues'][0]['text'] == '第一句话'
    assert Path(row['meme']['path']).is_file()
    assert len(row['memeSlots']) == 1
    props = collect_props(project)
    assert len(props) == 1
    assert props[0]['start'] == 0
    assert props[0]['end'] == 2.5


def test_project_splits_one_row_into_meme_slots(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    project = story.project([{
        'text': '第一句话第二句话', 'takeId': 'a' * 32, 'duration': 4,
        'imageId': 'galgame表情包/a.webp',
        'cues': [{'start': 0, 'end': 2, 'text': '第一句'}, {'start': 2, 'end': 4, 'text': '第二句'}],
        'memeSlots': [
            {'imageId': 'galgame表情包/b.png', 'start': 2, 'end': 4},
            {'imageId': 'galgame表情包/a.webp', 'start': 0, 'end': 2},
        ],
    }])
    row = project['script']['rows'][0]
    assert len(row['memeSlots']) == 2
    assert row['memeSlots'][1]['path'].endswith('.png')
    props = collect_props(project)
    assert [(item['start'], item['end']) for item in props] == [(0, 2), (2, 4)]


def test_import_files_copies_with_ordered_names(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    source = tmp_path / 'sticker_abc123.webp'
    source.write_bytes(b'RIFF1234WEBP')
    result = story.import_files([{'path': str(source), 'id': 'abc123'}])
    assert result['imported'] == 1
    imported = Path(result['items'][0]['path'])
    assert imported.name.startswith('抖音表情_001')
    assert imported.read_bytes() == b'RIFF1234WEBP'
    again = story.import_files([{'path': str(source), 'id': 'abc123'}])
    assert again['items'][0]['path'] == result['items'][0]['path']


def test_project_requires_voice_subtitles_and_image(tmp_path):
    story = EmojiStory(tmp_path / 'data', make_library(tmp_path))
    base = {'text': '话', 'takeId': 'a' * 32, 'duration': 2,
            'imageId': 'galgame表情包/a.webp', 'cues': [{'start': 0, 'end': 2, 'text': '话'}]}
    for key, message in [('takeId', '还没配音'), ('cues', '还没对齐字幕'), ('imageId', '还没选表情包')]:
        row = {**base, key: [] if key == 'cues' else ''}
        with pytest.raises(ValueError, match=message):
            story.project([row])


def make_wav(path, seconds=1.2, rate=16000):
    import wave
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b'\x00\x00' * int(rate * seconds))


def make_tone_wav(path, plan, rate=16000):
    """按 [(类型, 秒)] 拼一条有人声段的 WAV：tone 是正弦，silence 是静音。"""
    import wave

    import numpy as np
    chunks = []
    for kind, seconds in plan:
        count = int(rate * seconds)
        if kind == 'tone':
            timeline = np.arange(count) / rate
            chunks.append((np.sin(2 * np.pi * 220 * timeline) * 0.6 * 32767).astype(np.int16))
        else:
            chunks.append(np.zeros(count, dtype=np.int16))
    data = np.concatenate(chunks)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(data.tobytes())


def test_split_rows_cuts_whole_audio_by_speech_segments(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    whole = tmp_path / '整篇.wav'
    make_tone_wav(whole, [('tone', 2), ('silence', 1.5), ('tone', 2),
                          ('silence', 1.5), ('tone', 2)])
    audio = story.import_audio(whole.name, whole.read_bytes())
    result = story.split_rows(audio['id'], ['第一段话', '第二段话', '第三段话'])
    rows = result['rows']
    assert len(rows) == 3
    assert [row['text'] for row in rows] == ['第一段话', '第二段话', '第三段话']
    assert all(row['audioId'].endswith('.wav') for row in rows)
    assert all(len(row['audioId']) == 20 for row in rows)          # 16 位 hash + .wav
    assert all((story.audio_root / row['audioId']).is_file() for row in rows)
    assert [round(row['duration'], 1) for row in rows] == pytest.approx([2, 2, 2], abs=0.2)
    assert all(row['cues'] for row in rows)
    assert story._wav_duration(story.audio_root / rows[0]['audioId']) > 1.9


def test_split_rows_falls_back_to_char_ratio_when_counts_differ(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    whole = tmp_path / '整篇.wav'
    make_tone_wav(whole, [('tone', 2), ('silence', 1.5), ('tone', 2),
                          ('silence', 1.5), ('tone', 2)])
    audio = story.import_audio(whole.name, whole.read_bytes())
    rows = story.split_rows(audio['id'], ['短', '这一段的字多得很这一段的字多得很'])['rows']
    assert len(rows) == 2
    assert rows[0]['duration'] < rows[1]['duration']
    assert sum(row['duration'] for row in rows) > 4
    assert all(row['cues'] for row in rows)


def test_split_rows_rejects_bad_input(tmp_path):
    story = EmojiStory(tmp_path / 'data', make_library(tmp_path))
    with pytest.raises(ValueError, match='先拆出故事段落'):
        story.split_rows('../outside.wav', [])
    with pytest.raises(ValueError, match='音频编号不正确'):
        story.split_rows('../outside.wav', ['话'])


def test_transcribe_rows_groups_paragraphs_and_cuts_audio(tmp_path, monkeypatch):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    whole = tmp_path / '整篇.wav'
    make_wav(whole, seconds=6)
    audio = story.import_audio(whole.name, whole.read_bytes())

    import subtitle_asr

    def fake_recognize(path, model_root, **kwargs):
        return {
            'cues': [
                {'start': 0.2, 'end': 2.0, 'text': '第一句。'},
                {'start': 2.0, 'end': 2.6, 'text': '第二句。'},
                {'start': 4.2, 'end': 5.8, 'text': '第三段话。'},
            ],
            'duration': 6.0, 'device': 'cpu', 'model': 'fake',
        }

    monkeypatch.setattr(subtitle_asr, 'recognize', fake_recognize)
    result = story.transcribe_rows(audio['id'])
    rows = result['rows']
    assert len(rows) == 2
    assert rows[0]['text'] == '第一句。第二句。'
    assert rows[1]['text'] == '第三段话。'
    assert result['text'] == '第一句。第二句。\n第三段话。'
    assert rows[0]['cues'][0]['start'] == pytest.approx(0.2, abs=0.01)
    assert rows[1]['cues'][0]['start'] > 0
    assert all((story.audio_root / row['audioId']).is_file() for row in rows)


def test_align_whole_uses_speech_segments_and_original_text(tmp_path, monkeypatch):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    whole = tmp_path / '整篇.wav'
    make_wav(whole, seconds=6)
    audio = story.import_audio(whole.name, whole.read_bytes())

    import subtitle_asr

    def fake_recognize(path, model_root, **kwargs):
        return {
            'cues': [{'start': 0.0, 'end': 6.0, 'text': '到了晚上宿舍灯关了你一个人戴着耳机'}],
            'segments': [
                {'start': 0.0, 'end': 1.6, 'text': '到了晚上'},
                {'start': 1.6, 'end': 3.2, 'text': '宿舍灯关了'},
                {'start': 3.2, 'end': 5.0, 'text': '你一个人戴着耳机'},
            ],
            'duration': 6.0, 'device': 'cpu', 'model': 'fake',
        }

    monkeypatch.setattr(subtitle_asr, 'recognize', fake_recognize)
    result = story.align_whole(['到了晚上，宿舍灯关了。', '你一个人戴着耳机。'], audio['id'])
    rows = result['rows']
    assert len(rows) == 2
    assert rows[0]['text'] == '到了晚上，宿舍灯关了。'
    assert rows[0]['end'] == pytest.approx(3.2, abs=0.4)
    assert rows[1]['start'] == rows[0]['end']
    assert rows[1]['whole'] is True
    assert all(cue['end'] > cue['start'] for row in rows for cue in row['cues'])


def test_align_whole_reuses_segments_without_recognizing_again(tmp_path, monkeypatch):
    """听写已经出过句时间，对齐就不要再跑一遍识别。"""
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    whole = tmp_path / '整篇.wav'
    make_wav(whole, seconds=6)
    audio = story.import_audio(whole.name, whole.read_bytes())

    import subtitle_asr

    def boom(*args, **kwargs):
        raise AssertionError('不该再识别一遍')

    monkeypatch.setattr(subtitle_asr, 'recognize', boom)
    segments = [
        {'start': 0.0, 'end': 1.6, 'text': '到了晚上'},
        {'start': 1.6, 'end': 3.2, 'text': '宿舍灯关了'},
        {'start': 3.2, 'end': 5.0, 'text': '你一个人戴着耳机'},
    ]
    result = story.align_whole(['到了晚上，宿舍灯关了。', '你一个人戴着耳机。'], audio['id'], segments)
    rows = result['rows']
    assert [row['text'] for row in rows] == ['到了晚上，宿舍灯关了。', '你一个人戴着耳机。']
    assert rows[0]['end'] == pytest.approx(3.2, abs=0.4)
    assert rows[1]['start'] == rows[0]['end']
    assert rows[-1]['end'] == pytest.approx(6.0, abs=0.2)


def test_project_whole_keeps_one_audio_for_all_rows(tmp_path):
    story = EmojiStory(tmp_path / 'data', make_library(tmp_path))
    whole = tmp_path / '整篇.wav'
    make_wav(whole, seconds=6)
    audio = story.import_audio(whole.name, whole.read_bytes())
    rows = [{
        'text': '第一段', 'start': 0.0, 'end': 2.5, 'duration': 2.5,
        'imageId': 'galgame表情包/a.webp',
        'cues': [{'start': 0.0, 'end': 2.5, 'text': '第一段'}],
    }, {
        'text': '第二段', 'start': 2.5, 'end': 6.0, 'duration': 3.5,
        'imageId': 'galgame表情包/b.png',
        'cues': [{'start': 0.0, 'end': 3.5, 'text': '第二段'}],
    }]
    project = story.project_whole(rows, audio['id'])
    lines = project['script']['rows']
    assert project['script']['audioOnce'] is True
    assert lines[0]['audio']['audioId'] == audio['id']
    assert lines[1]['audio'] == {}
    assert (lines[0]['start'], lines[0]['end']) == (0.0, 2.5)
    assert lines[1]['start'] == 2.5


def test_import_audio_normalizes_and_project_uses_audio_id(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    source = tmp_path / '外部配音.WAV'
    make_wav(source)
    result = story.import_audio(source.name, source.read_bytes())
    assert result['id'].endswith('.wav')
    assert result['duration'] == pytest.approx(1.2, abs=0.01)
    assert story.import_audio(source.name, source.read_bytes())['id'] == result['id']

    project = story.project([{
        'text': '导入配音', 'audioId': result['id'], 'duration': 1.2,
        'imageId': 'galgame表情包/a.webp',
        'cues': [{'start': 0, 'end': 1.2, 'text': '导入配音'}],
    }])
    audio = project['script']['rows'][0]['audio']
    assert audio['audioId'] == result['id']
    assert Path(audio['path']).is_file()

    with pytest.raises(ValueError, match='音频编号不正确'):
        story.audio_path('../outside.wav')


def test_new_audio_routes_are_registered():
    import production_api
    for action in ('split-audio', 'transcribe'):
        assert f'/api/emoji-story/{action}' in production_api.POST_PATHS


def test_reveal_route_selects_file_inside_library_only(tmp_path, monkeypatch):
    # 素材库预览里“在文件夹中显示”：在资源管理器里选中库内那张图；
    # 库外的路径（穿越）和不存在的图都不给开。
    import os
    import subprocess

    import production_api
    from production_api import ProductionAPI
    from sprite_library import SpriteLibrary

    out_root = tmp_path / 'out'
    out_root.mkdir()
    service = ProductionAPI(tmp_path / 'data', out_root, SpriteLibrary(out_root / 'Sprites'))
    service.emoji_story = EmojiStory(tmp_path / 'data', make_library(tmp_path))
    launched = []
    monkeypatch.setattr(os, 'name', 'nt')
    monkeypatch.setattr(subprocess, 'Popen', lambda args: launched.append(args))

    class Handler:
        json = None

        def send_json(self, obj):
            self.json = obj

    handler = Handler()
    assert service.post(handler, '/api/emoji-story/reveal', {'id': 'galgame表情包/b.png'}) is not False
    assert handler.json['selected'] is True
    assert Path(handler.json['path']) == service.emoji_story.library_root / 'galgame表情包' / 'b.png'
    assert launched[0][0] == 'explorer' and launched[0][1].endswith('b.png')
    assert '/api/emoji-story/reveal' in production_api.POST_PATHS

    with pytest.raises(ValueError, match='表情包路径不正确'):
        service.post(Handler(), '/api/emoji-story/reveal', {'id': '../../outside.png'})
    with pytest.raises(ValueError, match='表情包不存在'):
        service.post(Handler(), '/api/emoji-story/reveal', {'id': 'galgame表情包/没有这张.png'})
    assert len(launched) == 1
