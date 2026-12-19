"""把《纸片人有话说》的节目目录解析成一份项目草稿。

一个成品集的结构（已由 EP01–EP05 实测）：

    EP05_欧尼，你喜欢被妹妹叫杂鱼吗？/
    ├── Material/
    │   ├── 视频脚本.txt      五部分：正文 / 旁白清单 / 天音清单 / 七海清单 / 注意事项
    │   ├── 中文字幕.txt      一行一条，含 ROUND 2! 这类画面字幕
    │   ├── 日语字幕.txt      与中文逐行对应
    │   ├── 剪映旁白.txt
    │   ├── 天音TTS/          EP05_001_天音.wav …
    │   └── 七海TTS/          EP05_002_七海.wav …
    └── ….mp4

正文里的写法是 `【说话人｜EP05_001_天音.wav】` + 台词，另外还有 `【画面字幕】`、
`【插入…使用游戏原声】`、`【画面静止…】` 这些没有配音的段。解析只认这几类标记，
认不出来的内容进 warnings，不猜。

注意：这里只做"读"，不改源目录里的任何文件（项目对素材是引用，不复制）。
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

MARKER = re.compile(r'^【(.+?)】\s*$')
SECTION = re.compile(r'^第[一二三四五六]部分')
AUDIO_FILE = re.compile(r'^(EP[\w\-]*\.wav)$', re.I)
AUDIO_IN_MARKER = re.compile(r'(.+?\.wav)$', re.I)
SPLIT_MARKER = re.compile(r'\s*[｜|]\s*')

# 没有配音的段，给一个占位时长，让时间轴不至于原地卡住（会标 estimated）
DEFAULT_BEAT_SECONDS = 1.2
GAP_SECONDS = 0.2


def _clean(line: str) -> str:
    return line.strip().lstrip('\ufeff')


def _read_text(path: Path) -> str:
    for encoding in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
        except OSError:
            return ''
    return ''


def _duration(path: Path):
    """WAV 头能读就读真实时长；读不了返回 None，绝不瞎猜。"""
    try:
        with wave.open(str(path), 'rb') as stream:
            frames, rate = stream.getnframes(), stream.getframerate()
            if frames <= 0 or rate <= 0:
                return None
            return round(frames / rate, 3)
    except (wave.Error, EOFError, OSError):
        return None


def _locate(material: Path, name: str):
    """按文件名在 Material 下找音频；同名多处时取最浅的一处。"""
    direct = material / name
    if direct.is_file():
        return direct
    hits = sorted(material.rglob(name), key=lambda p: (len(p.parts), str(p)))
    return hits[0] if hits else None


def _body_lines(lines: list[str]):
    """只取第一部分（视频正文），跳过其它部分。"""
    body, inside = [], False
    for line in lines:
        stripped = _clean(line)
        if SECTION.match(stripped):
            if '第一部分' in stripped:
                inside = True
                continue
            if inside:
                break
            continue
        if inside:
            body.append(line)
    return body if body else lines


def _blocks(body: list[str]):
    """按【】标记切块。"""
    blocks, current = [], None
    for line in body:
        stripped = _clean(line)
        if not stripped or set(stripped) <= {'='}:
            continue
        marker = MARKER.match(stripped)
        if marker:
            if current is not None:
                blocks.append(current)
            current = {'marker': marker.group(1).strip(), 'lines': []}
            continue
        if current is None:
            continue
        current['lines'].append(stripped)
    if current is not None:
        blocks.append(current)
    return blocks


def _to_row(block, material: Path, warnings: list[str]):
    marker = block['marker']
    parts = [part.strip() for part in SPLIT_MARKER.split(marker) if part.strip()]
    text = ' '.join(block['lines']).strip()
    head = parts[0] if parts else ''
    tail = parts[1] if len(parts) > 1 else ''

    audio_name = None
    if AUDIO_IN_MARKER.fullmatch(tail):
        audio_name = AUDIO_IN_MARKER.fullmatch(tail).group(1)
    elif AUDIO_IN_MARKER.fullmatch(head):
        audio_name = AUDIO_IN_MARKER.fullmatch(head).group(1)
        head = ''

    if audio_name:
        path = _locate(material, audio_name)
        if path is None:
            warnings.append(f'找不到音频：{audio_name}')
        speaker = head or '旁白'
        if speaker.startswith('开场'):
            speaker = speaker[2:].strip() or '旁白'   # 「开场旁白」就是一个说话人叫「旁白」
        return dict(kind='line', speaker=speaker, text=text,
                    audio=audio_name, audioPath=str(path) if path else '',
                    duration=_duration(path) if path else None, overlay='')

    if '画面字幕' in marker:
        return dict(kind='beat', speaker='', text='', audio=None, audioPath='',
                    duration=None, overlay=text)

    if '插入' in marker or '原声' in marker:
        return dict(kind='insert', speaker='', text=text, audio=None, audioPath='',
                    duration=None, overlay='', note=marker)

    return dict(kind='beat', speaker='', text=text, audio=None, audioPath='',
                duration=None, overlay='', note=marker)


def _japanese_map(lines: list[str]):
    """第二~四部分：wav 文件名 + 下一行日语台词。

    只取文件名后紧接着的第一个非空行——之前是把之后所有非空行一直累加，
    直到下一个 wav 文件名，结果每段最后一句都粘上了分隔线、下一部分的
    标题乃至注意事项（R7 冒烟抓到的：ja 尾巴上挂着「第四部分……」「第五部分……
    注意事项」）。日语台词在清单里就是一行一句，不跨行。
    """
    mapping, pending = {}, None
    for line in lines:
        stripped = _clean(line)
        match = AUDIO_FILE.match(stripped)
        if match:
            pending = match.group(1)
            mapping.setdefault(pending, '')
            continue
        if pending and stripped:
            mapping[pending] = stripped
            pending = None
    return {name: text for name, text in mapping.items() if text}


def _subtitle_lines(material: Path, name: str):
    path = material / name
    if not path.is_file():
        return [], ''
    lines = [_clean(line) for line in _read_text(path).splitlines()]
    return [line for line in lines if line], str(path)


def scan_episode(folder) -> dict:
    """解析一集目录，返回项目草稿（不改任何文件）。"""
    root = Path(str(folder)).expanduser()
    if not root.is_dir():
        raise ValueError('目录不存在：' + str(folder))
    material = root / 'Material' if (root / 'Material').is_dir() else root
    script = material / '视频脚本.txt'
    if not script.is_file():
        raise ValueError('这个目录里没有 Material/视频脚本.txt，不像是节目目录')

    lines = _read_text(script).splitlines()
    warnings = []
    rows = []
    for block in _blocks(_body_lines(lines)):
        rows.append(_to_row(block, material, warnings))

    if not rows:
        raise ValueError('脚本里没解析出任何段落，格式可能变了')

    japanese = _japanese_map(lines)
    for row in rows:
        if row.get('audio'):
            row['ja'] = japanese.get(row['audio'], '')

    roles, seen = [], set()
    for row in rows:
        name = row.get('speaker') or ''
        if row['kind'] != 'line' or not name or name in seen:
            continue
        seen.add(name)
        roles.append({'name': name, 'lines': sum(1 for item in rows
                                                 if item['kind'] == 'line' and item['speaker'] == name)})

    # 初版时间轴：按顺序累加真实时长；没有配音的段用占位时长并标 estimated
    clock, missing_audio = 0.0, 0
    for row in rows:
        seconds = row.get('duration')
        estimated = False
        if not seconds:
            seconds = DEFAULT_BEAT_SECONDS if row['kind'] == 'beat' else 0.0
            estimated = bool(seconds)
            if row['kind'] != 'beat':
                missing_audio += 1
        if not seconds:
            row['start'], row['end'], row['estimated'] = None, None, False
            continue
        start = round(clock, 2)
        end = round(clock + seconds, 2)
        row.update(start=start, end=end, estimated=estimated)
        clock = end + GAP_SECONDS

    zh, zh_path = _subtitle_lines(material, '中文字幕.txt')
    ja, ja_path = _subtitle_lines(material, '日语字幕.txt')
    if zh and ja and len(zh) != len(ja):
        warnings.append(f'中文字幕 {len(zh)} 行、日语字幕 {len(ja)} 行，行数对不上')
    narration, narration_path = _subtitle_lines(material, '剪映旁白.txt')

    spoken = [row for row in rows if row['kind'] == 'line' and row.get('duration')]
    title = next((_clean(line) for line in lines if _clean(line)), root.name)
    if missing_audio:
        warnings.append(f'{missing_audio} 个段落没音频（原声插入/缺文件），时间轴留空')

    return dict(
        title=title,
        name=title[:60] or root.name[:60],
        source=str(material),
        episode=root.name,
        roles=roles,
        rows=rows,
        subtitle=dict(zh=zh, ja=ja, narration=narration,
                      zhSource=zh_path, jaSource=ja_path, narrationSource=narration_path),
        warnings=warnings,
        totals=dict(rows=len(rows), lines=len(spoken), roles=len(roles),
                    cues=len(zh), seconds=round(clock, 2),
                    audioBytes=sum(Path(row['audioPath']).stat().st_size
                                   for row in spoken if row.get('audioPath'))),
    )
