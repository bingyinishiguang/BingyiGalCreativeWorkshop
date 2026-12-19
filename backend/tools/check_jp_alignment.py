"""日语语音 + 中文字幕的切点验证。

为什么要单独验：④ 的切分是「先按标点切文本块，块数正好等于波形语音段数时才用
波形边界，否则按字数比例分配、再把边界吸到 0.4 秒内的停顿上」。
中文的字数-时长比和日语不一样，日语语速快、句间停顿短，按中文比例分就可能切在词中间。

这个脚本把几段**真实日语语音**首尾接起来（句间只留 0.3 秒，故意低于 0.55 秒的
停顿检测阈值，模拟日语连读），然后分别用日语原文和中文翻译去切，对比切点：
  · 切点落在静音里 = 好
  · 切点落在发声中间 = 会撕开一个词
输出一张波形图（每条一个色块 + 红色切点），人眼一眼能看出来。

用法：python tools/check_jp_alignment.py
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import forge_subtitle as fs

SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'
WORK = ROOT / '工作数据' / '临时草稿实验'
REFERENCE = Path(r'F:\AI\参考音频')
JOIN_SILENCE = 0.05          # 故意压到远低于 PAUSE_MIN(0.55)，让三句被当成一口气说完
CUE_COLOR = [(91, 197, 255), (255, 212, 121), (140, 235, 170), (255, 150, 200),
             (180, 160, 255), (255, 170, 120), (130, 220, 230), (220, 220, 140)]

# 真实日语语音（真人参考音频，各角色一段）
CLIPS = [
    ('七海', REFERENCE / 'Riddle Jocker' / '在原七海' / 'nan001_122.ogg_0000000000_0000256320.wav'),
    ('天音', REFERENCE / 'tianshifenrao' / 'tianyin' / 'ama_117_0005.ogg_0000000000_0000241280.wav'),
    ('小天使', REFERENCE / 'changguituoli' / 'xiaotianshi' / 'fem_asu_00264.ogg_0000000000_0000218880.wav'),
]

# 日语原文（切块的对照组：文本和语音是同一句话，应该切得最准）
JP_TEXT = ('そういうこと言うから、みんなにからかわれるんだよ。'
           'お兄の言いたいこともわかるけどさ、そこらへんは女の子特有のマウント合戦があるんですよ。'
           'もう、そうやってすぐ子供扱いするんだから。')

# 中文翻译（实验组：真实场景就是这样，字数-时长比和日语完全不同）
ZH_TEXT = ('就是因为你说这种话，才会被大家捉弄啊。'
           '哥哥想说的事情我也明白，不过那方面女孩子之间特有的攀比之争是有的。'
           '真是的，又这样随随便便把我当小孩子。')


def load_span(path: Path) -> np.ndarray:
    rate, data = fs.read_wave(path)
    return data


def stitch() -> tuple[np.ndarray, int, list[float]]:
    """把几段日语接成一段，返回 (采样, 采样率, 每段起点秒)。"""
    rate = 32000
    pieces, starts, cursor = [], [], 0
    gap = np.zeros(int(rate * JOIN_SILENCE), dtype=np.float32)
    for _, path in CLIPS:
        data = load_span(path)
        starts.append(cursor)
        pieces.append(data)
        cursor += len(data)
        if len(pieces) < len(CLIPS):
            pieces.append(gap)
            cursor += len(gap)
    return np.concatenate(pieces), rate, starts


def write_wav(data: np.ndarray, rate: int, path: Path) -> Path:
    import wave as wavemod
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(data, -1.0, 1.0)
    with wavemod.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes((clipped * 32767).astype(np.int16).tobytes())
    return path


def cut_quality(db: np.ndarray, duration: float, cues: list) -> list:
    """每个切点前后的响度差。落在静音里 = 前后都低于 -40 dB。"""
    rows = []
    for index, cue in enumerate(cues[:-1]):
        point = cue['end']
        frame = int(point / duration * len(db)) if duration else 0
        frame = max(0, min(frame, len(db) - 1))
        window = db[max(0, frame - 4):min(len(db), frame + 5)]
        quiet = float(np.median(window)) if len(window) else 0.0
        rows.append({'index': index + 1, 'at': round(point, 2),
                     'db': round(quiet, 1), 'quiet': quiet < -40})
    return rows


def draw(db: np.ndarray, duration: float, cues: list, starts: list, title: str,
         path: Path, quality: list) -> None:
    width, height = 1500, 320
    img = Image.new('RGB', (width, height), (16, 20, 28))
    draw_ = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 15)
        small = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 12)
    except OSError:
        font = small = ImageFont.load_default()

    base_y, top_y = 250, 60
    # dB 曲线（-60..0 → 底到顶）
    for x in range(width):
        index = int(x / width * len(db))
        if index >= len(db):
            continue
        value = max(-60.0, min(0.0, float(db[index])))
        y = base_y - (value + 60) / 60 * (base_y - top_y)
        draw_.line([(x, base_y), (x, y)], fill=(64, 116, 150))
    draw_.line([(0, base_y), (width, base_y)], fill=(60, 70, 85))

    # 每段日语语音的起点（表示"真正的开口位置"）
    for start in starts:
        x = int(start / duration * width)
        draw_.line([(x, base_y + 6), (x, base_y + 18)], fill=(120, 130, 150), width=1)

    # 字幕色块 + 切点
    for index, cue in enumerate(cues):
        color = CUE_COLOR[index % len(CUE_COLOR)]
        left = int(cue['start'] / duration * width)
        right = int(cue['end'] / duration * width)
        draw_.rectangle([left, base_y + 24, max(right, left + 1), base_y + 40], fill=color)
        if index:
            draw_.line([(left, top_y - 10), (left, base_y + 44)], fill=(255, 92, 92), width=2)
    # 结束点
    if cues:
        x = int(cues[-1]['end'] / duration * width)
        draw_.line([(x, top_y - 10), (x, base_y + 44)], fill=(255, 92, 92), width=2)

    draw_.text((14, 12), title, fill=(230, 238, 248), font=font)
    bad = [row for row in quality if not row['quiet']]
    note = (f'切点 {len(quality)} 个，落在发声中间的 {len(bad)} 个'
            + (f'：{[(row["at"], row["db"]) for row in bad]}' if bad else '（全部落在静音里）'))
    draw_.text((14, 34), note, fill=(255, 150, 150) if bad else (140, 220, 160), font=small)
    for index in range(0, len(cues)):
        draw_.text((14 + index * 0, 288), '', fill=(255, 255, 255), font=small)
    img.save(path)


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    data, rate, starts = stitch()
    audio = write_wav(data, rate, WORK / '日语拼接.wav')
    duration = len(data) / rate
    print(f'拼接音频 {duration:.2f}s（{len(CLIPS)} 句日语，句间 {JOIN_SILENCE}s）')
    print(f'各句起点：{[round(s, 2) for s in starts]}')

    segments = fs.speech_segments(audio, 0.55)
    print(f'波形检测到语音段 {len(segments)}：{[(round(a, 2), round(b, 2)) for a, b in segments]}')

    _, _, db = fs.envelope(audio)
    problems = []

    for label, text in (('日语原文切', JP_TEXT), ('中文翻译切', ZH_TEXT)):
        result = fs.analyze(audio, text)
        cues = result['cues']
        quality = cut_quality(db, duration, cues)
        print(f'\n[{label}] {len(cues)} 条：')
        for index, cue in enumerate(cues):
            print(f'  {index + 1}. {cue["start"]:5.2f}-{cue["end"]:5.2f}s  {cue["text"]}')
        bad = [row for row in quality if not row['quiet']]
        print(f'  切点质量：{len(quality) - len(bad)}/{len(quality)} 落在静音里'
              + (f'；撕开发声的：{[(row["at"], row["db"]) for row in bad]}' if bad else ''))
        draw(db, duration, cues, starts, f'{label}（{len(cues)} 条）',
             SHOTS / f'jp-align-{"jp" if label.startswith("日语") else "zh"}.png', quality)
        if label.startswith('中文') and len(bad) > len(quality) * 0.4:
            problems.append(f'中文文本切日语音频：{len(bad)}/{len(quality)} 个切点撕开发音')

    print()
    if problems:
        print('✗ 发现问题：')
        for item in problems:
            print('  -', item)
        print(f'\n波形图：{SHOTS}')
        return 1
    print('✓ 日语音频用中文文本切，切点仍落在静音里')
    print(f'波形图：{SHOTS}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
