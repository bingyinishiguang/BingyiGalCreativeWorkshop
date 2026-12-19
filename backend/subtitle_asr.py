"""本地中文语音识别（字幕对齐页专用）。

设计约束：
- 音频已经在字幕页修过音，这里只按 16 kHz 单声道解码，时间轴从 0 开始。
- 有原稿时优先“ASR 锚定”：识别字级时间戳，再用 difflib 对回原稿，
  这样 TTS 把数字读成汉字、英文按发音读，也不会让整句时间轴崩掉。
- 没原稿时直接返回 ASR 草稿字幕；识别结果允许用户逐条改。
- faster-whisper 是可选依赖；模型按 large-v3-turbo > medium > small 自动找，
  找不到时给出可执行的安装提示，不静默退回比例估计。
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

import numpy as np

MODEL_NAMES = (
    'faster-whisper-large-v3-turbo',
    'faster-whisper-medium',
    'faster-whisper-small',
)
SAMPLE_RATE = 16000
MAX_CUE_SECONDS = 5.0
MAX_CUE_CHARS = 24
MIN_CUE_SECONDS = 0.7
DEFAULT_PROMPT = '以下是普通话讲故事旁白，请输出简体中文，保留标点。'

# 中文标点（含英文半角），只用于切分，不参与对齐。
PUNCT = '，。！？；、：,.!?;:\n\r\t '
_CLAUSE_RE = re.compile(r'[^，。！？；、：,.!?;:\n\r]+[，。！？；、：,.!?;:\n\r]*')
_CJK = r'\u3400-\u9fff'

_MODEL_CACHE = {}


class ASRError(RuntimeError):
    """识别链路可读的失败原因（前端直接显示）。"""


def find_model(root) -> Path:
    """在 SubtitleAlign/models 下按优先级找可用的 CTranslate2 模型。"""
    base = Path(root)
    if (base / 'model.bin').is_file():
        return base
    models = base / 'models'
    for name in MODEL_NAMES:
        candidate = models / name
        if (candidate / 'model.bin').is_file():
            return candidate
    tried = '、'.join(str(models / name) for name in MODEL_NAMES)
    raise ASRError(
        '中文识别模型未安装。请把 faster-whisper 模型放到 '
        f'{models}（试过：{tried}）'
    )


def decode_audio(path) -> np.ndarray:
    """用 PyAV 解码成 16 kHz 单声道 float32；不依赖 faster-whisper 的 av 版本。"""
    import av

    source = Path(path)
    if not source.is_file():
        raise ASRError('音频文件不存在：' + str(source))
    try:
        with av.open(str(source)) as container:
            stream = container.streams.audio[0]
            resampler = av.AudioResampler(
                format='s16', layout='mono', rate=SAMPLE_RATE)
            frames = []
            for frame in container.decode(stream):
                frames.extend(resampler.resample(frame) or [])
    except Exception as exc:
        raise ASRError('读不了这段音频：' + str(exc)) from exc
    if not frames:
        raise ASRError('这段音频里没有解码出声音')
    samples = np.concatenate(
        [frame.to_ndarray().reshape(-1) for frame in frames])
    return samples.astype(np.float32) / 32768.0


def clean_text(text: str) -> str:
    """Whisper 常在汉字之间塞空格；去掉汉字/中文标点旁的空格，保留英文词间空格。"""
    text = re.sub(r'\s+', ' ', (text or '')).strip()
    text = re.sub(r'\s*([，。！？；、：])\s*', r'\1', text)
    text = re.sub(rf'(?<=[{_CJK}])\s+(?=[{_CJK}])', '', text)
    return text


def _speech_chars(text: str) -> str:
    return ''.join(ch for ch in (text or '') if ch not in PUNCT)


def _split_pieces(text: str) -> list:
    """按标点切句，标点跟着前一段；连续标点不会切出空段。"""
    out, buf = [], ''
    for ch in text or '':
        buf += ch
        if ch in PUNCT:
            if _speech_chars(buf):
                out.append(buf.strip())
            buf = ''
    if _speech_chars(buf):
        out.append(buf.strip())
    return out or ([text.strip()] if text and text.strip() else [])


def _chunk_long(piece: str, limit: int = MAX_CUE_CHARS) -> list:
    """没标点的长句按字数切，尽量在引号/括号外切。"""
    if len(_speech_chars(piece)) <= limit:
        return [piece]
    out, buf, count = [], '', 0
    for ch in piece:
        buf += ch
        if ch not in PUNCT:
            count += 1
        if count >= limit and ch not in '“”「」『』（）()':
            out.append(buf)
            buf, count = '', 0
    if buf:
        out.append(buf)
    return out


def cues_from_segments(segments, total: float) -> list:
    """把 Whisper 段落切成 <=5s / <=24字的字幕 cue，按字数比例分时间。"""
    cues = []
    total = max(float(total or 0), 0.0)
    for seg in segments:
        text = clean_text(seg.get('text') or '')
        if not _speech_chars(text):
            continue
        start = max(0.0, float(seg.get('start') or 0.0))
        end = min(total, float(seg.get('end') or 0.0)) if total else float(seg.get('end') or 0.0)
        if end <= start:
            continue
        pieces = [p for piece in _split_pieces(text) for p in _chunk_long(piece)]
        weights = [max(1, len(_speech_chars(p))) for p in pieces]
        span = end - start
        cursor = start
        for index, (piece, weight) in enumerate(zip(pieces, weights)):
            if index == len(pieces) - 1:
                piece_end = end
            else:
                piece_end = cursor + span * weight / sum(weights)
            piece_end = max(cursor + 0.05, min(end, piece_end))
            cues.append({'start': round(cursor, 3), 'end': round(piece_end, 3),
                         'text': piece.strip(), 'conf': 'ASR'})
            cursor = piece_end
    return _close_gaps(_merge_short(cues), total)


def _join_text(left: str, right: str) -> str:
    left, right = (left or '').strip(), (right or '').strip()
    if not left:
        return right
    if not right:
        return left
    if left[-1] in PUNCT:
        return left + right
    return left + '，' + right


def _merge_short(cues):
    """4字以内的碎片并进邻居，避免字幕闪一下就过。"""
    if not cues:
        return cues
    out = [dict(cues[0])]
    for cue in cues[1:]:
        prev = out[-1]
        gap = cue['start'] - prev['end']
        if (prev['end'] - prev['start'] < 0.9
                and len(_speech_chars(prev['text'])) <= 8
                and gap <= 0.25):
            prev['end'] = cue['end']
            prev['text'] = _join_text(prev['text'], cue['text'])
            continue
        out.append(dict(cue))
    # 尾巴同样处理：最后一条太短就并回上一条。
    if (len(out) >= 2 and out[-1]['end'] - out[-1]['start'] < 0.9
            and len(_speech_chars(out[-1]['text'])) <= 8
            and out[-1]['start'] - out[-2]['end'] <= 0.25):
        out[-2]['end'] = out[-1]['end']
        out[-2]['text'] = _join_text(out[-2]['text'], out[-1]['text'])
        out.pop()
    return out


def _close_gaps(cues, total: float):
    """字幕轴首尾贴住 0/总时长，中间不留空档：停顿期间字幕继续显示。"""
    if not cues:
        return cues
    cues[0]['start'] = 0.0
    for index in range(1, len(cues)):
        cues[index]['start'] = cues[index - 1]['end']
    if total and cues[-1]['end'] < total:
        cues[-1]['end'] = round(float(total), 3)
    return cues


def _load_model(model_dir: Path, device='auto', compute_type=''):
    from faster_whisper import WhisperModel

    attempts = []
    if device == 'auto':
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                attempts.append(('cuda', compute_type or 'float16'))
        except Exception:
            pass
        attempts.append(('cpu', compute_type or 'int8'))
    else:
        attempts.append((device, compute_type or ('float16' if device == 'cuda' else 'int8')))

    last = None
    for dev, ctype in attempts:
        key = (str(model_dir), dev, ctype)
        if key in _MODEL_CACHE:
            return _MODEL_CACHE[key], dev, ctype
        try:
            model = WhisperModel(str(model_dir), device=dev, compute_type=ctype,
                                 local_files_only=True)
            _MODEL_CACHE[key] = model
            return model, dev, ctype
        except Exception as exc:
            last = exc
    raise ASRError(f'中文识别模型加载失败：{last}')


def recognize(audio_path, root, device='auto', compute_type='', model_path='') -> dict:
    """识别一段中文配音，返回 {'cues','text','duration','device','computeType'}。

    cues 是给字幕展示用的：短句合并过、首尾贴住 0/总时长，方便直接铺字幕轨。
    segments 是未经改动的语音句：起止就是说话的真时间，段边界只能认这一份，
    拿 cues 判断段落会把停顿算进上一条，切出半句。
    """
    model_dir = Path(model_path) if str(model_path or '').strip() else find_model(root)
    model, dev, ctype = _load_model(model_dir, device=device, compute_type=compute_type)
    audio = decode_audio(audio_path)
    duration = len(audio) / SAMPLE_RATE
    try:
        def _run_transcribe(use_vad: bool):
            kwargs = {
                'language': 'zh',
                'task': 'transcribe',
                'beam_size': 5,
                'best_of': 5,
                'temperature': 0.0,
                'vad_filter': use_vad,
                'word_timestamps': True,
                'condition_on_previous_text': False,
                'initial_prompt': DEFAULT_PROMPT,
            }
            if use_vad:
                kwargs['vad_parameters'] = {'min_silence_duration_ms': 350}
            segs, inf = model.transcribe(audio, **kwargs)
            return list(segs), inf

        try:
            segments, info = _run_transcribe(True)
        except Exception as vad_exc:
            #打包漏掉silero_vad.onnx时自动降级关闭VAD重试,避免直接报错
            msg = str(vad_exc)
            if 'NO_SUCHFILE' in msg or 'ONNXRuntimeError' in msg or 'silero_vad' in msg:
                segments, info = _run_transcribe(False)
            else:
                raise
        rows = []
        for seg in segments:
            text = clean_text(seg.text)
            if not _speech_chars(text):
                continue
            # 静音段/低置信度的机器幻觉直接丢掉；短片段尤其容易编出“点赞订阅”。
            no_speech = float(getattr(seg, 'no_speech_prob', 0) or 0)
            logprob = float(getattr(seg, 'avg_logprob', 0) or 0)
            if no_speech > 0.75 and logprob < -1.2:
                continue
            rows.append({'start': float(seg.start), 'end': float(seg.end),
                         'text': text})
    except Exception as exc:
        msg = str(exc)
        if 'NO_SUCHFILE' in msg or 'ONNXRuntimeError' in msg:
            raise ASRError('本地语音识别组件文件缺失，重装软件后再试') from exc
        raise ASRError('中文识别失败：' + msg) from exc
    if not rows:
        raise ASRError('没识别到中文台词：这段音频可能没人声，或音量太小')
    cues = cues_from_segments(rows, duration)
    if not cues:
        raise ASRError('没切出中文字幕')
    text = ''.join(c['text'] for c in cues)
    return {
        'cues': cues,
        'segments': [{'start': round(float(row['start']), 3),
                      'end': round(float(row['end']), 3),
                      'text': row['text']} for row in rows],
        'text': text,
        'duration': round(duration, 3),
        'model': model_dir.name,
        'device': dev,
        'computeType': ctype,
        'language': getattr(info, 'language', 'zh'),
    }


def _asr_log(message: str) -> None:
    if 'pytest' in __import__('sys').modules:
        return
    try:
        from datetime import datetime
        import app_paths
        log_path = app_paths.resolve_data_dir() / app_paths.STARTUP_LOG_NAME
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open('a', encoding='utf-8') as fh:
            fh.write(f'[asr-ja {datetime.now():%Y-%m-%d %H:%M:%S}] {message}\n')
    except Exception:
        pass


def recognize_ja_clause_times(audio_path, jp_clauses, root, device='auto', compute_type=''):
    #复用已缓存的faster-whisper做日文词级时间戳,模型缺失或失败则返回None回退比例估计
    if not jp_clauses:
        return None
    try:
        model_dir = find_model(root)
    except Exception as exc:
        _asr_log(f'skip: model missing ({exc})')
        return None
    try:
        model, _dev, _ctype = _load_model(model_dir, device=device, compute_type=compute_type)
        audio = decode_audio(audio_path)
        duration = len(audio) / SAMPLE_RATE
        if duration <= 0:
            _asr_log('skip: audio duration <= 0')
            return None

        def _run(use_vad: bool):
            kwargs = {
                'language': 'ja',
                'task': 'transcribe',
                'beam_size': 3,
                'temperature': 0.0,
                'vad_filter': use_vad,
                'word_timestamps': True,
                'condition_on_previous_text': False,
            }
            if use_vad:
                kwargs['vad_parameters'] = {'min_silence_duration_ms': 250}
            segs, _inf = model.transcribe(audio, **kwargs)
            return list(segs)

        try:
            segments = _run(True)
        except Exception as vad_exc:
            msg = str(vad_exc)
            if 'NO_SUCHFILE' in msg or 'ONNXRuntimeError' in msg or 'silero_vad' in msg:
                segments = _run(False)
            else:
                return None

        timeline = []
        for seg in segments:
            words = getattr(seg, 'words', None) or []
            for word in words:
                text = _speech_chars(getattr(word, 'word', '') or '')
                if not text:
                    continue
                ws = max(0.0, float(getattr(word, 'start', 0.0) or 0.0))
                we = min(duration, max(ws + 0.02, float(getattr(word, 'end', ws) or ws)))
                step = (we - ws) / len(text)
                for idx in range(len(text)):
                    timeline.append((ws + idx * step, ws + (idx + 1) * step))
        if len(timeline) < max(2, len(jp_clauses)):
            _asr_log(f'fallback: timeline chars={len(timeline)} < clauses={len(jp_clauses)}')
            return None
        weights = [max(1, len(_speech_chars(c))) for c in jp_clauses]
        total_w = sum(weights)
        spans = []
        cursor = 0
        for i, w in enumerate(weights):
            next_c = len(timeline) if i == len(weights) - 1 else min(
                len(timeline) - (len(weights) - 1 - i),
                max(cursor + 1, round(sum(weights[:i + 1]) * len(timeline) / total_w)))
            start = 0.0 if i == 0 else spans[-1]['end']
            speech_end = timeline[next_c - 1][1]
            end = duration if i == len(weights) - 1 else max(speech_end, timeline[next_c][0])
            spans.append({'start': round(start, 3), 'end': round(end, 3),
                          'speech_end': round(speech_end, 3), 'conf': 'MFA'})
            cursor = next_c
        _asr_log(f'hit: model={model_dir.name} chars={len(timeline)} clauses={len(spans)} dur={duration:.2f}s')
        return spans
    except Exception as exc:
        _asr_log(f'error: {exc}')
        return None


def _char_timeline(cues, total):
    """把 ASR cue 展开成 (字, 起, 止) 序列；标点不占时间。"""
    out = []
    for cue in cues:
        chars = [ch for ch in (cue.get('text') or '') if ch not in PUNCT]
        if not chars:
            continue
        start, end = float(cue['start']), float(cue['end'])
        step = max(0.02, (end - start) / len(chars))
        for index, ch in enumerate(chars):
            out.append((ch, start + index * step,
                        min(end, start + (index + 1) * step)))
    return out


def _clause_texts(text):
    """按中文标点切原稿，返回 [(片段, 片段首个有效字下标, 末字下标+1)]。"""
    normalized = re.sub(r'\r\n?', '\n', text or '')
    clauses, pos = [], 0
    for match in _CLAUSE_RE.finditer(normalized):
        piece = match.group(0)
        raw = piece
        if not _speech_chars(raw):
            pos += len(raw)
            continue
        local = [i for i, ch in enumerate(raw) if ch not in PUNCT]
        clauses.append((piece.strip(), pos + local[0], pos + local[-1] + 1))
        pos += len(raw)
    return clauses


def _map_char_times(asr_chars, target_chars, timeline, total):
    """原稿每个有效字 → (起, 止)：equal 段直接搬时间，增删段按两侧区间插值。"""
    times = [None] * len(target_chars)
    matcher = difflib.SequenceMatcher(None, asr_chars, target_chars, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal' and i2 - i1 == j2 - j1:
            for offset in range(j2 - j1):
                times[j1 + offset] = (timeline[i1 + offset][1],
                                      timeline[i1 + offset][2])
            continue
        if i1 < len(timeline):
            t0 = timeline[i1][1]
        elif timeline:
            t0 = timeline[-1][2]
        else:
            t0 = 0.0
        if i2 > i1:
            t1 = timeline[i2 - 1][2]
        elif i2 < len(timeline):
            t1 = timeline[i2][1]
        elif timeline:
            t1 = timeline[-1][2]
        else:
            t1 = total
        if j2 > j1:
            span = max(0.02, t1 - t0)
            step = span / (j2 - j1)
            for offset in range(j2 - j1):
                times[j1 + offset] = (t0 + offset * step,
                                      t0 + (offset + 1) * step)
    # 极端情况下补洞：按总时长平均铺开。
    fallback = max(0.02, float(total or 0) / max(1, len(target_chars)))
    for index, value in enumerate(times):
        if value is None:
            previous = times[index - 1][1] if index and times[index - 1] else 0.0
            times[index] = (previous, min(float(total or previous + fallback),
                                         previous + fallback))
    return times, matcher


def align_known_text(text: str, asr_cues, total: float) -> dict:
    """用 ASR 字级时间戳给已有原稿打轴（ASR 锚定，抗 TTS 改读法）。

    返回 {'cues','match','issues'}；对齐质量太差时抛 ASRError，由调用方回退 ASR 草稿。
    """
    import subtitle_align2 as sa

    target = sa.normalize_cn_punctuation(text or '')
    target_chars = [ch for ch in target if ch not in PUNCT]
    if not target_chars:
        raise ASRError('中文原稿是空的，没法对齐')
    timeline = _char_timeline(asr_cues, total)
    if not timeline:
        raise ASRError('ASR 没有可用时间戳')
    times, matcher = _map_char_times([item[0] for item in timeline], target_chars,
                                     timeline, total)

    clauses = _clause_texts(target)
    if not clauses:
        raise ASRError('中文原稿没有可对齐的字')
    clause_times = []
    for piece, first, last in clauses:
        start = times[max(0, min(first, len(times) - 1))][0]
        end = times[max(0, min(last - 1, len(times) - 1))][1]
        if end <= start:
            end = start + 0.05
        clause_times.append((start, end))
    ranges = sa.group(clause_times, [c[0] for c in clauses])
    cues = []
    for first, last in ranges:
        start = clause_times[first][0]
        end = clause_times[last - 1][1]
        body = ''.join(c[0] for c in clauses[first:last])
        body = sa.strip_cue_tail(body)
        if not _speech_chars(body):
            continue
        cues.append({'start': round(start, 3), 'end': round(end, 3),
                     'text': body, 'conf': 'ASR'})
    if not cues:
        raise ASRError('对齐后没有生成字幕')
    cues = _close_gaps(_merge_short(cues), float(total or cues[-1]['end']))
    match = sum(max(0, i2 - i1) for tag, i1, i2, _, _ in matcher.get_opcodes()
                if tag == 'equal') / max(1, len(target_chars))
    if match < 0.45:
        raise ASRError(f'识别文本和原稿差太多（匹配{match:.0%}），先按原稿检查识别结果')
    issues = sa.verify(cues, target, float(total or cues[-1]['end']))
    return {'cues': cues, 'match': round(match, 3), 'issues': issues}


def _paragraph_edges(times, spans, segments, total: float, snap=0.45, min_gap=0.6):
    """每段末字的结束时间吸附到最近的语音句边界，得到段与段的分界。

    段与段之间至少留 min_gap：稿子里有配音没念的句子（比如开头的标题行），
    字级时间会把它压成零点几秒，画面和字幕一闪就没了。
    """
    stops = [0.0, float(total or 0)]
    for seg in segments or []:
        start = float(seg.get('start') or 0)
        end = float(seg.get('end') or 0)
        if end > start:
            stops.extend([start, end])
    edges = [0.0]
    for first, last in spans[:-1]:
        value = times[max(first, last - 1)][1]
        near = [stop for stop in stops if abs(stop - value) <= snap]
        chosen = min(near, key=lambda stop: abs(stop - value)) if near else value
        edges.append(max(chosen, edges[-1] + 0.2))
    edges.append(max(float(total or 0), edges[-1] + 0.2))
    raw = list(edges)
    # 反向收一遍，免得最后一段被前面挤成负数
    for index in range(len(edges) - 2, 0, -1):
        edges[index] = min(edges[index], edges[index + 1] - min_gap)
    for index in range(1, len(edges) - 1):
        edges[index] = max(edges[index], edges[index - 1] + min_gap)
    edges[-1] = max(edges[-1], edges[-2] + 0.05)
    return edges, raw


def _hold_inside(cues, left, right, min_hold):
    """段内字幕：相邻条贴住，单条不足 min_hold 就向后面的空隙借，不越过段界。"""
    if not cues:
        return cues
    for index, cue in enumerate(cues):
        following = cues[index + 1]['start'] if index + 1 < len(cues) else right
        if following > cue['end']:
            cue['end'] = following
    for index, cue in enumerate(cues):
        if cue['end'] - cue['start'] >= min_hold - 0.001:
            continue
        limit = cues[index + 1]['start'] if index + 1 < len(cues) else right
        cue['start'] = max(left, min(cue['start'], cue['end'] - min_hold))
        cue['end'] = min(limit, max(cue['end'], cue['start'] + min_hold))
    return cues


def _cap_cue_chars(cues, cap: int = 18):
    """一条字幕最多 cap 个字：超了就在标点处再切一刀，时间按字数分。"""
    out = []
    for cue in cues:
        body = str(cue.get('text') or '')
        pieces = [p for p in _split_pieces(body) if _speech_chars(p)]
        if len(_speech_chars(body)) <= cap or len(pieces) < 2:
            out.append(cue)
            continue
        groups, buf = [], ''
        for piece in pieces:
            if buf and len(_speech_chars(buf + piece)) > cap:
                groups.append(buf)
                buf = piece
            else:
                buf += piece
        if _speech_chars(buf):
            groups.append(buf)
        if len(groups) < 2:
            out.append(cue)
            continue
        weights = [max(1, len(_speech_chars(group))) for group in groups]
        span = max(0.05, cue['end'] - cue['start'])
        cursor = cue['start']
        for index, (group, weight) in enumerate(zip(groups, weights)):
            end = cue['end'] if index == len(groups) - 1 else cursor + span * weight / sum(weights)
            out.append({'start': round(cursor, 3), 'end': round(max(cursor + 0.05, end), 3),
                        'text': group.strip()})
            cursor = end
    return out


def align_paragraphs(texts, segments, total: float,
                     min_hold: float = 0.55, max_cps: float = 11.0) -> dict:
    """整篇配音 + 拆好的段落 → 每段绝对起止 + 段内字幕，文字仍用原稿。

    segments 必须是 recognize 给的原始句时间（未做首尾闭合）。段边界吸附到
    真语音的句与句之间，吸不到才用字级时间，绝不按字数比例硬分——连读处
    按比例切会把下一句切掉半截，字幕就只剩零点几秒。
    """
    import subtitle_align2 as sa

    total = float(total or 0)
    cleaned = []
    for index, text in enumerate(texts or [], start=1):
        value = sa.normalize_cn_punctuation(str(text or '').strip())
        if not _speech_chars(value):
            raise ASRError(f'第{index}段没有文字')
        cleaned.append(value)
    if not cleaned:
        raise ASRError('请先拆出故事段落')
    timeline = _char_timeline(segments, total)
    if not timeline:
        raise ASRError('ASR 没有可用时间戳')

    target_chars, spans = [], []
    for text in cleaned:
        first = len(target_chars)
        target_chars.extend(ch for ch in text if ch not in PUNCT)
        spans.append((first, len(target_chars)))
    times, _matcher = _map_char_times([item[0] for item in timeline], target_chars,
                                      timeline, total)
    # 段太多、总时长不够时按比例缩一点，保证每段至少看得见
    min_gap = min_hold if total >= len(cleaned) * min_hold else max(0.2, total / max(1, len(cleaned)) * 0.8)
    edges, raw_edges = _paragraph_edges(times, spans, segments, total, min_gap=min_gap)

    rows, issues = [], []
    for index, (text, (first, _last)) in enumerate(zip(cleaned, spans)):
        clause_times, clause_texts, cursor = [], [], 0
        for piece, _a, _b in _clause_texts(text):
            count = len(_speech_chars(piece))
            if not count:
                continue
            left = times[min(first + cursor, len(times) - 1)][0]
            right = times[min(first + cursor + count - 1, len(times) - 1)][1]
            if right <= left:
                right = left + 0.05
            clause_times.append((left, right))
            clause_texts.append(piece)
            cursor += count
        cues = []
        for cue_first, cue_last in sa.group(clause_times, clause_texts):
            body = sa.strip_cue_tail(''.join(clause_texts[cue_first:cue_last]))
            if not _speech_chars(body):
                continue
            cues.append({'start': clause_times[cue_first][0],
                         'end': clause_times[cue_last - 1][1], 'text': body})
        left, right = edges[index], edges[index + 1]
        capped = _cap_cue_chars([dict(cue) for cue in cues])
        cues = _hold_inside(_merge_short(capped), left, right, min_hold)
        # 切分可能把逗号留在一条字幕的末尾；成片字幕句尾只留问号感叹号，
        # 逗号句号分号一律去掉（和 subtitle_align2.strip_cue_tail 同一套规则）。
        for cue in cues:
            trimmed = sa.strip_cue_tail(cue['text'])
            if _speech_chars(trimmed):
                cue['text'] = trimmed
        span = max(0.01, right - left)
        for cue in cues:
            length = len(_speech_chars(cue['text']))
            if length / max(0.01, cue['end'] - cue['start']) > max_cps:
                issues.append({'code': 'speed', 'severity': 'warning',
                               'message': f'第{index + 1}段「{cue["text"][:12]}」念得偏快',
                               'cue': None})
        if not cues:
            raise ASRError(f'第{index + 1}段没对齐出字幕')
        rows.append({
            'text': text,
            'start': round(left, 3),
            'end': round(right, 3),
            'duration': round(span, 3),
            'cues': [{'start': round(max(0.0, min(span, cue['start'] - left)), 3),
                      'end': round(max(0.0, min(span, cue['end'] - left)), 3),
                      'text': cue['text']} for cue in cues],
            'issues': [],
        })
        # 原始跨度短到不够放一句话，说明这段配音里没念到（常见于稿子开头的标题行）
        if raw_edges[index + 1] - raw_edges[index] < min_gap - 0.01 and len(_speech_chars(text)) >= 8:
            issues.append({'code': 'missing', 'severity': 'warning',
                           'message': f'第{index + 1}段在配音里没找到，像是稿子里多写的，删掉它的时长会更准',
                           'cue': None})
    return {'rows': rows, 'duration': round(total, 3), 'edges': [round(e, 3) for e in edges],
            'issues': issues}

