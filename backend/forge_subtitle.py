"""把一条已配音的台词切成字幕条（④ 字幕阶段的算法）。

依据 EP05 的真实草稿验证过的结论：
- 你剪的时候，字幕切点主要落在"说完一句话"的停顿上；26 条音频里只有 7 条被真的切开，
  阈值大约 0.55 秒（0.45 秒会切碎，0.6 秒会漏切）。
- 但还有一部分切点是"太长要硬切"，跟停顿无关，所以文本侧还要按标点和字数补切。
- 停顿保留在时间轴上（不吞掉），每条字幕贴合它对应的语音段。

只读音频，不改任何文件。
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

import numpy as np

PAUSE_MIN = 0.55          # 判定"这里是一句话说完"的停顿时长
MAX_CUE_CHARS = 40        # 只是兜底：超过这么多字才硬切（你实际剪的时候并不按字数切）
MAX_CUE_SECONDS = 8.0     # 同上，超过这么久才按时间等分
MIN_CUE_CHARS = 4         # 太短的碎片并进相邻块
MIN_CUE_SECONDS = 2.0     # 短于这个时长的字幕并进相邻（只对长音频）
MAX_READ_CPS = 11.0       # 一条字幕每秒最多塞这么多字，超了就补时长
MIN_CUE_HOLD = 0.55       # 再短就一闪而过，读不完
LONG_AUDIO_SECONDS = 30.0 # 超过这么长才当口播处理（对话单句不受影响）
# 细切分：判定"边界是不是落在真停顿上"用的停顿阈值（v2 对齐表的做法：
# ≥0.15 秒的停顿都算停顿；analyze 主流程的 0.55 秒是"一句话说完"的阈值，两码事）。
FINE_PAUSE_MIN = 0.15
# 边界离停顿多近算"贴上"（v2：离停顿不到 0.25 秒就挪到停顿上）。
# 文本块比语音段多时的逐级放宽（见 analyze）。0.22 是实测的底线：
# 再细就会切在词中间，比不切还难看。
LOOSER_GAPS = (0.40, 0.32, 0.26, 0.22)
LOOSEST_GAP = 0.22
SENTENCE_END = '。！？!?…'
CLAUSE_END = '，、；：,;'

# 贴波形：字幕的边要压在"有声音/没声音"的临界上，而不是停顿的正中间
FRAME = 0.01              # 10 毫秒一帧
SNAP_WINDOW = 0.35        # 边界最多挪这么多秒去找语音边沿
HEAD_PAD = 0.02           # 字幕比声音早出来一点点，别削掉起音
TAIL_PAD = 0.06           # 说完再多留一点点，读着不慌
ON_DB = 8.0               # 高出底噪这么多才算开口
OFF_DB = 5.0              # 掉到底噪以上这么多才算收声（迟滞，防抖）
PEAK_BUCKETS = 900        # 前端波形默认要多少个采样柱（够 900px 宽画一柱一像素）


def read_wave(path: Path):
    with wave.open(str(path), 'rb') as stream:
        rate, channels = stream.getframerate(), stream.getnchannels()
        frames = stream.getnframes()
        data = np.frombuffer(stream.readframes(frames), dtype=np.int16).astype(np.float32) / 32768
    # 立体声不降混的话 duration 会算成两倍，所有时间戳整体错一倍。
    if channels > 1 and len(data) >= channels:
        usable = len(data) - len(data) % channels
        data = data[:usable].reshape(-1, channels).mean(axis=1).astype(np.float32)
    return rate, data


def envelope(path: Path):
    """按 10 毫秒一帧算出响度（dB），后面判"开没开口"都用它。"""
    rate, data = read_wave(Path(path))
    window = max(1, int(rate * FRAME))
    count = len(data) // window
    if count == 0:
        return rate, np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float32)
    frames = data[:count * window].reshape(count, window)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    return rate, rms, db


def speech_mask(db: np.ndarray):
    """有声音 = True。带迟滞（开口的门槛比收声高），并抹掉单帧毛刺。"""
    if not len(db):
        return np.zeros(0, dtype=bool)
    floor = float(np.percentile(db, 10))
    high, low = floor + ON_DB, floor + OFF_DB
    mask = np.zeros(len(db), dtype=bool)
    speaking = False
    for index, value in enumerate(db):
        if speaking:
            if value < low:
                speaking = False
        elif value > high:
            speaking = True
        mask[index] = speaking
    # 短于 3 帧的孤立小块当毛刺
    index = 0
    while index < len(mask):
        if not mask[index]:
            index += 1
            continue
        end = index
        while end < len(mask) and mask[end]:
            end += 1
        if end - index < 3:
            mask[index:end] = False
        index = end
    return mask


def snap_to_waveform(spans, db: np.ndarray, mask: np.ndarray):
    """把字幕的切点压到波形上。

    两种情况分开处理：
    - 两条字幕之间有明显的停顿（>0.3 秒）：前一条收在"收声"，后一条起在"开口"；
    - 两条字幕是连着的（中间没停顿）：两条一起挪到这段里**最安静的那一毫秒**，
      像人剪一样切在波形的谷里，而不是按字数硬分。

    返回 (新的 spans, 挪动过的切点数)。
    """
    if not spans or not len(mask):
        return spans, 0
    limit = len(mask)
    window = max(1, int(round(SNAP_WINDOW / FRAME)))
    spans = [list(span) for span in spans]

    def first_onset(center):
        for index in range(max(1, center - window), min(limit - 1, center + window) + 1):
            if mask[index] and not mask[index - 1]:
                return index
        return None

    def last_offset(center):
        for index in range(min(limit - 2, center + window), max(0, center - window) - 1, -1):
            if mask[index] and not mask[index + 1]:
                return index
        return None

    def quietest(center, span=None):
        reach = span if span is not None else window
        left = max(0, center - reach)
        right = min(limit - 1, center + reach)
        if right <= left:
            return None
        return left + int(np.argmin(db[left:right + 1]))

    # 切点比「这段音频的中位响度再低 8 dB」还响，就认为窗口里没找到像样的谷。
    # 用相对值而不是固定 dB：不同音源的录音电平差很多。
    quiet_line = float(np.median(db)) - 8.0 if len(db) else -120.0
    moved = 0
    # 首尾：贴开口/收声
    onset = first_onset(int(round(spans[0][0] / FRAME)))
    if onset is not None:
        spans[0][0] = max(0.0, onset * FRAME - HEAD_PAD)
        moved += 1
    offset = last_offset(int(round(spans[-1][1] / FRAME)))
    if offset is not None:
        spans[-1][1] = min(limit * FRAME, (offset + 1) * FRAME + TAIL_PAD)
        moved += 1

    # 中间每一刀
    for index in range(len(spans) - 1):
        end_now, start_next = spans[index][1], spans[index + 1][0]
        gap = start_next - end_now
        if gap > 0.30:                      # 真有停顿：各贴各的
            offset = last_offset(int(round(end_now / FRAME)))
            onset = first_onset(int(round(start_next / FRAME)))
            new_end = ((offset + 1) * FRAME + TAIL_PAD) if offset is not None else end_now
            new_start = (onset * FRAME - HEAD_PAD) if onset is not None else start_next
            if offset is not None:
                moved += 1
            if onset is not None:
                moved += 1
            # 两个吸附点撞上就各退一步取中点。
            # 只约束「别越过对方原来的边界」是不够的：这 0.42 秒的间隙里
            # A 的尾巴能延到 4.60、B 的脑门能推到 4.31，照样压在一起。
            if new_end > new_start:
                middle = (new_end + new_start) / 2
                new_end = new_start = middle
            spans[index][1] = max(0.0, new_end)
            spans[index + 1][0] = max(0.0, new_start)
        else:                               # 连着的：一起切到谷里
            centre = int(round(((end_now + start_next) / 2) / FRAME))
            # 顺序很重要：**先找谷，再退回开口点**。
            # 反过来的话，first_onset 会把切点吸到某个字的起音上——那里是满响的，
            # 效果就是"从一个词中间撕开"。日语连读几乎没有长停顿，这个分支几乎每条都走到，
            # 实测会有一半切点落在 -27 dB 这种明显还有声音的位置。
            spot = quietest(centre)
            if spot is None or db[spot] > quiet_line:
                # 窗口里找不到像样的谷（语速极快、或这段本身就带底噪），
                # 把窗口放大三倍再找一次，仍不行才退回开口点。
                wider = quietest(centre, window * 3)
                if wider is not None and (spot is None or db[wider] < db[spot]):
                    spot = wider
            if spot is None:
                spot = first_onset(centre)
            if spot is not None:
                cut = spot * FRAME
                spans[index][1] = cut
                spans[index + 1][0] = cut
                moved += 1

    # 夹紧，别让任何一条翻过来
    for index, (start, end) in enumerate(spans):
        if end - start < 2 * FRAME:
            spans[index][1] = start + 2 * FRAME
    return [(round(start, 3), round(end, 3)) for start, end in spans], moved


def speech_segments(path: Path, gap_min: float = PAUSE_MIN):
    """返回 [(start, end)]：去掉停顿后的语音段。"""
    _, _, db = envelope(Path(path))
    count = len(db)
    if count == 0:
        return [(0.0, 0.0)]
    threshold = float(np.percentile(db, 20)) + 6
    silent = db < threshold
    gaps, start = [], None
    for index, flag in enumerate(silent):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            if (index - start) * 0.01 >= gap_min:
                gaps.append((start * 0.01, index * 0.01))
            start = None
    segments, previous = [], 0.0
    for left, right in gaps:
        if left - previous > 0.05:
            segments.append((round(previous, 3), round(left, 3)))
        previous = right
    total = count * 0.01
    if total - previous > 0.05:
        segments.append((round(previous, 3), round(total, 3)))
    return segments or [(0.0, round(total, 3))]


def _pieces(text: str):
    """按任何标点切开，保留标点（句末和逗号都算）。"""
    return [piece for piece in re.split(r'(?<=[%s%s])' % (re.escape(SENTENCE_END), re.escape(CLAUSE_END)), text)
            if piece.strip()]


def _hard_split(text: str, limit: int):
    """按字数硬切，优先在逗号处断。"""
    result, rest = [], text
    while len(rest) > limit:
        cut = max((rest.rfind(ch, 0, limit) for ch in CLAUSE_END), default=-1)
        if cut < limit // 2:
            cut = limit - 1
        result.append(rest[:cut + 1].strip())
        rest = rest[cut + 1:].strip()
    if rest:
        result.append(rest)
    return result


def split_text(text: str, count: int, max_chars: int = MAX_CUE_CHARS):
    """把一句台词分成 count 块：优先在标点处断，其次按字数。"""
    text = (text or '').strip()
    count = max(count, 1)
    if not text:
        return [''] * count

    pieces = []
    for piece in _pieces(text) or [text]:
        pieces.extend(_hard_split(piece, max_chars) if len(piece) > max_chars else [piece])
    # 太碎的并进相邻，避免出现「呐，」这种独立一条
    merged = []
    for piece in pieces:
        if merged and len(piece.strip()) < MIN_CUE_CHARS:
            merged[-1] += piece
        else:
            merged.append(piece)
    pieces = merged or [text]

    # 多了：合并最长的相邻两块里较短的那对，直到数量对上
    while len(pieces) > count:
        pairs = [(len(pieces[i]) + len(pieces[i + 1]), i) for i in range(len(pieces) - 1)]
        _, index = min(pairs)
        pieces[index] += pieces.pop(index + 1)

    # 少了：优先在最长那块的标点处一分为二，没有标点才按字数对半
    while len(pieces) < count:
        index = max(range(len(pieces)), key=lambda i: len(pieces[i]))
        longest = pieces[index]
        cut = max((longest.rfind(ch, 1, len(longest) - 1) for ch in CLAUSE_END), default=-1)
        if cut <= 0:
            if len(longest) < 4:
                break
            cut = len(longest) // 2 - 1
        pieces[index:index + 1] = [longest[:cut + 1].strip(), longest[cut + 1:].strip()]
    return pieces


def fine_pauses(path: Path):
    """返回 [(start, end)]：≥0.15 秒的停顿区间（细切分）。

    只用来判定字幕边界是不是落在真停顿上，不参与切分本身。"""
    fine = speech_segments(Path(path), FINE_PAUSE_MIN)
    return [[round(fine[i][1], 3), round(fine[i + 1][0], 3)]
            for i in range(len(fine) - 1)]


def peaks(path, buckets: int = PEAK_BUCKETS):
    """给前端画波形用的包络数据。

    每桶返回 [最低, 最高]（按整段峰值归一化到 -1..1），外加真实时长。
    非 PCM WAV（mp3/aac）读不了 —— 不抛错，返回空 peaks + 说明，
    让界面降级成一条灰线并提示"仍可试听"，而不是整页报错。
    """
    path = Path(str(path))
    if not path.is_file():
        raise ValueError('音频文件不存在：' + str(path))
    try:
        buckets = max(16, min(int(buckets or PEAK_BUCKETS), 4000))
    except (TypeError, ValueError):
        buckets = PEAK_BUCKETS
    try:
        rate, data = read_wave(path)
    except (wave.Error, EOFError) as error:
        return {'peaks': [], 'duration': 0.0, 'buckets': 0,
                'note': '这个音频不是 PCM WAV（%s），画不了波形，但仍可试听' % error}
    duration = round(len(data) / rate, 3) if rate else 0.0
    if not len(data):
        return {'peaks': [], 'duration': duration, 'buckets': 0, 'note': '音频是空的'}

    size = max(1, len(data) // buckets)
    count = len(data) // size
    frame = data[:count * size].reshape(count, size)
    low, high = frame.min(axis=1), frame.max(axis=1)
    # 归一化下限：极轻的录音别被放大成满屏噪声
    scale = max(float(np.max(np.abs(data))), 0.02)
    return {'peaks': [[round(float(a) / scale, 3), round(float(b) / scale, 3)]
                      for a, b in zip(low, high)],
            'duration': duration, 'buckets': count, 'note': ''}


def min_read_seconds(text) -> float:
    """一条字幕读得完的最短时间：按每秒最多 11 个字算，再给个 0.55 秒的保底。"""
    return max(MIN_CUE_HOLD, len(str(text or '').strip()) / MAX_READ_CPS)


def enforce_min_duration(cues, duration, passes: int = 4):
    """把被压得太短的字幕补到读得完，时间从相邻那条"富余"里挪。

    贴波形只认声音边沿，遇到连读会把一条压到零点几秒（实测 17 个字挤进
    0.77 秒）。字幕首尾相接，右边没有空隙可借，所以靠移动边界解决：
    邻居自己也读得完、还有富余，就把它的一部分让出来，总时长不变、不重叠。
    """
    result = [dict(cue) for cue in cues or []]
    count = len(result)
    if not count:
        return result
    for _ in range(max(1, passes)):
        changed = False
        for index in range(count):
            cue = result[index]
            start, end = float(cue['start']), float(cue['end'])
            deficit = min_read_seconds(cue.get('text')) - (end - start)
            if deficit <= 0.001:
                continue
            if index + 1 < count:
                following = result[index + 1]
                spare = ((float(following['end']) - float(following['start']))
                         - min_read_seconds(following.get('text')))
                give = min(deficit, spare)
                if give > 0.01:
                    cue['end'] = round(end + give, 3)
                    following['start'] = round(float(following['start']) + give, 3)
                    changed = True
                    continue
            if index > 0:
                previous = result[index - 1]
                spare = ((float(previous['end']) - float(previous['start']))
                         - min_read_seconds(previous.get('text')))
                give = min(deficit, spare)
                if give > 0.01:
                    cue['start'] = round(start - give, 3)
                    previous['end'] = round(start - give, 3)
                    changed = True
        if not changed:
            break
    return [cue for cue in result if cue['end'] > cue['start']]


def analyze(audio_path, text: str, gap_min: float = PAUSE_MIN,
            max_chars: int = MAX_CUE_CHARS, max_seconds: float = MAX_CUE_SECONDS,
            snap: bool = True):
    """返回 {'cues': [{text,start,end}], 'duration':秒, 'segments':n}。

    切几刀由标点决定（句末必切，逗号看长度），时长按字数比例分，
    再把内部边界吸附到检测到的停顿上（有停顿才吸）。
    """
    path = Path(str(audio_path))
    if not path.is_file():
        raise ValueError('音频文件不存在：' + str(audio_path))
    rate, data = read_wave(path)
    duration = round(len(data) / rate, 3)
    segments = speech_segments(path, gap_min)
    pauses = [(segments[i][1] + segments[i + 1][0]) / 2 for i in range(len(segments) - 1)]

    speech_start = segments[0][0] if segments else 0.0
    speech_end = segments[-1][1] if segments else duration
    span = max(speech_end - speech_start, 0.1)

    # 先按标点切，再按"每块至少一句像样的长度"合并
    pieces = split_text(text, 1) if not text.strip() else _pieces(text.strip())
    pieces = [piece for piece in pieces if piece.strip()]
    if not pieces:
        pieces = [text.strip() or '']
    # 太碎的并进前一块
    merged = []
    for piece in pieces:
        if merged and len(piece.strip()) < MIN_CUE_CHARS:
            merged[-1] += piece
        else:
            merged.append(piece)
    pieces = merged

    # 块太长就再切（按字数上限，兜底）
    final = []
    for piece in pieces:
        final.extend(_hard_split(piece, max_chars) if len(piece) > max_chars else [piece])
    pieces = final

    # 块比波形段多：说明这段话比文本"连"得多。
    # 日语 TTS 尤其明显——10 秒里可能只有一处 0.55 秒的停顿，切成 4 条就只能按字数硬分，
    # 结果切在词中间。这里逐级放宽停顿阈值，**找到刚好够分块的粒度就停**：
    # 再往下放宽会把词切开（实测 0.15 秒反而比 0.22 秒差）。
    if len(pieces) > len(segments) and gap_min > LOOSEST_GAP:
        for looser in LOOSER_GAPS:
            if looser >= gap_min:
                continue
            trial = speech_segments(path, looser)
            if len(trial) >= len(pieces):
                segments = trial
                gap_min = looser
                # 分段换了，停顿点和首尾都要跟着重算
                pauses = [(segments[i][1] + segments[i + 1][0]) / 2
                          for i in range(len(segments) - 1)]
                speech_start = segments[0][0] if segments else 0.0
                speech_end = segments[-1][1] if segments else duration
                span = max(speech_end - speech_start, 0.1)
                break

    # 时长：块数和语音段数一致时直接用语音段边界（最准）；否则按字数比例，再吸附停顿
    if len(pieces) == len(segments):
        spans = [(seg[0], seg[1]) for seg in segments]
    else:
        weights = [max(len(piece.strip()), 1) for piece in pieces]
        total_weight = sum(weights)
        edges = [speech_start]
        cursor = speech_start
        for weight in weights[:-1]:
            cursor += span * weight / total_weight
            snapped = next((point for point in pauses if abs(point - cursor) <= 0.4), None)
            edges.append(snapped if snapped is not None else cursor)
        edges.append(speech_end)
        spans = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
        # 长音频（口播，几十秒以上）没有 1:1 的语音段可对，按比例切容易碎成两秒一条；
        # 把太短的并进下一句，逼近人剪字幕的节奏（实测 EP03 平均 3.9 秒一条）。
        # 只对长音频生效：对话的单句（几秒钟）绝不动，否则整集字幕会从 63 条掉到 51 条。
        if duration >= LONG_AUDIO_SECONDS:
            index = 0
            while index < len(spans) - 1:
                if spans[index][1] - spans[index][0] < MIN_CUE_SECONDS:
                    pieces[index] = pieces[index].rstrip() + pieces[index + 1].lstrip()
                    spans[index] = (spans[index][0], spans[index + 1][1])
                    spans.pop(index + 1)
                    pieces.pop(index + 1)
                    continue
                index += 1

    cues = [{'text': piece.strip(), 'start': round(span_a, 3), 'end': round(span_b, 3)}
            for piece, (span_a, span_b) in zip(pieces, spans)]

    # 贴波形：把每条字幕的起止压到真正的"开口/收声"上（这一步是手感的关键）
    hugged = 0
    if snap:
        _, _, db = envelope(path)
        mask = speech_mask(db)
        snapped, hugged = snap_to_waveform([(cue['start'], cue['end']) for cue in cues], db, mask)
        for cue, (start, end) in zip(cues, snapped):
            cue['start'], cue['end'] = round(start, 3), round(end, 3)

    # 时间轴单调化：贴波形/按比例分摊在极短音频上会推出交叉边界
    # （两句话挤进 2 秒时实测出现过），剪映草稿构建不容忍片段重叠，出口统一钳制。
    for index in range(len(cues) - 1):
        if cues[index]['end'] > cues[index + 1]['start']:
            cues[index]['end'] = cues[index + 1]['start']
    cues = [cue for cue in cues if cue['end'] > cue['start']]

    # 贴波形偶尔会把一条压成零点几秒（实测 17 个字压进 0.77 秒，根本读不完）。
    # 按字数给个下限，不够就往后面借一点，借到的空间由下一条让出。
    cues = enforce_min_duration(cues, duration)

    return {'cues': cues, 'duration': duration, 'segments': len(segments),
            'pauses': len(pauses), 'hugged': hugged,
            # 前端拼"一条接一条"的字幕和标 SNAPPED/EST 要用：
            # segmentSpans = 本次最终采用的语音段（放宽停顿阈值之后的那版），
            # finePauses = ≥0.15 秒的停顿区间（边界落在里面或离它不到 0.25 秒就算贴上真停顿）。
            'segmentSpans': [[round(a, 3), round(b, 3)] for a, b in segments],
            'finePauses': fine_pauses(path)}


if __name__ == '__main__':
    import json
    import sys
    if len(sys.argv) < 2:
        raise SystemExit('用法：python forge_subtitle.py <音频路径> [文本]')
    sample = Path(sys.argv[1])
    line = sys.argv[2] if len(sys.argv) > 2 else ''
    print(json.dumps(analyze(sample, line), ensure_ascii=False, indent=2))
