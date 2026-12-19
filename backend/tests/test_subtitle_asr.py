"""字幕识别（subtitle_asr）：切句、短句合并、原稿锚定。

这些用例不加载模型：识别模型是否可用由真实链路验收，这里锁纯函数，
避免 CI 因 2GB 权重缺失而跳过整组测试。
"""
import pytest

import subtitle_asr as sa


def test_clean_text_removes_spaces_between_han():
    assert sa.clean_text('你 好， 世 界 Galgame 玩 家') == '你好，世界 Galgame 玩家'


def test_cues_from_segments_splits_punctuation_and_closes_gaps():
    cues = sa.cues_from_segments([
        {'start': 0.0, 'end': 3.0, 'text': '第一句。第二句！'},
        {'start': 3.4, 'end': 5.0, 'text': '第三句，'},
    ], total=5.0)
    assert [c['text'] for c in cues] == ['第一句。', '第二句！', '第三句，']
    assert cues[0]['start'] == 0.0
    assert cues[-1]['end'] == 5.0
    for left, right in zip(cues, cues[1:]):
        assert left['end'] == right['start']


def test_short_cue_merges_into_neighbour():
    cues = sa.cues_from_segments([
        {'start': 0.0, 'end': 0.3, 'text': '呐'},
        {'start': 0.35, 'end': 3.2, 'text': '你肯定喜欢被叫杂鱼吧。'},
    ], total=3.2)
    assert len(cues) == 1
    assert cues[0]['text'] == '呐，你肯定喜欢被叫杂鱼吧。'


def test_align_known_text_maps_original_wording_back():
    asr = [{'start': 0.0, 'end': 3.3,
            'text': '奥尼,你肯定喜欢被一摸多脚砸鱼吧。', 'conf': 'ASR'}]
    result = sa.align_known_text('呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？', asr, 3.372)
    assert result['match'] > 0.6
    assert len(result['cues']) == 1
    assert result['cues'][0]['text'] == '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？'
    assert result['cues'][0]['start'] == 0.0
    assert result['cues'][0]['end'] == 3.372
    assert result['issues'] == []


def test_align_rejects_hopeless_transcript():
    asr = [{'start': 0.0, 'end': 2.0, 'text': '完全不相干的一句话', 'conf': 'ASR'}]
    with pytest.raises(sa.ASRError):
        sa.align_known_text('另一段完全不同的原稿', asr, 2.0)


def test_find_model_explains_missing_model(tmp_path):
    with pytest.raises(sa.ASRError) as exc:
        sa.find_model(tmp_path)
    assert '中文识别模型未安装' in str(exc.value)


SEGMENTS = [
    {'start': 0.0, 'end': 1.2, 'text': '到了晚上'},
    {'start': 1.2, 'end': 2.4, 'text': '宿舍灯关了'},
    {'start': 2.4, 'end': 3.9, 'text': '你一个人戴着耳机'},
    {'start': 3.9, 'end': 5.1, 'text': '那点白天收起来的情绪'},
    {'start': 5.1, 'end': 6.2, 'text': '才敢慢慢出来'},
    {'start': 6.2, 'end': 7.4, 'text': '第二天上课'},
]


def test_align_paragraphs_uses_original_text_and_snaps_to_speech():
    result = sa.align_paragraphs([
        '到了晚上，宿舍灯关了，你一个人戴着耳机，那点白天收起来的情绪，才敢慢慢出来。',
        '第二天上课。'], SEGMENTS, 7.4)
    assert len(result['rows']) == 2
    first, second = result['rows']
    # 段边界落在真语音的句末（6.2），不是按字数比例切进「第二天上课」
    assert abs(first['end'] - 6.2) < 0.35
    assert second['start'] == first['end']
    assert first['cues'][0]['text'].startswith('到了晚上')
    assert second['cues'][0]['text'] == '第二天上课'


def test_align_paragraphs_keeps_short_cue_readable():
    segments = [
        {'start': 0.0, 'end': 0.2, 'text': '才敢'},
        {'start': 0.2, 'end': 3.0, 'text': '慢慢出来'},
    ]
    result = sa.align_paragraphs(['才敢慢慢出来。'], segments, 3.0)
    cues = result['rows'][0]['cues']
    assert cues
    for cue in cues:
        assert cue['end'] - cue['start'] >= 0.5


def test_align_paragraphs_rejects_empty_paragraph():
    with pytest.raises(sa.ASRError):
        sa.align_paragraphs(['   '], SEGMENTS, 7.4)


def test_cue_tails_drop_commas_and_keep_question_marks():
    result = sa.align_paragraphs([
        '到了晚上，宿舍灯关了，你一个人戴着耳机，那点白天收起来的情绪，才敢慢慢出来。',
        '你还记得她吗？我永远记得。'], SEGMENTS + [
        {'start': 6.2, 'end': 7.0, 'text': '你还记得她吗'},
        {'start': 7.0, 'end': 7.4, 'text': '我永远记得'},
    ], 7.4)
    texts = [cue['text'] for row in result['rows'] for cue in row['cues']]
    assert texts
    # 句尾不出现逗号句号分号，问号感叹号留着
    for text in texts:
        assert not text.rstrip().endswith(('，', '。', '；', '、', '：', ',', '.', ';', ':'))
    assert any('？' in text for text in texts)


def test_align_paragraphs_gives_min_duration_when_paragraph_not_spoken():
    # 稿子第一行是标题，配音里没有念，不能把它压成 0.2 秒送进画面
    result = sa.align_paragraphs([
        '纸片人心事03｜故事是假的，情绪是真的',
        '到了晚上，宿舍灯关了，你一个人戴着耳机。'], SEGMENTS, 7.4)
    first, second = result['rows']
    assert first['duration'] >= 0.55
    assert second['start'] == first['end']
    assert second['end'] == 7.4
    codes = [item['code'] for item in result['issues']]
    assert 'missing' in codes

