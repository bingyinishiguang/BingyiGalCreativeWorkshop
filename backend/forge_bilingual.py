"""双语字幕：用日语原文决定时间轴，把中文翻译贴上去。

为什么不能直接拿中文去切日语音频：
    波形切点只保证「这条字幕的时间边界落在开口/收声上」，
    但中文的断句位置和日语的停顿位置本来就不一样。
    按字数比例分配时，第 3 条中文可能对应到日语的第 4 句——时间没错，语义错半句。

这里的做法：
    1. 日语原文切时间轴（它和语音一一对应，标点就是 TTS 停顿时长），时间最准；
    2. 日语和中文各自按句末标点切成句子；
   3. 句数相同 → 一句配一句（翻译通常就是这样，覆盖绝大多数情况）；
       句数不同 → 中文**整句不切开**，只把它的边界吸到最近的日语块边界
       （别按比例切中文流，那会切出「全没在玩游戏」这种把词劈开的碎片）；
   4. 一句日语被切成多条字幕时，中文按日语各条的字数比例再切一次，
      然后把句内过短的块并回去（见 _merge_short）。

对外只暴露 `align_cues(jp_cues, jp_text, zh_text)`：纯函数，不碰音频，好测。
"""
from __future__ import annotations

import re
from collections import defaultdict

# 句末标点。… 会连着出现两个（……），切完过滤空块即可。
SENTENCE_END = '。！？!?…'
# 句内可断处，中文和日语都覆盖
CLAUSE_END = '，、；：,;'
# 中文少于这么多字就并回相邻条。
# 日语常用逗号把一句分成两段（「もしかして、もう飽きちゃったの？」），
# 中文却是一个整句，硬按比例切就会切出「难道是已」+「经玩腻了吗？」这种把词劈开的碎块。
MIN_ZH_CHARS = 6


def split_sentences(text: str) -> list:
    """按句末标点切句，保留标点。

    连续标点特殊处理：「等等……」会被切成「等等…」+「…」，
    「是吗？。」同理。所以切完把「只剩标点」的碎片并回前一块。
    """
    text = (text or '').strip()
    if not text:
        return []
    parts = re.split(r'(?<=[%s])' % re.escape(SENTENCE_END), text)
    merged = []
    for piece in parts:
        if not piece:
            continue
        if not piece.strip(SENTENCE_END):      # 整块只有标点 → 接回上一句
            if merged:
                merged[-1] += piece
            continue
        if piece.strip():
            merged.append(piece.strip())
    return merged or [text]


def _flat(text: str) -> str:
    """去掉所有空白，只留内容字符。用来在原文里定位切出来的片段。"""
    return re.sub(r'\s+', '', text or '')


def _sentence_of_index(flat_text: str, start: int) -> int:
    """扁平文本里第 start 个字符属于第几句。"""
    cursor = 0
    for index, sentence in enumerate(split_sentences(flat_text)):
        cursor += len(_flat(sentence))
        if start < cursor:
            return index
    return max(0, len(split_sentences(flat_text)) - 1)


def _owners(cues: list, jp_text: str) -> list:
    """每条日语字幕属于日语原文的第几句。

    不按字符数硬算：analyze 会 strip 和合并片段，长度对不上。
    改成在扁平化原文里顺序查找每个 cue 的文本，查到哪儿算哪儿。
    """
    flat = _flat(jp_text)
    owners, cursor = [], 0
    for cue in cues:
        piece = _flat(cue.get('text') or '')
        found = flat.find(piece, cursor) if piece else -1
        at = found if found >= 0 else cursor
        owners.append(_sentence_of_index(flat, at))
        cursor = at + len(piece)
    return owners


def _split_by_weights(text: str, weights: list) -> list:
    """按权重把一段文本切成 len(weights) 块，尽量在标点处断。"""
    text = (text or '').strip()
    count = len(weights)
    if count <= 1 or not text:
        return [text] + [''] * max(0, count - 1)
    total = max(sum(weights), 1)
    pieces, cursor = [], 0
    for index, weight in enumerate(weights[:-1]):
        target = cursor + len(text) * weight / total
        cut = int(round(target))
        cut = max(cursor + 1, min(cut, len(text) - (count - 1 - index)))
        # 附近（±3 字）有标点就挪过去，别把词切开
        best = None
        for delta in range(0, 4):
            for probe in (cut - delta, cut + delta):
                if cursor < probe < len(text) and text[probe - 1] in CLAUSE_END + SENTENCE_END:
                    best = probe
                    break
            if best is not None:
                break
        cut = best if best is not None else cut
        pieces.append(text[cursor:cut].strip())
        cursor = cut
    pieces.append(text[cursor:].strip())
    return pieces


def _ratio_cues(jp_cues: list, zh_sentences: list) -> list:
    """句数对不上时的兜底：**中文整句不切开**，边界吸附到最近的日语块边界。

    早先的写法是按日语各句时长把中文"字符流"硬切，结果切出「全没在玩游戏」这种
    从词中间断开的碎片——比错位还难读。现在保证每句中文完整，只是它的起止
    落在日语的某个真实停顿上。
    """
    if not jp_cues or not zh_sentences:
        return []
    start0, end0 = jp_cues[0]['start'], jp_cues[-1]['end']
    total = max(end0 - start0, 1e-6)
    edges = [cue['start'] for cue in jp_cues[1:]] + [end0]

    lengths = [max(len(_flat(text)), 1) for text in zh_sentences]
    total_len = sum(lengths)

    result, cursor, previous = [], 0, start0
    for index, sentence in enumerate(zh_sentences):
        cursor += lengths[index]
        if index == len(zh_sentences) - 1:
            cut = end0
        else:
            target = start0 + total * cursor / total_len
            usable = [edge for edge in edges if edge > previous + 1e-6]
            cut = min(usable, key=lambda edge: abs(edge - target)) if usable else target
        cut = min(max(cut, previous + 0.04), end0)
        result.append({'start': round(previous, 3), 'end': round(cut, 3),
                       'text': sentence, 'jp': ''})
        previous = cut
    return result


def _merge_short(block: list, minimum: int = MIN_ZH_CHARS) -> list:
    """把一句日语里切得太碎的中文并回去。

    只在"同一句"内部合并，不跨句——跨句合并会把两条不同意思的字幕压成一条。
    三个位置分开处理：句首并进下一条（起点取原来那条的）、句尾并进上一条、
    中间并进前一条。句首那条最容易漏：它前面没有块可并。
    """
    if len(block) <= 1:
        return block
    items = [dict(cue) for cue in block]

    while len(items) > 1 and len(_flat(items[0]['text'])) < minimum:
        head = items.pop(0)
        items[0]['start'] = head['start']
        items[0]['text'] = (head['text'] + items[0]['text']).strip()
        items[0]['jp'] = (head.get('jp') or '') + (items[0].get('jp') or '')

    while len(items) > 1 and len(_flat(items[-1]['text'])) < minimum:
        tail = items.pop()
        items[-1]['end'] = tail['end']
        items[-1]['text'] = (items[-1]['text'] + tail['text']).strip()
        items[-1]['jp'] = (items[-1].get('jp') or '') + (tail.get('jp') or '')

    merged = []
    for item in items:
        if merged and len(_flat(item['text'])) < minimum:
            merged[-1]['end'] = item['end']
            merged[-1]['text'] = (merged[-1]['text'] + item['text']).strip()
            merged[-1]['jp'] = (merged[-1].get('jp') or '') + (item.get('jp') or '')
            continue
        merged.append(item)
    return merged


def align_cues(jp_cues: list, jp_text: str, zh_text: str) -> dict:
    """给已经按日语切好的字幕补上中文。

    jp_cues: [{start, end, text}] —— text 是日语，时间已经贴过波形
    jp_text: 喂给 TTS 的日语原文
    zh_text: 中文翻译

    返回 {'cues': [{start, end, text(中文), jp(日语)}], 'mode', 'sentences'}
      mode='sentence' 句数一一对应（最准）
      mode='ratio'    句数对不上，按日语时长比例摊
      mode='single'   没给日语原文，原样返回
    """
    if not zh_text or not str(zh_text).strip():
        return {'cues': [dict(cue) for cue in jp_cues], 'mode': 'single',
                'sentences': {'jp': 0, 'zh': 0}}
    if not jp_text or not str(jp_text).strip():
        # 没日语原文就只能整段中文当一条，别硬猜
        text = str(zh_text).strip()
        cues = [dict(cue) for cue in jp_cues]
        if cues:
            for cue in cues:
                cue['text'] = ''
            cues[0]['text'] = text
        return {'cues': cues, 'mode': 'single', 'sentences': {'jp': 0, 'zh': 1}}

    owners = _owners(jp_cues, jp_text)
    groups = defaultdict(list)
    for index, sentence_no in enumerate(owners):
        groups[sentence_no].append(index)

    zh_sentences = split_sentences(zh_text)
    jp_count = max(groups) + 1 if groups else 0

    if jp_count == len(zh_sentences):
        mapping = {sentence_no: zh_sentences[sentence_no] for sentence_no in range(jp_count)}
        mode = 'sentence'
    else:
        # 句数对不上：中文句子整句保留，边界吸到日语块边界上
        cues = _ratio_cues(jp_cues, zh_sentences)
        for item in cues:
            if not item['text']:
                item['text'] = item.get('jp') or ''
        return {'cues': cues, 'mode': 'ratio',
                'sentences': {'jp': jp_count, 'zh': len(zh_sentences)}}

    result = []
    for sentence_no in range(jp_count):
        ids = groups.get(sentence_no) or []
        if not ids:
            continue
        zh_piece = (mapping.get(sentence_no) or '').strip()
        if len(ids) == 1:
            block = [{'start': jp_cues[ids[0]]['start'], 'end': jp_cues[ids[0]]['end'],
                      'text': zh_piece, 'jp': jp_cues[ids[0]].get('text') or ''}]
        else:
            # 一句日语被切成多条：中文按各条日语的字数比例再切一次
            weights = [max(len(_flat(jp_cues[i].get('text') or '')), 1) for i in ids]
            parts = _split_by_weights(zh_piece, weights)
            block = [{'start': jp_cues[cue_id]['start'], 'end': jp_cues[cue_id]['end'],
                      'text': part, 'jp': jp_cues[cue_id].get('text') or ''}
                     for cue_id, part in zip(ids, parts)]
        # 切碎了就并回来，别把"已经""想听"这种词劈成两条
        result.extend(_merge_short(block))

    # 有句子对不上时，空字幕会把整条轨撕开，至少把原文顶上
    for item in result:
        if not item['text']:
            item['text'] = item.get('jp') or ''

    # 时间轴单调化：细拆/合并短块可能留下交叉边界（短音频实测出现过
    # [0.84~0.86] 与 [0.84~1.79] 同起点重叠），剪映草稿构建不容忍，
    # 出口统一钳制，保证 start<end 且互不重叠。
    for index in range(len(result) - 1):
        if result[index]['end'] > result[index + 1]['start']:
            result[index]['end'] = result[index + 1]['start']
    result = [cue for cue in result if cue['end'] > cue['start']]

    return {'cues': result, 'mode': mode,
            'sentences': {'jp': jp_count, 'zh': len(zh_sentences)}}
