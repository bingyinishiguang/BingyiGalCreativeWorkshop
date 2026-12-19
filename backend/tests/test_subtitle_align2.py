"""Subtitle alignment v2 (subtitle_align2.py): validator-first tests.

Reference data (all hand-confirmed, see SUBTITLE-ALIGN-PROBLEM.md):
- 丛雨 case: 4 cues, confirmed correct by the user 2026-11-21.
  JP: ご主人は、何年もひとりの人を好きでいて、ずっと優しくしていたら、
      いつか恋人になれると思う？
  CN: 主人，如果喜欢一个人很多年，一直对她温柔，总有一天能成为恋人吗？
  Answer: 0-1.21 主人 / 1.21-3.91 如果喜欢一个人很多年 /
          3.91-5.94 一直对她温柔 / 5.94-8.03 总有一天能成为恋人吗？
- Letter case: 34 lines / 79 v2 cues / 45 internal boundaries in
  draft-test/letter/alignment.json; long wav + per-line clips.

The letter whole-audio run is a stress test (no line structure given);
the per-line run is the production shape (one script row at a time)
and the apples-to-apples comparison with M4's 33/45.
"""
import json
from pathlib import Path

import pytest

import subtitle_align2 as sa

BASE = Path(__file__).resolve().parent.parent.parent.parent
CONGYU_TRIMMED = BASE / 'draft-test/materials/voice_congyu_trimmed.wav'
CONGYU_RAW = BASE / 'draft-test/materials/voice_congyu.wav'
LETTER_DIR = BASE / 'draft-test/letter'
LETTER_WAV = Path.home() / 'workspace/user/files/____________________0_z9cc.wav'
LETTER_JP = Path.home() / 'workspace/user/files/TTS-3.txt'
LETTER_CN = Path.home() / 'workspace/user/files/upload-8.txt'

JP_CONGYU = ('ご主人は、何年もひとりの人を好きでいて、'
             'ずっと優しくしていたら、いつか恋人になれると思う？')
CN_CONGYU = '主人，如果喜欢一个人很多年，一直对她温柔，总有一天能成为恋人吗？'
CONGYU_EXPECTED = [
    (0.0, 1.21, '主人'),
    (1.21, 3.91, '如果喜欢一个人很多年'),
    (3.91, 5.94, '一直对她温柔'),
    (5.94, 8.03, '总有一天能成为恋人吗？'),
]


def _need(path):
    if not Path(path).exists():
        pytest.skip(f'missing reference data: {path}')


# ---------------------------------------------------------------- validator
def test_validator_congyu_hand_built():
    """Validator first (section 11.2): the confirmed 丛雨 answer passes
    every check with no errors and no warnings."""
    cues = [{'text': t, 'start': s, 'end': e, 'conf': 'SNAPPED'}
            for s, e, t in CONGYU_EXPECTED]
    problems = sa.verify(cues, CN_CONGYU, 8.03)
    assert problems == [], problems


def test_verify_catches_chars_lost():
    cues = [{'text': '主人', 'start': 0.0, 'end': 1.21, 'conf': 'SNAPPED'},
            {'text': '如果喜欢一个人很多年', 'start': 1.21, 'end': 3.91,
             'conf': 'SNAPPED'}]
    problems = sa.verify(cues, CN_CONGYU, 8.03)
    assert any(p['code'] == 'chars_lost' and p['severity'] == 'error'
               for p in problems)


def test_verify_catches_tail_and_gap():
    cues = [{'text': '主人，', 'start': 0.0, 'end': 1.21, 'conf': 'SNAPPED'},
            {'text': '如果喜欢一个人很多年', 'start': 1.5, 'end': 3.91,
             'conf': 'SNAPPED'}]
    problems = sa.verify(cues, CN_CONGYU, 8.03)
    codes = {p['code'] for p in problems if p['severity'] == 'error'}
    assert 'tail' in codes
    assert 'gap_overlap' in codes


def test_verify_all_clause_tail_punctuation_is_error():
    """Cue tails keep only ？/！ (plus any closing quote/bracket)."""
    for mark in ('；', '、', '，', '。'):
        cues = [{'text': '作品' + mark, 'start': 0.0, 'end': 2.0,
                 'conf': 'EST'}]
        problems = sa.verify(cues, '作品' + mark, 2.0)
        assert any(p['code'] == 'tail' and p['severity'] == 'error'
                   for p in problems), (mark, problems)


def test_verify_name_split():
    cues = [{'text': '王', 'start': 0.0, 'end': 1.0, 'conf': 'EST'},
            {'text': '林来了', 'start': 1.0, 'end': 2.0, 'conf': 'EST'}]
    problems = sa.verify(cues, '王林来了', 2.0, names=('王林',))
    assert any(p['code'] == 'name_split' for p in problems)


# ---------------------------------------------------------------- CN atoms
def test_cn_atoms_name_lock_and_rejoin():
    atoms = sa.segment_cn('王林和丛雨去玩Galgame。', names=('王林',))
    assert ''.join(atoms) == '王林和丛雨去玩Galgame。'
    assert '王林' in atoms, atoms
    assert '丛雨' in atoms, atoms
    # 王林 is one atom: no cut can fall between 王 and 林
    assert '王' not in atoms and '林' not in atoms


def test_cn_atoms_lexicon_words():
    """Fallback segmenter (no jieba here) keeps common words whole so the
    DP cannot cut inside 如果/喜欢/总有一天."""
    atoms = sa.segment_cn(CN_CONGYU)
    assert ''.join(atoms) == CN_CONGYU
    for word in ('如果', '喜欢', '一个', '很多', '一直', '温柔', '总有',
                 '一天', '成为', '恋人'):
        # the word sits inside a single atom (punctuation may ride it):
        # no atom boundary falls inside the word
        assert any(word in a for a in atoms), atoms


def test_no_jieba_fallback_is_real_path():
    """jieba is not installed in the workspace venv or system python;
    the stdlib fallback is the real path, not a dead branch."""
    assert sa.HAS_JIEBA is False
    assert sa.segment_cn('如果喜欢一个人很多年') != []


def test_strip_cue_tail():
    assert sa.strip_cue_tail('主人，') == '主人'
    assert sa.strip_cue_tail('写了又删。') == '写了又删'
    assert sa.strip_cue_tail('作品；') == '作品'
    assert sa.strip_cue_tail('总有一天能成为恋人吗？') == '总有一天能成为恋人吗？'
    assert sa.strip_cue_tail('太好了！') == '太好了！'
    assert sa.strip_cue_tail('写了又删。写了又删。') == '写了又删。写了又删'
    assert sa.strip_cue_tail('王林、') == '王林'
    assert sa.strip_cue_tail('「你好。」') == '「你好」'
    assert sa.strip_cue_tail('真的吗?') == '真的吗？'
    assert sa.strip_cue_tail('太好了!') == '太好了！'


def test_split_jp_handles_punctuation_runs_and_quotes():
    text = 'ねえ、本当ですか？！「行く。」と言った。'
    assert sa.split_jp_sentences(text) == ['ねえ、本当ですか？！', '「行く。」と言った。']
    assert sa.split_jp_clauses(text) == ['ねえ、', '本当ですか？！', '「行く。」と言った。']


def test_short_line_dictionary_anchor_survives_atom_position_rounding():
    atoms = sa.segment_cn('嗯一起加油。')
    pairs = sa._dict_anchor_pairs(atoms, ['うん、', '一緒に頑張ろう。'])
    assert any(atoms[s:e] == ['一起'] and cset == {1}
               for s, e, cset, _word in pairs)


def test_join_cn_spans_restores_only_missing_clause_comma():
    assert sa._join_cn_spans(['今天因为下雨', '就在家看书。']) == '今天因为下雨，就在家看书。'
    assert sa._join_cn_spans(['今天因为下雨，', '就在家看书。']) == '今天因为下雨，就在家看书。'


# ---------------------------------------------------------------- JP timing
def test_clause_times_from_tokens_arithmetic():
    spans = sa.clause_times_from_tokens([100, 100], [False, True], 8.0)
    assert len(spans) == 2
    # 40 ms per token; no trailing sentence gap after the final clause.
    assert spans == [(0.0, 4.0), (4.0, 8.0)]


def test_nested_token_counts_are_exact_and_only_inter_sentence_gaps():
    jp = 'ご主人は、今日は頑張ろう。明日も、一緒に頑張ろう。'
    times = sa.time_jp_clauses(None, jp, token_counts=[[25, 50], [25, 50]])
    # 1.0 + (2.0 + 0.1 inter-sentence pause) + 1.0 + 2.0 = 6.1 s.
    # The pause belongs to the preceding clause so cue coverage has no gap.
    assert [(c['start'], c['end']) for c in times] == [
        (0.0, 1.0), (1.0, 3.1), (3.1, 4.1), (4.1, 6.1)]
    assert [c['conf'] for c in times] == [
        'LINE_START', 'TOKEN', 'TOKEN', 'TOKEN']


def test_jp_clause_timing_congyu_trimmed():
    _need(CONGYU_TRIMMED)
    ct = sa.time_jp_clauses(str(CONGYU_TRIMMED), JP_CONGYU)
    assert len(ct) == 4
    bounds = [c['start'] for c in ct] + [ct[-1]['end']]
    for got, want in zip(bounds, [0.0, 1.21, 3.91, 5.94, 8.03]):
        assert abs(got - want) <= 0.05, (bounds, want)
    assert ct[0]['conf'] == 'LINE_START'
    assert all(c['conf'] == 'SNAPPED' for c in ct[1:])


def test_measure_span_untrimmed_congyu():
    _need(CONGYU_RAW)
    span = sa.measure_span(str(CONGYU_RAW))
    # raw wav 9.107 s: leading ~1.0 s silence, speech ends ~9.03 s
    assert abs(span[0] - 1.00) <= 0.05, span
    assert abs(span[1] - 9.03) <= 0.05, span


def test_energy_segments_letter_reproduces_reference():
    """2%-of-peak segmenter reproduces the reference tables: 81 fine
    sub-segments (>= 0.15 s gaps) and 44 coarse segments (>= 0.30 s)."""
    _need(LETTER_WAV)
    fine = sa.energy_segments(str(LETTER_WAV), 0.15)
    assert len(fine) == 81, len(fine)
    coarse = []
    for a, b in fine:
        if coarse and a - coarse[-1][1] < sa.COARSE_GAP_S:
            coarse[-1] = (coarse[-1][0], b)
        else:
            coarse.append((a, b))
    assert len(coarse) == 44, len(coarse)
    assert abs(coarse[0][0] - 0.34) <= 0.02
    assert abs(coarse[-1][1] - 174.94) <= 0.02


def test_letter_clips_match_alignment_json():
    """All 34 line clips match alignment.json line durations < 20 ms."""
    _need(LETTER_DIR / 'alignment.json')
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    assert len(ref['lines']) == 34
    bad = []
    for li, line in enumerate(ref['lines'], 1):
        clip = LETTER_DIR / 'clips' / f'line_{li:02d}.wav'
        if not clip.exists():
            pytest.skip(f'missing clip {clip}')
        span = sa.measure_span(str(clip))
        dur = span[1] - span[0]
        if abs(dur - line['duration']) > 0.02:
            bad.append((li, round(dur, 3), line['duration']))
    assert bad == [], bad


# ---------------------------------------------------------------- full pipeline: 丛雨
def test_pipeline_congyu_exact():
    """End to end on the trimmed 丛雨 wav: the 4 confirmed cues, text
    and times exact (50 ms tolerance)."""
    _need(CONGYU_TRIMMED)
    res = sa.align_subtitles(str(CONGYU_TRIMMED), JP_CONGYU, CN_CONGYU)
    assert len(res['cues']) == 4
    for cue, (s, e, t) in zip(res['cues'], CONGYU_EXPECTED):
        assert cue['text'] == t, cue
        assert abs(cue['start'] - s) <= 0.05, cue
        assert abs(cue['end'] - e) <= 0.05, cue
    assert res['violations'] == [], res['violations']
    assert res['anchors_dropped'] is False
    # the address anchor (主人 -> clause 0) is kept
    assert (0, 0) in res['anchors'] and (1, 0) in res['anchors']


def test_pipeline_congyu_srt_roundtrip():
    _need(CONGYU_TRIMMED)
    res = sa.align_subtitles(str(CONGYU_TRIMMED), JP_CONGYU, CN_CONGYU)
    srt = res['srt']
    assert srt.count('-->') == 4
    assert '主人' in srt and '总有一天能成为恋人吗？' in srt
    assert '主人，' not in srt  # tail comma stripped


def test_ear_check_list_marks_est():
    _need(CONGYU_TRIMMED)
    res = sa.align_subtitles(str(CONGYU_TRIMMED), JP_CONGYU, CN_CONGYU)
    assert isinstance(res['ear_check'], list)
    # the 1.21 s address cue is flagged as short (duration warning),
    # not as an EST boundary (it is SNAPPED)
    assert all(item['cue'] >= 1 for item in res['ear_check'])


# ---------------------------------------------------------------- align DP
def test_align_empty_assignment():
    """Section 11 fix: a JP clause with no CN counterpart must not break
    the DP -- it takes zero atoms and every CN atom is still consumed."""
    jp = ['あ、', 'い、', 'う。']
    atoms = sa.segment_cn('你好。')
    cuts, info = sa.align(atoms, jp)
    assert len(cuts) == 3
    assert cuts[0][0] == 0 and cuts[-1][1] == len(atoms)
    assert sum(k - i for i, k in cuts) == len(atoms)
    assert sum(1 for i, k in cuts if i == k) >= 1  # empty clauses are legal


def test_align_splits_cn_piece_at_japanese_clauses():
    """Japanese, not Chinese commas, is the clause-boundary ruler."""
    jp = sa.split_jp_clauses(
        'ご主人は、何年もひとりの人を好きでいて、ずっと優しくしていたら、'
        'いつか恋人になれると思う？')
    atoms = sa.segment_cn('主人如果喜欢一个人很多年一直对她温柔总有一天能成为恋人吗？')
    cuts, _ = sa.align(atoms, jp)
    got = [sa.strip_cue_tail(''.join(atoms[i:k])) for i, k in cuts if i < k]
    assert got == ['主人', '如果喜欢一个人很多年', '一直对她温柔',
                   '总有一天能成为恋人吗？']


def test_align_does_not_split_name_without_cn_comma():
    jp = sa.split_jp_clauses('王林、今日は一緒に図書館へ行こう。')
    atoms = sa.segment_cn('王林今天一起去图书馆吧。')
    cuts, _ = sa.align(atoms, jp, names=('王林',))
    got = [sa.strip_cue_tail(''.join(atoms[i:k])) for i, k in cuts if i < k]
    assert got == ['王林', '今天一起去图书馆吧']


def test_align_anchor_pin_respected():
    """A name anchor pins the DP: 丛雨 must land in the clause whose
    Japanese contains it, even when length alone would put it elsewhere."""
    jp = ['長い長い長い長い長い長い長い長い長い日本語の文、', '丛雨が笑う。']
    atoms = sa.segment_cn('这是一个很长很长的中文句子，丛雨笑了。')
    pins = sa.find_anchors(atoms, jp, names=('丛雨',))
    assert any(atoms[a] == '丛雨' and c == 1 for a, c in pins), pins
    cuts, info = sa.align(atoms, jp, names=('丛雨',))
    i, k = cuts[1]
    assert '丛雨' in ''.join(atoms[i:k]), cuts


def test_anchor_rejects_ambiguous_word():
    """A word the CN uses twice but the JP once (未来) cannot pin both
    occurrences to the one JP clause."""
    jp = ['未来の自分に、', '会いたい。']
    atoms = sa.segment_cn('未来的生活很好，未来会更好。')
    pins = sa.find_anchors(atoms, jp)
    assert pins == [], pins


def test_pen_table_rules():
    atoms = sa.segment_cn('三个人，的确很好。')
    pen = sa._pen_table(atoms)
    # cutting before 的 (in 的确) is penalised
    idx = atoms.index('的确很好。') if '的确很好。' in atoms else None
    assert pen is not None
    # number-classifier split: cutting between 三 and 个 is penalised
    # (三/个 are separate atoms here since 三个 is not in the lexicon)
    assert any(p > 0 for p in pen), pen


def test_pen_collocation_not_split():
    atoms = sa.segment_cn('总有一天能成为恋人吗？')
    pen = sa._pen_table(atoms)
    # the cut between 总有 and 一天 (inside 总有一天) is penalised
    cut = atoms.index('一天')
    assert pen[cut] >= sa.COLL_PEN, (atoms, pen)


# ---------------------------------------------------------------- group + compact
def test_group_address_stands_alone():
    times = [(0.0, 0.32), (0.32, 2.48), (2.48, 3.67), (3.67, 5.33)]
    spans = ['欧尼，', '这封信我想了很久，', '删了又写，', '写了又删。']
    groups = sa.group(times, spans)
    assert groups[0] == (0, 1), groups  # 欧尼， is its own cue


def test_group_merges_short_clauses_toward_two_to_four_seconds():
    """Short clauses merge, but a single long Japanese clause is not cut."""
    times = [(0.0, 1.4), (1.4, 2.8), (2.8, 5.0)]
    spans = ['第一句。', '第二句。', '第三句。']
    groups = sa.group(times, spans)
    assert groups == [(0, 2), (2, 3)], groups


def test_compact_clauses_absorbs_empties():
    times = [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0)]
    spans = ['a', '', 'b', '']
    t, s, confs, orig = sa.compact_clauses(times, spans, ['A', 'B', 'C', 'D'])
    assert s == ['a', 'b']
    assert t == [(0.0, 1.0), (1.0, 4.0)]
    assert t[-1][1] - t[0][0] == 4.0  # total coverage preserved
    assert orig == [(0, 1), (1, 4)]


def test_compact_clauses_sentence_final_empty_goes_to_preceding():
    """Section 17 fix: an empty clause that ENDS a sentence completes
    the preceding piece's sentence, so its span attaches to the
    PRECEDING cue (line 1 clause 2 時間がかかった。: 删了又写 must
    start at 4.05, not 2.44, or the subtitle shows it while the audio
    still says 時間がかかった). A mid-sentence empty still attaches
    to the FOLLOWING cue (line 8 clause 1 これからの生活にも、:
    boundary stays 0.76). A blanket attach-to-preceding would move
    line 8's boundary to 2.07; a blanket attach-to-following was the
    old bug."""
    # line 1, MFA clause times
    times = [(0.0, 1.06), (1.06, 2.44), (2.44, 4.05), (4.05, 5.32),
             (5.32, 6.54)]
    spans = ['欧尼，', '这封信我想了很久，', '', '删了又写，', '写了又删。']
    ends = [False, False, True, False, True]
    t, s, confs, orig = sa.compact_clauses(times, spans, ['MFA'] * 5, ends)
    assert s == ['欧尼，', '这封信我想了很久，', '删了又写，', '写了又删。']
    assert t == [(0.0, 1.06), (1.06, 4.05), (4.05, 5.32), (5.32, 6.54)]
    assert orig == [(0, 1), (1, 3), (3, 4), (4, 5)]
    # line 8: mid-sentence empty still goes to the following cue
    t2, s2, _, orig2 = sa.compact_clauses(
        [(0.0, 0.76), (0.76, 2.07), (2.07, 4.67)],
        ['可是，', '', '未来的生活真的会一直给你留下时间吗？'],
        ['MFA'] * 3, [False, False, True])
    assert s2 == ['可是，', '未来的生活真的会一直给你留下时间吗？']
    assert t2 == [(0.0, 0.76), (0.76, 4.67)]
    assert orig2 == [(0, 1), (1, 3)]
    # a mid-sentence empty followed by a sentence-final empty: both
    # fold into the preceding unit (same sentence, no overlap)
    t3, s3, _, orig3 = sa.compact_clauses(
        [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0)],
        ['a', '', '', 'b'], ['E'] * 4, [False, False, True, False])
    assert s3 == ['a', 'b']
    assert t3 == [(0.0, 3.0), (3.0, 4.0)]
    assert orig3 == [(0, 3), (3, 4)]
    # a whole JP sentence with no CN counterpart (preceding cue ends a
    # sentence too): falls through to the following cue, as before
    t4, s4, _, orig4 = sa.compact_clauses(
        [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)],
        ['a。', '', 'b'], ['E'] * 3, [True, True, False])
    assert s4 == ['a。', 'b']
    assert t4 == [(0.0, 1.0), (1.0, 3.0)]
    assert orig4 == [(0, 1), (1, 3)]


# ---------------------------------------------------------------- letter pipeline
def _letter_v2_boundaries():
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    first = ref['lines'][0]['start']
    out = []
    for line in ref['lines']:
        for a, _ in zip(line['cues'], line['cues'][1:]):
            out.append(a['end'] + line['start'] - first)
    return ref, out


def test_letter_perline_row_spans():
    """Production shape (one script row at a time): all 34 row spans
    within 0.25 s of the reference."""
    _need(LETTER_DIR / 'alignment.json')
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    bad = []
    for li, line in enumerate(ref['lines'], 1):
        clip = LETTER_DIR / 'clips' / f'line_{li:02d}.wav'
        if not clip.exists():
            pytest.skip(f'missing clip {clip}')
        jp = ''.join(sents[i - 1] for i in line['jp_indices'])
        res = sa.align_subtitles(str(clip), jp, line['text'])
        want = line['end'] - line['start']
        got = res['cues'][-1]['end'] - res['cues'][0]['start']
        if abs(res['cues'][0]['start']) > 0.25 or abs(got - want) > 0.25:
            bad.append((li, round(got, 2), round(want, 2)))
    assert bad == [], bad


def test_letter_perline_boundary_reproduction():
    """Per-line pipeline vs the 45 hand-mapped v2 boundaries.
    Measured 26/45 at 0.25 s (was 27/45 before the 2026-11-21 v2
    corrections): the one lost boundary is line 25 @1.03 -- the EST
    pipeline's 0.75 boundary matched the OLD v2 value 0.76, which the
    adjudication showed was itself wrong (v2 had snapped to a breath
    swell; MFA puts the clause start at 1.03). The EST pipeline
    reproduces v2's energy-snap errors by construction, so fixing the
    reference costs it that hit; this is a measurement artefact of a
    corrected v2 boundary, not a regression. See
    draft-test/letter/V2-CORRECTIONS-20261121.md. Floor 25 guards
    against real regressions. The remaining gap is proportional clause
    timing (no MFA / no generation log) -- see the module docstring."""
    _need(LETTER_DIR / 'alignment.json')
    ref, v2b = _letter_v2_boundaries()
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    first = ref['lines'][0]['start']
    bounds = []
    for li, line in enumerate(ref['lines'], 1):
        clip = LETTER_DIR / 'clips' / f'line_{li:02d}.wav'
        if not clip.exists():
            pytest.skip(f'missing clip {clip}')
        jp = ''.join(sents[i - 1] for i in line['jp_indices'])
        res = sa.align_subtitles(str(clip), jp, line['text'])
        off = line['start'] - first
        bounds.extend(c['end'] + off for c in res['cues'][:-1])
    hit = sum(1 for b in v2b
              if bounds and min(abs(b - p) for p in bounds) <= 0.25)
    assert hit >= 25, f'only {hit}/45 boundaries reproduced'


def test_letter_whole_audio_boundary_reproduction():
    """Stress test (whole 175 s audio, no line structure given): the
    pipeline reproduces some of the 45 boundaries. Measured 18/45
    (was 14/45 before the Stage 2 dictionary scorer); floor 15.
    Per-line is the production shape; whole-audio is harder because
    sentence spans must be inferred from proportions."""
    _need(LETTER_WAV)
    _need(LETTER_DIR / 'alignment.json')
    ref, v2b = _letter_v2_boundaries()
    jp = LETTER_JP.read_text(encoding='utf-8')
    cn = LETTER_CN.read_text(encoding='utf-8')
    res = sa.align_subtitles(str(LETTER_WAV), jp, cn)
    bounds = [c['end'] for c in res['cues'][:-1]]
    hit = sum(1 for b in v2b
              if bounds and min(abs(b - p) for p in bounds) <= 0.25)
    assert hit >= 15, f'only {hit}/45 boundaries reproduced'
    # no errors from the validator (warnings allowed)
    assert not any(v['severity'] == 'error' for v in res['violations'])


# ---------------------------------------------------------------- dictionary scorer (Stage 2)
def test_dict_anchors_line29_if_locks():
    """もし<->如果 pins clause 0 and いつか<->有一天 pins clause 1;
    their different Chinese comma position must not discard a valid anchor."""
    jp = ['もし、', 'いつか遊ぶ時間がなくなったり、',
          '以前ほど好きではなくなったりしても、', 'それでいい。']
    atoms = sa.segment_cn('如果有一天，你没时间玩了，或者不再像以前那么喜欢，也没关系。')
    pairs = sa._dict_anchor_pairs(atoms, jp)
    by_word = {}
    for s, e, cs, w in pairs:
        by_word.setdefault(w, set()).update(cs)
    assert by_word.get('如果') == {0}, pairs
    assert by_word.get('有一天') == {1}, pairs
    assert by_word.get('玩') == {1}, pairs
    assert by_word.get('喜欢') == {2}, pairs
    assert by_word.get('没关系') == {3}, pairs


def test_dict_anchors_line1_write_erase():
    """書/消 are in clauses 3 and 4 (and 書く is also in clause 1);
    信 pins to clause 1, 又 to clause 4."""
    jp = ['お兄、', 'この手紙を書くのに、', '時間がかかった。',
          '書いては消して、', 'また書いては消して。']
    atoms = sa.segment_cn('欧尼，这封信我想了很久，删了又写，写了又删。')
    pairs = sa._dict_anchor_pairs(atoms, jp)
    by_word = {}
    for s, e, cs, w in pairs:
        by_word.setdefault(w, set()).update(cs)
    assert by_word.get('写') == {1, 3, 4}, pairs
    assert by_word.get('删') == {3, 4}, pairs
    assert by_word.get('信') == {1}, pairs
    assert by_word.get('又') == {4}, pairs


def test_dict_anchors_line8_demo_keshi():
    """でも<->可是 pins the first piece to clause 0; 残<->留下 pins to
    clause 2. 時間/生活 are shared surface strings: the substring
    mechanism owns them, the dictionary must not double-count them."""
    jp = ['でも、', 'これからの生活にも、',
          'ずっとゲームをする時間が残されているのかな？']
    atoms = sa.segment_cn('可是，未来的生活真的会一直给你留下时间吗？')
    pairs = sa._dict_anchor_pairs(atoms, jp)
    by_word = {}
    for s, e, cs, w in pairs:
        by_word.setdefault(w, set()).update(cs)
    assert by_word.get('可是') == {0}, pairs
    assert by_word.get('留下') == {2}, pairs
    assert '时间' not in by_word and '生活' not in by_word, pairs


def test_scorer_counts_distinct_words_not_occurrences():
    """A span holding both 删了又写 and 写了又删 counts 写/删/又 once
    each (3 words), not twice each (6 occurrences): otherwise the DP
    farms the bonus by piling repeated words onto the one clause that
    matches them all (line 1 broke at U>=3 before this fix)."""
    jp = ['お兄、', 'この手紙を書くのに、', '時間がかかった。',
          '書いては消して、', 'また書いては消して。']
    atoms = sa.segment_cn('欧尼，这封信我想了很久，删了又写，写了又删。')
    scorer = sa.DictionaryScorer(atoms, jp)
    # span [10:18] (both pieces) on clause 4: 写/删/又 each once
    assert scorer.span_bonus(4, 10, 18, atoms, jp) == pytest.approx(
        3 * sa.DICT_MATCH_UNITS)
    # same span on clause 2 (matches none of the three): -3 units
    assert scorer.span_bonus(2, 10, 18, atoms, jp) == pytest.approx(
        -3 * sa.DICT_MISPLACE_UNITS)


def test_align_dict_fixes_three_lines():
    """Dictionary anchors keep each semantic span on its JP clause.
    Atom-level cuts may split a Chinese comma-delimited piece when the
    Japanese structure requires it (这封信 / 我想了很久), while compaction
    still attaches any empty clause without losing coverage."""
    cases = [
        (['お兄、', 'この手紙を書くのに、', '時間がかかった。',
          '書いては消して、', 'また書いては消して。'],
         '欧尼，这封信我想了很久，删了又写，写了又删。',
         [(0, 2), (2, 6), (6, 10), (10, 14), (14, 18)]),
        (['でも、', 'これからの生活にも、',
          'ずっとゲームをする時間が残されているのかな？'],
         '可是，未来的生活真的会一直给你留下时间吗？',
         [(0, 1), (1, 4), (4, 14)]),
        (['もし、', 'いつか遊ぶ時間がなくなったり、',
          '以前ほど好きではなくなったりしても、', 'それでいい。'],
         '如果有一天，你没时间玩了，或者不再像以前那么喜欢，也没关系。',
         [(0, 1), (1, 8), (8, 16), (16, 18)]),
    ]
    for jp, cn, want in cases:
        atoms = sa.segment_cn(cn)
        cuts, _ = sa.align(atoms, jp)
        assert cuts == want, (jp, cuts, want)


# ---------------------------------------------------------------- MFA timing
MFA_DIR = Path.home() / 'workspace/research_notes/mfa-validation-20261121'
MFA_OUT = MFA_DIR / 'output'
MFA_BIGBEAM = MFA_DIR / 'out_bigbeam'
MFA_DICT_BIG = MFA_DIR / 'out_dict_test' / 'output_big'
# Line-12 big-beam override (SOLUTION.md sections 18-19, 22): the big-beam
# (100/400) TextGrid is complete for line 12 (26 words incl.
# deltaforce/cs) and passes the gate at loglik -53.11 vs median
# -50.12. It is used for line 12 ONLY -- the big beam's line_13
# alignment is wrong (first 2.48 s marked silence, 遊んで on top of
# で's audio) and would pass the gate at -52.33, so the corpus default
# stays beam 10/40.
# Swapped 2026-11-22 to the big-beam + custom-dictionary TextGrid
# (SOLUTION.md section 22): readings audio-confirmed -- custom dict
# DeltaForce -> デルタフォース, CS -> シーエス; phone tier is real
# (deltaforce d e ɾ ɯ t a ɸ oː s ɯ, cs ɕ iː e s ɨ), no spn blobs;
# cs/に boundary 5.40 (was 5.58 from the spn blob). Word starts move
# by <=0.02 s vs the old override (王者 2.71->2.73, cs 5.24->5.23);
# the old TextGrid is untouched at out_bigbeam/line_12.TextGrid.
LINE_12_BIGBEAM_OVERRIDE = {
    'line_12': {
        'textgrid': MFA_DICT_BIG / 'line_12.TextGrid',
        'loglik': -61.38,
        # Run-consistent gate: this TextGrid comes from the dict run,
        # whose corpus median is -58.48 (verified from the run's
        # corpus.db: n=35, median -58.48, gate -63.48), NOT the original
        # run's -50.12 -- the medians shifted systematically between
        # runs (fMLLR), so a cross-run comparison fails the gate.
        'loglik_median': -58.48,
        'reason': ('big-beam (100/400) + custom-dict TextGrid: complete '
                   'word tier (26 words), readings audio-confirmed '
                   '(DeltaForce=デルタフォース, CS=シーエス), real phone '
                   'tier (no spn), cs/に boundary 5.40; loglik -61.38 '
                   'passes its own run\'s gate (median -58.48, gate '
                   '-63.48); original beam 10/40 failed outright '
                   '(NoAlignmentsError)'),
    },
}
JP_CONGYU_CLAUSES = ['ご主人は、', '何年もひとりの人を好きでいて、',
                     'ずっと優しくしていたら、', 'いつか恋人になれると思う？']


def _mfa_results():
    p = MFA_DIR / 'results.json'
    if not p.exists():
        pytest.skip(f'missing MFA results: {p}')
    return json.loads(p.read_text())


def test_parse_mfa_textgrid_congyu():
    tg = MFA_OUT / 'congyu.TextGrid'
    if not tg.exists():
        pytest.skip(f'missing MFA output: {tg}')
    tiers = sa.parse_mfa_textgrid(tg)
    words = [(s, e, t) for s, e, t in tiers['words'] if t.strip()]
    assert words[0][2] == 'ご' and abs(words[0][0]) < 0.05
    assert any(t == '主人' for _, _, t in words)


def test_mfa_clause_times_congyu():
    """MFA clause boundaries = next-clause first-word starts, within
    0.05 s of the confirmed 丛雨 answer (3/3)."""
    tg = MFA_OUT / 'congyu.TextGrid'
    if not tg.exists():
        pytest.skip(f'missing MFA output: {tg}')
    spans, info = sa.mfa_clause_times(tg, JP_CONGYU_CLAUSES)
    assert info['usable'], info
    assert info['oov'] == [], info
    bounds = [s['start'] for s in spans[1:]]
    for got, want in zip(bounds, [1.21, 3.91, 5.94]):
        assert abs(got - want) <= 0.05, (bounds, want)


def test_mfa_words_to_clauses_casefold_galgame():
    """MFA lowercases Latin words in the word tier ('galgame') while the
    transcript keeps the capital ('Galgame'): the matcher must
    casefold, or every such word goes UNMATCHED. line_02's galgame
    matches and produces no OOV record."""
    tg = MFA_OUT / 'line_02.TextGrid'
    if not tg.exists():
        pytest.skip(f'missing MFA output: {tg}')
    clauses = ['お兄はいつも、', '一生Galgameを遊び続けると言っているよね。']
    spans, info = sa.mfa_clause_times(tg, clauses)
    assert info['usable'], info
    assert info['oov'] == [], info
    assert spans[1]['start'] == pytest.approx(1.1, abs=0.05)
    assert spans[1]['end'] == pytest.approx(3.38, abs=0.05)


def test_mfa_quality_gate():
    """Log-likelihood gate (section 14 condition 3): below
    median - 5 the line is unusable; above it passes; with no loglik
    numbers there is no gate to apply."""
    tg = MFA_OUT / 'congyu.TextGrid'
    if not tg.exists():
        pytest.skip(f'missing MFA output: {tg}')
    _, info = sa.mfa_clause_times(tg, JP_CONGYU_CLAUSES,
                                  loglik=-56.0, loglik_median=-50.0)
    assert not info['usable'] and info['gate_pass'] is False
    assert 'loglik' in info['reason']
    _, info = sa.mfa_clause_times(tg, JP_CONGYU_CLAUSES,
                                  loglik=-49.0, loglik_median=-50.0)
    assert info['usable'] and info['gate_pass'] is True
    _, info = sa.mfa_clause_times(tg, JP_CONGYU_CLAUSES)
    assert info['usable'] and info['gate_pass'] is None


def test_mfa_missing_textgrid_unusable():
    spans, info = sa.mfa_clause_times('/nonexistent.TextGrid', ['あ、'])
    assert spans == [] and not info['usable']
    assert 'missing' in info['reason']


def test_pipeline_mfa_congyu_exact():
    """Full pipeline with MFA timing: the 4 confirmed cues, exact."""
    tg = MFA_OUT / 'congyu.TextGrid'
    if not tg.exists():
        pytest.skip(f'missing MFA output: {tg}')
    _need(CONGYU_TRIMMED)
    res = sa.align_subtitles(str(CONGYU_TRIMMED), JP_CONGYU, CN_CONGYU,
                             mfa={'textgrid': tg})
    assert res['timing_source'] == 'MFA', res.get('mfa_info')
    assert len(res['cues']) == 4
    for cue, (s, e, t) in zip(res['cues'], CONGYU_EXPECTED):
        assert cue['text'] == t, cue
        assert abs(cue['start'] - s) <= 0.05, cue
        assert abs(cue['end'] - e) <= 0.05, cue
    assert res['violations'] == [], res['violations']


def test_pipeline_mfa_fallback_line12():
    """line_12 has no TextGrid (MFA failed on the DeltaForce/CS game
    names): the pipeline falls back to EST and says why. No reading is
    invented for DeltaForce/CS -- they stay on the list of names that
    need the user's TTS readings (see the MFA report)."""
    _need(LETTER_DIR / 'alignment.json')
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    line = ref['lines'][11]
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    jp = ''.join(sents[i - 1] for i in line['jp_indices'])
    res = sa.align_subtitles(
        str(LETTER_DIR / 'clips' / 'line_12.wav'), jp, line['text'],
        mfa={'textgrid': MFA_OUT / 'line_12.TextGrid'})
    assert res['timing_source'] == 'EST'
    assert res['mfa_info'] is not None
    assert not res['mfa_info']['usable']
    assert 'missing' in res['mfa_info']['reason']


def test_pipeline_mfa_override_line12():
    """line_12 with the big-beam TextGrid override (section 18): the
    original beam 10/40 run failed outright (no TextGrid), but the
    big-beam (100/400) TextGrid is complete (26 words incl.
    deltaforce/cs) and passes the gate (-53.11 vs median -50.12).
    The pipeline uses it and produces 4 MFA cues (0-2.03 / 2.03-2.71 /
    2.71-5.24 / 5.24-6.83); the override is recorded in mfa_info. The
    corpus default stays beam 10/40 -- the big beam's line_13 alignment
    is wrong, so the override is line-12-only by construction (the map
    has exactly one entry). The 2.71 boundary is the section 21
    word-level split: the merged cue 2.03-5.24 splits at 王者's start,
    the first word of 问你要不要一起玩王者荣耀、三角洲、火影忍者's
    content -- v2's 2.66 within 0.05 s. Cue 3 (5.24-6.83) does NOT
    split: its piece 4/5 boundary has no anchor near the right place
    (変えて 6.61 is positionally rejected, word fraction 0.875 vs
    atom fraction 0.154)."""
    _need(LETTER_DIR / 'alignment.json')
    res_mfa = _mfa_results()
    med = res_mfa['loglik']['median']
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    line = ref['lines'][11]
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    jp = ''.join(sents[i - 1] for i in line['jp_indices'])
    res = sa.align_subtitles(
        str(LETTER_DIR / 'clips' / 'line_12.wav'), jp, line['text'],
        mfa={'textgrid': MFA_OUT / 'line_12.TextGrid',
             'loglik_median': med},
        line_id='line_12', mfa_overrides=LINE_12_BIGBEAM_OVERRIDE)
    assert res['timing_source'] == 'MFA', res.get('mfa_info')
    assert res['mfa_info']['override'] is True
    assert 'big-beam' in res['mfa_info']['override_reason']
    assert res['mfa_info']['gate_pass'] is True
    got = [(c['start'], c['end']) for c in res['cues']]
    assert len(got) == 4, got
    for (s, e), (ws, we) in zip(got, [(0.0, 2.03), (2.03, 2.71),
                                      (2.71, 5.24), (5.24, 6.83)]):
        assert abs(s - ws) <= 0.05 and abs(e - we) <= 0.05, got
    assert [c['text'] for c in res['cues']] == [
        '有时候，你明明已经打算打开游戏了',
        '朋友却突然发来消息',
        '问你要不要一起玩王者荣耀、三角洲、火影忍者',
        '或者CS。你可能就这样改变了原本的计划'], res['cues']
    assert res['cues'][1].get('word_split') is True
    assert res['cues'][2].get('word_split') is True
    # No ERRORS: verify() reports two soft speed warnings (cue 2 is a
    # 0.68 s fragment at 13.2 chars/s, cue 4 was already 11.3 chars/s
    # as the merged cue) -- the speed cap is a soft penalty by design
    # (section 10), and the split is correct: the meaning is hung on
    # the right time even though the fragment reads fast.
    assert all(v['severity'] != 'error' for v in res['violations']), \
        res['violations']
    assert {v['code'] for v in res['violations']} == {'speed'}, \
        res['violations']


def test_pipeline_mfa_allowlist_line13():
    """line_13's TextGrid exists but its loglik (-56.4) is below
    median - 5. The gate verdict itself is unchanged (gate_pass stays
    False) -- but line_13 is on the human-verified allow-list
    (section 18: the original beam-10/40 alignment is correct, 12/12
    words, boundary 2.99; the low score is GPT-SoVITS prosody), so
    the gate is bypassed and the MFA timing is used: the single
    internal boundary is 2.99, not the EST 1.84. The same call
    WITHOUT a line_id still falls back on the gate -- the allow-list
    changes nothing for any other line."""
    _need(LETTER_DIR / 'alignment.json')
    res_mfa = _mfa_results()
    ll, med = res_mfa['loglik']['per_file'], res_mfa['loglik']['median']
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    line = ref['lines'][12]
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    jp = ''.join(sents[i - 1] for i in line['jp_indices'])
    mfa = {'textgrid': MFA_OUT / 'line_13.TextGrid',
           'loglik': ll.get('line_13'), 'loglik_median': med}
    res = sa.align_subtitles(
        str(LETTER_DIR / 'clips' / 'line_13.wav'), jp, line['text'],
        mfa=mfa, line_id='line_13')
    assert res['timing_source'] == 'MFA', res.get('mfa_info')
    assert res['mfa_info']['gate_pass'] is False
    assert res['mfa_info']['gate_allowlisted'] is True
    assert res['mfa_info']['allowlist_reason']
    got = [c['end'] for c in res['cues'][:-1]]
    assert len(got) == 1, got
    assert abs(got[0] - 2.99) <= 0.05, got
    # same call, no line_id: the gate still fires, EST fallback
    res2 = sa.align_subtitles(
        str(LETTER_DIR / 'clips' / 'line_13.wav'), jp, line['text'],
        mfa=mfa)
    assert res2['timing_source'] == 'EST'
    assert res2['mfa_info']['gate_pass'] is False
    assert res2['mfa_info']['gate_allowlisted'] is False
    assert 'loglik' in res2['mfa_info']['reason']


def test_pipeline_mfa_line25_26():
    """Corrected clips + MFA: line 25's clause boundaries are the MFA
    next-clause starts (1.03 / 2.57 / 4.49). The first one disagrees
    with the new v2 (0.76) by 0.27 s: v2 snapped to a 0.02 s energy
    blip at 130.00-130.02, MFA's words say clause 1 ends 0.61 and
    clause 2 starts 1.03 -- MFA is right here, the v2 boundary is the
    suspect one. Line 26's boundary (2.16) matches v2 (2.056)."""
    _need(LETTER_DIR / 'alignment.json')
    ref = json.loads((LETTER_DIR / 'alignment.json').read_text())
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    for li, want_bounds in ((25, [1.03, 2.57, 4.49]), (26, [2.16])):
        tg = MFA_OUT / f'line_{li:02d}.TextGrid'
        if not tg.exists():
            pytest.skip(f'missing MFA output: {tg}')
        line = ref['lines'][li - 1]
        jp = ''.join(sents[i - 1] for i in line['jp_indices'])
        res = sa.align_subtitles(
            str(LETTER_DIR / 'clips' / f'line_{li:02d}.wav'), jp,
            line['text'], mfa={'textgrid': tg})
        assert res['timing_source'] == 'MFA', res.get('mfa_info')
        got = [c['end'] for c in res['cues'][:-1]]
        assert len(got) == len(want_bounds), (li, got)
        for g, w in zip(got, want_bounds):
            assert abs(g - w) <= 0.05, (li, got, want_bounds)


def test_letter_perline_mfa_boundary_reproduction():
    """Per-line pipeline WITH MFA vs the 45 v2 boundaries.
    Measured 28/45 at 0.25 s (23/45 at 0.1 s), SNAPPED 19/19 (all
    19 within 0.1 s) after the section 21 word-level split -- total
    up from 27/45: line 12's v2 split 2.66 is now hit via the word
    boundary 2.71 (王者's start). The other two within-clause v2
    splits stay missed on purpose: 1.40 falls inside とき (a
    proportional artefact; the pipeline's 2.03 next onset is right)
    and 4.89 is a convention difference (v2 lands 0.02 from the
    content end 忍者 4.91; the pipeline's 5.24 is the next onset).
    No line falls back any more: line 12 uses the big-beam TextGrid
    override, line 13 the gate allow-list. Floors: SNAPPED >= 18,
    total >= 26 (one point below the measured 19/28)."""
    _need(LETTER_DIR / 'alignment.json')
    res_mfa = _mfa_results()
    ll, med = res_mfa['loglik']['per_file'], res_mfa['loglik']['median']
    ref, v2b = _letter_v2_boundaries()
    sents = sa.split_jp_sentences(LETTER_JP.read_text(encoding='utf-8'))
    first = ref['lines'][0]['start']
    v2_snapped = []
    for line in ref['lines']:
        for k in range(len(line['cues']) - 1):
            if line['cues'][k + 1]['conf'] == 'SNAPPED':
                v2_snapped.append(line['cues'][k]['end']
                                  + line['start'] - first)
    bounds = []
    fallbacks = {}
    for li, line in enumerate(ref['lines'], 1):
        clip = LETTER_DIR / 'clips' / f'line_{li:02d}.wav'
        if not clip.exists():
            pytest.skip(f'missing clip {clip}')
        jp = ''.join(sents[i - 1] for i in line['jp_indices'])
        name = f'line_{li:02d}'
        res = sa.align_subtitles(
            str(clip), jp, line['text'],
            mfa={'textgrid': MFA_OUT / f'{name}.TextGrid',
                 'loglik': ll.get(name), 'loglik_median': med},
            line_id=name, mfa_overrides=LINE_12_BIGBEAM_OVERRIDE)
        off = line['start'] - first
        bounds.extend(c['end'] + off for c in res['cues'][:-1])
        if res['timing_source'] != 'MFA':
            fallbacks[li] = res['mfa_info']['reason']
    hit = sum(1 for b in v2b
              if bounds and min(abs(b - p) for p in bounds) <= 0.25)
    hit_snapped = sum(1 for b in v2_snapped
                      if bounds and min(abs(b - p) for p in bounds) <= 0.25)
    assert hit_snapped >= 18, f'MFA SNAPPED only {hit_snapped}/19'
    assert hit >= 26, f'MFA total only {hit}/45'
    assert fallbacks == {}, fallbacks


# ---------------------------------------------------------------- word-level split (section 21)

# Line 12's merged cue 2 (atoms 9-33 of the line's CN): piece 0 =
# 朋友却突然发来消息， piece 1 = 问你要不要一起玩王者荣耀、三角洲、
# 火影忍者，. Words from the big-beam TextGrid (clip seconds).
_LINE12_CUE2_ATOMS = ['朋友', '却', '突然', '发', '来', '消', '息，',
                      '问', '你', '要', '不', '要', '一', '起', '玩',
                      '王者', '荣耀、', '三', '角', '洲、', '火', '影',
                      '忍', '者，']
_LINE12_CUE2_WORDS = [(2.03, 2.44, '友達', 1), (2.44, 2.71, 'から', 1),
                      (2.71, 3.05, '王者', 1), (3.05, 3.40, '栄耀', 1),
                      (3.40, 3.51, 'や', 1), (3.51, 4.20, 'deltaforce', 1),
                      (4.20, 4.54, '火影', 2), (4.54, 4.91, '忍者', 2)]


def test_word_piece_assignments_line12():
    """The word -> piece assignment for line 12's merged cue 2: 友達
    anchors piece 0 via the dictionary (友達 <-> 朋友, no shared
    surface); 王者 anchors piece 1 via the dictionary (王者栄耀 <->
    王者荣耀, 王者 is the compound's head), 火影 / 忍者 via shared
    kanji, deltaforce via the dictionary (DeltaForce <-> 三角洲).
    栄耀 is unassigned -- JP 栄 (U+6804) is not CN 荣 (U+8363), so
    there is no shared surface, and the dictionary prefix rule does
    not cover a middle constituent (a documented trade-off; the split
    does not need it, 王者 is the earliest piece-1 word). から and
    や are unassigned -- 1-char particles, and から's substring
    overlap with だから has no CN occurrence （所以） in the cue, so
    it cannot anchor."""
    assigned = sa._word_piece_assignments(_LINE12_CUE2_WORDS,
                                          _LINE12_CUE2_ATOMS, 0, 24)
    assert assigned == {0: 0, 2: 1, 5: 1, 6: 1, 7: 1}, assigned


def test_split_cues_at_words_line12():
    """The split itself on line 12's merged cue: 2.03-5.24 becomes
    2.03-2.71 / 2.71-5.24 at 王者's start (the earliest word of piece
    1); part texts are re-derived from the atoms and tail-stripped
    (朋友却突然发来消息， -> 朋友却突然发来消息); confs come from the
    boundary word's clause; split parts are marked word_split."""
    cue = {'text': '朋友却突然发来消息，问你要不要一起玩王者荣耀、三角洲、'
                   '火影忍者，',
           'start': 2.03, 'end': 5.24, 'conf': 'MFA',
           'clauses': (0, 2), 'atoms': (0, 24)}
    clause_times = [{'conf': 'MFA'}, {'conf': 'MFA'}, {'conf': 'MFA'}]
    orig = [(1, 2), (2, 3)]
    out = sa.split_cues_at_words([cue], _LINE12_CUE2_ATOMS,
                                 _LINE12_CUE2_WORDS, clause_times, orig)
    assert [(c['start'], c['end']) for c in out] == [(2.03, 2.71),
                                                     (2.71, 5.24)], out
    assert [c['text'] for c in out] == [
        '朋友却突然发来消息',
        '问你要不要一起玩王者荣耀、三角洲、火影忍者'], out
    assert [c['atoms'] for c in out] == [(0, 7), (7, 24)], out
    assert all(c.get('word_split') is True for c in out)
    assert all(c['conf'] == 'MFA' for c in out)


def test_split_cues_at_words_positional_reject():
    """Line 12's cue 3 (5.24-6.83) must NOT split: 変えて is assigned
    to piece 1 (dictionary 変 <-> 改变）, but its word fraction 0.875
    vs the piece boundary's atom fraction 0.154 fails the positional
    check -- the true piece 4/5 boundary is 6.47 (そう's start),
    which has no anchor at all, so the cue stays merged."""
    atoms = ['或者', 'CS。', '你', '可能', '就', '这', '样', '改变',
             '了', '原', '本', '的', '计划。']
    words = [(5.24, 5.58, 'cs', 3), (5.58, 5.65, 'に', 3),
             (5.65, 6.22, '誘われる', 3), (6.22, 6.42, 'こと', 3),
             (6.42, 6.44, 'も', 3), (6.44, 6.47, 'ある', 3),
             (6.47, 6.49, 'そう', 4), (6.49, 6.52, 'して', 4),
             (6.52, 6.58, '予定', 5), (6.58, 6.61, 'を', 5),
             (6.61, 6.76, '変えて', 5), (6.76, 6.83, 'しまう', 5)]
    cue = {'text': '或者CS。你可能就这样改变了原本的计划。',
           'start': 5.24, 'end': 6.83, 'conf': 'MFA',
           'clauses': (0, 3), 'atoms': (0, 13)}
    clause_times = [{'conf': 'MFA'}] * 6
    orig = [(3, 4), (4, 5), (5, 6)]
    out = sa.split_cues_at_words([cue], atoms, words, clause_times, orig)
    assert out == [cue], out


def test_split_cues_at_words_no_anchor_no_split():
    """A merged cue whose next piece has no word anchor stays merged
    (the safe fallback): here neither piece's words match the other
    piece's text, so no boundary is placed."""
    atoms = ['甲乙，', '丙丁。']
    words = [(0.0, 0.4, 'あい', 0), (0.4, 0.8, 'うえ', 0)]
    cue = {'text': '甲乙，丙丁。', 'start': 0.0, 'end': 1.0,
           'conf': 'MFA', 'clauses': (0, 1), 'atoms': (0, 2)}
    out = sa.split_cues_at_words([cue], atoms, words,
                                 [{'conf': 'MFA'}], [(0, 1)])
    assert out == [cue], out


def test_split_cues_at_words_degenerate_guard():
    """A split that would leave a < 0.2 s part is dropped entirely:
    the anchored boundary word starts at 0.05, so the first part
    would be 0.05 s; the cue stays whole even though the positional
    check passes (0.75 vs 0.5, diff 0.25 == tolerance)."""
    atoms = ['甲乙，', '丙丁。']
    words = [(0.0, 0.05, '甲乙', 0), (0.05, 0.5, '丙丁', 0)]
    cue = {'text': '甲乙，丙丁。', 'start': 0.0, 'end': 1.0,
           'conf': 'MFA', 'clauses': (0, 1), 'atoms': (0, 2)}
    out = sa.split_cues_at_words([cue], atoms, words,
                                 [{'conf': 'MFA'}], [(0, 1)])
    assert out == [cue], out


def test_mfa_origin():
    """_mfa_origin takes the median per-clause start difference over
    clauses >= 1 (clause 0's trimmed start is forced to 0.0, so its
    difference is not the origin); a single-clause line falls back
    to clause 0."""
    spans = [{'start': 0.5}, {'start': 2.0}, {'start': 3.0}]
    ct = [{'start': 0.0}, {'start': 1.5}, {'start': 2.5}]
    assert sa._mfa_origin(spans, ct) == 0.5
    assert sa._mfa_origin([{'start': 0.3}], [{'start': 0.0}]) == 0.3
    assert sa._mfa_origin([], ct) == 0.0


def test_mfa_clause_times_exposes_words():
    """mfa_clause_times records the per-word times in info['words']
    (clip timeline, OOV excluded) -- the data the word-level split
    consumes. Line 12's big-beam TextGrid has 26 real words, no OOV,
    so all 26 are exposed with clause indices."""
    _need(MFA_BIGBEAM / 'line_12.TextGrid')
    clauses = ['ゲームを始めようとしたとき、',
               '友達から王者栄耀やDeltaForce、', '火影忍者、',
               'CSに誘われることもある。', 'そうして、',
               '予定を変えてしまう。']
    spans, info = sa.mfa_clause_times(
        str(MFA_BIGBEAM / 'line_12.TextGrid'), clauses, -53.11, None,
        line_id='line_12')
    assert info['usable'] is True
    assert len(info['words']) == 26, info['words']
    assert info['words'][8] == {'start': 2.71, 'end': 3.05,
                                'text': '王者', 'clause': 1}
    assert info['words'][11] == {'start': 3.51, 'end': 4.2,
                                 'text': 'deltaforce', 'clause': 1}


def test_align_prefers_cn_punctuation_over_mid_word_cut():
    jp = ('放課後の教室は、もうほとんど誰も残っていなかった。'
          '窓から差し込む夕日が机の上に長い影を落としていて、僕はノートを閉じる手を止めた。'
          'ねえ、もし明日も同じ時間にここで会えたら、ちゃんと昨日の続きを話してくれるかな。')
    cn = ('放学后的教室里，几乎已经没什么人了。'
          '从窗外照进来的夕阳在桌面上拉出长长的影子，我停下了合上笔记本的手。'
          '喂，如果明天同一个时间还能在这里见面的话，你能把昨天没说完的话好好告诉我吗。')
    clauses = sa.split_jp_clauses(jp)
    atoms = sa.segment_cn(cn)
    spans, _ = sa.align(atoms, clauses)
    texts = [''.join(atoms[a:b]) for a, b in spans]
    assert texts == [
        '放学后的教室里，',
        '几乎已经没什么人了。',
        '从窗外照进来的夕阳在桌面上拉出长长的影子，',
        '我停下了合上笔记本的手。',
        '喂，',
        '如果明天同一个时间还能在这里见面的话，',
        '你能把昨天没说完的话好好告诉我吗。',
    ]
