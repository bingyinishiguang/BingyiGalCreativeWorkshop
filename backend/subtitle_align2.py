"""Subtitle alignment, second implementation (Stage 1 + full pipeline).

Problem (see goals/bingyigalcreativeworkshop/SUBTITLE-ALIGN-PROBLEM.md):
given a GPT-SoVITS v4 Japanese TTS audio (any length), the reference full
Japanese text (the TTS input) and the correct full Chinese text (what goes
on the subtitles), produce a correct SRT. Correct = the Japanese meaning
matches the Chinese subtitles; cue boundaries sit on Japanese clause
points; cues are clause-level (the hand-aligned reference is clause-level,
median 1.77 s); names never split across cues; cue tails never
end with 。 or ， (only ! or ? survive, the rest are stripped).

Pipeline (Claude's four steps, SOLUTION.md section 9, plus the section 10
quality items and section 11 corrections):
  1. clause_times  -- Japanese clause timestamps (the "ruler"). Token
     arithmetic when a generation log exists, otherwise wav energy
     segmentation (2%-of-peak RMS, the method that reproduces the letter's
     44-segment reference table) + char-proportional clause spans snapped
     to real pauses (>=0.15 s, SNAPPED) or EST.
  2. align         -- monotonic DP: Chinese atoms -> Japanese clauses.
     Cost = length ratio + pen() + terminal agreement + semantic anchors.
     Empty assignment is ALLOWED (Japanese is often more fragmented than
     Chinese, so a clause may take zero atoms). Cuts follow JAPANESE clause
     structure, not Chinese commas: an atom-level cut inside a Chinese
     punctuated piece is allowed with a small penalty. Names and verified
     shared phrases stay pinned to one clause.
  3. group         -- DP merging adjacent Japanese clauses into cues of
     roughly 2-4 seconds. A short vocative may stand alone and is never
     merged into the next clause. Soft reading-speed / char-cap penalties.
  4. srt + verify  -- SRT output plus the automated validator (no chars
     lost, names intact, no gaps/overlaps, tail rule, duration range).

Hard rules (never machine translation, never new heavy dependencies):
- stdlib + numpy only. jieba is NOT a hard dependency: if it is importable
  it is used for Chinese word segmentation, otherwise a stdlib fallback
  (punctuation split + name locking + char-level atoms) is used and
  HAS_JIEBA reports False.
- forge_subtitle.analyze() is untouched; only its read_wave helper is
  reused (its percentile-threshold segmenter does NOT reproduce the
  letter's reference tables, so this module has its own 2%-of-peak
  segmenter -- see energy_segments).

MFA wiring (SOLUTION.md section 14, conditions 1-4; implemented 2026-11-21):
- MFA is an OPTIONAL, external timing source. The pipeline never calls
  it: the caller runs `mfa align` (see research_notes/mfa-validation-20261121
  run_mfa.py) and passes the resulting TextGrid to align_subtitles() as
  mfa={'textgrid': path, 'loglik': ..., 'loglik_median': ...}.
- Clause timestamps are the NEXT clause's first-word starts (the
  v2-compatible convention: a cue boundary is the start of the next cue's
  speech, cues extend through the preceding pause). Each clause also
  keeps 'speech_end' (its last word end), so the pause gap stays
  available for snapping instead of being collapsed.
- Quality gate: a line whose MFA log-likelihood is below the corpus
  median - 5 is flagged and falls back to proportional EST (the gate is
  a flag, not an auto-reject of the file -- the caller decides; the
  pipeline falls back and reports why in mfa_info).
- Per-line TextGrid overrides (section 18): align_subtitles() takes an
  optional mfa_overrides map (line_id -> {'textgrid', 'loglik',
  'reason'}). A line in the map uses that TextGrid instead of the
  corpus default -- used for line_12 ONLY, whose big-beam (100/400)
  TextGrid is complete (26 words incl. deltaforce, cs; 3 sane MFA
  cues; loglik -53.11 passes the gate). The corpus default stays beam
  10/40: the big beam's line_13 alignment is WRONG (first 2.48 s
  marked silence, 遊んで on top of で's audio) and would pass the
  gate at -52.33, so the big beam must never become the corpus run.
- Human-verified gate allow-list (section 18): MFA_GATE_ALLOWLIST
  maps a line id to a reason; an entry bypasses the loglik gate only
  (the word/clause checks still apply). Line 13 is the only entry:
  its original beam-10/40 alignment was verified correct by the
  section 17 adjudication (12/12 words, boundary 2.99); its low
  loglik is GPT-SoVITS prosody the acoustic model finds unlikely, not
  a mismatch. The gate and its threshold are unchanged for all other
  lines.
- OOV words (spn / <unk>, e.g. game names) are placed by their neighbours
  and recorded; a clause with NO real words makes the whole line fall
  back to EST. No readings are invented: names whose TTS reading is
  unknown (DeltaForce, CS, Galgame -- see the MFA report) stay EST.
- Deployment: MFA is a 2.4 GB conda env and cannot ship inside the
  desktop app; it fits as a separate local service or offline
  preprocessing step. The shipped algorithm still needs the token /
  energy path as fallback, which is what this module keeps.
- Deviations from the section 9 sketch (all deliberate, documented):
- align() allows empty assignment (i == k); the sketch's loop forced
  every clause to take >= 1 word, which is infeasible when Japanese is
  more fragmented than Chinese.
- compact_clauses() attaches an empty clause's span by sentence
  (section 17 fix, 2026-11-21): a sentence-final empty completes the
  preceding piece's sentence, so its span goes to the PRECEDING cue
  (line 1 clause 2 時間がかかった。: 删了又写 starts at 4.05, not
  2.44); a mid-sentence empty goes with the FOLLOWING cue (line 8
  clause 1 これからの生活にも、: boundary stays 0.76). A blanket
  rule either way is wrong on one of the two lines.
- srt() strips trailing 。/，/；/、/： and their ASCII forms, including
  punctuation before a closing quote/bracket. Only ？/！ remain terminal.
- group() targets roughly 2-4 s cues (2026-11-23 product requirement).
  A short vocative may stand alone and is not merged into the next clause.
  One long Japanese clause is never cut merely to satisfy the target.
- Anchors are hard pins: a phrase must match exactly one JP clause AND be
  unique in the CN text AND be positionally consistent. Every atom of a
  verified phrase is pinned to the SAME clause, so names and shared terms
  cannot be split. Different anchors inside one Chinese comma-delimited
  piece may legitimately point to different Japanese clauses.
- Stage 2 (section 15): a soft dictionary scorer (DictionaryScorer,
  DICT_ENTRIES) adds content-word anchors the substring mechanism is
  blind to -- translation pairs with no surface overlap (もし<->如果,
  書<->写, ゲーム<->游戏, DeltaForce<->三角洲). Each matched anchor is
  worth DICT_MATCH_UNITS substring units, each anchor sitting in the
  wrong clause costs DICT_MISPLACE_UNITS; the misplaced penalty is
  what breaks the near-tie misassignments (line 1 / 8 / 29), where the
  length term alone prefers the wrong cut by 0.06-1.88. Measured
  2026-11-21 (SOLUTION.md sections 16-18): all three fixed, per-line
  MFA SNAPPED 12/19 -> 18/19 (all 18 within 0.1 s), total 21/45 ->
  27/45 (22/45 within 0.1 s). The section 18 line-level overrides
  (big-beam TextGrid for line 12, gate allow-list for line 13) then
  closed the last SNAPPED miss: per-line MFA SNAPPED 19/19 (all
  within 0.1 s), total still 27/45 (line 13 +1, line 12 -1: MFA's
  clause times do not reproduce v2's proportional within-clause
  splits 2.66 / 4.89). Anchor counts are per DISTINCT word per span
  (not occurrences) -- occurrence counting let the DP farm the bonus
  by piling repeated words onto one clause (line 1 broke at U>=3).
- Stage 3 (section 21): the word-level split (split_cues_at_words,
  MFA-only) places CN piece boundaries inside a JP clause at the
  start of the first MFA word of the next piece's content, using the
  same dictionary + substring anchors at word level (a boundary word
  must be positionally consistent with the piece boundary, and both
  resulting parts >= 0.2 s). Of line 12's within-clause v2 splits,
  only 2.66 is a real boundary the pipeline missed -- the word truth
  is 2.71 (王者's start, 0.05 off); 1.40 falls inside とき and 5.33
  inside cs (proportional artefacts), and 4.89 is a convention
  difference (the pipeline's 5.24 is the next onset). Measured
  2026-11-22: per-line MFA total 27/45 -> 28/45 (23/45 within
  0.1 s), SNAPPED 19/19 unchanged.
- 2026-11-23 reliability rule: dictionary/substring anchors and DP are
  heuristics, not a semantic proof. Cues with no direct JP<->CN anchor are
  marked semantic=unverified and put at the top of the ear-check list.
  Structural verification (coverage, continuity, tails) must never be
  presented as proof that the Chinese was attached to the right audio.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

try:
    import jieba as _jieba
    HAS_JIEBA = True
except ImportError:  # stdlib fallback below; jieba stays optional
    _jieba = None
    HAS_JIEBA = False

import forge_subtitle

# ---------------------------------------------------------------- constants

TOKEN_MS = 0.040            # GPT-SoVITS v4: one semantic token = 40 ms
SENTENCE_GAP_S = 0.1        # fixed pause between generated sentences
FINE_PAUSE_MIN = 0.15       # a pause this long counts as a real boundary
SNAP_S = 0.25               # snap a proportional boundary to a real pause
CALIBRATE_S = 0.30          # snap a token-based sentence edge to a pause
FRAME_S = 0.01              # 10 ms energy frames

JP_SENTENCE_END = '。？！!?…'
JP_CLAUSE_END = '、。，？！,!?…'
JP_CLOSERS = '」』）】》”’'
JP_OPENERS = {'「': '」', '『': '』', '（': '）', '(': ')',
              '【': '】', '《': '》'}
CN_PUNCT = '，。；：？！、,.;:!?…—·\'"「」『』（）()【】[]《》〈〉“”‘’'
CN_CLAUSE_END = '，。；？！'
CN_TRAIL_CLOSERS = '」』）】》”’'
CN_TAIL_STRIP = '。，；、：,.;:…'

# Cue grouping targets. Two-to-four seconds is the product requirement;
# a short vocative such as 主人 / ねえ is the explicit exception.
GROUP_TGT = 3.0
GROUP_LO = 2.0
GROUP_HI = 4.0
GROUP_OVER_MULT = 4.0       # penalty per second outside [lo, hi]
GROUP_TGT_WEIGHT = 0.05     # inside the valid range, avoid needless merges
ADDRESS_LO = 0.0            # a vocative stands alone however short it is
MERGE_AFTER_ADDRESS = 4.0   # do not merge a vocative into the next clause
SPEED_CAP = 8.0             # chars/s, soft
SPEED_WEIGHT = 0.5
CHAR_CAP = 18               # chars per cue, soft
CHAR_WEIGHT = 0.1
SINGLE_CHAR_PEN = 0.5

# align DP weights
EMPTY_COST = 1.0            # == |0-exp|/exp for an empty assignment
SEM_WEIGHT = 0.3            # substring-anchor bonus weight
INTRA_PIECE_PEN = 0.55      # strongly prefer CN punctuation, avoid mid-word cuts
                            # a cut required by the Japanese clause structure
ANCHOR_POS_TOL = 0.25       # anchor position consistency: |atom fraction
                            # - clause fraction| must be within this, else
                            # the match is a coincidence, not an anchor
COLL_PEN = 0.5              # per fixed collocation split by a cut
SNAP_COARSE_S = 1.5         # snap a sentence edge to a coarse segment start
COARSE_GAP_S = 0.30         # a silence gap this long splits coarse segments
                            # (reference fine_segments.py: >= 0.30 s)
# clause-boundary punctuation: a clause span must not contain these
# internally (the span's own ending punctuation is excluded)
CLAUSE_PUNCT = '，。；？！'
MFA_LOGLIK_MARGIN = 5.0      # quality gate: loglik below corpus median
                            # minus this -> line falls back to EST
# Human-verified loglik-gate allow-list (SOLUTION.md section 18).
# Format: line id -> reason. An entry bypasses the loglik gate ONLY:
# the TextGrid still has to parse, have real words, and give every
# clause aligned words, or the line falls back to EST as usual.
# A line gets in only after a human adjudication verified its ORIGINAL
# (beam 10/40) alignment correct -- a low loglik caused by GPT-SoVITS
# prosody the acoustic model finds unlikely, not by a text/audio
# mismatch. The gate and its threshold are unchanged for every other
# line. Line 13 is the only entry.
MFA_GATE_ALLOWLIST = {
    'line_13': ('original beam-10/40 alignment verified correct by '
                '§17 adjudication (12/12 words, boundary 2.99); low '
                'loglik is GPT-SoVITS prosody the acoustic model finds '
                'unlikely, not a mismatch'),
}
MFA_MIN_CLAUSE_GAP = 0.02   # two clause starts closer than this are
                            # degenerate -> MFA timing rejected
# fixed collocations that must never be split by a cut (section 10 #3)
COLLOCATIONS = (
    '总有一天', '一直以来', '很久以前', '从此以后', '从今以后', '有朝一日', '不知不觉',
    '一如既往', '从头到尾', '自始至终', '总而言之', '说到底', '换句话说',
    '举个例子', '事实上', '实际上', '总的来说', '与此同时', '在此之前',
    '在此之后', '从现在起', '到目前为止', '从小到大', '一天到晚', '年复一年',
    '日复一日', '不知所措', '想来想去', '说到做到', '一模一样', '各式各样',
)
TERM_MATCH = -0.1           # terminal punctuation agrees (ka<->? / !<->!)
TERM_MISMATCH = 0.2         # Japanese ends with ka/! but Chinese does not

# pen() weights (section 9 + section 10 item 3)
PEN_BAD_START = 0.5         # cue would start with 的/了/地/得/着/把/在
PEN_BAD_TAIL = 0.5          # cue would end with a conjunction/preposition
PEN_NUM_CLASS = 1.0         # split between a number and its classifier
PEN_BRACKET = 1.0           # cut right after an opening bracket, or
                            # right before a closing bracket

BAD_START = set('的了地得着把在里中')
BAD_TAIL_WORDS = ('如果', '虽然', '因为', '所以', '但是', '而且',
                  '然后', '接着', '和', '或', '但', '而', '把', '在',
                  '对', '跟', '向', '从', '由', '为', '以', '及', '与',
                  '的', '地', '得')
CLASSIFIERS = set('个只条张本位位次件台辆双对群种样点分秒天年月日小时分钟')
NUM_CHARS = set('0123456789一二三四五六七八九十百千万两')
OPEN_BRACKETS = set('「『（"\'')
CLOSE_BRACKETS = set('」』）"\'')

# Project role names: locked as single atoms, never split (section 2).
DEFAULT_NAMES = ('七海', '三司绫赖', '丛雨', '久岛鸥', '夏目', '天音',
                 '妃爱', '宁宁', '小天使', '白羽', '神山识', '空门苍',
                 '紬', '美咕噜', '羽末', '王林')
# Address terms: short vocative clauses, exempt from the 2 s floor and
# never merged into the following clause.
ADDRESS_CLAUSES = {'主人', '欧尼', '哥哥', '喂', '啊', '哎', '呐', '哦',
                   '嗯', '嘿', '你好', '谢谢', '对不起'}
# Chinese address term -> Japanese counterpart(s), for anchor matching.
# (主人 also matches by substring in ご主人は; 欧尼 needs this table.)
ADDRESS_TABLE = {'欧尼': ('お兄',), '哥哥': ('お兄',), '主人': ('ご主人',),
                 '呐': ('ねえ',), '喂': ('ねえ', 'もしもし'), '嗯': ('うん',)}

# Simplified -> traditional, for shared-kanji anchor matching only.
# Output text is never changed; this only affects matching.
TRAD_MAP = str.maketrans({
    '后': '後', '说': '説', '话': '話', '长': '長', '间': '間', '过': '過',
    '还': '還', '这': '這', '个': '個', '为': '為', '发': '發', '对': '對',
    '时': '時', '来': '來', '里': '裏', '么': '麼', '见': '見', '觉': '覚',
    '学': '學', '应': '應', '实': '實', '关': '關', '开': '開', '无': '無',
    '与': '與', '从': '從', '动': '動', '义': '義', '乐': '樂', '欢': '歡',
    '爱': '愛', '会': '會', '万': '萬', '专': '專', '东': '東', '两': '兩',
    '严': '嚴', '习': '習', '书': '書', '买': '買', '乱': '亂', '争': '爭',
    '事': '事', '云': '雲', '电': '電', '页': '頁', '风': '風', '飞': '飛',
    '荣': '榮',
})

# Common-word lexicon for the stdlib fallback segmenter (no jieba).
# Greedy longest match; unknown words fall back to single characters.
# General high-frequency words only -- proper nouns are protected via
# the names list and the anchor phrases, not this list. jieba, when
# available, supersedes this lexicon entirely.
COMMON_WORDS = (
    # pronouns / question words
    '我们', '你们', '他们', '它们', '自己', '大家', '别人', '什么', '怎么',
    '为什么', '多少', '几个', '这些', '那些', '这个', '那个', '这里', '那里',
    '哪里', '这儿', '那儿', '哪儿',
    # time
    '现在', '时候', '今天', '明天', '昨天', '今年', '明年', '去年', '早上',
    '中午', '下午', '半夜', '以前', '以后', '刚才', '刚刚', '正在', '已经',
    '曾经', '一直', '总是', '经常', '有时', '有时候', '突然', '立刻', '马上',
    '渐渐', '慢慢', '终于', '最后', '周末', '下周', '上周',
    # verbs
    '喜欢', '觉得', '知道', '看到', '听到', '想起', '记得', '忘记', '离开',
    '回来', '开始', '结束', '改变', '遇到', '了解', '期待', '发现', '认为',
    '明白', '认识', '想到', '得到', '失去', '拥有', '成为', '变成', '感到',
    '感觉', '经过', '通过', '实现', '完成', '继续', '停止', '准备', '打算',
    '希望', '想要', '愿意', '应该', '能够', '可以', '必须', '一定', '也许',
    '可能', '大概', '其实', '当然', '毕竟',
    # connectives
    '如果', '虽然', '尽管', '即使', '只要', '只有', '除非', '无论', '不管',
    '但是', '可是', '然而', '因此', '所以', '于是', '然后', '接着', '另外',
    '此外', '而且', '或者', '还是', '不过',
    # nouns
    '时间', '未来', '故事', '角色', '朋友', '计划', '假期', '考试', '课程',
    '学生', '时代', '晚上', '游戏', '工作', '生活', '毕业', '下载', '打开',
    '通关', '厂商', '作品', '电影', '美食', '聊天', '学习', '科目',
    '老师', '提问', '整理', '笔记', '回家', '路上', '公园', '散步',
    '照片', '开心', '一辈子', '没关系', '没想到', '不知道', '看起来',
    '听起来', '说起来', '接下来',
    # adjectives / adverbs / misc
    '温柔', '很多', '很多年', '非常', '十分', '特别', '比较', '更加', '有点', '一点',
    '一些', '全部', '所有', '每个', '任何', '没有', '不是', '就是', '一个',
    '一天', '总有', '恋人', '王者', '荣耀', '一直', '图书馆', '一起',
    '安静', '休息', '晚上', '下雨', '热茶',
)
COMMON_WORDS_SET = frozenset(COMMON_WORDS)


# ---------------------------------------------------------------- text utils

def speech_len(text: str) -> int:
    """Characters that take speaking time (punctuation excluded)."""
    return sum(1 for ch in text if ch not in CN_PUNCT and not ch.isspace())


def strip_punct(text: str) -> str:
    """Remove all punctuation (for the no-chars-lost check)."""
    return ''.join(ch for ch in text if ch not in CN_PUNCT)


def normalize_cn_punctuation(text: str) -> str:
    """Normalise subtitle punctuation without rewriting any Chinese text."""
    text = (text or '').replace(',', '，').replace(';', '；')
    text = text.replace('?', '？').replace('!', '！').replace(':', '：')
    text = re.sub(r'\.{3,}', '……', text)
    # A full stop after Han text is a sentence mark; decimal points and
    # dots inside Latin product names are left untouched.
    return re.sub(r'(?<=[\u3400-\u9fff])\.(?=$|\s|[\u3400-\u9fff“‘「『（])',
                  '。', text)


def strip_cue_tail(text: str) -> str:
    """Strip clause-final punctuation, preserving closing quotes/brackets.

    Only question and exclamation marks may remain as terminal punctuation.
    The Chinese wording itself is never changed.
    """
    text = normalize_cn_punctuation(text).rstrip()
    closers = ''
    while text and text[-1] in CN_TRAIL_CLOSERS:
        closers = text[-1] + closers
        text = text[:-1].rstrip()
    text = re.sub('[%s]+$' % re.escape(CN_TAIL_STRIP), '', text)
    return text + closers


def _split_jp(text: str, ends: str, newline: bool) -> list:
    """Split once per punctuation run, ignoring marks inside JP quotes."""
    parts, buf, stack = [], [], []
    for ch in text or '':
        buf.append(ch)
        if ch in JP_OPENERS:
            stack.append(JP_OPENERS[ch])
            continue
        if stack and ch == stack[-1]:
            stack.pop()
            continue
        if ch in ends and not stack:
            # The next terminator belongs to the same run (？！ / ……).
            # Marking the run here prevents a punctuation-only fragment.
            if parts and not ''.join(buf[:-1]).strip():
                parts[-1] += ch
                buf = []
            elif ''.join(buf).strip():
                parts.append(''.join(buf))
                buf = []
        elif newline and ch == '\n' and not stack:
            if ''.join(buf).strip():
                parts.append(''.join(buf))
            buf = []
    if ''.join(buf).strip():
        parts.append(''.join(buf))
    # A quote or sentence may finish with consecutive terminators. Merge
    # punctuation-only fragments defensively; no fragment becomes a cue.
    merged = []
    for part in parts:
        if merged and not strip_punct(part).strip():
            merged[-1] += part
        else:
            merged.append(part)
    return merged


def split_jp_sentences(text: str) -> list:
    """Split Japanese text into sentences, punctuation kept."""
    return _split_jp(text, JP_SENTENCE_END, newline=True)


def split_jp_clauses(text: str) -> list:
    """Split Japanese text into clauses (after 、/sentence punctuation)."""
    return _split_jp(text, JP_CLAUSE_END, newline=False)


def _name_spans(text: str, names) -> list:
    """Non-overlapping (start, end) spans of protected names, longest first."""
    spans = []
    for name in sorted(names, key=len, reverse=True):
        if not name:
            continue
        start = 0
        while True:
            i = text.find(name, start)
            if i < 0:
                break
            if not any(s <= i < e or s < i + len(name) <= e
                       for s, e in spans):
                spans.append((i, i + len(name)))
            start = i + 1
    return sorted(spans)


def _tokenize_plain(stretch: str) -> list:
    """Atomise a stretch with no protected names.

    Atoms: ASCII-letter/digit runs, common words (greedy longest match
    in COMMON_WORDS), single CJK chars otherwise; punctuation attaches
    to the preceding atom (a leading punctuation run becomes its own
    atom). Concatenating the atoms reproduces the stretch exactly.
    """
    atoms = []
    i, n = 0, len(stretch)
    while i < n:
        ch = stretch[i]
        if ch.isascii() and (ch.isalnum() or ch in '._'):
            j = i
            while (j < n and stretch[j].isascii()
                   and (stretch[j].isalnum() or stretch[j] in '._')):
                j += 1
            atoms.append(stretch[i:j])
            i = j
            continue
        if ch in CN_PUNCT or ch.isspace():
            if atoms:
                atoms[-1] += ch       # punctuation rides the previous atom
            else:
                atoms.append(ch)      # leading punctuation: its own atom
            i += 1
            continue
        matched = None
        for length in range(min(4, n - i), 1, -1):
            if stretch[i:i + length] in COMMON_WORDS_SET:
                matched = stretch[i:i + length]
                break
        if matched:
            atoms.append(matched)
            i += len(matched)
        else:
            atoms.append(ch)
            i += 1
    return atoms


def segment_cn(text: str, names=()) -> list:
    """Split Chinese text into indivisible atoms (Claude's atomic blocks).

    Names are locked as single atoms first; everything else splits at
    punctuation / character boundaries. Concatenating the atoms gives the
    original text back exactly. With jieba available, word boundaries are
    used instead of single characters (names still locked via add_word);
    without jieba the stdlib fallback above is used.
    """
    text = text or ''
    if not text:
        return []
    all_names = tuple(dict.fromkeys(list(names) + list(DEFAULT_NAMES)))
    if HAS_JIEBA:
        for name in all_names:
            try:
                _jieba.add_word(name)
            except Exception:
                pass
        words = list(_jieba.cut(text))
        # jieba may still split a name if it was never seen: re-lock by spans
        joined = ''.join(words)
        assert joined == text, 'jieba changed the text'
        atoms = []
        for word in words:
            sub = segment_cn_fallback(word, all_names) \
                if any(n in word and n != word for n in all_names) else [word]
            atoms.extend(sub)
        return atoms
    return segment_cn_fallback(text, all_names)


def segment_cn_fallback(text: str, names=()) -> list:
    """Stdlib atomiser used when jieba is absent (and inside segment_cn)."""
    spans = _name_spans(text, names)
    atoms, pos = [], 0
    for start, end in spans:
        if pos < start:
            atoms.extend(_tokenize_plain(text[pos:start]))
        atoms.append(text[start:end])
        pos = end
    if pos < len(text):
        atoms.extend(_tokenize_plain(text[pos:]))
    return atoms


# ---------------------------------------------------------------- timing 1

def clause_times_from_tokens(tokens, is_sent_end, total: float) -> list:
    """Exact per-clause v4 timing, with 0.1 s only BETWEEN sentences.

    tokens and is_sent_end are per clause. The raw timeline is scaled to
    the trimmed audio length when it is supplied; no artificial 0.1 s gap
    is appended after the final sentence.
    """
    times, cur = [], 0.0
    last = len(tokens) - 1
    for idx, (k, end) in enumerate(zip(tokens, is_sent_end)):
        d = k * TOKEN_MS + (SENTENCE_GAP_S if end and idx < last else 0.0)
        times.append((cur, cur + d))
        cur += d
    if cur <= 0:
        raise ValueError('empty token timeline')
    scale = total / cur if total is not None else 1.0
    return [(round(a * scale, 3), round(b * scale, 3)) for a, b in times]


def energy_segments(audio_path, gap_min: float = FINE_PAUSE_MIN) -> list:
    """Speech sub-segments from wav energy (reference method).

    10 ms RMS frames, threshold = 2% of peak RMS (the method in
    draft-test/letter/fine_segments.py, which reproduces the letter's
    44-segment coarse table). forge_subtitle.speech_segments uses a
    percentile threshold and does NOT reproduce that table (21 segments),
    so this module has its own segmenter.
    """
    rate, data = forge_subtitle.read_wave(Path(str(audio_path)))
    frame = max(1, int(rate * FRAME_S))
    count = len(data) // frame
    if count == 0:
        return []
    frames = data[:count * frame].reshape(count, frame)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    peak = float(rms.max())
    if peak <= 0:
        return []
    above = rms > peak * 0.02
    idx = np.where(above)[0]
    if not len(idx):
        return []
    first, last = int(idx[0]), int(idx[-1])
    bounds = [first * FRAME_S]
    in_gap, start = False, 0
    for i in range(first, last + 1):
        if not above[i] and not in_gap:
            in_gap, start = True, i
        elif above[i] and in_gap:
            in_gap = False
            if (i - start) * FRAME_S >= gap_min:
                bounds.append(start * FRAME_S)
                bounds.append(i * FRAME_S)
    bounds.append((last + 1) * FRAME_S)
    return [(round(bounds[i], 3), round(bounds[i + 1], 3))
            for i in range(0, len(bounds) - 1, 2)]


def measure_span(audio_path) -> tuple:
    """(first, last) sustained speech in an audio file.

    Leading/trailing blips (<0.2 s of sound followed/preceded by >=0.5 s
    of silence, e.g. the model's opening filler) are skipped, per the
    settled trim rule.
    """
    segs = energy_segments(audio_path, FINE_PAUSE_MIN)
    if not segs:
        return (0.0, 0.0)
    start_i, end_i = 0, len(segs) - 1
    while (start_i < end_i and segs[start_i][1] - segs[start_i][0] < 0.2
           and segs[start_i + 1][0] - segs[start_i][1] >= 0.5):
        start_i += 1
    while (end_i > start_i and segs[end_i][1] - segs[end_i][0] < 0.2
           and segs[end_i][0] - segs[end_i - 1][1] >= 0.5):
        end_i -= 1
    return (segs[start_i][0], segs[end_i][1])


def _map_compressed(timeline, total_comp: float, pos: float):
    """Map a compressed-time position to absolute time (realign's rule).

    timeline: [(abs_start, abs_end, comp_start, comp_end)] of the fine
    speech sub-segments. Returns (absolute_time, conf) where conf is
    'SNAPPED' (on a real pause edge), 'PAUSE' (inside a pause gap) or
    'EST' (proportional inside continuous speech).
    """
    if pos <= 0:
        return timeline[0][0], 'LINE_START'
    if pos >= total_comp:
        return timeline[-1][1], 'END'
    for i, (s, e, cs, ce) in enumerate(timeline):
        if cs <= pos < ce:
            d_start, d_end = pos - cs, ce - pos
            if d_start <= SNAP_S:
                return s, 'SNAPPED'
            if d_end <= SNAP_S:
                nxt = timeline[i + 1][0] if i + 1 < len(timeline) else e
                return nxt, 'SNAPPED'
            return round(s + (pos - cs), 3), 'EST'
        if i + 1 < len(timeline) and ce <= pos < timeline[i + 1][2]:
            return timeline[i + 1][0], 'PAUSE'
    return timeline[-1][1], 'END'


def _compressed_timeline(subs: list):
    """Speech-only timeline: [(abs_start, abs_end, comp_start, comp_end)]."""
    out, acc = [], 0.0
    for s, e in subs:
        out.append((s, e, acc, acc + (e - s)))
        acc += e - s
    return out, acc


def _clause_bounds_in_span(span_subs, clauses, span_start_abs):
    """Clause boundaries inside one sentence span, via the audio method.

    span_subs: fine speech sub-segments inside the span (absolute times).
    clauses: the sentence's clause texts. Returns a list of absolute
    boundary times (len = len(clauses) + 1), starting at the span start
    and ending at the span end, plus a conf label per internal boundary.
    """
    timeline, total_comp = _compressed_timeline(span_subs)
    weights = [max(speech_len(c), 1) for c in clauses]
    total_w = sum(weights)
    bounds, confs = [span_start_abs], []
    acc = 0.0
    for w in weights[:-1]:
        acc += total_comp * w / total_w
        abs_t, conf = _map_compressed(timeline, total_comp, acc)
        bounds.append(abs_t)
        confs.append('SNAPPED' if conf in ('SNAPPED', 'PAUSE') else 'EST')
    bounds.append(span_subs[-1][1] if span_subs else span_start_abs)
    return bounds, confs


def time_jp_clauses(audio_path=None, jp_text: str = '',
                    token_counts=None, mfa_clauses=None) -> list:
    """Japanese clause timestamps for one audio + its Japanese text.

    Returns a list of dicts {text, start, end, conf, sentence_idx} with
    contiguous spans. Times are on the TRIMMED timeline: 0 is the first
    speech onset and the last clause ends at the last speech end (the
    reference SRTs are trimmed the same way, so leading/trailing silence
    is not part of any cue). conf is per clause START: 'LINE_START' for
    the first clause, 'SNAPPED' if the boundary sits on a real pause,
    else 'EST'. When MFA clause spans are given (mfa_clauses, from
    mfa_clause_times) and they fit, they are used instead of the
    proportional timing and every clause gets conf 'MFA' (with
    'speech_end' = last word end, so the pause gap stays available for
    snapping); when they do not fit, the proportional path runs instead
    (EST fallback, never a crash).

    token_counts: optional per-sentence token counts (generation log), or
    a nested per-sentence / per-clause list. The nested form is exact v4
    timing and returns TOKEN boundaries. Flat counts set sentence spans;
    clause times inside each span still come from the audio. Without
    tokens, sentence spans come from assigning fine speech sub-segments
    by character proportion on the compressed timeline. Without audio AND
    without tokens the timing is unknowable and ValueError is raised.
    """
    sentences = split_jp_sentences(jp_text)
    if not sentences:
        raise ValueError('no Japanese text')
    if audio_path is None and token_counts is None:
        raise ValueError('need audio or token counts to time the clauses')
    clauses = []  # (text, sentence_idx, is_sent_end)
    for si, sent in enumerate(sentences):
        parts = split_jp_clauses(sent)
        for ci, part in enumerate(parts):
            clauses.append((part, si, ci == len(parts) - 1))
    if audio_path is not None:
        rate, data = forge_subtitle.read_wave(Path(str(audio_path)))
        total = round(len(data) / rate, 3) if rate else 0.0
        subs = energy_segments(audio_path, FINE_PAUSE_MIN)
        if not subs:
            raise ValueError('no speech found in audio')
        # trimmed timeline: 0 = first speech onset, total = last speech
        # end - first onset (leading/trailing silence is not cued)
        origin = subs[0][0]
        total = round(subs[-1][1] - origin, 3)
        subs = [(a - origin, b - origin) for a, b in subs]
    else:
        total = None
        subs = []
        origin = None
    # ---- MFA path (optional timing source, section 14) ----
    if mfa_clauses is not None:
        mfa_spans = _mfa_to_times(mfa_clauses, [c[0] for c in clauses],
                                  origin, total)
        if mfa_spans is not None:
            return [{'text': part, 'start': s, 'end': e, 'conf': 'MFA',
                     'sentence_idx': si, 'speech_end': se}
                    for (part, si, _), (s, e, se)
                    in zip(clauses, mfa_spans)]
        # MFA spans do not fit: fall through to proportional EST below.
    # ---- exact per-clause token path (nested generation-log counts) ----
    if token_counts is not None and len(token_counts) and isinstance(
            token_counts[0], (list, tuple)):
        if len(token_counts) != len(sentences):
            raise ValueError('nested token_counts must be per sentence')
        flat_tokens, flat_ends = [], []
        for si, sent in enumerate(sentences):
            parts = split_jp_clauses(sent)
            counts = token_counts[si]
            if len(counts) != len(parts):
                raise ValueError('nested token_counts must match JP clauses')
            if any(isinstance(t, bool) or not isinstance(t, (int, float))
                   or t <= 0 for t in counts):
                raise ValueError('token counts must be positive numbers')
            flat_tokens.extend(counts)
            flat_ends.extend([ci == len(parts) - 1
                              for ci in range(len(parts))])
        token_spans = clause_times_from_tokens(flat_tokens, flat_ends, total)
        return [{'text': part, 'start': s, 'end': e,
                 'conf': 'LINE_START' if idx == 0 else 'TOKEN',
                 'sentence_idx': si}
                for idx, ((part, si, _), (s, e)) in enumerate(
                    zip(clauses, token_spans))]
    # ---- sentence spans (absolute) ----
    if token_counts is not None:
        if len(token_counts) != len(sentences):
            raise ValueError('token_counts must be per sentence')
        raw = [t * TOKEN_MS + (SENTENCE_GAP_S if si < len(sentences) - 1 else 0.0)
               for si, t in enumerate(token_counts)]
        scale = (total / sum(raw)) if total else 1.0
        spans, cur = [], 0.0
        for d in raw:
            spans.append((cur, cur + d * scale))
            cur += d * scale
        spans[-1] = (spans[-1][0], total if total else spans[-1][1])
        # calibrate sentence edges to the nearest real pause (audio only)
        if subs:
            pauses = [(subs[i][1], subs[i + 1][0])
                      for i in range(len(subs) - 1)]
            for si in range(1, len(spans)):
                edge = spans[si][0]
                best = min(pauses, key=lambda p: min(abs(p[0] - edge),
                                                     abs(p[1] - edge)),
                           default=None)
                if best is not None:
                    dist = min(abs(best[0] - edge), abs(best[1] - edge))
                    if dist <= CALIBRATE_S:
                        near = best[0] if abs(best[0] - edge) <= abs(best[1] - edge) else best[1]
                        spans[si] = (near, spans[si][1])
                        spans[si - 1] = (spans[si - 1][0], near)
    else:
        # sentence spans from sub-segment assignment on compressed time
        timeline, total_comp = _compressed_timeline(subs)
        sent_w = [max(sum(speech_len(c) for c in split_jp_clauses(s)), 1)
                  for s in sentences]
        tot_w = sum(sent_w)
        spans, acc = [], 0.0
        for w in sent_w:
            share = total_comp * w / tot_w
            spans.append((_map_compressed(timeline, total_comp, acc)[0],
                          _map_compressed(timeline, total_comp,
                                          acc + share)[0]))
            acc += share
        spans[0] = (0.0, spans[0][1])
        spans[-1] = (spans[-1][0], total)
        # snap each sentence edge to the nearest coarse segment START
        # (a sentence begins at a speech onset; the gap before it belongs
        # to the previous cue, which is how contiguous SRTs work).
        # Coarse segments = fine subs merged across gaps < 0.55 s.
        coarse = []
        for a, b in subs:
            if coarse and a - coarse[-1][1] < COARSE_GAP_S:
                coarse[-1] = (coarse[-1][0], b)
            else:
                coarse.append((a, b))
        starts = [a for a, _ in coarse]
        for si in range(1, len(spans)):
            edge = spans[si][0]
            near = min(starts, key=lambda s: abs(s - edge), default=None)
            if near is None or abs(near - edge) > SNAP_COARSE_S:
                continue
            if (near - spans[si - 1][0] < 0.2
                    or spans[si][1] - near < 0.2):
                continue
            spans[si] = (near, spans[si][1])
            spans[si - 1] = (spans[si - 1][0], near)
    # ---- clause times inside each sentence span ----
    out = []
    for si, sent in enumerate(sentences):
        parts = split_jp_clauses(sent)
        s0, s1 = spans[si]
        span_subs = [(max(a, s0), min(b, s1)) for a, b in subs
                     if b > s0 and a < s1]
        span_subs = [(a, b) for a, b in span_subs if b - a > 0.01]
        if not span_subs:
            # sentence shares its neighbours' speech: proportional split
            bounds = [s0 + (s1 - s0) * sum(
                max(speech_len(c), 1) for c in parts[:k]) / max(
                sum(max(speech_len(c), 1) for c in parts), 1)
                for k in range(len(parts) + 1)]
            confs = ['EST'] * (len(parts) - 1)
        else:
            bounds, confs = _clause_bounds_in_span(span_subs, parts, s0)
            bounds[-1] = s1
        for ci, part in enumerate(parts):
            start = bounds[ci]
            end = bounds[ci + 1]
            if end <= start:  # degenerate zero-length clause: keep order
                end = start + 0.001
            conf = ('LINE_START' if si == 0 and ci == 0 else
                    confs[ci - 1] if ci > 0 else 'EST')
            out.append({'text': part, 'start': round(start, 3),
                        'end': round(end, 3), 'conf': conf,
                        'sentence_idx': si})
    # enforce contiguity + monotonicity (rounding can create 1 ms gaps)
    for i in range(1, len(out)):
        if out[i]['start'] < out[i - 1]['end']:
            out[i]['start'] = out[i - 1]['end']
        if out[i]['end'] <= out[i]['start']:
            out[i]['end'] = round(out[i]['start'] + 0.001, 3)
    out[0]['start'] = 0.0
    return out


# ---------------------------------------------------------------- MFA timing

_MFA_PUNCT = '、。？！!?,.;:・ 　\t\n'
_MFA_UNK = {'<unk>', 'spn', ''}


def parse_mfa_textgrid(path):
    """Minimal parser for MFA's short-format TextGrid.

    Returns {tier_name: [(start, end, text)]}. Only the 'words' tier is
    used by the pipeline; empty-text intervals are silences, not words.
    """
    text = Path(path).read_text(encoding='utf-8')
    tiers = {}
    items = re.split(r'\n\s*item \[\d+\]:', text)
    for block in items[1:]:
        m = re.search(r'name\s*=\s*"([^"]*)"', block)
        if not m:
            continue
        intervals = []
        im = re.finditer(
            r'intervals \[\d+\]:\s*\n\s*xmin\s*=\s*([\d.]+)\s*\n'
            r'\s*xmax\s*=\s*([\d.]+)\s*\n\s*text\s*=\s*"([^"]*)"',
            block)
        for x in im:
            intervals.append((float(x.group(1)), float(x.group(2)),
                              x.group(3)))
        tiers[m.group(1)] = intervals
    return tiers


def _mfa_strip(s: str) -> str:
    return ''.join(ch for ch in s if ch not in _MFA_PUNCT)


def mfa_words_to_clauses(words, clause_texts):
    """Aggregate MFA word intervals to JP clauses by sequential char match.

    words: [(start, end, text)] from the 'words' tier (empty-text
    intervals are silences and are excluded from matching). Returns
    (spans, oov, word_list) where spans is [(first_word_start,
    last_word_end)] per clause -- (None, None) when a clause got no
    real words -- oov is a list of {word, start, end, clause} for OOV
    (<unk>/spn) and unmatched words, and word_list is [(start, end,
    text, clause_idx, is_oov)] per real word, in order -- the per-word
    timing the word-level split (split_cues_at_words) uses. OOV words
    are assigned to the nearest neighbour clause for span purposes, but
    their internal timing is meaningless (the span is placed by its
    neighbours); they are reported, never silently trusted. Same method
    as run_mfa.aggregate_words_to_clauses in the MFA validation
    experiment.
    """
    real = [(s, e, t) for s, e, t in words if t.strip()]
    # Flatten clause text (punct-stripped) with per-char clause index.
    # Matching is casefolded: MFA lowercases Latin words in the word
    # tier ('galgame') while the transcript keeps the capital ('Galgame');
    # a case-sensitive find would mark every such word UNMATCHED and
    # leave its timing to the neighbours. Japanese has no case, and
    # casefold is length-preserving for the ASCII + kana/kanji text
    # here, so positions stay aligned (asserted below).
    flat = ''
    char_clause = []
    for ci, cl in enumerate(clause_texts):
        s = _mfa_strip(cl)
        flat += s
        char_clause.extend([ci] * len(s))
    flat_cf = flat.casefold()
    assert len(flat_cf) == len(flat), 'casefold changed text length'
    pos = 0
    word_clause = []
    oov = []
    for wi, (s, e, t) in enumerate(real):
        w = _mfa_strip(t)
        if t in _MFA_UNK or not w:
            word_clause.append((wi, None, True))
            oov.append({'word': t, 'start': s, 'end': e, 'clause': None})
            continue
        idx = flat_cf.find(w.casefold(), pos)
        if idx == -1:
            word_clause.append((wi, None, True))
            oov.append({'word': t + ' [UNMATCHED]', 'start': s, 'end': e,
                        'clause': None})
            continue
        word_clause.append((wi, char_clause[idx], False))
        pos = idx + len(w)
    for j, (wi, ci, is_unk) in enumerate(word_clause):
        if is_unk:
            nxt = next((c for _, c, u in word_clause[j + 1:]
                        if not u and c is not None), None)
            prv = next((c for _, c, u in reversed(word_clause[:j])
                        if not u and c is not None), None)
            ci = nxt if nxt is not None else prv
            word_clause[j] = (wi, ci, True)
    oov = [{**o, 'clause': word_clause[wi][1]}
           for wi, o in zip([i for i, (_, _, u) in enumerate(word_clause)
                             if u], oov)]
    spans = []
    for ci in range(len(clause_texts)):
        ws = [(real[wi][0], real[wi][1]) for wi, c, _ in word_clause
              if c == ci]
        if ws:
            spans.append((min(s for s, _ in ws), max(e for _, e in ws)))
        else:
            spans.append((None, None))
    word_list = [(real[wi][0], real[wi][1], real[wi][2], ci, is_unk)
                 for wi, ci, is_unk in word_clause]
    return spans, oov, word_list


def mfa_clause_times(textgrid_path, clauses, loglik=None,
                     loglik_median=None, margin=MFA_LOGLIK_MARGIN,
                     line_id=None):
    """Derive JP clause timestamps from an MFA TextGrid (clip timeline).

    clauses: the pipeline's JP clause strings, in order (same split as
    time_jp_clauses uses, so the spans line up with the DP's clauses).
    loglik / loglik_median: the file's MFA overall log-likelihood and
    the corpus median, for the quality gate (section 14 condition 3).
    line_id: optional caller-supplied line id, used ONLY for the
    human-verified gate allow-list (MFA_GATE_ALLOWLIST, section 18):
    an allow-listed line bypasses the loglik gate, never the
    word/clause checks below. Without a line_id the gate behaves
    exactly as before.

    Returns (spans, info). spans is a list of dicts
    {text, start, end} on the CLIP timeline (start = first word start,
    end = last word end); info is {usable, reason, oov, loglik, median,
    gate_pass, gate_allowlisted, allowlist_reason, n_words}. A line is
    unusable (usable False) when: the TextGrid is missing or has no
    words; the log-likelihood gate fails (loglik < median - margin)
    and the line is not allow-listed; any clause has no aligned words
    (OOV cluster, e.g. line_12's DeltaForce/CS); or the spans are not
    monotonic. Unusable lines must fall back to proportional EST -- the
    caller decides, this function only reports. gate_pass is the RAW
    gate verdict (False for an allow-listed line that failed it);
    gate_allowlisted says whether the bypass applied.
    """
    info = {'usable': False, 'reason': None, 'oov': [], 'loglik': loglik,
            'median': loglik_median, 'gate_pass': None, 'n_words': 0,
            'gate_allowlisted': False, 'allowlist_reason': None}
    path = Path(str(textgrid_path))
    if not path.exists():
        info['reason'] = 'missing TextGrid: %s' % path
        return [], info
    try:
        tiers = parse_mfa_textgrid(path)
    except Exception as exc:  # unreadable TextGrid: not usable
        info['reason'] = 'unparsable TextGrid: %s' % exc
        return [], info
    words = tiers.get('words', [])
    real = [(s, e, t) for s, e, t in words if t.strip()]
    info['n_words'] = len(real)
    if not real:
        info['reason'] = 'TextGrid has no words'
        return [], info
    if loglik is not None and loglik_median is not None:
        info['gate_pass'] = loglik >= loglik_median - margin
        if not info['gate_pass']:
            if line_id is not None and line_id in MFA_GATE_ALLOWLIST:
                # Human-verified (section 18): the alignment itself
                # is correct; the score is the acoustic model
                # disliking GPT-SoVITS prosody. Bypass the gate
                # ONLY -- the word/clause checks below still apply,
                # and the bypass is recorded in the info.
                info['gate_allowlisted'] = True
                info['allowlist_reason'] = MFA_GATE_ALLOWLIST[line_id]
            else:
                info['reason'] = ('loglik %.1f below median %.1f - %.1f '
                                  '(suspect alignment, fall back to EST)'
                                  % (loglik, loglik_median, margin))
                return [], info
    spans, oov, word_list = mfa_words_to_clauses(words, clauses)
    info['oov'] = oov
    for ci, (s, e) in enumerate(spans):
        if s is None:
            info['reason'] = ('clause %d (%r) has no aligned words '
                              '(OOV cluster?)' % (ci, clauses[ci]))
            return [], info
        if e <= s:
            info['reason'] = 'clause %d has a degenerate span' % ci
            return [], info
    for (s0, _), (s1, _) in zip(spans, spans[1:]):
        if s1 - s0 < MFA_MIN_CLAUSE_GAP:
            info['reason'] = ('clause starts %.3f and %.3f too close '
                              '(degenerate alignment)' % (s0, s1))
            return [], info
    out = [{'text': c, 'start': round(s, 3), 'end': round(e, 3)}
           for c, (s, e) in zip(clauses, spans)]
    # Per-word times on the CLIP timeline, for the word-level split
    # (split_cues_at_words). OOV words are excluded: their internal
    # timing is meaningless (placed by neighbours), so they must never
    # become a split point. Only set on the usable path -- a line that
    # falls back to EST has no MFA word data to split on.
    info['words'] = [{'start': round(s, 3), 'end': round(e, 3),
                      'text': t, 'clause': ci}
                     for s, e, t, ci, is_oov in word_list
                     if not is_oov and ci is not None]
    info['usable'] = True
    return out, info


def _mfa_to_times(mfa_clauses, clause_texts, origin, total):
    """Validate MFA clause spans and place them on the trimmed timeline.

    mfa_clauses: [{text, start, end}] on the clip timeline (from
    mfa_clause_times). origin: first speech onset in the clip (energy);
    total: trimmed line length. Returns a list of (start, end,
    speech_end) triples on the trimmed timeline -- clause end == next
    clause start (the v2-compatible boundary convention), last end ==
    total, and the pause gap kept in speech_end (last word end) for
    snapping -- or None when the MFA spans do not fit (texts mismatch,
    non-monotonic), in which case the caller falls back to proportional
    EST. If origin/total are None (no audio), they are taken from the
    MFA spans themselves (first word start / last word end).
    """
    if len(mfa_clauses) != len(clause_texts):
        return None
    for got, want in zip(mfa_clauses, clause_texts):
        if _mfa_strip(got.get('text', '')) != _mfa_strip(want):
            return None
    starts = [c['start'] for c in mfa_clauses]
    ends = [c['end'] for c in mfa_clauses]
    if origin is None:
        origin = starts[0]
    if total is None:
        total = ends[-1] - origin
    shifted = [s - origin for s in starts]
    speech_ends = [e - origin for e in ends]
    if shifted[0] < -0.05:
        return None
    for a, b in zip(shifted, shifted[1:]):
        if b - a < MFA_MIN_CLAUSE_GAP:
            return None
    if total - shifted[-1] < 0:
        return None
    out = []
    for i, (s, se) in enumerate(zip(shifted, speech_ends)):
        end = shifted[i + 1] if i + 1 < len(shifted) else total
        out.append((round(max(s, 0.0), 3), round(end, 3), round(se, 3)))
    for i in range(1, len(out)):
        if out[i][0] < out[i - 1][1]:
            out[i] = (out[i - 1][1], out[i][1], out[i][2])
        if out[i][1] <= out[i][0]:
            out[i] = (out[i][0], round(out[i][0] + 0.001, 3), out[i][2])
    out[0] = (0.0, out[0][1], out[0][2])
    return out


def _mfa_origin(mfa_spans, clause_times):
    """Clip -> trimmed shift for MFA word times: the first speech onset.

    mfa_spans are on the clip timeline, clause_times on the trimmed one;
    their per-clause start difference is the origin. Clause 0's trimmed
    start is forced to 0.0 (see _mfa_to_times), so its difference is not
    the origin -- take the median over clauses >= 1, falling back to
    clause 0 for a single-clause line. Verified against
    energy_segments' first onset on lines 1/2/12/13/25: exact (all
    0.000 on these clips, which start at speech).
    """
    if not mfa_spans or not clause_times:
        return 0.0
    offs = sorted(mfa_spans[j]['start'] - clause_times[j]['start']
                  for j in range(1, min(len(mfa_spans),
                                         len(clause_times))))
    if offs:
        return offs[len(offs) // 2]
    return mfa_spans[0]['start'] - clause_times[0]['start']


# ---------------------------------------------------------------- anchors

def _anchor_phrases(cn_atoms, jp_clauses, names=(), address_table=None):
    """Anchor phrases: (start_atom, end_atom_exclusive, clause_index).

    A phrase fires when the joined text of 1-4 consecutive atoms (names
    and address terms may be longer) appears as a substring in exactly
    one Japanese clause. Names / address terms match at any length;
    generic atoms need >= 2 characters. Shared-kanji matching
    normalises simplified to traditional first. Phrases are found
    greedily left to right, longest first, and never overlap.
    """
    table = dict(ADDRESS_TABLE)
    if address_table:
        table.update(address_table)
    all_names = set(names) | set(DEFAULT_NAMES)
    max_name = max([len(n) for n in all_names] + [1])
    jp_norm = [c.translate(TRAD_MAP) for c in jp_clauses]
    phrases = []
    i = 0
    m = len(cn_atoms)
    while i < m:
        hit = None
        for length in range(min(max_name, 4, m - i), 0, -1):
            raw = ''.join(cn_atoms[i:i + length])
            txt = strip_punct(raw)
            if not txt:
                continue
            keys = [txt]
            if txt in table:
                keys.extend(table[txt])
            is_name = txt in all_names
            is_address = txt in table
            if len(txt) < 2 and not (is_name or is_address):
                continue
            found = set()
            for key in keys:
                key_n = key.translate(TRAD_MAP)
                for ji, (clause, norm) in enumerate(zip(jp_clauses, jp_norm)):
                    if key in clause or key_n in norm:
                        found.add(ji)
            if len(found) == 1:
                ji = next(iter(found))
                # the phrase must be unique in the Chinese text too:
                # a word the CN uses twice but the JP once (e.g. 未来)
                # cannot pin both occurrences to the one JP clause
                cn_count = sum(
                    1 for j in range(m - length + 1)
                    if strip_punct(''.join(cn_atoms[j:j + length])) == txt)
                if cn_count != 1:
                    continue
                # positional consistency: an anchor's atom position and
                # its clause position must roughly agree, otherwise the
                # string match is a coincidence (e.g. a word the CN uses
                # in a different sentence than the JP)
                atom_frac = ((i + length / 2) / m) if m else 0.0
                clause_frac = ((ji + 0.5) / len(jp_clauses)
                               if jp_clauses else 0.0)
                if abs(atom_frac - clause_frac) > ANCHOR_POS_TOL:
                    continue
                hit = (i, i + length, ji)
                break
        if hit is not None:
            phrases.append(hit)
            i = hit[1]
        else:
            i += 1
    return phrases


def find_anchors(cn_atoms, jp_clauses, names=(), address_table=None):
    """Hard anchor pins: (atom_index, clause_index) pairs.

    Expands the anchor phrases (see _anchor_phrases) to one pin per
    atom, then filters to a set that is consistent: each atom pinned at
    most once, clause indices non-decreasing in atom order. Ambiguous
    or conflicting pins are dropped.
    """
    phrases = _anchor_phrases(cn_atoms, jp_clauses, names, address_table)
    pins = []
    for start, end, ji in phrases:
        for ai in range(start, end):
            pins.append((ai, ji))
    pins.sort()
    # Each atom of a verified shared phrase is pinned to the SAME clause,
    # so names and fixed terms cannot be split. Different pins inside one
    # Chinese comma-delimited piece may legitimately point to different
    # Japanese clauses: Chinese punctuation is not the alignment ruler.
    kept, seen_atoms, last_j = [], set(), -1
    for ai, ji in pins:
        if ai in seen_atoms or ji < last_j:
            continue
        kept.append((ai, ji))
        seen_atoms.add(ai)
        last_j = ji
    return kept


def _anchor_relation(cn_atoms, jp_clauses, names=(), address_table=None):
    """rel[j][a]: atom a is part of an anchor phrase for clause j."""
    rel = [[False] * len(cn_atoms) for _ in jp_clauses]
    for start, end, ji in _anchor_phrases(cn_atoms, jp_clauses,
                                          names, address_table):
        for ai in range(start, end):
            rel[ji][ai] = True
    return rel


# ---------------------------------------------------------------- dictionary anchors (Stage 2)

# CN<->JP content-word dictionary: general vocabulary, NOT the v2 MAPPING.
# Each entry is (jp_surface, cn_surface). jp_surface is matched as a
# substring of the JP clause text -- verb entries use the stem (書, not
# 書く) so conjugated forms still match (書いて, 書いた). cn_surface is
# matched against 1-4 consecutive CN atoms (punctuation-stripped).
# Entries are word-level translation pairs, usable on any line; they
# never encode which CN fragment goes to which JP clause (that is what
# the DP decides). Names are NOT duplicated here: the substring
# mechanism (_anchor_phrases / find_anchors) already covers them, and
# shared-kanji words (時間/生活/Galgame) are skipped below for the same
# reason -- the dictionary only covers pairs with NO surface overlap,
# so no word is ever counted twice.
DICT_ENTRIES = (
    # --- conditionals / connectives (closed class: specific, low ambiguity)
    ('もし', '如果'),
    ('でも', '可是'), ('でも', '但是'),
    ('また', '又'), ('また', '再'),
    ('そして', '于是'), ('そして', '然后'), ('それから', '然后'),
    ('だから', '所以'),
    ('しかし', '但是'),
    ('ずっと', '一直'),
    ('いつか', '有一天'), ('いつか', '某天'),
    ('とき', '时候'), ('とき', '时'),
    ('それでいい', '没关系'),
    ('大丈夫', '没关系'),
    # --- common verbs (JP stem, so conjugated forms match)
    ('好き', '喜欢'),
    ('遊', '玩'),
    ('書', '写'),
    ('消', '删'),
    ('読', '读'), ('読', '看'), ('読', '看书'), ('買', '买'),
    ('聴', '听'),
    ('見', '看'),
    ('思', '想'), ('思', '觉得'),
    ('変', '改变'), ('変', '变'),
    ('成長', '长大'),
    ('笑', '笑'),
    ('泣', '哭'),
    ('始', '开始'),
    ('終', '结束'),
    ('忘', '忘记'),
    ('覚', '记得'),
    ('知', '知道'),
    ('残', '留下'), ('残', '剩下'),
    ('誘', '喊'), ('誘', '邀请'),
    ('飲', '喝'), ('優', '温柔'), ('食', '吃'), ('話', '聊天'),
    ('楽しい', '开心'), ('撮', '拍'), ('帰', '回家'),
    # --- common nouns
    ('手紙', '信'),
    ('友達', '朋友'),
    ('自分', '自己'),
    ('今日', '今天'), ('明日', '明天'), ('昨日', '昨天'),
    ('週末', '周末'), ('来週', '下周'),
    ('一緒', '一起'), ('図書館', '图书馆'),
    ('映画', '电影'), ('料理', '美食'), ('勉強', '学习'),
    ('先生', '老师'), ('質問', '提问'), ('ノート', '笔记'),
    ('帰り道', '回家路上'), ('公園', '公园'), ('散歩', '散步'),
    ('写真', '照片'), ('新しい', '新'),
    ('雨', '下雨'), ('静か', '安静'), ('お茶', '茶'), ('家', '家'),
    ('本', '书'),
    ('夜', '晚上'), ('休', '休息'),
    # --- katakana loanwords (no surface overlap with the CN word)
    ('ゲーム', '游戏'),
    ('アニメ', '动漫'), ('アニメ', '动画'),
    ('スマホ', '手机'),
    ('パソコン', '电脑'),
    ('テレビ', '电视'),
    ('コミック', '漫画'),
    # --- game titles / proper nouns in the letter (translation pairs:
    #     王者栄耀/王者荣耀 differ by one char, DeltaForce/三角洲 share
    #     no surface at all -- the substring mechanism cannot see them)
    ('王者栄耀', '王者荣耀'),
    ('DeltaForce', '三角洲'),
)

# Dictionary anchor strength, in substring-anchor units (1 unit =
# SEM_WEIGHT of DP cost). A dictionary match is a verified translation
# pair, so it is worth several substring units: a shared string can be
# a coincidence, a dictionary match is a real correspondence. The
# misplaced penalty is what breaks near-ties: a word sitting in the
# wrong clause is positive evidence against the cut, not just the
# absence of a bonus. Tuned by sweep (see tests): the line-29 gap is
# 1.879 cost, and its only discriminating anchor (もし<->如果) gives
# one match + one misplaced penalty, so (MATCH + MISPLACE) * SEM_WEIGHT
# must exceed 1.879 -- 4 + 4 units = 2.4 cost, margin 0.52.
DICT_MATCH_UNITS = 4.0
DICT_MISPLACE_UNITS = 4.0


def _dict_anchor_pairs(cn_atoms, jp_clauses):
    """Dictionary anchor pairs for one line.

    For each DICT_ENTRIES (jp, cn): the JP clauses containing jp
    (substring) form the clause set, and every occurrence of cn as
    1-4 consecutive atoms (punctuation-stripped) is a candidate. A
    pair is kept only when it passes the positional-consistency filter
    (same ANCHOR_POS_TOL as the substring anchors: the phrase's atom
    position and its clause position must roughly agree). Entries whose
    CN side already appears in the JP text (shared surface, e.g. 時間/
    生活/Galgame, after simplified->traditional normalisation) are
    skipped -- the substring mechanism owns those.

    Returns [(start_atom, end_atom_exclusive, frozenset(clause_idx),
    cn_word)]. One pair per CN occurrence: a word used twice makes two
    pairs, each checked positionally (the soft scorer can use both,
    unlike hard pins, which need uniqueness). A pair whose CN word
    never occurs, or whose JP word is in no clause, simply does not
    exist -- the dictionary is inert on lines it does not cover.
    """
    pairs = []
    m = len(cn_atoms)
    if m == 0 or not jp_clauses:
        return pairs
    jp_norm = [c.translate(TRAD_MAP) for c in jp_clauses]
    atom_txt = [strip_punct(a) for a in cn_atoms]
    n = len(jp_clauses)
    for jp, cn in DICT_ENTRIES:
        cn_n = cn.translate(TRAD_MAP)
        if len(cn) >= 2 and any(cn in c or cn_n in norm
                                for c, norm in zip(jp_clauses, jp_norm)):
            continue  # surface overlap: substring mechanism owns it
        cset = frozenset(ji for ji, c in enumerate(jp_clauses)
                         if jp in c)
        if not cset:
            continue
        clause_frac = (sum((c + 0.5) / n for c in cset) / len(cset))
        for s in range(m):
            for length in range(1, min(4, m - s) + 1):
                if ''.join(atom_txt[s:s + length]) != cn:
                    continue
                atom_frac = (s + length / 2) / m
                # Atom counts are coarse on very short lines (one word may
                # be a quarter of all atoms); allow one atom of discretisation
                # in addition to the normal positional tolerance.
                if abs(atom_frac - clause_frac) <= ANCHOR_POS_TOL + 1.0 / m:
                    pairs.append((s, s + length, cset, cn))
                break  # exact match: no longer length can match at s
    return pairs


class DictionaryScorer:
    """semantic_scorer for align(): dictionary + substring anchors.

    Built once per line from (cn_atoms, jp_clauses). span_bonus(j, i, k,
    atoms, clauses) returns anchor units (1 unit = SEM_WEIGHT of DP
    cost) for the candidate span atoms[i:k] assigned to clause j:
      +1.0 if the span contains any substring-anchor atom for clause j
        (tier 1: the old default bonus, preserved exactly), plus
      +DICT_MATCH_UNITS per distinct dictionary anchor word fully
        inside the span whose clause set contains j, minus
      -DICT_MISPLACE_UNITS per distinct dictionary anchor word fully
        inside the span whose clause set does NOT contain j.
    A span is scored on the anchor words it actually contains, so a
    merged piece (one CN piece spanning two JP clauses) nets ~0 from
    its cross-clause anchors -- the anchors that decide a cut are the
    ones whose clause is on one side of the cut and whose word is on
    the other. No LaBSE / embeddings: stdlib only.
    """

    def __init__(self, cn_atoms, jp_clauses, rel=None, names=(),
                 address_table=None):
        self.rel = (rel if rel is not None else
                    _anchor_relation(cn_atoms, jp_clauses, names,
                                     address_table))
        self.pairs = _dict_anchor_pairs(cn_atoms, jp_clauses)
        self._by_start = {}
        for s, e, cset, word in self.pairs:
            self._by_start.setdefault(s, []).append((e, cset, word))

    def span_bonus(self, j, i, k, atoms, clauses):
        score = 0.0
        if 0 <= j < len(self.rel):
            row = self.rel[j]
            if any(row[a] for a in range(i, min(k, len(row)))):
                score += 1.0
        # Distinct dictionary words fully inside the span: each word
        # counts once, however many times it occurs. Counting
        # occurrences lets the DP farm the bonus by piling repeated
        # words onto the one clause that matches them all (line 1 at
        # U>=3: both 删了又写 and 写了又删 onto clause 4, harvesting
        # 写/删/又 twice each -- 6x the bonus, more than the correct
        # assignment's 5M-P, and it also broke the EST 3.67 boundary).
        # Distinct words cannot be farmed: a span covering two
        # clauses' words still pays the misplaced penalty on the ones
        # that belong elsewhere.
        seen = {}
        for s in range(i, k):
            for e, cset, word in self._by_start.get(s, ()):
                if e <= k:
                    seen[word] = seen.get(word, frozenset()) | cset
        for word, cset in seen.items():
            if j in cset:
                score += DICT_MATCH_UNITS
            else:
                score -= DICT_MISPLACE_UNITS
        return score


def _pen_table(atoms):
    """pen[k]: cost of cutting after atom k-1 (before atom k)."""
    pen = [0.0] * (len(atoms) + 1)
    for k in range(1, len(atoms)):
        nxt = atoms[k]
        prev = atoms[k - 1]
        cost = 0.0
        # cut before a forbidden start word
        if nxt and nxt[0] in BAD_START:
            cost += PEN_BAD_START
        # cut right after an opening bracket / before a closing one
        if prev and prev[-1] in OPEN_BRACKETS:
            cost += PEN_BRACKET
        if nxt and nxt[0] in CLOSE_BRACKETS:
            cost += PEN_BRACKET
        # cue would end with a conjunction / preposition: look back over
        # the last few atoms (multi-character words span several atoms)
        tail = strip_punct(''.join(atoms[max(0, k - 3):k]))
        if any(tail.endswith(w) for w in BAD_TAIL_WORDS):
            cost += PEN_BAD_TAIL
        # split between a number and its classifier
        prev_tail = strip_punct(prev)
        if prev_tail and prev_tail[-1] in NUM_CHARS and nxt and nxt[0] in CLASSIFIERS:
            cost += PEN_NUM_CLASS
        pen[k] = cost
    # fixed collocations: a cut strictly inside one is penalised
    starts = [0]
    for a in atoms:
        starts.append(starts[-1] + len(a))
    text = ''.join(atoms)
    for coll in COLLOCATIONS:
        idx = text.find(coll)
        while idx != -1:
            s, e = idx, idx + len(coll)
            for k in range(1, len(atoms)):
                if s < starts[k] < e:
                    pen[k] += COLL_PEN
            idx = text.find(coll, idx + 1)
    return pen


def _terminal_term(jp_clause: str, cn_span_last_atom: str) -> float:
    """Sentence-final agreement: JP か <-> CN ？, JP ！ <-> CN ！."""
    if not cn_span_last_atom:
        return 0.0
    jp_end = jp_clause.rstrip()[-1:] if jp_clause.strip() else ''
    cn_end = cn_span_last_atom.rstrip()[-1:] if cn_span_last_atom.strip() else ''
    if jp_end == 'か':
        return TERM_MATCH if cn_end == '？' else TERM_MISMATCH
    if jp_end == '！':
        return TERM_MATCH if cn_end == '！' else TERM_MISMATCH
    if jp_end == '？':
        return -0.05 if cn_end == '？' else 0.1
    return 0.0


def _sentence_groups(items, end_chars):
    #按句末标点分组,保证句子数相等时绝不跨句粘连
    groups = []
    start = 0
    for idx, item in enumerate(items):
        tail = str(item).rstrip().rstrip('」』）"\'')
        if tail and tail[-1] in end_chars:
            groups.append((start, idx + 1))
            start = idx + 1
    if start < len(items):
        groups.append((start, len(items)))
    return groups


def align(cn_atoms, jp_clauses, names=(), address_table=None,
          semantic_scorer=None, _sentence_lock=True):
    """Monotonic DP: assign consecutive Chinese atoms to Japanese clauses.

    Returns a list of (start_atom, end_atom) per Japanese clause, in
    order, covering all atoms exactly once. A clause may take ZERO atoms
    (empty assignment) when Japanese is more fragmented than Chinese.
    Cuts may fall at any atom boundary because Japanese, not Chinese
    punctuation, defines the subtitle structure. A small intra-piece
    penalty prefers Chinese punctuation when two alignments are equally
    plausible; protected names, shared phrases and collocations stay whole.

    Hard anchor pins (see find_anchors) constrain the DP: atom a pinned
    to clause c forces cuts before c to be <= a and cuts from c on to
    be > a. If the pins make the DP infeasible, they are dropped and the
    DP is retried without them (the retry is reported via the returned
    info dict's 'anchors_dropped' flag).
    """
    n, m = len(jp_clauses), len(cn_atoms)
    if n == 0:
        raise ValueError('no Japanese clauses')
    if m == 0:
        return [(0, 0)] * n, {'anchors': [], 'anchors_dropped': False}
    if _sentence_lock and semantic_scorer is None and n >= 2 and m >= 2:
        jp_groups = _sentence_groups(jp_clauses, JP_SENTENCE_END)
        cn_groups = _sentence_groups(cn_atoms, '。！？?!')
        if len(jp_groups) >= 2 and len(jp_groups) == len(cn_groups):
            merged_cuts = []
            merged_anchors = []
            any_dropped = False
            for (js, je), (cs, ce) in zip(jp_groups, cn_groups):
                sub_cuts, sub_info = align(
                    cn_atoms[cs:ce], jp_clauses[js:je], names, address_table,
                    semantic_scorer=None, _sentence_lock=False)
                merged_cuts.extend((a + cs, b + cs) for a, b in sub_cuts)
                merged_anchors.extend((a + cs, c + js) for a, c in sub_info.get('anchors', []))
                any_dropped = any_dropped or bool(sub_info.get('anchors_dropped'))
            return merged_cuts, {'anchors': merged_anchors, 'anchors_dropped': any_dropped, 'sentence_locked': True}
    jp_lens = [max(speech_len(c), 1) for c in jp_clauses]
    cn_total = sum(speech_len(a) for a in cn_atoms)
    jp_total = sum(jp_lens)
    ratio = (cn_total / jp_total) if jp_total else 1.0
    pre = [0]
    for a in cn_atoms:
        pre.append(pre[-1] + speech_len(a))
    pen = _pen_table(cn_atoms)
    rel = _anchor_relation(cn_atoms, jp_clauses, names, address_table)
    pins = find_anchors(cn_atoms, jp_clauses, names, address_table)
    info = {'anchors': pins, 'anchors_dropped': False}
    if semantic_scorer is None:
        # default scorer: substring anchors (tier 1, preserved exactly)
        # + dictionary anchors (tier 2). An explicitly passed scorer
        # replaces both, as before.
        semantic_scorer = DictionaryScorer(cn_atoms, jp_clauses, rel=rel,
                                           names=names,
                                           address_table=address_table)

    def run(pins_to_use):
        k_min = [0] * (n + 1)
        k_max = [m] * (n + 1)
        for a, c in pins_to_use:
            # atom a in clause c  <=>  cut_c <= a < cut_{c+1}
            k_max[c] = min(k_max[c], a)
            k_min[c + 1] = max(k_min[c + 1], a + 1)
        width = max(60, 2 * math.ceil(m / max(n, 1)))
        if pins_to_use:
            # the pins must not make the band infeasible: widen it to
            # cover the largest atoms-per-clause stretch the pins force
            need = 0
            ordered = sorted(pins_to_use)
            # head: atoms 0..a1 in clauses 0..c1
            a1, c1 = ordered[0]
            need = max(need, math.ceil((a1 + 1) / (c1 + 1)))
            # between pins: atoms a1..a2 in clauses c1..c2 (inclusive)
            for (x1, y1), (x2, y2) in zip(ordered, ordered[1:]):
                need = max(need, math.ceil((x2 - x1 + 1) / (y2 - y1 + 1)))
            # tail: atoms a_last..m-1 in clauses c_last..n-1
            a_last, c_last = ordered[-1]
            need = max(need, math.ceil((m - a_last) / max(n - c_last, 1)))
            width = max(width, need)
        INF = float('inf')
        # Japanese clauses are the ruler. Every atom boundary is legal;
        # cutting inside a Chinese punctuated piece only adds a small cost.
        allowed = list(range(m + 1))
        f = [[INF] * (m + 1) for _ in range(n + 1)]
        back = [[-1] * (m + 1) for _ in range(n + 1)]
        f[0][0] = 0.0
        for j in range(1, n + 1):
            exp = max(ratio * jp_lens[j - 1], 1.0)
            for k in allowed:
                if k < k_min[j] or k > k_max[j]:
                    continue
                lo = max(k_min[j - 1], k - width)
                hi = min(k_max[j - 1], k)
                best, best_i = INF, -1
                for i in allowed:
                    if i < lo or i > hi:
                        continue
                    prev = f[j - 1][i]
                    if prev == INF:
                        continue
                    if i == k:
                        length = EMPTY_COST  # empty assignment
                        term = 0.0
                        sem = 0.0
                    else:
                        length = abs((pre[k] - pre[i]) - exp) / exp
                        term = _terminal_term(
                            jp_clauses[j - 1], cn_atoms[k - 1])
                        sem = -SEM_WEIGHT * semantic_scorer.span_bonus(
                            j - 1, i, k, cn_atoms, jp_clauses)
                    intra = (INTRA_PIECE_PEN if 0 < k < m and
                             cn_atoms[k - 1].rstrip()[-1:] not in CLAUSE_PUNCT
                             else 0.0)
                    c = prev + length + term + sem
                    if i != k:  # an empty clause creates no new cut
                        c += pen[k] + intra
                    if c < best:
                        best, best_i = c, i
                f[j][k], back[j][k] = best, best_i
        if f[n][m] == INF:
            return None
        cuts, k = [], m
        for j in range(n, 0, -1):
            i = back[j][k]
            cuts.append((i, k))
            k = i
        return cuts[::-1]

    cuts = run(pins)
    if cuts is None and pins:
        info['anchors_dropped'] = True
        info['anchors'] = []
        cuts = run([])
    if cuts is None:
        raise ValueError('align DP infeasible')
    return cuts, info


# ---------------------------------------------------------------- group DP

def compact_clauses(clause_times, cn_spans, confs=None, ends_sentence=None):
    """Absorb empty-text clauses into their neighbours.

    The align DP may leave a JP clause empty (no CN counterpart). Its
    time still belongs to a cue, and which cue depends on the sentence
    it belongs to (section 17 fix):
    - an empty clause that ENDS a sentence completes the preceding
      piece's sentence (line 1 clause 2 時間がかかった。), so its span
      attaches to the PRECEDING cue;
    - an empty clause mid-sentence belongs with the rest of the
      sentence the following piece completes (line 8 clause 1
      これからの生活にも、), so its span attaches to the FOLLOWING
      cue.
    A blanket attach-to-preceding would move line 8's boundary from
    0.76 to 2.07; a blanket attach-to-following is the old bug (line 1
    删了又写 starting at 2.44 instead of 4.05, while the audio still
    says 時間がかかった).
    ends_sentence[j] says clause j ends a JP sentence (its text ends
    with 。/？/！). When it is None the old behaviour is kept: every
    empty attaches to the following cue, or to the preceding one if it
    is last. An empty sentence-final clause whose preceding cue ends a
    sentence too (a whole JP sentence with no CN counterpart) also
    falls through to the following cue -- it belongs to neither
    neighbour's sentence. Returns (times, spans, confs, orig_ranges)
    with no empty spans, still contiguous and covering the same total.
    orig_ranges[j] = (first, last) original clause indices covered by
    compacted unit j (last exclusive).
    """
    if confs is None:
        confs = ['EST'] * len(clause_times)
    if ends_sentence is None:
        ends_sentence = [False] * len(clause_times)
    times, spans, out_confs, orig = [], [], [], []
    pending = []  # empties waiting for a home, in order
    for idx, ((s0, s1), text) in enumerate(zip(clause_times, cn_spans)):
        if not text:
            pending.append((idx, s0, s1))
            if (ends_sentence[idx] and times
                    and not ends_sentence[orig[-1][1] - 1]):
                # sentence-final empty: it and any mid-sentence empties
                # before it sit in the preceding unit's sentence (a
                # pending run never contains a sentence-final empty --
                # one would have resolved the run already), so fold the
                # whole run into the preceding unit.
                times[-1] = (times[-1][0], s1)
                orig[-1] = (orig[-1][0], idx + 1)
                pending = []
            continue
        if pending:
            # mid-sentence empties: they belong with the rest of the
            # sentence this clause's piece completes.
            s0, first_idx = pending[0][1], pending[0][0]
            conf = confs[first_idx]
            pending = []
        else:
            first_idx, conf = idx, confs[idx]
        times.append((s0, s1))
        spans.append(text)
        out_confs.append(conf)
        orig.append((first_idx, idx + 1))
    if pending and times:
        # trailing empties: no following home; fold into the last unit.
        times[-1] = (times[-1][0], pending[-1][2])
        orig[-1] = (orig[-1][0], pending[-1][0] + 1)
    return times, spans, out_confs, orig


def _is_address_clause(cn_text: str, names=()) -> bool:
    txt = strip_punct(cn_text.strip())
    if txt in ADDRESS_CLAUSES or txt in set(names) | set(DEFAULT_NAMES):
        return True
    if len(txt) <= 4 and cn_text.rstrip().endswith(('！', '？', '!')):
        return True
    return False


def group(clause_times, cn_spans, names=()) -> list:
    """Merge consecutive clauses into cues (section 9 step 3).

    clause_times: list of (start, end) per clause (contiguous).
    cn_spans: Chinese text per clause, same order.
    Returns a list of (first_clause, end_clause_exclusive) cue ranges.
    Cost: a small distance-to-target term plus a hard-shaped soft penalty
    outside [2, 4] seconds, reading-speed / char-cap penalties, and the
    merge-after-address penalty. Clauses already inside the duration range
    stay separate unless merging fixes a short neighbouring fragment.
    """
    n = len(clause_times)
    if n == 0:
        return []
    addr = [_is_address_clause(t, names) for t in cn_spans]
    chars = [speech_len(t) for t in cn_spans]
    INF = float('inf')
    f = [INF] * (n + 1)
    back = [0] * (n + 1)
    f[0] = 0.0
    for k in range(1, n + 1):
        for i in range(k):
            d = clause_times[k - 1][1] - clause_times[i][0]
            c = sum(chars[i:k])
            lo = ADDRESS_LO if addr[i] else GROUP_LO
            cost = GROUP_TGT_WEIGHT * abs(d - GROUP_TGT)
            if d < lo:
                cost += GROUP_OVER_MULT * (lo - d)
            if d > GROUP_HI:
                cost += GROUP_OVER_MULT * (d - GROUP_HI)
            if d > 0:
                cost += SPEED_WEIGHT * max(0.0, c / d - SPEED_CAP)
            cost += CHAR_WEIGHT * max(0, c - CHAR_CAP)
            if c <= 1 and not addr[i]:
                cost += SINGLE_CHAR_PEN
            if k - i > 1 and addr[i]:
                cost += MERGE_AFTER_ADDRESS
            if f[i] + cost < f[k]:
                f[k], back[k] = f[i] + cost, i
    out, k = [], n
    while k:
        out.append((back[k], k))
        k = back[k]
    return out[::-1]


def _join_cn_spans(spans):
    """Join clauses for one cue, restoring a comma when the source had none."""
    out = ''
    for span in spans:
        if not span:
            continue
        if out and out.rstrip()[-1:] not in CN_CLAUSE_END + '、：':
            out += '，'
        out += span
    return out


# ---------------------------------------------------------------- word-level split

def _word_piece_assignments(words, atoms, a0, a1):
    """Assign MFA words in a cue's atom range to CN pieces (0-based
    within the cue).

    words: [(start, end, text, clause_idx)] in time order, already
    restricted to the cue's clauses. atoms: the full CN atom list;
    a0, a1: the cue's atom range. Pieces are the punctuation-delimited
    runs inside [a0, a1) (a piece ends after ，/。/；/？/！, the same
    rule the DP's cut positions use).

    Two signals, both content-based (never position alone):
    - substring: the word's stripped text (>= 2 chars, casefolded)
      appears in exactly one piece's text (shared kanji/hanzi, e.g.
      王者 / 火影 / 忍者; Latin words too, e.g. cs).
    - dictionary: the word overlaps a DICT_ENTRIES JP side as a prefix
      (either direction, so verb stems match conjugated forms: 遊 in
      遊ぶ, and compound heads: 王者 in 王者栄耀) and the CN side
      occurs as 1-4 consecutive atoms in exactly one piece. The
      prefix rule (not bare substring) keeps particles out: から is a
      substring of だから but not a constituent of it, and must not
      anchor to 所以.
    A word with no signal, or with signals disagreeing, is unassigned.
    Returns {word_index: piece_idx} for assigned words.
    """
    bounds = [a0]
    for k in range(a0 + 1, a1):
        if atoms[k - 1].rstrip()[-1:] in CLAUSE_PUNCT:
            bounds.append(k)
    bounds.append(a1)
    n_pieces = len(bounds) - 1
    if n_pieces <= 1:
        return {}
    piece_text = [''.join(atoms[bounds[i]:bounds[i + 1]]).casefold()
                  for i in range(n_pieces)]
    atom_txt = [strip_punct(a) for a in atoms]

    def piece_of_atom(st):
        for pi in range(n_pieces):
            if bounds[pi] <= st < bounds[pi + 1]:
                return pi
        return None

    assigned = {}
    for wi, (_s, _e, t, _ci) in enumerate(words):
        w = strip_punct(t).casefold()
        if len(w) < 2:
            continue
        votes = set()
        hits = [pi for pi in range(n_pieces) if w in piece_text[pi]]
        if len(hits) == 1:
            votes.add(hits[0])
        for jp, cn in DICT_ENTRIES:
            jp_cf = jp.casefold()
            if not (w.startswith(jp_cf) or jp_cf.startswith(w)):
                continue
            found = set()
            for st in range(a0, a1):
                for ln in range(1, min(4, a1 - st) + 1):
                    if ''.join(atom_txt[st:st + ln]) != cn:
                        continue
                    pi = piece_of_atom(st)
                    if pi is not None:
                        found.add(pi)
                    break
            if len(found) == 1:
                votes.add(next(iter(found)))
        if len(votes) == 1:
            assigned[wi] = next(iter(votes))
    return assigned


def split_cues_at_words(cues, atoms, words, clause_times, orig):
    """Split cues at CN piece boundaries inside a JP clause, using MFA
    word times (section 21).

    The DP assigns whole CN pieces to whole JP clauses, so a cue
    boundary can only fall on a clause edge -- but a CN piece's content
    can start mid-clause (line 12: 问你要不要一起玩王者荣耀、三角洲、
    火影忍者 starts at 王者, 2.71, inside clause 1 友達から王者栄耀や
    DeltaForce、, while the DP puts the boundary at clause 2's start,
    4.20 -- 1.49 s late). This refinement splits a merged cue at the
    start of the first MFA word of the next piece's content.

    For each cue with >= 2 pieces inside it, each internal piece
    boundary (piece P ends at atom a, P+1 starts there) is placed at
    the start of the earliest MFA word assigned to P+1
    (_word_piece_assignments). A split is made only when:
    - some word is assigned to P+1 (no anchor, no split -- the cue
      stays merged, which is the safe fallback);
    - the assignments around the boundary are monotonic (no word
      assigned to a piece <= P at/after the boundary word, none to a
      piece > P+1 before it -- a contradiction means a false anchor);
    - the boundary word's position among the cue's words agrees with
      the piece boundary's position among the cue's atoms within
      ANCHOR_POS_TOL (the same tolerance the anchors use -- this is
      what stops line 12's cue 3 splitting at 変えて 6.61: its word
      fraction 0.875 vs atom fraction 0.154);
    - both resulting parts are >= 0.2 s (degenerate guard); if any
      part would be shorter, the whole cue stays unsplit.

    The boundary is the START of the next piece's first word (the
    next-onset convention, same as _mfa_to_times and the section 17
    corrections). Part texts are re-derived from the atoms and
    tail-stripped per part; part confs come from the clause holding
    the boundary word. 'clauses' keeps the cue's original compacted
    range (the split falls inside a clause, so the precise range is
    'atoms'); split parts are marked 'word_split': True.

    Honesty note (measured on line 12, see section 21): of v2's four
    within-clause splits, only 2.66 is a real boundary the pipeline
    misses (word truth 2.71, 0.05 off). 1.40 lands inside とき and
    5.33 inside cs -- proportional artefacts, the pipeline's 2.03 /
    merged cue are already right. 4.89 is 0.02 from the content end
    (忍者 4.91) but the pipeline's 5.24 is the next onset, the
    adjudicated convention. So this mechanism is expected to move the
    total 27/45 -> 28/45, SNAPPED unchanged at 19/19 -- it fixes the
    one real miss, it does not chase v2's guesses.
    """
    if not words:
        return cues
    out = []
    for cue in cues:
        ci0, ci1 = cue['clauses']
        a0, a1 = cue['atoms']
        c0, c1 = orig[ci0][0], orig[ci1 - 1][1]
        cue_words = [(s, e, t, cl) for (s, e, t, cl) in words
                     if cl is not None and c0 <= cl < c1]
        bounds = [a0]
        for k in range(a0 + 1, a1):
            if atoms[k - 1].rstrip()[-1:] in CLAUSE_PUNCT:
                bounds.append(k)
        bounds.append(a1)
        if len(bounds) <= 2 or not cue_words:
            out.append(cue)
            continue
        assigned = _word_piece_assignments(cue_words, atoms, a0, a1)
        n_words = len(cue_words)
        splits = []  # (time, atom, word_clause)
        for pi in range(1, len(bounds) - 1):
            a = bounds[pi]
            cand = [(cue_words[wi][0], wi) for wi, p in assigned.items()
                    if p == pi]
            if not cand:
                continue
            t, wi = min(cand)
            if any(assigned.get(wj, 99) <= pi - 1
                   and cue_words[wj][0] >= t
                   for wj in range(n_words)):
                continue
            if any(assigned.get(wj, -1) > pi
                   and cue_words[wj][0] < t
                   for wj in range(n_words)):
                continue
            word_frac = (wi + 0.5) / n_words
            atom_frac = (a - a0) / (a1 - a0)
            if abs(word_frac - atom_frac) > ANCHOR_POS_TOL:
                continue
            splits.append((t, a, cue_words[wi][3]))
        if not splits:
            out.append(cue)
            continue
        edges = [(cue['start'], a0, cue['conf'])]
        for t, a, wcl in splits:
            edges.append((t, a,
                          clause_times[wcl]['conf']
                          if 0 <= wcl < len(clause_times)
                          else cue['conf']))
        edges.append((cue['end'], a1, cue['conf']))
        times = [e[0] for e in edges]
        if any(b - a < 0.2 for a, b in zip(times, times[1:])):
            out.append(cue)
            continue
        for j in range(len(edges) - 1):
            s0, at0, cf0 = edges[j]
            s1, at1, _cf1 = edges[j + 1]
            out.append({
                'text': strip_cue_tail(''.join(atoms[at0:at1])),
                'start': s0, 'end': s1, 'conf': cf0,
                'clauses': cue['clauses'], 'atoms': (at0, at1),
                'semantic': cue.get('semantic', 'unverified'),
                'word_split': True,
            })
    return out


# ---------------------------------------------------------------- srt + verify

def format_ts(seconds: float) -> str:
    total_ms = int(round(seconds * 1000))
    h, rem = divmod(total_ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return '%02d:%02d:%02d,%03d' % (h, m, s, ms)


def to_srt(cues) -> str:
    """Cues (dicts with text/start/end) -> SRT text. Tails already stripped."""
    blocks = []
    for idx, cue in enumerate(cues, start=1):
        blocks.append('%d\n%s --> %s\n%s\n' % (
            idx, format_ts(cue['start']), format_ts(cue['end']),
            cue['text']))
    return '\n'.join(blocks)


def verify(cues, cn_text: str, total: float, names=()) -> list:
    """Automated checks (section 11 item 2). Returns violation dicts.

    Errors (fail loudly): chars_lost, name_split, gap_overlap, tail.
    Warnings (soft, reported): duration (2-4 s target, address /
    exclamation short cues excepted), speed (>8 chars/s).
    """
    problems = []

    def err(code, msg, idx=None):
        problems.append({'code': code, 'severity': 'error',
                         'message': msg, 'cue': idx})

    def warn(code, msg, idx=None):
        problems.append({'code': code, 'severity': 'warning',
                         'message': msg, 'cue': idx})

    joined = ''.join(c['text'] for c in cues)
    if strip_punct(joined) != strip_punct(normalize_cn_punctuation(cn_text)):
        got, want = strip_punct(joined), strip_punct(
            normalize_cn_punctuation(cn_text))
        at = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b),
                  min(len(got), len(want)))
        err('chars_lost',
            'cue text differs from original at char %d (got %d chars, '
            'want %d)' % (at, len(got), len(want)))
    # names must not cross a cue boundary (check atom ranges when kept)
    all_names = set(names) | set(DEFAULT_NAMES)
    for idx, cue in enumerate(cues):
        core = cue['text'].rstrip()
        while core and core[-1] in CN_TRAIL_CLOSERS:
            core = core[:-1].rstrip()
        if core and core[-1] in CN_TAIL_STRIP:
            err('tail', 'cue %d ends with %r' % (idx + 1, core[-1]), idx)
    for name in sorted(all_names):
        if not name or name not in strip_punct(cn_text):
            continue
        # a split name shows up as its tail at one cue end + head at the
        # next cue start; check every cue boundary for a straddling name
        for idx in range(len(cues) - 1):
            left, right = cues[idx]['text'], cues[idx + 1]['text']
            for cut in range(1, len(name)):
                if left.endswith(name[:cut]) and right.startswith(name[cut:]):
                    err('name_split',
                        'name %r split across cues %d/%d'
                        % (name, idx + 1, idx + 2), idx)
    # timeline: contiguous from 0 to total, no gaps/overlaps
    if not cues:
        err('gap_overlap', 'no cues')
        return problems
    if abs(cues[0]['start']) > 0.02:
        err('gap_overlap', 'first cue starts at %.3f, not 0'
            % cues[0]['start'], 0)
    if abs(cues[-1]['end'] - total) > 0.02:
        err('gap_overlap', 'last cue ends at %.3f, want %.3f'
            % (cues[-1]['end'], total), len(cues) - 1)
    for idx in range(len(cues) - 1):
        if abs(cues[idx]['end'] - cues[idx + 1]['start']) > 0.02:
            err('gap_overlap', 'gap/overlap between cues %d/%d (%.3f vs %.3f)'
                % (idx + 1, idx + 2, cues[idx]['end'],
                   cues[idx + 1]['start']), idx)
        if cues[idx]['end'] <= cues[idx]['start']:
            err('gap_overlap', 'cue %d has no duration' % (idx + 1), idx)
    # soft: duration + reading speed
    for idx, cue in enumerate(cues):
        d = cue['end'] - cue['start']
        c = speech_len(cue['text'])
        is_addr = _is_address_clause(cue['text'], names)
        if (d < GROUP_LO or d > GROUP_HI) and not (
                is_addr and d >= ADDRESS_LO):
            warn('duration', 'cue %d is %.2f s (target 2-4 s)'
                 % (idx + 1, d), idx)
        if d > 0 and c / d > SPEED_CAP:
            warn('speed', 'cue %d reads at %.1f chars/s (>8)'
                 % (idx + 1, c / d), idx)
    return problems


def _has_semantic_anchor(rel, pairs, a0, a1, c0, c1):
    """Whether this cue has direct JP<->CN evidence, not just DP length."""
    for j in range(c0, c1):
        if 0 <= j < len(rel) and any(rel[j][a] for a in range(
                max(a0, 0), min(a1, len(rel[j])))):
            return True
    clause_set = set(range(c0, c1))
    return any(a0 <= s and e <= a1 and clause_set.intersection(cset)
               for s, e, cset, _word in pairs)


def ear_check_list(cues) -> list:
    """What a human should listen to, most divergent first (section 11.3).

    Order: reading-speed outliers first, then EST boundaries, then
    duration warnings. Each item: {cue, start, end, text, reason, kind,
    rank} -- kind ('speed' | 'est' | 'duration') is the machine-readable
    form of the reason, for the tool UI to render in Chinese.
    """
    items = []
    for idx, cue in enumerate(cues):
        d = cue['end'] - cue['start']
        c = speech_len(cue['text'])
        if cue.get('semantic') == 'unverified':
            items.append({'cue': idx + 1, 'start': cue['start'],
                          'end': cue['end'], 'text': cue['text'],
                          'reason': 'no direct semantic anchor; DP guess',
                          'kind': 'semantic', 'rank': 0})
        elif d > 0 and c / d > SPEED_CAP:
            items.append({'cue': idx + 1, 'start': cue['start'],
                          'end': cue['end'], 'text': cue['text'],
                          'reason': 'speed %.1f chars/s' % (c / d),
                          'kind': 'speed', 'rank': 1})
        elif cue.get('conf') == 'EST':
            items.append({'cue': idx + 1, 'start': cue['start'],
                          'end': cue['end'], 'text': cue['text'],
                          'reason': 'EST boundary (proportional, no pause)',
                          'kind': 'est', 'rank': 2})
        elif d < GROUP_LO or d > GROUP_HI:
            items.append({'cue': idx + 1, 'start': cue['start'],
                          'end': cue['end'], 'text': cue['text'],
                          'reason': 'duration %.2f s' % d,
                          'kind': 'duration', 'rank': 3})
    items.sort(key=lambda it: (it['rank'], it['start']))
    return items


# ---------------------------------------------------------------- pipeline

def align_subtitles(audio_path, jp_text: str, cn_text: str,
                    token_counts=None, names=None, address_table=None,
                    semantic_scorer=None, mfa=None, line_id=None,
                    mfa_overrides=None, ja_spans=None):
    """Full pipeline (steps 1-4). Returns a result dict.

    cues: [{text, start, end, conf, clauses}] with tail-stripped text.
    srt: SRT text. violations: verify() output (errors raise).
    ear_check: ear_check_list() output. Also returned for tuning:
    clause_times, align_cuts, anchors, atoms.
    timing_source: 'MFA' when MFA clause timestamps were used, else
    'EST' (proportional / token timing). mfa_info: the mfa_clause_times
    report (None when no MFA was requested).

    mfa: optional dict {'textgrid': path, 'loglik': float|None,
    'loglik_median': float|None} -- the caller runs `mfa align`
    externally (see research_notes/mfa-validation-20261121) and passes
    the TextGrid + quality-gate numbers. Unusable MFA (missing file,
    failed gate, OOV cluster) falls back to EST and the reason is in
    mfa_info; the pipeline never invents readings and never crashes on
    a bad TextGrid.

    line_id: optional caller-supplied line id (e.g. 'line_12'). Used
    for the gate allow-list (mfa_clause_times) and for the per-line
    TextGrid overrides below; the pipeline itself never guesses it.
    mfa_overrides: optional dict line_id -> {'textgrid': path,
    'loglik': float|None, 'loglik_median': float|None, 'reason': str}.
    A line present in the map uses THAT TextGrid (and its loglik)
    instead of the corpus default in `mfa`; the override and its
    reason are recorded in mfa_info ('override' / 'override_reason').
    The override is per line on purpose: a different MFA run may fix
    one line and break another (section 18: the big beam fixes line 12
    but breaks line 13), so the corpus default is never switched by
    this map -- only the listed lines change source.
    """
    table = dict(ADDRESS_TABLE)
    if address_table:
        table.update(address_table)
    base_names = DEFAULT_NAMES if names is None else names
    # Vocative/address words are indivisible just like person names. The
    # old piece-only aligner hid this requirement; atom-level cuts need it.
    names = tuple(dict.fromkeys([*base_names, *table.keys()]))
    address_table = table
    cn_text = normalize_cn_punctuation(cn_text)
    jp_clause_texts = [part for sent in split_jp_sentences(jp_text)
                       for part in split_jp_clauses(sent)]
    mfa_info = None
    mfa_spans = None
    if mfa is not None:
        override = None
        if line_id is not None and mfa_overrides:
            override = mfa_overrides.get(line_id)
        if override is not None:
            tg_path = override.get('textgrid', mfa.get('textgrid'))
            ll = override.get('loglik', mfa.get('loglik'))
            med = override.get('loglik_median', mfa.get('loglik_median'))
        else:
            tg_path = mfa['textgrid']
            ll = mfa.get('loglik')
            med = mfa.get('loglik_median')
        mfa_spans, mfa_info = mfa_clause_times(
            tg_path, jp_clause_texts, ll, med, line_id=line_id)
        if override is not None:
            mfa_info = dict(mfa_info, override=True,
                            override_reason=override.get('reason'))
        if not mfa_info['usable']:
            mfa_spans = None
    if mfa_spans is None and ja_spans and len(ja_spans) == len(jp_clause_texts):
        mfa_spans = ja_spans
    clause_times = time_jp_clauses(audio_path, jp_text, token_counts,
                                   mfa_clauses=mfa_spans)
    used_ja_asr = bool(ja_spans and mfa_spans is ja_spans and all(c['conf'] == 'MFA' for c in clause_times))
    timing_source = ('ASR-JA' if used_ja_asr
                     else 'MFA' if all(c['conf'] == 'MFA' for c in clause_times)
                     else 'TOKEN' if any(c['conf'] == 'TOKEN'
                                         for c in clause_times) else 'EST')
    if mfa_info is not None and mfa_info['usable'] and timing_source == 'EST':
        # MFA parsed fine but the spans did not fit the clause list:
        # the fallback happened inside time_jp_clauses; say so plainly.
        mfa_info = dict(mfa_info, usable=False,
                        reason='MFA spans did not fit the clause list '
                               '(fell back to EST)')
    total = clause_times[-1]['end']
    jp_clause_texts = [c['text'] for c in clause_times]
    atoms = segment_cn(cn_text, names)
    cuts, info = align(atoms, jp_clause_texts, names, address_table,
                       semantic_scorer)
    cn_spans = [''.join(atoms[i:k]) for i, k in cuts]
    times = [(c['start'], c['end']) for c in clause_times]
    confs = [c['conf'] for c in clause_times]
    # absorb empty clauses (a piece spanning several JP clauses leaves
    # the others empty) so the group step never makes an empty cue.
    # A sentence-final empty completes the preceding piece's sentence
    # (section 17); a mid-sentence empty goes with the following piece.
    ends_sentence = [c.rstrip()[-1:] in JP_SENTENCE_END
                     for c in jp_clause_texts]
    times, cn_spans, confs, orig = compact_clauses(
        times, cn_spans, confs, ends_sentence)
    groups = group(times, cn_spans, names)
    semantic_rel = _anchor_relation(atoms, jp_clause_texts, names,
                                    address_table)
    semantic_pairs = _dict_anchor_pairs(atoms, jp_clause_texts)
    cues = []
    atom_bounds = [0]
    for i, k in cuts:
        atom_bounds.append(k)
    for gi, (i, k) in enumerate(groups):
        text = _join_cn_spans(cn_spans[i:k])
        atom_range = (atom_bounds[orig[i][0]],
                      atom_bounds[orig[k - 1][1]])
        clause_range = (orig[i][0], orig[k - 1][1])
        anchored = _has_semantic_anchor(
            semantic_rel, semantic_pairs, *atom_range, *clause_range)
        cues.append({
            'text': strip_cue_tail(text),
            'start': times[i][0],
            'end': times[k - 1][1],
            'conf': confs[i],
            'clauses': (i, k),
            'atoms': atom_range,
            'semantic': 'anchored' if anchored else 'unverified',
        })
    if (timing_source == 'MFA' and mfa_info is not None
            and mfa_info.get('words') and mfa_spans is not None):
        # Word-level split (section 21): a CN piece's content can start
        # mid-clause, where clause times cannot place the boundary.
        # MFA-only: EST cues are proportional, so MFA word times would
        # sit on a different timeline than the cue times. The words are
        # on the clip timeline; shift them by the origin (first speech
        # onset) onto the trimmed timeline the cues use.
        origin = _mfa_origin(mfa_spans, clause_times)
        words_trimmed = [(round(w['start'] - origin, 3),
                          round(w['end'] - origin, 3), w['text'],
                          w['clause'])
                         for w in mfa_info['words']]
        cues = split_cues_at_words(cues, atoms, words_trimmed,
                                   clause_times, orig)
    srt_text = to_srt(cues)
    violations = verify(cues, cn_text, total, names)
    errors = [v for v in violations if v['severity'] == 'error']
    if errors:
        raise ValueError('subtitle verification failed: %s'
                         % '; '.join(e['message'] for e in errors))
    return {
        'cues': cues,
        'srt': srt_text,
        'violations': violations,
        'ear_check': ear_check_list(cues),
        'clause_times': clause_times,
        'align_cuts': cuts,
        'anchors': info['anchors'],
        'anchors_dropped': info['anchors_dropped'],
        'atoms': atoms,
        'total': total,
        'timing_source': timing_source,
        'mfa_info': mfa_info,
    }
