"""复合片段展开：内层时间要正确换算到外层，嵌套也要能穿。"""
import draft_traverse as traverse


def text_material(mid, text):
    import json
    return {'id': mid, 'type': 'text', 'content': json.dumps({'text': text, 'styles': [{'size': 5.0}]})}


def text_track(name, segments):
    return {'type': 'text', 'name': name, 'segments': segments}


def segment(material_id, start_us, length_us, source_start=0, refs=None):
    return {'id': f'seg-{material_id}', 'material_id': material_id,
            'target_timerange': {'start': start_us, 'duration': length_us},
            'source_timerange': {'start': source_start, 'duration': length_us},
            'extra_material_refs': refs or []}


def compound_material(mid, inner, name='复合片段1'):
    return {'id': mid, 'type': 'draft', 'name': name, 'combination_id': 'C-1', 'draft': inner}


def test_plain_draft_without_compound():
    content = {
        'materials': {'texts': [text_material('t1', '第一句')]},
        'tracks': [text_track('字幕', [segment('t1', 1_000_000, 2_000_000)])],
    }
    items = traverse.expand(content)
    assert len(items) == 1
    assert items[0]['start'] == 1.0 and items[0]['end'] == 3.0
    assert items[0]['text'] == '第一句'
    assert items[0]['source'] == ''


def test_compound_times_are_shifted_to_outer_timeline():
    inner = {
        'materials': {'texts': [text_material('t1', '里面的句子')]},
        'tracks': [text_track('', [segment('t1', 2_000_000, 2_000_000)])],
    }
    outer = {
        'materials': {'texts': [], 'drafts': [compound_material('c1', inner)]},
        'tracks': [
            # 片段指向占位素材，真正的复合内容在 extra_material_refs 里
            {'type': 'video', 'name': '背景', 'segments': [segment('v1', 10_000_000, 5_000_000,
                                                                  source_start=2_000_000, refs=['c1'])]},
        ],
    }
    items = traverse.expand(outer)
    assert len(items) == 1
    # 内层 2s 对应外层 source 2s，所以 10s 处开始；时长 2s
    assert items[0]['start'] == 10.0
    assert items[0]['end'] == 12.0
    assert items[0]['text'] == '里面的句子'
    assert '复合片段1' in items[0]['source']


def test_nested_compound_accumulates_offset():
    innermost = {
        'materials': {'texts': [text_material('t1', '最里面')]},
        'tracks': [text_track('', [segment('t1', 0, 1_000_000)])],
    }
    middle = {
        'materials': {'texts': [], 'drafts': [compound_material('c2', innermost, '内层')]},
        'tracks': [{'type': 'video', 'name': '', 'segments': [
            segment('v2', 0, 4_000_000, source_start=0, refs=['c2'])]}],
    }
    outer = {
        'materials': {'texts': [], 'drafts': [compound_material('c1', middle, '外层')]},
        'tracks': [{'type': 'video', 'name': '', 'segments': [
            segment('v1', 20_000_000, 10_000_000, source_start=0, refs=['c1'])]}],
    }
    items = traverse.expand(outer)
    assert [item['text'] for item in items] == ['最里面']
    assert items[0]['start'] == 20.0
    assert items[0]['end'] == 21.0
    assert items[0]['depth'] == 2


def test_subtitle_cues_sorted_and_filtered():
    content = {
        'materials': {
            'texts': [text_material('t1', '后面'), text_material('t2', '前面'), text_material('t3', '')],
            'audios': [{'id': 'a1', 'name': 'a.wav', 'path': 'X:/a.wav'}],
        },
        'tracks': [
            text_track('字幕', [segment('t1', 5_000_000, 1_000_000),
                                segment('t3', 6_000_000, 1_000_000)]),
            {'type': 'audio', 'name': '对白', 'segments': [segment('a1', 0, 1_000_000)]},
            text_track('字幕', [segment('t2', 1_000_000, 1_000_000)]),
        ],
    }
    cues = traverse.subtitle_cues(content)
    assert [cue['text'] for cue in cues] == ['前面', '后面']
    assert all(cue['kind'] in ('text', 'subtitle') for cue in cues)
    clips = traverse.audio_clips(content)
    assert len(clips) == 1 and clips[0]['name'] == 'a.wav'


def test_compound_names_and_depth_guard():
    inner = {'materials': {'texts': [text_material('t1', 'x')]},
             'tracks': [text_track('', [segment('t1', 0, 1_000_000)])]}
    content = {'materials': {'drafts': [compound_material('c1', inner, '甲')]},
               'tracks': [{'type': 'video', 'name': '', 'segments': [
                   segment('v1', 0, 1_000_000, refs=['c1'])]}]}
    assert traverse.compound_names(content) == ['甲']
    # 人为造一个超过层数上限的嵌套，不能无限递归
    deep = inner
    for index in range(traverse.MAX_DEPTH + 3):
        deep = {'materials': {'texts': [], 'drafts': [compound_material(f'c{index}', deep, f'层{index}')]},
                'tracks': [{'type': 'video', 'name': '', 'segments': [
                    segment(f'v{index}', 0, 1_000_000, refs=[f'c{index}'])]}]}
    assert traverse.expand(deep) == []
