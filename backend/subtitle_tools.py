"""Strict SRT import and editable, audio-relative subtitle cues."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path


END_MARKS = '，,。．.!！?？;；:：、…'
# Sentence punctuation cleared from a cue's tail; currency/percent signs stay.
TAIL_MARKS = END_MARKS + '～~—–－'
CLOSERS = '\"\'”’」』）》】〕〉）)]}'
# Closer -> opener, so a dangling closer left by trim_lead() is dropped too.
OPENER_OF = {'"': '"', "'": "'", '”': '“', '’': '‘', '」': '「', '』': '『',
             '）': '（', '》': '《', '】': '【', '〕': '〔', '〉': '〈',
             ')': '(', ']': '[', '}': '{'}
# Opener -> closer, used to remove the partner of a stripped leading mark.
CLOSER_OF = {v: k for k, v in OPENER_OF.items()}


def is_mark(char):
    """True for punctuation and symbols: a subtitle may never open on one."""
    # Punctuation (comma, quote, bracket, ellipsis...) plus symbol signs (～ ♪ ・)
    # all count as marks at the edges of a cue.
    return unicodedata.category(char)[0] in ('P', 'S')


def trim_lead(text):
    """Drop leading marks so a cue never opens with punctuation."""
    text = str(text or '').lstrip()
    while text and is_mark(text[0]):
        opener, text = text[0], text[1:].lstrip()
        closer = CLOSER_OF.get(opener)
        if closer and closer in text:
            # The opener just went away, so its closer would dangle mid-line.
            text = text.replace(closer, '', 1).lstrip()
    return text


def trim_tail(text, keep_closers=True):
    """Drop trailing sentence punctuation; symbols such as % or ¥ are kept."""
    text = str(text or '').rstrip()
    suffix = ''
    while text:
        char = text[-1]
        if char in CLOSERS:
            if keep_closers and OPENER_OF[char] in text[:-1]:
                # Balanced pair inside the line: the closer belongs to the wording.
                suffix = char + suffix
            # A closer with no opener is a leftover edge mark and is dropped.
        elif char not in TAIL_MARKS:
            break
        text = text[:-1].rstrip()
    return text + suffix


def format_subtitle(text):
    """Rewrite one cue: no leading mark, no closing comma/period sentence mark."""
    text = trim_lead(text)
    text = re.sub(r'[，,。．！？!?；;]+', '，', text)
    text = re.sub(r'(?<!\d)\.(?!\d)', '，', text)
    text = re.sub(r'，\s*，', '，', text)
    # Trim last so a merged "，。" cannot survive as a trailing comma.
    return trim_tail(text.strip())


def read_text(path):
    raw = Path(path).read_bytes()
    if len(raw) > 2_000_000:
        raise ValueError('字幕文件超过 2 MB')
    encodings = ('utf-16',) if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else ('utf-8-sig','gb18030')
    for encoding in encodings:
        try:
            return raw.decode(encoding)
        except UnicodeError:
            continue
    raise ValueError('无法识别字幕编码，请保存为 UTF-8')


def parse_srt(text):
    if not isinstance(text, str) or len(text) > 2_000_000:
        raise ValueError('字幕内容过大或格式不正确')
    stamp = r'(\d{1,3}):(\d{2}):(\d{2})[,.](\d{3})'
    timing = re.compile(r'^' + stamp + r'\s*-->\s*' + stamp + r'\s*$')
    cues = []
    def seconds(parts):
        h, m, s, ms = map(int, parts)
        if m >= 60 or s >= 60:
            raise ValueError('字幕时间格式不正确')
        return h*3600 + m*60 + s + ms/1000
    for block in re.split(r'\n\s*\n', text.replace('\r\n', '\n').strip().lstrip('\ufeff')):
        if not block.strip():
            continue
        lines = block.splitlines()
        if lines[0].strip().isdigit():
            lines = lines[1:]
        if not lines:
            raise ValueError('字幕缺少时间轴')
        match = timing.fullmatch(lines[0].strip())
        if not match or len(lines) < 2:
            raise ValueError(f'第 {len(cues)+1} 条字幕格式不正确')
        start, end = seconds(match.groups()[:4]), seconds(match.groups()[4:])
        content = '\n'.join(lines[1:]).strip()
        if end <= start or not content or len(content) > 2000:
            raise ValueError('字幕须有文字且结束时间大于开始时间')
        cues.append({'start': start, 'end': end, 'text': content})
        if len(cues) > 10000:
            raise ValueError('每个音频最多一万条字幕')
    return cues


def to_srt(cues):
    def stamp(seconds):
        milliseconds = round(seconds * 1000)
        hours, rest = divmod(milliseconds, 3_600_000)
        minutes, rest = divmod(rest, 60_000)
        secs, ms = divmod(rest, 1000)
        return f'{hours:02}:{minutes:02}:{secs:02},{ms:03}'
    return '\n\n'.join(f'{i+1}\n{stamp(c["start"])} --> {stamp(c["end"])}\n{c["text"]}' for i,c in enumerate(cues))+'\n'


def validate_cues(cues, duration):
    if not isinstance(cues, list) or len(cues) > 10000:
        raise ValueError('字幕数量或格式不正确')
    clean = []
    for cue in cues:
        try:
            start, end = float(cue['start']), float(cue['end'])
            text = format_subtitle(cue['text'])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError('字幕格式不正确') from error
        if not (0 <= start < end <= duration+.05) or not text or len(text) > 2000:
            raise ValueError('字幕时间须位于音频内，且文字不能为空')
        clean.append({'start': start, 'end': min(end, duration), 'text': text})
    return sorted(clean, key=lambda c: c['start'])
