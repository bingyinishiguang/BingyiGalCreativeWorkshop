"""口播的整段配音：几千字切成小块逐块生成，再拼成一条长音频。

为什么必须分段：`local_tts.generate` 有 1—1000 字的硬限制，而口播文案常常两三千字。
切块的优先顺序：段落 → 句号/问号/叹号 → 逗号 → 硬切，尽量别在词中间断。

拼接用标准库 `wave`，不依赖 ffmpeg；块与块之间插 60 毫秒静音，避免尾音被切掉。
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

CHUNK_LIMIT = 900          # 每块最多这么多字（留出余量给 1000 字上限）
# CPU 上一块 900 字要十几分钟、必然超时；按设备自动缩小块
CHUNK_LIMITS = {'gpu': 900, 'cpu': 120}
JOIN_SILENCE = 0.06        # 块之间插的静音（秒）
SENTENCE_END = '。！？!?…；;\n'
CLAUSE_END = '，、,：:'


def chunk_limit_for(device) -> int:
    name = str(device or '').strip().lower()
    if name in ('gpu', 'cuda'):
        return CHUNK_LIMITS['gpu']
    return CHUNK_LIMITS.get(name, CHUNK_LIMIT)


def estimate_seconds(text_length: int, device) -> float:
    """粗估生成耗时（实测 GPU ~3.8 字/秒、CPU ~0.5 字/秒），用来在界面上提醒。"""
    rate = 0.5 if str(device or '').strip().lower() == 'cpu' else 3.8
    return round(text_length / rate, 1)


def split_text(text: str, limit: int = CHUNK_LIMIT):
    """把长文案切成不超过 limit 字的块，尽量落在句末标点上。"""
    text = (text or '').strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    # 先按段落切开，段落仍然太长再按句子切
    pieces = []
    for paragraph in re.split(r'\n+', text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= limit:
            pieces.append(paragraph)
            continue
        buffer = ''
        for sentence in re.split(r'(?<=[%s])' % re.escape(SENTENCE_END), paragraph):
            if not sentence:
                continue
            if len(buffer) + len(sentence) <= limit:
                buffer += sentence
                continue
            if buffer:
                pieces.append(buffer)
            buffer = sentence
            # 单句就超长 → 按逗号继续切，最后只能硬切
            while len(buffer) > limit:
                cut = max((buffer.rfind(ch, 0, limit) for ch in CLAUSE_END), default=-1)
                if cut < limit // 2:
                    cut = limit
                pieces.append(buffer[:cut])
                buffer = buffer[cut:]
        if buffer:
            pieces.append(buffer)
    return [piece for piece in pieces if piece.strip()]


def _wav_params(path: Path):
    with wave.open(str(path), 'rb') as stream:
        return (stream.getnchannels(), stream.getsampwidth(), stream.getframerate())


def stitch(wav_files, output, silence=JOIN_SILENCE):
    """把多段 wav 拼成一条；参数不一致会明确报错，不静默出怪声。"""
    files = [Path(str(item)) for item in wav_files]
    if not files:
        raise ValueError('没有可拼接的音频')
    for item in files:
        if not item.is_file():
            raise ValueError(f'音频不存在：{item}')
    params = _wav_params(files[0])
    for item in files[1:]:
        if _wav_params(item) != params:
            raise ValueError(f'音频参数不一致，无法直接拼接：{item.name}')
    channels, width, rate = params
    gap = b'\x00' * int(rate * silence) * channels * width
    output = Path(str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), 'wb') as target:
        target.setnchannels(channels)
        target.setsampwidth(width)
        target.setframerate(rate)
        for index, item in enumerate(files):
            with wave.open(str(item), 'rb') as source:
                target.writeframes(source.readframes(source.getnframes()))
            if index != len(files) - 1:
                target.writeframes(gap)
    return {'path': str(output), 'duration': round(duration_of(output), 3),
            'chunks': len(files), 'sampleRate': rate}


def duration_of(path) -> float:
    with wave.open(str(path), 'rb') as stream:
        rate = stream.getframerate()
        return stream.getnframes() / rate if rate else 0.0


def synthesize_whole(text: str, generate, output, limit: int = None,
                     silence: float = JOIN_SILENCE, workdir=None, device=None):
    """分段生成再拼接。

    generate(chunk_text, index, chunk_dir) -> wav 路径（由调用方决定怎么调 TTS）
    limit 不给就按设备自动定（GPU 900 字、CPU 260 字）。
    """
    limit = limit or chunk_limit_for(device)
    chunks = split_text(text, limit)
    if not chunks:
        raise ValueError('文案是空的')
    base = Path(str(workdir or Path(str(output)).parent / 'chunks'))
    base.mkdir(parents=True, exist_ok=True)
    produced = []
    for index, chunk in enumerate(chunks):
        path = generate(chunk, index, base)
        produced.append(path)
    result = stitch(produced, output, silence)
    result['textLength'] = len(text)
    result['chunkLengths'] = [len(chunk) for chunk in chunks]
    result['device'] = device or ''
    return result


if __name__ == '__main__':
    sample = '欧尼酱，我给未来可能不再玩 Galgame 的你，写了一封信。' * 60
    chunks = split_text(sample)
    print('文案字数:', len(sample), '| 切成', len(chunks), '块 | 最长', max(len(c) for c in chunks))
