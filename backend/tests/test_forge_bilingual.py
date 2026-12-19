"""双语字幕：日语定时间轴，中文贴上去。

测试数据尽量用真实案例（天音那段日语 TTS 的切分结果），
因为这里最容易出错的地方就是「cue 的文本和原文对不上位置」。
"""
import pytest

import forge_bilingual as fb

# 真实日语原文（喂给 TTS 的那句）
JP = ('お兄ちゃん、最近全然ゲームしてないよね。'
      'もしかして、もう飽きちゃったの？'
      '私はまだ、あの話の続きが聞きたいんだけどな。')

# 对应中文翻译（三句对三句）
ZH = '哥哥，最近你完全没在玩游戏了吧。难道是已经玩腻了吗？我还想听那个故事的后续呢。'

# 日语原文切出来的 6 条字幕（时间是实测的，已经贴过波形）
JP_CUES = [
    {'start': 0.01, 'end': 0.89, 'text': 'お兄ちゃん、'},
    {'start': 0.89, 'end': 3.43, 'text': '最近全然ゲームしてないよね。'},
    {'start': 3.43, 'end': 4.58, 'text': 'もしかして、'},
    {'start': 4.58, 'end': 6.04, 'text': 'もう飽きちゃったの？'},
    {'start': 6.04, 'end': 7.31, 'text': '私はまだ、'},
    {'start': 7.31, 'end': 10.15, 'text': 'あの話の続きが聞きたいんだけどな。'},
]


def test_split_sentences_keeps_punctuation():
    assert fb.split_sentences('第一句。第二句！第三句？') == ['第一句。', '第二句！', '第三句？']
    # 省略号会连着出现两个，不能切出空块
    assert fb.split_sentences('等等……还有呢。') == ['等等……', '还有呢。']
    assert fb.split_sentences('') == []
    assert fb.split_sentences('没有标点的一句话') == ['没有标点的一句话']


def test_same_sentence_count_maps_one_to_one():
    """三句日语对三句中文：每句中文必须落到自己那句日语的时间上。"""
    result = fb.align_cues(JP_CUES, JP, ZH)
    assert result['mode'] == 'sentence'
    assert result['sentences'] == {'jp': 3, 'zh': 3}

    cues = result['cues']
    # 三句中文出三条字幕：日语虽然切了 6 块，同句内的碎块要并回来
    assert len(cues) == 3
    assert [cue['text'] for cue in cues] == ['哥哥，最近你完全没在玩游戏了吧。',
                                             '难道是已经玩腻了吗？',
                                             '我还想听那个故事的后续呢。']
    # 边界必须落在日语三句的真实停顿上（3.43 / 6.04），一秒不差
    assert [round(cue['start'], 2) for cue in cues] == [0.01, 3.43, 6.04]
    assert round(cues[-1]['end'], 2) == 10.15
    # 每条都带日语原文，方便对照
    assert all(cue['jp'] for cue in cues)


def test_short_pieces_inside_one_sentence_get_merged():
    """一句日语里中文被切太碎（「难道是已」+「经玩腻了吗？」）要并回整句，不能把词劈开。"""
    result = fb.align_cues(JP_CUES, JP, ZH)
    cues = result['cues']
    for cue in cues:
        assert '难道是已' != cue['text'].strip()
        assert not cue['text'].endswith('难道是已')
    # 任何一条都不该短到读不出一句话
    assert all(len(cue['text']) >= fb.MIN_ZH_CHARS for cue in cues)
    # 中文一个字都不能丢
    joined = ''.join(cue['text'] for cue in cues)
    assert ''.join(joined.split()) == ''.join(ZH.split())


def test_chinese_has_fewer_sentences_keeps_each_sentence_whole():
    """中文句数比日语少：整句保留，边界吸到最近的日语停顿，绝不从词中间切开。"""
    result = fb.align_cues(JP_CUES, JP, '哥哥，最近你完全没在玩游戏了吧。难道玩腻了？')
    assert result['mode'] == 'ratio'
    assert len(result['cues']) == 2                       # 两句中文就两条字幕
    assert result['cues'][0]['text'] == '哥哥，最近你完全没在玩游戏了吧。'
    assert result['cues'][1]['text'] == '难道玩腻了？'
    # 边界在日语的某个真实停顿上
    assert round(result['cues'][0]['end'], 2) in {0.89, 3.43, 4.58, 6.04, 7.31}
    # 不许重叠
    assert result['cues'][0]['end'] <= result['cues'][1]['start']


def test_more_chinese_sentences_also_survives():
    """中文翻得比日语碎（一句话拆成三句）也不能崩。"""
    zh = '哥哥。最近你完全没在玩游戏了吧？难道是已经玩腻了吗？我还想听后续呢。'
    result = fb.align_cues(JP_CUES, JP, zh)
    assert result['mode'] == 'ratio'
    assert all(cue['text'].strip() for cue in result['cues'])


def test_without_chinese_returns_original():
    result = fb.align_cues(JP_CUES, JP, '')
    assert result['mode'] == 'single'
    assert [c['text'] for c in result['cues']] == [c['text'] for c in JP_CUES]


def test_without_japanese_does_not_guess():
    """没有日语原文时不硬猜：整段中文放第一条，其余留空（调用方会顶上原文）。"""
    result = fb.align_cues(JP_CUES, '', ZH)
    assert result['mode'] == 'single'
    assert result['cues'][0]['text'] == ZH
    assert all(not cue['text'] for cue in result['cues'][1:])


def test_owner_detection_skips_whitespace_and_missing_pieces():
    """cue 文本被 strip 过、或和原文有细微差异时，不能让后面全错位。"""
    cues = [
        {'start': 0.0, 'end': 1.0, 'text': 'お兄ちゃん、'},
        {'start': 1.0, 'end': 2.0, 'text': '不存在的片段'},          # 原文里找不到
        {'start': 2.0, 'end': 3.0, 'text': 'もう飽きちゃったの？'},
    ]
    owners = fb._owners(cues, JP)
    assert owners[0] == 0                       # 第一句
    assert owners[1] >= 0                       # 找不到也不能抛
    assert owners[2] == 1                       # 第二句，不能因为上一条找不到就串到别处
    assert owners == sorted(owners)             # 顺序不能倒退


def test_empty_inputs_do_not_raise():
    assert fb.align_cues([], JP, ZH)['cues'] == []
    assert fb.align_cues(JP_CUES, JP, '   ')['mode'] == 'single'
