"""导出草稿：片段收集 + 真正生成一份草稿再解回来核对。"""
import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest

import forge_export

DRAFTS = Path(__file__).resolve().parents[1]


def make_wav(path: Path, seconds: float = 1.0, rate: int = 16000):
    frames = int(rate * seconds)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b'\x00\x00' * frames)
    return path


def make_png(path: Path):
    from PIL import Image
    Image.new('RGB', (64, 36), (20, 30, 40)).save(path)
    return path


def project_of(tmp_path, rows, background='', bgm=''):
    return {'name': '测试集', 'kind': 'drama', 'audioMode': 'perLine',
            'background': {'path': str(background)}, 'bgm': {'path': str(bgm)},
            'script': {'mode': 'drama', 'rows': rows}}


def test_collect_clips_places_whole_audio_once(tmp_path):
    wav = make_wav(tmp_path / 'whole.wav', 6.0)
    rows = [
        {'kind': 'line', 'text': '第一段', 'start': 0.0, 'end': 2.5,
         'audio': {'path': str(wav), 'duration': 6.0},
         'cues': [{'text': '第一段', 'start': 0.0, 'end': 2.5}]},
        {'kind': 'line', 'text': '第二段', 'start': 2.5, 'end': 6.0,
         'audio': {},
         'cues': [{'text': '第二段', 'start': 0.0, 'end': 3.5}]},
    ]
    project = project_of(tmp_path, rows)
    project['script']['audioOnce'] = True
    audio_clips, cues, _cards, problems = forge_export.collect_clips(
        project, lambda row: row['audio'].get('path') or '')
    assert problems == []
    assert len(audio_clips) == 1
    assert audio_clips[0]['start'] == 0.0
    assert audio_clips[0]['duration'] == pytest.approx(6.0)
    # 字幕仍按各段绝对起点铺，不跟着那条音频走
    assert cues[0]['start'] == 0.0
    assert cues[-1]['start'] == pytest.approx(2.5)
    assert cues[-1]['end'] == pytest.approx(6.0)


def test_collect_clips_handles_both_audio_shapes(tmp_path):
    wav = make_wav(tmp_path / 'a.wav', 2.0)
    rows = [
        {'kind': 'beat', 'text': '', 'start': 0, 'end': 1.2},
        {'kind': 'line', 'text': '第一句', 'start': 0,
         'audio': {'path': str(wav), 'duration': 2.0},
         'cues': [{'text': '第一句', 'start': 0, 'end': 1.0}]},
        {'kind': 'line', 'text': '第二句', 'start': 2.2,
         'audio': 'b.wav', 'audioPath': str(wav), 'duration': 1.5,
         'cues': [{'text': '第二句', 'start': 0.1, 'end': 1.4}]},
    ]
    audio_clips, cues, cards, problems = forge_export.collect_clips(project_of(tmp_path, rows), lambda row: row['audio']['path'] if isinstance(row['audio'], dict) else row['audioPath'])
    assert len(audio_clips) == 2
    assert audio_clips[1]['start'] == 2.2
    # 第二条的 cue 是相对该行音频起的，换算成绝对时间要加 2.2
    assert [round(cue['start'], 2) for cue in cues] == [0.0, 2.3]
    assert problems == []


def test_collect_clips_reports_missing_audio(tmp_path):
    rows = [{'kind': 'line', 'text': '没配音', 'start': 0, 'audio': None}]
    audio_clips, cues, cards, problems = forge_export.collect_clips(project_of(tmp_path, rows), lambda row: '')
    assert audio_clips == []
    assert any('还没配音' in text for text in problems)


def test_collect_clips_keeps_beat_cards(tmp_path):
    rows = [
        {'kind': 'beat', 'start': 0, 'end': 1.2, 'overlay': '第一轮Round 1'},
        {'kind': 'beat', 'start': 5, 'end': 6, 'overlay': ''},              # 空的不算
        {'kind': 'line', 'text': '台词', 'start': 1.2, 'audio': None},
    ]
    _, _, cards, _ = forge_export.collect_clips(project_of(tmp_path, rows), lambda row: '')
    assert len(cards) == 1
    assert cards[0]['text'] == '第一轮Round 1'
    assert cards[0]['start'] == 0 and cards[0]['end'] == 1.2


def test_build_requires_audio(tmp_path):
    with pytest.raises(ValueError, match='配音'):
        forge_export.build(project_of(tmp_path, []), {'draftDirectory': str(tmp_path)}, lambda row: '')


def test_build_requires_background(tmp_path):
    wav = make_wav(tmp_path / 'a.wav')
    rows = [{'kind': 'line', 'text': '有配音', 'start': 0,
             'audio': {'path': str(wav), 'duration': 1.0}}]
    with pytest.raises(ValueError, match='背景'):
        forge_export.build(project_of(tmp_path, rows), {'draftDirectory': str(tmp_path)},
                           lambda row: row['audio']['path'])


def test_build_creates_decodable_draft(tmp_path):
    pytest.importorskip('pyJianYingDraft')
    wav = make_wav(tmp_path / 'a.wav', 1.5)
    background = make_png(tmp_path / 'bg.png')
    rows = [
        {'kind': 'line', 'text': '你好', 'start': 0,
         'audio': {'path': str(wav), 'duration': 1.5},
         'cues': [{'text': '你好', 'start': 0, 'end': 1.4}]},
    ]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project_of(tmp_path, rows, background), {'draftDirectory': str(output)},
                                lambda row: row['audio']['path'])
    final = Path(result['path'])
    assert final.is_dir() and (final / 'media').is_dir()
    assert result['audio'] == 1 and result['cues'] == 1
    data = json.loads((final / 'draft_content.json').read_text(encoding='utf-8'))
    assert [track['type'] for track in data['tracks']] == ['video', 'audio', 'text']
    # 素材路径要指向最终目录，而不是临时构建目录
    for material in data['materials']['videos'] + data['materials']['audios']:
        assert '.forge-building-' not in material['path']
        assert Path(material['path']).is_file()
    assert data['duration'] == 1_500_000
    # 字幕要落成「真字幕」且带描边：压在浅色/花背景上，没有黑边根本看不清。
    # 这条是端到端验的——从 build 写盘再读回来，不是只测 apply_subtitle_style。
    subtitle = data['materials']['texts'][0]
    assert subtitle['type'] == 'subtitle'
    style = json.loads(subtitle['content'])['styles'][0]
    assert style['strokes'][0]['width'] == forge_export.SUBTITLE_BORDER_WIDTH
    assert subtitle['border_color'] == '#000000'
    # 素材要登记进 draft_meta_info.json，否则剪映左侧素材库是空的
    meta = json.loads((final / 'draft_meta_info.json').read_text(encoding='utf-8'))
    entries = next(group['value'] for group in meta['draft_materials'] if group['type'] == 0)
    assert len(entries) == 2                      # 1 张背景 + 1 段音频
    assert all(Path(item['file_Path']).is_file() for item in entries)
    assert meta['draft_name'] and meta['draft_fold_path'] == str(final)
    # 封面：剪映首页的草稿卡片显示它，没有就是一片空白
    cover = final / 'draft_cover.jpg'
    assert cover.is_file() and cover.stat().st_size > 0
    assert meta['draft_cover'] == str(cover)


def test_build_refuses_missing_directory(tmp_path):
    wav = make_wav(tmp_path / 'a.wav')
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': 'x', 'start': 0, 'audio': {'path': str(wav), 'duration': 1.0}}]
    with pytest.raises(ValueError, match='输出目录'):
        forge_export.build(project_of(tmp_path, rows, background),
                           {'draftDirectory': str(tmp_path / '不存在')}, lambda row: row['audio']['path'])


def test_collect_props_reads_cue_insert(tmp_path):
    image = make_png(tmp_path / '信封.png')
    rows = [{'kind': 'line', 'start': 2.0, 'cues': [
        {'start': 0, 'end': 1.5, 'text': 'a', 'insert': {'type': 'image', 'path': str(image)}},
        {'start': 1.5, 'end': 3.0, 'text': 'b'},
        {'start': 3.0, 'end': 4.0, 'text': 'c', 'insert': {'type': 'image', 'path': str(tmp_path / '没了.png')}},
    ]}]
    props = forge_export.collect_props(project_of(tmp_path, rows))
    assert len(props) == 1
    assert props[0]['start'] == 2.0 and props[0]['end'] == 3.5
    assert props[0]['path'].endswith('信封.png')


def test_build_adds_prop_track(tmp_path):
    pytest.importorskip('pyJianYingDraft')
    wav = make_wav(tmp_path / 'a.wav', 3.0)
    background = make_png(tmp_path / 'bg.png')
    prop = make_png(tmp_path / '信纸.png')
    rows = [{'kind': 'line', 'text': '你好', 'start': 0,
             'audio': {'path': str(wav), 'duration': 3.0},
             'cues': [{'text': '你好', 'start': 0, 'end': 1.5, 'insert': {'type': 'image', 'path': str(prop)}}]}]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project_of(tmp_path, rows, background), {'draftDirectory': str(output)},
                                lambda row: row['audio']['path'])
    assert result['props'] == 1
    data = json.loads((Path(result['path']) / 'draft_content.json').read_text(encoding='utf-8'))
    names = [track['name'] for track in data['tracks']]
    assert '道具' in names
    prop_track = next(track for track in data['tracks'] if track['name'] == '道具')
    assert len(prop_track['segments']) == 1
    # 表情大小默认 0.92，居中（剪映 scale 相对适应画布算）
    segment = prop_track['segments'][0]
    assert segment['clip']['scale']['x'] == pytest.approx(forge_export.EMOJI_SCALE)
    assert segment['clip']['scale']['y'] == pytest.approx(forge_export.EMOJI_SCALE)
    assert segment['clip']['transform']['x'] == 0 and segment['clip']['transform']['y'] == 0


def test_build_props_are_contiguous_and_scalable(tmp_path):
    """表情段首尾相接不留空档，占比可由 options 覆盖。"""
    pytest.importorskip('pyJianYingDraft')
    wav = make_wav(tmp_path / 'a.wav', 6.0)
    background = make_png(tmp_path / 'bg.png')
    first = make_png(tmp_path / '一.png')
    second = make_png(tmp_path / '二.png')
    rows = [{'kind': 'line', 'text': '第一句', 'start': 0,
             'audio': {'path': str(wav), 'duration': 3.0},
             'cues': [{'text': '第一句', 'start': 0, 'end': 3.0, 'insert': {'type': 'image', 'path': str(first)}}]},
            {'kind': 'line', 'text': '第二句', 'start': 3.5,
             'audio': {'path': str(wav), 'duration': 2.0},
             'cues': [{'text': '第二句', 'start': 3.5, 'end': 5.5, 'insert': {'type': 'image', 'path': str(second)}}]}]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project_of(tmp_path, rows, background),
                                {'draftDirectory': str(output), 'emojiScale': 0.5},
                                lambda row: row['audio']['path'])
    data = json.loads((Path(result['path']) / 'draft_content.json').read_text(encoding='utf-8'))
    prop_track = next(track for track in data['tracks'] if track['name'] == '道具')
    segments = sorted(prop_track['segments'], key=lambda item: item['target_timerange']['start'])
    assert len(segments) == 2
    # 第一张一直挂到第二张开始，中间不露黑：段与段首尾相接
    first, second = segments
    assert first['target_timerange']['start'] == 0
    assert first['target_timerange']['start'] + first['target_timerange']['duration'] == second['target_timerange']['start']
    assert segments[0]['clip']['scale']['x'] == pytest.approx(0.5)
    # 超出区间夹回上限
    assert forge_export._emoji_scale({'emojiScale': 9}) == forge_export.EMOJI_SCALE_MAX
    assert forge_export._emoji_scale({}) == pytest.approx(forge_export.EMOJI_SCALE)


def test_build_respects_include_switches(tmp_path):
    pytest.importorskip('pyJianYingDraft')
    wav = make_wav(tmp_path / 'a.wav', 3.0)
    background = make_png(tmp_path / 'bg.png')
    prop = make_png(tmp_path / '道具.png')
    rows = [
        {'kind': 'beat', 'start': 0, 'end': 1.0, 'overlay': '第一轮'},
        {'kind': 'line', 'text': '你好', 'start': 0,
         'audio': {'path': str(wav), 'duration': 3.0},
         'cues': [{'text': '你好', 'start': 0, 'end': 1.5, 'insert': {'type': 'image', 'path': str(prop)}}]},
    ]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project_of(tmp_path, rows, background),
                                {'draftDirectory': str(output), 'includeCards': False, 'includeProps': False},
                                lambda row: row['audio']['path'])
    assert result['cards'] == 0 and result['props'] == 0
    data = json.loads((Path(result['path']) / 'draft_content.json').read_text(encoding='utf-8'))
    names = [track['name'] for track in data['tracks']]
    assert '文字卡' not in names and '道具' not in names


def test_collect_sprites_per_cue_pose_override(tmp_path):
    """姿势可以逐句换：成品稿里同一集会用到 3~4 种姿势。"""
    library = tmp_path / 'lib'
    folder = library / '作品' / '甲'
    folder.mkdir(parents=True)
    for group in ('姿势A_衣服', '姿势B_衣服'):
        for expression in ('平静', '害羞'):
            (folder / f'甲_{group}_{expression}.png').write_bytes(b'png')
    project = {
        'roles': [{'id': 'r1', 'name': '甲', 'portrait': {
            'work': '作品', 'role': '甲', 'group': '姿势A_衣服'}}],
        'script': {'rows': [{'kind': 'line', 'start': 0, 'cues': [
            {'start': 0, 'end': 1, 'text': 'a', 'cast': {'r1': '平静'}},
            {'start': 1, 'end': 2, 'text': 'b', 'cast': {'r1': '平静'},
             'pose': {'r1': '姿势B_衣服'}},          # 这一句换姿势
            {'start': 2, 'end': 3, 'text': 'c', 'cast': {'r1': '害羞'}},   # 不写就沿用 B
        ]}]},
    }
    timeline = forge_export.collect_sprites(project, library)['r1']
    names = [Path(item[2]).name for item in timeline]
    assert names[0] == '甲_姿势A_衣服_平静.png'
    assert names[-1] == '甲_姿势B_衣服_害羞.png'


def test_plan_describes_tracks_without_writing(tmp_path):
    """导出预览：只算轨道，不写任何文件。"""
    wav = make_wav(tmp_path / 'a.wav', 3.0)
    background = make_png(tmp_path / 'bg.png')
    prop = make_png(tmp_path / '道具.png')
    rows = [
        {'kind': 'beat', 'start': 0, 'end': 1.0, 'overlay': '第一轮'},
        {'kind': 'line', 'text': '你好', 'start': 0,
         'audio': {'path': str(wav), 'duration': 3.0},
         'cues': [{'text': '你好', 'start': 0, 'end': 1.5, 'insert': {'type': 'image', 'path': str(prop)}},
                  {'text': '再见', 'start': 1.5, 'end': 3.0}]},
    ]
    project = project_of(tmp_path, rows, background)
    before = set(p.name for p in tmp_path.iterdir())
    result = forge_export.plan(project, lambda row: row['audio']['path'])
    assert set(p.name for p in tmp_path.iterdir()) == before      # 没写任何文件
    assert result['duration'] == 3.0
    names = [track['name'] for track in result['tracks']]
    assert names[:2] == ['背景', '对白'] or '背景' in names
    subtitle = next(track for track in result['tracks'] if track['name'] == '字幕')
    assert len(subtitle['segments']) == 2
    assert subtitle['segments'][0]['label'] == '你好'
    assert result['counts']['cues'] == 2 and result['counts']['cards'] == 1


def test_plan_reports_missing_bgm(tmp_path):
    wav = make_wav(tmp_path / 'a.wav', 2.0)
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': 'x', 'start': 0, 'audio': {'path': str(wav), 'duration': 2.0}}]
    project = project_of(tmp_path, rows, background, bgm=str(tmp_path / '没有.wav'))
    result = forge_export.plan(project, lambda row: row['audio']['path'])
    assert any('BGM' in text for text in result['warnings'])


def test_plan_segments_carry_row_and_cue_for_navigation(tmp_path):
    """点预览里的字幕块要能跳回 ④，所以 plan 必须带 rowId / cueIndex。"""
    wav = make_wav(tmp_path / 'a.wav', 3.0)
    background = make_png(tmp_path / 'bg.png')
    rows = [{'id': 'row-1', 'kind': 'line', 'text': '你好', 'start': 0,
             'audio': {'path': str(wav), 'duration': 3.0},
             'cues': [{'text': '第一句', 'start': 0, 'end': 1.4},
                      {'text': '第二句', 'start': 1.5, 'end': 3.0}]}]
    result = forge_export.plan(project_of(tmp_path, rows, background), lambda row: row['audio']['path'])
    subtitle = next(track for track in result['tracks'] if track['name'] == '字幕')
    assert [segment['rowId'] for segment in subtitle['segments']] == ['row-1', 'row-1']
    assert [segment['cueIndex'] for segment in subtitle['segments']] == [0, 1]


def test_default_directory_points_at_jianying_drafts():
    # 本机应该能自动找到剪映草稿箱；找不到时返回空串也可以接受
    value = forge_export.default_directory()
    assert value == '' or 'JianyingPro' in value


def test_subtitle_style_turns_text_into_real_subtitle(tmp_path):
    content = {
        'materials': {'texts': [
            {'id': 't1', 'type': 'text', 'font_size': 15.0, 'letter_spacing': 0.0,
             'content': json.dumps({'text': '呐，欧尼', 'styles': [
                 {'size': 8.0, 'strokes': [{'width': 0.06}]}]})},
            {'id': 't2', 'type': 'text', 'font_size': 15.0,
             'content': json.dumps({'text': 'ROUND 1', 'styles': [{'size': 15.0}]})},
        ]},
        'tracks': [
            {'type': 'text', 'name': '字幕', 'segments': [
                {'material_id': 't1', 'clip': {'transform': {'x': 0.3, 'y': 0.2}}}]},
            {'type': 'text', 'name': '文字卡', 'segments': [
                {'material_id': 't2', 'clip': {'transform': {'x': 0, 'y': 0}}}]},
            {'type': 'audio', 'segments': [{'clip': {'transform': {'x': 0, 'y': 0}}}]},
        ],
    }
    forge_export.apply_subtitle_style(content, '')
    material = content['materials']['texts'][0]
    assert material['type'] == 'subtitle'
    assert material['font_size'] == 5.0
    assert abs(material['letter_spacing'] - 0.05) < 1e-9
    style = json.loads(material['content'])['styles'][0]
    assert style['size'] == 5.0
    # 描边必须留着：字幕压在浅色/花背景上，没有黑边根本看不清。
    # 参数照你手工精修的 EP05 成品草稿实测值（黑边 width 0.08）。
    strokes = style['strokes']
    assert strokes and strokes[0]['width'] == forge_export.SUBTITLE_BORDER_WIDTH
    assert strokes[0]['content']['solid']['color'] == [0.0, 0.0, 0.0]
    assert material['border_color'] == '#000000'
    assert material['border_width'] == forge_export.SUBTITLE_BORDER_WIDTH
    assert style['useLetterColor'] is True
    # 成片里字幕是粗体，常规字重排出来偏瘦。
    assert style['bold'] is True
    # 材质层的描边字段也要有，否则剪映「字幕」面板里的描边开关显示成关闭
    assert material['border_alpha'] == 1.0
    assert style['fill']['content']['render_type'] == 'solid'
    assert content['tracks'][0]['segments'][0]['clip']['transform'] == {'x': 0.0, 'y': -0.72963}
    # 文字卡不能被改成字幕；音频轨也不能被动
    card = content['materials']['texts'][1]
    assert card['type'] == 'text'
    assert content['tracks'][1]['segments'][0]['clip']['transform'] == {'x': 0, 'y': 0}
    assert content['tracks'][2]['segments'][0]['clip']['transform'] == {'x': 0, 'y': 0}


def test_subtitle_style_sets_font_when_available(tmp_path):
    install = tmp_path / 'jianying'
    font = install / 'Resources' / 'Font' / 'SystemFont' / 'zh-hans.ttf'
    font.parent.mkdir(parents=True)
    font.write_bytes(b'font')
    content = {'materials': {'texts': [
        {'id': 't1', 'type': 'text', 'content': json.dumps({'styles': [{'size': 8.0}]})}]},
        'tracks': [{'type': 'text', 'name': '字幕', 'segments': [{'material_id': 't1'}]}]}
    forge_export.apply_subtitle_style(content, str(install))
    style = json.loads(content['materials']['texts'][0]['content'])['styles'][0]
    assert style['font']['path'].endswith('Resources/Font/SystemFont/zh-hans.ttf')


def test_collect_sprites_merges_same_expression(tmp_path):
    library = tmp_path / 'lib'
    folder = library / '作品' / '角色'
    folder.mkdir(parents=True)
    for expression in ('平静', '害羞'):
        (folder / f'角色_姿势A_衣服_{expression}.png').write_bytes(b'png')
    project = {
        'roles': [{'id': 'r1', 'name': '甲', 'portrait': {'work': '作品', 'role': '角色', 'group': '姿势A_衣服'}}],
        'script': {'rows': [{'kind': 'line', 'start': 0, 'cues': [
            {'start': 0, 'end': 1, 'text': 'a', 'cast': {'r1': '平静'}},
            {'start': 1, 'end': 2, 'text': 'b', 'cast': {'r1': '平静'}},   # 表情没变 → 合并
            {'start': 2.5, 'end': 3.5, 'text': 'c', 'cast': {'r1': '害羞'}},
        ]}]},
    }
    clips = forge_export.collect_sprites(project, library)
    timeline = clips['r1']
    assert len(timeline) == 2
    # 表情没变就一直铺（中间那句的空隙也补上），变的时候才切
    assert timeline[0][0] == 0 and abs(timeline[0][1] - 2.5) < 1e-6
    assert timeline[1][0] == 2.5 and timeline[1][1] == 3.5
    assert timeline[0][1] == timeline[1][0]          # 首尾相接，不留缝
    assert timeline[0][2].endswith('平静.png')


def test_collect_sprites_keeps_listener_on_screen(tmp_path):
    """听的人也要在场：只在 cast 里写了说话的人，另一个角色照样全程铺满且不留缝。"""
    library = tmp_path / 'lib'
    folder = library / '作品' / '甲'
    folder.mkdir(parents=True)
    for expression in ('平静', '害羞'):
        (folder / f'甲_姿势A_衣服_{expression}.png').write_bytes(b'png')
    project = {
        'roles': [
            {'id': 'r1', 'name': '甲', 'portrait': {'work': '作品', 'role': '甲', 'group': '姿势A_衣服'}},
            {'id': 'r2', 'name': '乙', 'portrait': {'work': '作品', 'role': '甲', 'group': '姿势A_衣服'}},
        ],
        'script': {'rows': [{'kind': 'line', 'start': 0, 'cues': [
            {'start': 0, 'end': 1, 'text': 'a', 'cast': {'r1': '害羞'}},
            {'start': 1.6, 'end': 2, 'text': 'b', 'cast': {'r2': '害羞'}},
        ]}]},
    }
    clips = forge_export.collect_sprites(project, library)
    assert set(clips) == {'r1', 'r2'}
    for role_id in ('r1', 'r2'):
        timeline = clips[role_id]
        assert timeline[0][0] == 0 and abs(timeline[-1][1] - 2) < 1e-6   # 全程覆盖
        for earlier, later in zip(timeline, timeline[1:]):
            assert abs(earlier[1] - later[0]) < 1e-6                     # 首尾相接


def test_collect_sprites_skips_roles_without_portrait(tmp_path):
    project = {
        'roles': [{'id': 'r1', 'name': '甲'}],
        'script': {'rows': [{'kind': 'line', 'start': 0,
                             'cues': [{'start': 0, 'end': 1, 'text': 'a', 'cast': {'r1': '平静'}}]}]},
    }
    assert forge_export.collect_sprites(project, tmp_path) == {}


def test_build_adds_one_track_per_role(tmp_path):
    pytest.importorskip('pyJianYingDraft')
    library = tmp_path / 'lib'
    folder = library / '作品' / '角色'
    folder.mkdir(parents=True)
    from PIL import Image
    for expression in ('平静', '害羞'):
        Image.new('RGB', (200, 600), (30, 40, 50)).save(folder / f'角色_姿势A_衣服_{expression}.png')

    wav = make_wav(tmp_path / 'a.wav', 3.0)
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': '你好', 'start': 0,
             'audio': {'path': str(wav), 'duration': 3.0},
             'cues': [{'text': '你好', 'start': 0, 'end': 1.4, 'cast': {'r1': '平静'}},
                      {'text': '再见', 'start': 1.5, 'end': 3.0, 'cast': {'r1': '害羞'}}]}]
    project = project_of(tmp_path, rows, background)
    project['roles'] = [{'id': 'r1', 'name': '甲', 'portrait': {
        'work': '作品', 'role': '角色', 'group': '姿势A_衣服', 'side': 'right', 'mirror': True}}]

    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project, {'draftDirectory': str(output), 'portraitRoot': str(library)},
                                lambda row: row['audio']['path'])
    assert result['sprites'] == 2
    data = json.loads((Path(result['path']) / 'draft_content.json').read_text(encoding='utf-8'))
    types = [track['type'] for track in data['tracks']]
    assert types == ['video', 'video', 'audio', 'text']       # 背景 + 立绘 + 对白 + 字幕
    sprite_track = data['tracks'][1]
    assert sprite_track['name'] == '立绘 甲'
    first = sprite_track['segments'][0]
    assert first['clip']['flip']['horizontal'] is True
    assert abs(first['clip']['scale']['x'] - forge_export.SPRITE_SCALE) < 1e-6
    assert abs(first['clip']['transform']['x'] - forge_export.SIDE_X['right']) < 1e-6


def test_media_pack_copies_same_source_once(tmp_path):
    """同一张图被反复引用只该复制一份。

    立绘轨里「延续上一张表情」很常见，一个角色同一表情能出现十几段。
    以前每次 copy 都建新文件，media/ 里会堆出「xxx_版本2.png」这种副本。
    """
    from draft_media import MediaPack

    source = make_png(tmp_path / '七海_平静.png')
    pack = MediaPack(tmp_path / 'stage', tmp_path / 'final')
    (tmp_path / 'stage').mkdir()

    first = pack.copy(source, '七海_平静')
    second = pack.copy(source, '七海_平静')
    third = pack.copy(source, '另一个名字')

    assert first == second == third
    assert len(list((tmp_path / 'stage').iterdir())) == 1
    assert '版本' not in first.name


def test_media_pack_copies_same_source_once(tmp_path):
    """同一张图被反复引用只该复制一份。

    立绘轨里「延续上一张表情」很常见，一个角色同一表情能出现十几段。
    以前每次 copy 都建新文件，media/ 里会堆出「xxx_版本2.png」这种副本。
    """
    from draft_media import MediaPack

    source = make_png(tmp_path / '七海_平静.png')
    pack = MediaPack(tmp_path / 'stage', tmp_path / 'final')
    (tmp_path / 'stage').mkdir()

    first = pack.copy(source, '七海_平静')
    second = pack.copy(source, '七海_平静')
    third = pack.copy(source, '另一个名字')

    assert first == second == third
    assert len(list((tmp_path / 'stage').iterdir())) == 1
    assert '版本' not in first.name


def make_tone_wav(path: Path, seconds: float = 3.02, rate: int = 16000):
    """带开头杂音的配音：0.1s 短音 + 0.85s 静音 + 2s 说话 + 0.07s 静音。"""
    import math
    import struct
    frames = int(rate * seconds)
    data = bytearray()
    for i in range(frames):
        t = i / rate
        if t < 0.10 or 0.95 <= t < 2.95:
            value = math.sin(2 * math.pi * 440.0 * t)
        else:
            value = 0.0
        data += struct.pack('<h', int(0.5 * 32767 * value))
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(data))
    return path


def test_trim_voice_cuts_leading_filler(tmp_path):
    wav = make_tone_wav(tmp_path / 'line.wav')
    out = tmp_path / 'trimmed.wav'
    head, duration, full = forge_export._trim_voice_wav(wav, out)
    assert abs(head - 0.95) < 0.02
    assert abs(duration - 2.0) < 0.02
    assert abs(full - 3.02) < 0.02
    assert out.is_file()
    with wave.open(str(out), 'rb') as stream:
        assert abs(stream.getnframes() / stream.getframerate() - 2.0) < 0.02


def test_trim_voice_keeps_silent_wav(tmp_path):
    wav = make_wav(tmp_path / 'silent.wav', 1.5)
    out = tmp_path / 'trimmed.wav'
    head, duration, full = forge_export._trim_voice_wav(wav, out)
    assert head is None
    assert abs(duration - 1.5) < 0.01


def test_build_from_template_single_line(tmp_path):
    """模板模式：修音 + 换素材 + SRT 字幕，草稿总长等于配音长度。"""
    pytest.importorskip('pyJianYingDraft')
    from PIL import Image
    wav = make_tone_wav(tmp_path / 'a.wav')
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': '你好再见', 'start': 0, 'roleId': 'r1',
             'audio': {'path': str(wav), 'duration': 3.02},
             'cues': [{'text': '你好', 'start': 0.95, 'end': 1.95, 'cast': {'r1': '平静'}},
                      {'text': '再见', 'start': 1.95, 'end': 2.95, 'cast': {'r1': '害羞'}}]}]
    project = project_of(tmp_path, rows, background)
    library = tmp_path / 'lib'
    folder = library / '作品' / '角色'
    folder.mkdir(parents=True)
    for expression in ('平静', '害羞'):
        Image.new('RGB', (200, 600), (30, 40, 50)).save(folder / f'角色_姿势A_衣服_{expression}.png')
    project['roles'] = [{'id': 'r1', 'name': '甲', 'portrait': {
        'work': '作品', 'role': '角色', 'group': '姿势A_衣服', 'side': 'left'}}]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project, {'draftDirectory': str(output), 'exportMode': 'template',
                                          'portraitRoot': str(library)},
                                lambda row: row['audio']['path'])
    assert result['mode'] == 'template'
    assert len(result['trims']) == 1
    assert abs(result['trims'][0]['head'] - 0.95) < 0.02
    final = Path(result['path'])
    data = json.loads((final / 'draft_content.json').read_text(encoding='utf-8'))
    assert data['duration'] == 2_000_000
    # 字幕按剪完的音频从 0 开始：第一句 0-1.0，第二句 1.0-2.0
    texts = {m['id']: m for m in data['materials']['texts']}
    sub = next(track for track in data['tracks'] if track['name'] == '字幕')
    got = [(s['target_timerange']['start'], s['target_timerange']['duration'],
            json.loads(texts[s['material_id']]['content'])['text']) for s in sub['segments']]
    assert got == [(0, 1_000_000, '你好'), (1_000_000, 1_000_000, '再见')]
    voice = next(track for track in data['tracks'] if track['name'] == '对白')
    assert voice['segments'][0]['target_timerange']['duration'] == 2_000_000
    assert all(max(s['target_timerange']['start'] + s['target_timerange']['duration']
                   for s in track['segments']) == 2_000_000
               for track in data['tracks'] if track['segments'])
    # 素材路径都在新草稿自己的 media/ 里，不指模板；模板用完就删
    for material in data['materials']['videos'] + data['materials']['audios']:
        assert '.forge-template-' not in material['path']
        assert Path(material['path']).is_file()
    assert not list(output.glob('.forge-template-*'))
    assert not list(output.glob('.forge-building-*'))


def two_tone_lines(tmp_path):
    """两行连续对白：每行都是 3.02s 配音（0.95s 开头杂音 + 2s 说话 + 0.07s 尾音），
    第二行起点紧贴第一行记录终点（3.02s），修音后应该排紧成 4.0s。"""
    wav1 = make_tone_wav(tmp_path / 'a.wav')
    wav2 = make_tone_wav(tmp_path / 'b.wav')
    background = make_png(tmp_path / 'bg.png')
    rows = [
        {'kind': 'line', 'text': '第一句', 'start': 0, 'roleId': 'r1',
         'audio': {'path': str(wav1), 'duration': 3.02},
         'cues': [{'text': '你好', 'start': 0.95, 'end': 1.95},
                  {'text': '再见', 'start': 1.95, 'end': 2.95}]},
        {'kind': 'line', 'text': '第二句', 'start': 3.02, 'roleId': 'r1',
         'audio': {'path': str(wav2), 'duration': 3.02},
         'cues': [{'text': '你好', 'start': 0.95, 'end': 1.95},
                  {'text': '再见', 'start': 1.95, 'end': 2.95}]},
    ]
    return project_of(tmp_path, rows, background)


def test_plan_shows_trimmed_durations(tmp_path):
    """plan 预览要显示修音后的时长：两行 3.02s 的配音，预览是 4.0s 不是 6.04s，
    第二行起点 2.0s（不是 3.02s），且不写任何文件。"""
    project = two_tone_lines(tmp_path)
    before = set(p.name for p in tmp_path.iterdir())
    result = forge_export.plan(project, lambda row: row['audio']['path'])
    assert set(p.name for p in tmp_path.iterdir()) == before      # 还是不写文件
    assert result['trimmed'] is True
    assert result['duration'] == 4.0
    assert len(result['trims']) == 2
    assert all(abs(trim['head'] - 0.95) < 0.02 for trim in result['trims'])
    voice = next(track for track in result['tracks'] if track['name'] == '对白')
    assert [(seg['start'], seg['end']) for seg in voice['segments']] == [(0, 2.0), (2.0, 4.0)]
    assert all(seg['trimmed'] for seg in voice['segments'])
    subtitle = next(track for track in result['tracks'] if track['name'] == '字幕')
    assert [(seg['start'], seg['end']) for seg in subtitle['segments']] == [
        (0, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0)]
    assert [seg['rowStart'] for seg in subtitle['segments']] == [0, 0, 2.0, 2.0]


def test_plan_scratch_mode_shows_recorded_durations(tmp_path):
    """scratch 模式的预览按记录时长算（和旧导出一致），不修音也不重排。"""
    project = two_tone_lines(tmp_path)
    result = forge_export.plan(project, lambda row: row['audio']['path'], export_mode='scratch')
    assert result['trimmed'] is False
    assert result['exportMode'] == 'scratch'
    assert result['duration'] == 6.04
    voice = next(track for track in result['tracks'] if track['name'] == '对白')
    assert [(seg['start'], seg['end']) for seg in voice['segments']] == [(0, 3.02), (3.02, 6.04)]
    assert not any('未修音' in text for text in result['warnings'])


def test_plan_labels_untrimmed_estimate_when_wav_missing(tmp_path):
    """配音文件还没生成：预览不能悄悄拿记录时长当实测数，要标成未修音估计。"""
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': '还没配', 'start': 0,
             'audio': {'path': str(tmp_path / '没了.wav'), 'duration': 3.0},
             'cues': [{'text': '还没配', 'start': 0, 'end': 3.0}]}]
    result = forge_export.plan(project_of(tmp_path, rows, background),
                               lambda row: row['audio']['path'])
    assert result['trimmed'] is False
    assert result['duration'] == 3.0          # 只有记录时长可看，先标出来
    assert any('未修音' in text for text in result['warnings'])


def test_plan_silent_wav_is_untrimmed_estimate(tmp_path):
    """文件在但量不到说话声（全静音）：同样是估计，不是实测。"""
    wav = make_wav(tmp_path / 'silent.wav', 3.0)
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': '静音', 'start': 0,
             'audio': {'path': str(wav), 'duration': 3.0}}]
    result = forge_export.plan(project_of(tmp_path, rows, background),
                               lambda row: row['audio']['path'])
    assert result['trimmed'] is False
    assert result['duration'] == 3.0
    assert any('未修音' in text for text in result['warnings'])


def test_reflow_row_starts_preserves_gaps(tmp_path):
    """重排只吃掉修音剪掉的时长：行与行之间原来留的空隙（0.98s）原样保留，
    beat 行（文字卡）也跟着挪。"""
    project = {'script': {'rows': [
        {'kind': 'line', 'start': 0, 'end': 3.02},
        {'kind': 'beat', 'start': 4.0, 'end': 5.0},
        {'kind': 'line', 'start': 5.0, 'end': 8.02},
    ]}}
    shifted = forge_export._reflow_row_starts(project, {0: 1.02})
    assert shifted == 1.02
    rows = project['script']['rows']
    assert (rows[0]['start'], rows[0]['end']) == (0, 3.02)
    assert (rows[1]['start'], rows[1]['end']) == (2.98, 3.98)
    assert (rows[2]['start'], rows[2]['end']) == (3.98, 7.0)


def test_template_build_reflows_row_starts(tmp_path):
    """模板模式导出：修音后第二行往前挪，配音/字幕首尾相接，总长 4.0s。"""
    pytest.importorskip('pyJianYingDraft')
    project = two_tone_lines(tmp_path)
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project, {'draftDirectory': str(output), 'exportMode': 'template'},
                                lambda row: row['audio']['path'])
    assert result['mode'] == 'template'
    assert len(result['trims']) == 2
    assert result['duration'] == 4.0
    final = Path(result['path'])
    data = json.loads((final / 'draft_content.json').read_text(encoding='utf-8'))
    assert data['duration'] == 4_000_000
    voice = next(track for track in data['tracks'] if track['name'] == '对白')
    got_voice = [(s['target_timerange']['start'], s['target_timerange']['duration'])
                 for s in voice['segments']]
    assert got_voice == [(0, 2_000_000), (2_000_000, 2_000_000)]   # 首尾相接，不留空隙
    texts = {m['id']: m for m in data['materials']['texts']}
    sub = next(track for track in data['tracks'] if track['name'] == '字幕')
    got_sub = [(s['target_timerange']['start'], s['target_timerange']['duration'],
                json.loads(texts[s['material_id']]['content'])['text']) for s in sub['segments']]
    assert got_sub == [(0, 1_000_000, '你好'), (1_000_000, 1_000_000, '再见'),
                       (2_000_000, 1_000_000, '你好'), (3_000_000, 1_000_000, '再见')]
    assert all(max(s['target_timerange']['start'] + s['target_timerange']['duration']
                   for s in track['segments']) == 4_000_000
               for track in data['tracks'] if track['segments'])
    assert not list(output.glob('.forge-template-*'))
    assert not list(output.glob('.forge-building-*'))


def test_reflow_row_starts_clamps_overlap_to_contiguous(tmp_path):
    """重排的夹紧：上一行修完只剩 2.0s，下一行就算按位移算出来是 1.48s，
    也不能盖到上一行身上，顶到 2.0s 首尾相接——否则剪映轨道直接报重叠。"""
    project = {'script': {'rows': [
        {'kind': 'line', 'start': 0, 'end': 2.0},       # 已是修音后的 end
        {'kind': 'line', 'start': 2.5, 'end': 5.52},
    ]}}
    forge_export._reflow_row_starts(project, {0: 1.02})
    rows = project['script']['rows']
    assert (rows[0]['start'], rows[0]['end']) == (0, 2.0)
    assert (rows[1]['start'], rows[1]['end']) == (2.0, 5.02)


# ---------------------------------------------------------------------------
# M6：v1 新数据块 → 旧行形状的适配层（normalize_for_export）
# ---------------------------------------------------------------------------

def v1_project(tmp_path, rows, voice_lines=None, subtitle_lines=None, **extra):
    """v1 形状的项目：行上只有 id/roleId/text/emotion，配音和字幕在新块里。"""
    project = {'name': '测试集', 'kind': 'drama', 'audioMode': 'perLine',
               'background': {'path': str(make_png(tmp_path / 'bg.png'))},
               'bgm': {'path': ''},
               'script': {'mode': 'drama', 'rows': rows},
               'voice': {'lines': voice_lines or {}},
               'subtitle': {'lines': subtitle_lines or {}}}
    project.update(extra)
    return project


def test_normalize_maps_voice_and_subtitle_blocks(tmp_path):
    """M3/M4 的块要拼回行上：takeId、时长、毫秒字幕 + head、行级表情。"""
    wav = make_wav(tmp_path / 'a.wav', 2.0)
    rows = [{'id': 'r1', 'roleId': 'c1', 'text': '第一句', 'emotion': '平静'},
            {'id': 'r2', 'roleId': 'c1', 'text': '第二句', 'emotion': '害羞'}]
    voice_lines = {'r1': {'takeId': 'take-1', 'wav': 'take-1', 'durationMs': 2000,
                          'tokens': 50, 'status': 'done'},
                   'r2': {'takeId': 'take-2', 'wav': 'take-2', 'durationMs': 3000,
                          'tokens': 75, 'status': 'done'}}
    subtitle_lines = {'r1': {'cues': [{'startMs': 0, 'endMs': 1000, 'text': '第一句',
                                       'conf': 'SNAPPED'}],
                             'trimmedMs': 2000, 'headTrimMs': 500, 'fullMs': 2500,
                             'cast': {'c1': '平静'}},
                      'r2': {'cues': [{'startMs': 0, 'endMs': 1500, 'text': '第二句',
                                       'conf': 'EST'}],
                             'trimmedMs': 3000, 'headTrimMs': 0, 'fullMs': 3000,
                             'cast': {'c1': '害羞'}}}
    project = v1_project(tmp_path, rows, voice_lines, subtitle_lines)
    out = forge_export.normalize_for_export(project)
    # 原项目不动
    assert 'audio' not in project['script']['rows'][0]
    assert 'kind' not in project['script']['rows'][0]
    got = out['script']['rows']
    assert [row['kind'] for row in got] == ['line', 'line']
    # 行间默认 0.3s：第一行 0 起，第二行 2.0 + 0.3
    assert got[0]['start'] == 0
    assert got[1]['start'] == 2.3
    assert got[0]['audio'] == {'takeId': 'take-1', 'duration': 2.0}
    assert got[1]['audio'] == {'takeId': 'take-2', 'duration': 3.0}
    # 字幕毫秒 → 秒，加回 headTrimMs（500ms）：第一句 0.5–1.5
    assert got[0]['cues'] == [{'start': 0.5, 'end': 1.5, 'text': '第一句',
                               'cast': {'c1': '平静'}}]
    assert got[1]['cues'] == [{'start': 0.0, 'end': 1.5, 'text': '第二句',
                               'cast': {'c1': '害羞'}}]


def test_normalize_uses_wav_path_when_file_exists(tmp_path):
    """wav 是已存在的文件路径时走 path，不当成 takeId。"""
    wav = make_wav(tmp_path / 'a.wav', 1.5)
    rows = [{'id': 'r1', 'roleId': '', 'text': '一句', 'emotion': ''}]
    voice_lines = {'r1': {'wav': str(wav), 'durationMs': 1500, 'status': 'done'}}
    out = forge_export.normalize_for_export(v1_project(tmp_path, rows, voice_lines))
    assert out['script']['rows'][0]['audio'] == {'path': str(wav), 'duration': 1.5}


def test_normalize_respects_explicit_start(tmp_path):
    """行上已经写了 start 的，尊重它；下一行从它往后排。"""
    rows = [{'id': 'r1', 'roleId': '', 'text': '一句', 'emotion': '', 'start': 5.0},
            {'id': 'r2', 'roleId': '', 'text': '二句', 'emotion': ''}]
    voice_lines = {'r1': {'takeId': 't1', 'durationMs': 2000},
                   'r2': {'takeId': 't2', 'durationMs': 1000}}
    out = forge_export.normalize_for_export(v1_project(tmp_path, rows, voice_lines))
    got = out['script']['rows']
    assert got[0]['start'] == 5.0
    assert got[1]['start'] == 7.3     # 5.0 + 2.0 + 0.3


def test_normalize_whole_mode_attaches_whole_to_first_row(tmp_path):
    """口播整段：整段 wav + 整段字幕挂到第一行，其余行只留空 audio（共用）。"""
    wav = make_wav(tmp_path / 'whole.wav', 10.0)
    rows = [{'id': 'r1', 'roleId': '', 'text': '上半句', 'emotion': ''},
            {'id': 'r2', 'roleId': '', 'text': '下半句', 'emotion': ''}]
    project = v1_project(tmp_path, rows)
    project['audioMode'] = 'whole'
    project['voice'] = {'whole': {'wav': str(wav), 'durationMs': 10000, 'tokens': 250}}
    project['subtitle'] = {'whole': {'cues': [{'startMs': 0, 'endMs': 5000, 'text': '上半句'},
                                     {'startMs': 5000, 'endMs': 10000, 'text': '下半句'}],
                                     'trimmedMs': 10000, 'headTrimMs': 0, 'fullMs': 10000}}
    out = forge_export.normalize_for_export(project)
    got = out['script']['rows']
    assert got[0]['audio'] == {'path': str(wav), 'duration': 10.0}
    assert len(got[0]['cues']) == 2
    assert got[0]['cues'][1] == {'start': 5.0, 'end': 10.0, 'text': '下半句', 'cast': {}}
    assert got[1]['audio'] == {}


def test_plan_on_v1_shaped_project(tmp_path):
    """plan() 直接吃 v1 项目：时长按适配后的布局算，字幕条数对得上。"""
    wav1 = make_wav(tmp_path / 'a.wav', 2.0)
    wav2 = make_wav(tmp_path / 'b.wav', 2.0)
    rows = [{'id': 'r1', 'roleId': '', 'text': '第一句', 'emotion': ''},
            {'id': 'r2', 'roleId': '', 'text': '第二句', 'emotion': ''}]
    voice_lines = {'r1': {'wav': str(wav1), 'durationMs': 2000, 'status': 'done'},
                   'r2': {'wav': str(wav2), 'durationMs': 2000, 'status': 'done'}}
    subtitle_lines = {'r1': {'cues': [{'startMs': 0, 'endMs': 2000, 'text': '第一句'}],
                             'trimmedMs': 2000, 'headTrimMs': 0, 'fullMs': 2000},
                      'r2': {'cues': [{'startMs': 0, 'endMs': 2000, 'text': '第二句'}],
                             'trimmedMs': 2000, 'headTrimMs': 0, 'fullMs': 2000}}
    project = v1_project(tmp_path, rows, voice_lines, subtitle_lines)
    result = forge_export.plan(project, lambda row: row['audio']['path'])
    assert result['duration'] == 4.3     # 2.0 + 0.3 + 2.0
    assert result['counts']['audio'] == 2
    assert result['counts']['cues'] == 2
    voice = next(track for track in result['tracks'] if track['name'] == '对白')
    assert [(seg['start'], seg['end']) for seg in voice['segments']] == [(0, 2.0), (2.3, 4.3)]


def test_plan_scratch_mode_keeps_v1_layout(tmp_path):
    """scratch 模式也不修音不重排：适配后的布局就是最终布局。"""
    wav1 = make_wav(tmp_path / 'a.wav', 2.0)
    rows = [{'id': 'r1', 'roleId': '', 'text': '第一句', 'emotion': ''}]
    voice_lines = {'r1': {'wav': str(wav1), 'durationMs': 2000, 'status': 'done'}}
    subtitle_lines = {'r1': {'cues': [{'startMs': 0, 'endMs': 2000, 'text': '第一句'}],
                             'trimmedMs': 2000, 'headTrimMs': 0, 'fullMs': 2000}}
    project = v1_project(tmp_path, rows, voice_lines, subtitle_lines)
    result = forge_export.plan(project, lambda row: row['audio']['path'], export_mode='scratch')
    assert result['exportMode'] == 'scratch'
    assert result['duration'] == 2.0
    assert result['counts']['audio'] == 1


# ---------------------------------------------------------------------------
# M6：导出前备份 + 死媒体文件剪除
# ---------------------------------------------------------------------------

def test_prune_dead_media_files_removes_unreferenced(tmp_path):
    """media/ 里没被 JSON 引用的文件删掉，被引用的留着。"""
    media = tmp_path / 'media'
    media.mkdir()
    (media / 'keep.png').write_bytes(b'1')
    (media / 'dead.png').write_bytes(b'2')
    (media / 'dead.wav').write_bytes(b'3')
    content = {'materials': {'videos': [{'id': 'v1', 'path': '/x/media/keep.png'}],
                              'audios': []}}
    removed = forge_export._prune_dead_media_files(tmp_path, content)
    assert removed == 2
    assert (media / 'keep.png').is_file()
    assert not (media / 'dead.png').exists()
    assert not (media / 'dead.wav').exists()


def test_template_build_backs_up_existing_draft(tmp_path):
    """同名再导一次：旧草稿先打 zip 备份，名字不变，第二次是新的。"""
    pytest.importorskip('pyJianYingDraft')
    wav = make_tone_wav(tmp_path / 'a.wav')
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': '你好再见', 'start': 0, 'roleId': 'r1',
             'audio': {'path': str(wav), 'duration': 3.02},
             'cues': [{'text': '你好', 'start': 0.95, 'end': 1.95, 'cast': {'r1': '平静'}}]}]
    project = project_of(tmp_path, rows, background)
    output = tmp_path / 'drafts'
    output.mkdir()
    opts = {'draftDirectory': str(output), 'name': '测试草稿', 'exportMode': 'template'}
    first = forge_export.build(project, opts, lambda row: row['audio']['path'])
    assert first['backup'] == ''
    assert first['name'] == '测试草稿'
    import zipfile
    second = forge_export.build(project, opts, lambda row: row['audio']['path'])
    assert second['name'] == '测试草稿'
    assert second['backup']
    backup = Path(second['backup'])
    assert backup.is_file() and backup.suffix == '.zip'
    assert backup.parent == output
    with zipfile.ZipFile(backup) as archive:
        assert 'draft_content.json' in archive.namelist()
    assert Path(second['path']).is_dir()


def test_template_build_prunes_dead_media_files(tmp_path):
    """模板模式：被换掉的占位文件不能留在 media/ 里，留下的都得被 JSON 引用。"""
    pytest.importorskip('pyJianYingDraft')
    from PIL import Image
    wav = make_tone_wav(tmp_path / 'a.wav')
    background = make_png(tmp_path / 'bg.png')
    rows = [{'kind': 'line', 'text': '你好再见', 'start': 0, 'roleId': 'r1',
             'audio': {'path': str(wav), 'duration': 3.02},
             'cues': [{'text': '你好', 'start': 0.95, 'end': 1.95, 'cast': {'r1': '平静'}},
                      {'text': '再见', 'start': 1.95, 'end': 2.95, 'cast': {'r1': '害羞'}}]}]
    project = project_of(tmp_path, rows, background)
    library = tmp_path / 'lib'
    folder = library / '作品' / '角色'
    folder.mkdir(parents=True)
    for expression in ('平静', '害羞'):
        Image.new('RGB', (200, 600), (30, 40, 50)).save(folder / f'角色_姿势A_衣服_{expression}.png')
    project['roles'] = [{'id': 'r1', 'name': '甲', 'portrait': {
        'work': '作品', 'role': '角色', 'group': '姿势A_衣服', 'side': 'left'}}]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project, {'draftDirectory': str(output), 'exportMode': 'template',
                                          'portraitRoot': str(library)},
                                lambda row: row['audio']['path'])
    assert result['prunedFiles'] >= 1
    final = Path(result['path'])
    data = json.loads((final / 'draft_content.json').read_text(encoding='utf-8'))
    referenced = {Path(m['path']).name
                  for kind in ('videos', 'audios')
                  for m in data['materials'].get(kind) or []}
    on_disk = {p.name for p in (final / 'media').iterdir() if p.is_file()}
    assert on_disk <= referenced, f'dead files left: {on_disk - referenced}'


def test_template_build_shared_sprite_image_does_not_ambiguous(tmp_path):
    """回归：两个角色共用同一张立绘图（同作品同角色同表情）时，模板模式不能
    报 AmbiguousMaterial——同一个占位文件只建一个素材对象（M6 Box 验收发现）。"""
    pytest.importorskip('pyJianYingDraft')
    from PIL import Image
    wav1 = make_tone_wav(tmp_path / 'a.wav')
    wav2 = make_tone_wav(tmp_path / 'b.wav')
    background = make_png(tmp_path / 'bg.png')
    rows = [
        {'kind': 'line', 'text': '第一句', 'start': 0, 'roleId': 'r1',
         'audio': {'path': str(wav1), 'duration': 3.02},
         'cues': [{'text': '第一句', 'start': 0.95, 'end': 2.95, 'cast': {'r1': '平静'}}]},
        {'kind': 'line', 'text': '第二句', 'start': 3.02, 'roleId': 'r2',
         'audio': {'path': str(wav2), 'duration': 3.02},
         'cues': [{'text': '第二句', 'start': 0.95, 'end': 2.95, 'cast': {'r2': '平静'}}]},
    ]
    project = project_of(tmp_path, rows, background)
    library = tmp_path / 'lib'
    folder = library / '作品' / '角色'
    folder.mkdir(parents=True)
    Image.new('RGB', (200, 600), (30, 40, 50)).save(folder / '角色_姿势A_衣服_平静.png')
    # 两个角色绑同一份立绘（替身库里只有这一个角色），表情也一样
    project['roles'] = [
        {'id': 'r1', 'name': '甲', 'portrait': {
            'work': '作品', 'role': '角色', 'group': '姿势A_衣服', 'side': 'left'}},
        {'id': 'r2', 'name': '乙', 'portrait': {
            'work': '作品', 'role': '角色', 'group': '姿势A_衣服', 'side': 'right'}},
    ]
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(project, {'draftDirectory': str(output), 'exportMode': 'template',
                                          'portraitRoot': str(library)},
                                lambda row: row['audio']['path'])
    assert result['mode'] == 'template'
    assert result['duration'] == 4.0
    final = Path(result['path'])
    data = json.loads((final / 'draft_content.json').read_text(encoding='utf-8'))
    assert len(data['tracks']) == 5     # 背景 + 立绘甲 + 立绘乙 + 对白 + 字幕
    sprite_tracks = [t for t in data['tracks'] if t['name'].startswith('立绘')]
    assert len(sprite_tracks) == 2
    assert all(len(t['segments']) == 1 for t in sprite_tracks)


def test_normalize_keeps_row_audio_and_stacks_starts(tmp_path):
    """表情包讲故事的项目把 audio 挂在行上（没有 voice.lines）：适配层不能把
    每行 start 都留成 0，否则道具轨整排重叠，模板导出直接报 SegmentOverlap。"""
    wav = make_wav(tmp_path / 'a.wav', 2.0)
    image = make_png(tmp_path / 'meme.png')
    rows = [
        {'id': 'emoji001', 'kind': 'line', 'text': '第一句', 'end': 1.8,
         'audio': {'path': str(wav), 'duration': 1.8},
         'cues': [{'text': '第一句', 'start': 0, 'end': 1.8}],
         'memeSlots': [{'start': 0, 'end': 1.8, 'path': str(image)}]},
        {'id': 'emoji002', 'kind': 'line', 'text': '第二句', 'end': 2.2,
         'audio': {'path': str(wav), 'duration': 2.2},
         'cues': [{'text': '第二句', 'start': 0, 'end': 2.2}],
         'memeSlots': [{'start': 0, 'end': 2.2, 'path': str(image)}]},
    ]
    project = {'script': {'gap': 0.1, 'rows': rows}}
    out = forge_export.normalize_for_export(project)
    got = [(row['start'], row['audio']['duration']) for row in out['script']['rows']]
    assert got == [(0.0, 1.8), (1.9, 2.2)]
    props = forge_export.collect_props(out)
    assert [(item['start'], item['end']) for item in props] == [(0.0, 1.8), (1.9, 4.1)]


def test_trim_shifts_meme_slots_so_props_do_not_overlap(tmp_path):
    """修音剪掉开头 0.95 秒后，表情槽位要跟着平移并按新时长截尾，
    否则第一行的图会压到第二行，模板导出报重叠。"""
    project = two_tone_lines(tmp_path)
    image = make_png(tmp_path / 'meme.png')
    for row in project['script']['rows']:
        row['memeSlots'] = [{'start': 0.95, 'end': 2.95, 'path': str(image)}]
    trim_dir = tmp_path / 'trim'
    trim_dir.mkdir()
    patched, trims, problems, measured = forge_export._patch_project_for_trim(
        project, lambda row: row['audio']['path'], trim_dir, write_trimmed=False)
    assert problems == [] and measured
    first = patched['script']['rows'][0]['memeSlots'][0]
    assert (round(first['start'], 2), round(first['end'], 2)) == (0, 2.0)
    props = forge_export.collect_props(patched)
    assert props[0]['end'] <= props[1]['start'] + 1e-6
    assert [round(item['start'], 2) for item in props] == [0.0, 2.0]



def test_empty_draft_directory_uses_detected_default(monkeypatch, tmp_path):
    import forge_export
    monkeypatch.setattr(forge_export, 'default_directory', lambda: str(tmp_path))
    assert forge_export._resolve_destination({'draftDirectory': ''}) == tmp_path
    assert forge_export._resolve_destination({}) == tmp_path
    typed = tmp_path / '本机自选'
    typed.mkdir()
    assert forge_export._resolve_destination({'draftDirectory': str(typed)}) == typed


def registered_photos(draft):
    meta = json.loads((Path(draft) / 'draft_meta_info.json').read_text(encoding='utf-8'))
    group = next(group for group in meta['draft_materials'] if group['type'] == 0)
    return meta, [item for item in group['value'] if item['metetype'] == 'photo']


def prop_project(tmp_path):
    wav = make_wav(tmp_path / 'a.wav', 2.0)
    image = make_png(tmp_path / '表情.png')
    rows = [{'kind': 'line', 'text': '你好', 'start': 0,
             'audio': {'path': str(wav), 'duration': 2.0},
             'cues': [{'text': '你好', 'start': 0, 'end': 2.0,
                       'insert': {'type': 'image', 'path': str(image)}}]}]
    return project_of(tmp_path, rows, make_png(tmp_path / 'bg.png'))


def test_scratch_draft_registers_props_in_local_materials(tmp_path):
    """表情要进 draft_meta_info 的素材登记，剪映本地素材区才看得见。"""
    pytest.importorskip('pyJianYingDraft')
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(prop_project(tmp_path),
                                {'draftDirectory': str(output), 'install': ''},
                                lambda row: row['audio']['path'])
    meta, photos = registered_photos(result['path'])
    names = {item['extra_info'] for item in photos}
    assert '表情.png' in names
    assert all(Path(item['file_Path']).is_file() for item in photos)
    # 剪映自己写的是带下划线那个键
    assert meta['draft_timeline_materials_size_'] > 0


def test_template_draft_registers_props_in_local_materials(tmp_path):
    """模板模式走 _register_from_content，临时目录带 8.3 短名时也不能落空。"""
    pytest.importorskip('pyJianYingDraft')
    output = tmp_path / 'drafts'
    output.mkdir()
    result = forge_export.build(prop_project(tmp_path),
                                {'draftDirectory': str(output), 'exportMode': 'template',
                                 'install': ''},
                                lambda row: row['audio']['path'])
    assert result['mode'] == 'template'
    meta, photos = registered_photos(result['path'])
    names = {item['extra_info'] for item in photos}
    assert '表情.png' in names
    assert all(Path(item['file_Path']).is_file() for item in photos)
    assert all(item['width'] and item['height'] for item in photos)
    assert meta['draft_timeline_materials_size_'] > 0
