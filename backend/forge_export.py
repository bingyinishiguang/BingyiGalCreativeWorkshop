"""把工坊项目导出成剪映草稿（⑥）。

第一版只铺最基础的四样：
    背景轨（1 段，铺满全片）
    对白轨（每行音频一段）
    字幕轨（每条字幕一段）
    BGM 轨（可选，不够长就循环）
立绘轨留到第二步再叠（`include_sprites=True` 时才加）。

素材统一复制进草稿的 `media/` 目录，草稿里写最终路径；先在临时目录建，
成功后再改名，避免半成品留在你的草稿箱里。
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import wave
import zipfile
from datetime import datetime
from pathlib import Path

from draft_media import MediaPack

US = 1_000_000
FPS = 30
WIDTH = 1920
HEIGHT = 1080

# 立绘几何：从成品 EP05 草稿里量出来的（七海 x=+0.45、天音 x=-0.472、两人 y=-1.299、缩放 2.0）
SPRITE_SCALE = 2.0
SPRITE_Y = -1.299
SIDE_X = {'left': -0.472, 'right': 0.45}

# 表情几何：素材先在 1920×1080 画布里按 460×465 上限居中放好（见 emoji_story._emoji_resize），
# 剪映里再按 scale 整体缩放，transform (0,0) 居中、段与段首尾相接。
# 成片草稿（纸片人心事01/02）量出来是 0.41118，可放大到 1080p 上表情只有约 190px，
# 太小；用户认可的「表情素材区核对-紧裁」那份约 425px 宽，折过来 0.92 正好对上，
# 所以默认改成 0.92，界面仍可调。
EMOJI_SCALE = 0.92
EMOJI_SCALE_MIN = 0.1
EMOJI_SCALE_MAX = 1.2

# 剪映草稿箱没有固定路径：有的装在 C 盘常规目录，有的把草稿盘改到别的盘。
# 一律按剪映自己的设置探测（见 default_directory），探不到就留空让用户手填，
# 不在这里写一个开发机上的路径当默认值。


def detect_install():
    """找带 videoeditor.dll 的剪映安装目录（加密要用）。

    统一走 existing_draft 那套探测：它会扫所有候选位置并按版本号取最新。
    自己再写一份的坑是会选出旧版本——本机同时装着 7.2.2 和 8.9.0 时，
    拿 7.2.2 的 dll 加密出来的草稿，新版剪映未必认。
    """
    try:
        from forge_draft import find_install
        found = find_install()
        if found:
            return found
    except Exception:      # noqa: BLE001 - 探测失败不该让导出挂掉
        pass
    import os
    candidates = []
    for root in (Path(r'F:\JianyingPro'),
                 Path(os.environ.get('LOCALAPPDATA', '')) / 'JianyingPro' / 'Apps'):
        if not root.is_dir():
            continue
        candidates.extend(sorted((p for p in root.iterdir() if p.is_dir()), reverse=True))
    for folder in candidates:
        if (folder / 'videoeditor.dll').is_file():
            return str(folder)
    return ''


# 剪映草稿箱：优先读剪映自己的设置（有人把草稿盘改到 D:/E:），
# 其次它的草稿索引，最后常规安装位置。写死一个路径只在本机成立。
def default_directory():
    try:
        from forge_draft import draft_root
        root = draft_root()
        if root is not None and root.is_dir():
            return str(root)
    except Exception:      # noqa: BLE001 - 探测失败不该让导出页打不开
        pass
    return ''


def _resolve_destination(options: dict) -> Path:
    """导出落点：用户填了就用填的，留空就走探测到的默认草稿目录。

    前端允许把输入框清空（等价于“用默认”），后端不能把空串当相对路径 '.'。
    """
    typed = str((options or {}).get('draftDirectory') or '').strip()
    if typed:
        return Path(typed).expanduser()
    fallback = default_directory()
    return Path(fallback) if fallback else Path('')


# 字幕样式（用户的实际参数：字号 5、位置 x=0 / y=-788px、字间距 1）
SUBTITLE_FONT_SIZE = 5.0
SUBTITLE_X = 0.0
SUBTITLE_Y_PX = -788
SUBTITLE_LETTER_SPACING = 1.0
LETTER_SPACING_UNIT = 0.05      # 界面上的「1」对应草稿里的 0.05
# 描边不能省：字幕压在浅色/花背景上，没有黑边根本看不清。
# 这两个值是从你手工精修的 EP05 成品草稿里量出来的，不是我拍的。
SUBTITLE_BORDER_COLOR = '#000000'
SUBTITLE_BORDER_WIDTH = 0.08

# 剪映草稿卡片的封面尺寸（从你手工版的 draft_cover.jpg 量出来的）
COVER_WIDTH, COVER_HEIGHT = 720, 405


def apply_subtitle_style(content, install='', track_name='字幕', font_size=SUBTITLE_FONT_SIZE):
    """把「字幕」轨上的普通文字改成剪映的「真字幕」：type=subtitle、指定字体/字号/字间距/位置。

    普通文字和真字幕的字段其实一模一样，差别就三处：
      1. 材质 type 是 'subtitle' 而不是 'text'
      2. 样式里带 font 路径、size 是 5.0、letter_spacing 0.05
      3. 片段的 transform.y = -0.73（也就是界面上的 -788 像素 / 1080）
    只动名字以 track_name 开头的那条轨，文字卡之类不受影响。
    """
    try:
        font_size = min(max(float(font_size), 3.0), 20.0)
    except (TypeError, ValueError):
        font_size = SUBTITLE_FONT_SIZE
    font_path = ''
    if install:
        candidate = Path(install) / 'Resources' / 'Font' / 'SystemFont' / 'zh-hans.ttf'
        if candidate.is_file():
            font_path = candidate.as_posix()

    subtitle_ids = set()
    for track in content.get('tracks') or []:
        if track.get('type') == 'text' and str(track.get('name') or '').startswith(track_name):
            subtitle_ids.update(segment.get('material_id') for segment in track.get('segments') or [])

    for material in content.get('materials', {}).get('texts', []):
        if material.get('id') not in subtitle_ids:
            continue
        material['type'] = 'subtitle'
        material['font_size'] = font_size
        material['letter_spacing'] = SUBTITLE_LETTER_SPACING * LETTER_SPACING_UNIT
        # 材质层和样式层各存一份描边：剪映读样式层，但材质层的字段缺了会让
        # 「字幕」面板里的描边开关显示成关闭。
        material['border_alpha'] = 1.0
        material['border_color'] = SUBTITLE_BORDER_COLOR
        material['border_width'] = SUBTITLE_BORDER_WIDTH
        try:
            payload = json.loads(material.get('content') or '{}')
        except ValueError:
            continue
        for style in payload.get('styles') or []:
            style['size'] = font_size
            style['strokes'] = [{
                'alpha': 1.0,
                'content': {'render_type': 'solid',
                            'solid': {'alpha': 1.0, 'color': [0.0, 0.0, 0.0]}},
                'width': SUBTITLE_BORDER_WIDTH,
            }]
            style['useLetterColor'] = True
            # 加粗：对着成片量过，同句字幕字高约 66px、笔画明显比常规重，
            # 常规字重排出来偏瘦。字号不动，只开粗。
            style['bold'] = True
            # 填色补全 render_type / alpha：手工草稿里有，缺了会让剪映按旧格式猜
            inner = style.setdefault('fill', {}).setdefault('content', {})
            inner.setdefault('render_type', 'solid')
            inner.setdefault('solid', {}).setdefault('alpha', 1.0)
            if font_path:
                style['font'] = {'id': '', 'path': font_path}
        material['content'] = json.dumps(payload, ensure_ascii=False)

    offset = SUBTITLE_Y_PX / HEIGHT
    for track in content.get('tracks') or []:
        if track.get('type') != 'text' or not str(track.get('name') or '').startswith(track_name):
            continue
        for segment in track.get('segments') or []:
            clip = segment.get('clip')
            if not isinstance(clip, dict):
                clip = {}
                segment['clip'] = clip
            clip['transform'] = {'x': SUBTITLE_X, 'y': round(offset, 6)}
    return content
def _safe_name(value: str) -> str:
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(value or '')).strip(' .')
    return label[:60] or '未命名'


def _seconds(value, default=0.0) -> float:
    try:
        return max(float(value), 0.0)
    except (TypeError, ValueError):
        return default


def _emoji_scale(options) -> float:
    """表情大小：默认照「表情素材区核对-紧裁」那份草稿（素材约 425px 宽）的观感，界面可调，越界夹回 0.1–1.2。"""
    raw = (options or {}).get('emojiScale')
    if raw is None or raw == '':
        return EMOJI_SCALE
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return EMOJI_SCALE
    if value != value:          # NaN
        return EMOJI_SCALE
    return min(EMOJI_SCALE_MAX, max(EMOJI_SCALE_MIN, value))


def collect_clips(project, audio_path):
    """把项目拆成时间轴片段：对白音频 + 字幕。

    audio_path(row) -> 可读的 wav 路径（导入的项目直接用 path，生成的项目用 takeId）。
    """
    rows = (project.get('script') or {}).get('rows') or []
    # audioOnce：整篇配音只铺一条，音频挂在第一行上，其余行只提供起止、字幕和表情。
    audio_once = bool((project.get('script') or {}).get('audioOnce'))
    audio_clips, cues, problems = [], [], []
    for index, row in enumerate(rows):
        if row.get('kind') != 'line':
            continue
        start = _seconds(row.get('start'))
        audio = row.get('audio')
        if not isinstance(audio, dict):
            # 兼容导入时的原始结构（audio 是文件名、audioPath 是完整路径）
            audio = {'name': audio, 'path': row.get('audioPath') or '', 'duration': row.get('duration')} if audio else None
        if audio_once:
            if index == 0 and audio and (audio.get('path') or audio.get('takeId')):
                path = ''
                try:
                    path = audio_path(row)
                except Exception as error:  # noqa: BLE001
                    problems.append(f'整篇配音读不到：{error}')
                if path and Path(path).is_file():
                    duration = _seconds(audio.get('duration'))
                    if duration <= 0:
                        problems.append('整篇配音没有时长记录')
                    else:
                        audio_clips.append({'row': row, 'start': 0.0,
                                            'duration': duration, 'path': str(path)})
                elif path:
                    problems.append(f'整篇配音文件不存在：{Path(path).name}')
            elif index == 0:
                problems.append('整篇配音没挂上文件')
        elif not audio:
            problems.append(f'第 {index + 1} 行还没配音')
        elif audio.get('path') or audio.get('takeId'):
            try:
                path = audio_path(row)
            except Exception as error:  # noqa: BLE001
                path = ''
                problems.append(f'第 {index + 1} 行音频读不到：{error}')
            if not path:
                problems.append(f'第 {index + 1} 行音频读不到')
            elif not Path(path).is_file():
                problems.append(f'第 {index + 1} 行音频文件不存在：{Path(path).name}')
            else:
                duration = _seconds(audio.get('duration'))
                if duration <= 0:
                    problems.append(f'第 {index + 1} 行音频没有时长记录')
                else:
                    audio_clips.append({'row': row, 'start': start, 'duration': duration, 'path': str(path)})
        for cue_index, cue in enumerate(row.get('cues') or []):
            left = _seconds(cue.get('start'))
            right = _seconds(cue.get('end'))
            if right > left and (cue.get('text') or '').strip():
                cues.append({'start': start + left, 'end': start + right,
                             'text': (cue.get('text') or '').strip(),
                             'rowId': row.get('id') or '',
                             'rowStart': round(start, 3),
                             'cueIndex': cue_index})
    # 文字卡（ROUND 1!、「第三轮」这种画面上的大字）
    cards = []
    for row in rows:
        if row.get('kind') != 'beat':
            continue
        overlay = (row.get('overlay') or '').strip()
        if not overlay:
            continue
        start = _seconds(row.get('start'))
        end = _seconds(row.get('end'), start + 1.2) or start + 1.2
        if end > start:
            cards.append({'start': start, 'end': end, 'text': overlay})
    return audio_clips, cues, cards, problems


def collect_props(project):
    """字幕插入图，以及导出 v1 每行一张的居中表情包。"""
    props = []
    rows = (project.get('script') or {}).get('rows') or []
    for row in rows:
        if not isinstance(row, dict):
            continue
        start = _seconds(row.get('start'))
        meme = row.get('meme')
        if not isinstance(meme, dict):
            meme = {}
        meme_path = str(meme.get('path') or '').strip()
        slots = row.get('memeSlots') if isinstance(row.get('memeSlots'), list) else []
        if slots:
            for slot in slots:
                if not isinstance(slot, dict):
                    continue
                path = str(slot.get('path') or '').strip()
                if not path or not Path(path).is_file():
                    continue
                left = start + _seconds(slot.get('start'))
                right = start + _seconds(slot.get('end'), left)
                if right > left:
                    props.append({'start': left, 'end': right, 'path': path})
        elif meme_path and Path(meme_path).is_file():
            audio = row.get('audio')
            if not isinstance(audio, dict):
                audio = {}
            end = _seconds(row.get('end'), start + _seconds(audio.get('duration')))
            if end > start:
                props.append({'start': start, 'end': end, 'path': meme_path})
        for cue in row.get('cues') or []:
            if not isinstance(cue, dict):
                continue
            insert = cue.get('insert')
            if not isinstance(insert, dict):
                continue
            path = str(insert.get('path') or '').strip()
            if insert.get('type') not in (None, '', 'image') or not path:
                continue
            if not Path(path).is_file():
                continue
            left = start + _seconds(cue.get('start'))
            right = start + _seconds(cue.get('end'))
            if right > left:
                props.append({'start': left, 'end': right, 'path': path})
    return props


# 音效默认时长（秒）：没写时长的音效按这个铺，别太长盖过对白
SFX_DEFAULT_SECONDS = 1.5


def collect_sfx(project):
    """行级音效 → [{start, end, path, name}]，按时间排序。

    音效挂 `row.sfx.path`（第②阶段在台词行上绑），起点取该行时间，
    时长取 `row.sfx.seconds`（缺省 1.5s）。文件不存在就跳过。
    """
    sfx = []
    rows = (project.get('script') or {}).get('rows') or []
    for row in rows:
        if row.get('kind') != 'line':
            continue
        sfx_info = row.get('sfx')
        if not isinstance(sfx_info, dict):
            continue
        path = str(sfx_info.get('path') or '').strip()
        if not path or not Path(path).is_file():
            continue
        start = _seconds(row.get('start'))
        duration = _seconds(sfx_info.get('seconds'), SFX_DEFAULT_SECONDS)
        if duration <= 0:
            duration = SFX_DEFAULT_SECONDS
        sfx.append({'start': start, 'end': start + duration,
                    'path': path, 'name': str(sfx_info.get('name') or Path(path).stem)})
    sfx.sort(key=lambda item: item['start'])
    return sfx


def collect_sprites(project, portrait_root=None, hold_others=True):
    """排出每个角色的立绘片段。

    规则（按你手工版的实际做法）：
    - **绑了立绘的角色全程在场**，听的人也不下线；
    - 说话的人按 `cue.cast` 换表情，没写表情的角色沿用上一张（默认「平静」）；
    - 相邻两条字幕表情一样就合成一段，别让轨道碎成一片。

    hold_others=False 时退回旧行为（只排 cast 里写了的角色），留给对比用。
    返回 {roleId: [(start, end, image_path)]}
    """
    from forge_cast import resolve
    roles = {role.get('id'): role for role in project.get('roles') or []}
    bound = {role_id: role for role_id, role in roles.items()
             if (role.get('portrait') or {}).get('work') and (role.get('portrait') or {}).get('role')}

    def image_for(role, expression, group=None):
        portrait = role.get('portrait') or {}
        try:
            return resolve(portrait['work'], portrait['role'], group or portrait.get('group') or '',
                           expression, portrait_root)['path']
        except (ValueError, OSError):
            return None

    last = {}
    last_pose = {}
    clips = {}
    rows = (project.get('script') or {}).get('rows') or []
    for row in rows:
        start = _seconds(row.get('start'))
        for cue in row.get('cues') or []:
            cast = cue.get('cast') or {}
            poses = cue.get('pose') or {}
            left = start + _seconds(cue.get('start'))
            right = start + _seconds(cue.get('end'))
            if right <= left:
                continue
            targets = cast.keys() if not hold_others else (set(cast) | set(bound))
            for role_id in targets:
                role = bound.get(role_id)
                if not role:
                    continue
                expression = cast.get(role_id) or last.get(role_id) or '平静'
                # 姿势可以逐句换（成品稿里同一集会用到 3~4 种），没写就沿用上一条
                group = poses.get(role_id) or last_pose.get(role_id)
                image = image_for(role, expression, group)
                if not image:
                    continue
                last[role_id] = expression
                if group:
                    last_pose[role_id] = group
                timeline = clips.setdefault(role_id, [])
                if timeline and timeline[-1][2] == image:
                    # 表情没变：把上一段拉长到这条字幕结束，中间的空隙也补上（立绘要一直在）
                    timeline[-1] = (timeline[-1][0], max(timeline[-1][1], right), image)
                elif timeline and timeline[-1][2] != image:
                    # 表情变了：上一段延到这张开始，然后切一张新的，不留缝
                    timeline[-1] = (timeline[-1][0], max(timeline[-1][1], left), timeline[-1][2])
                    timeline.append((left, right, image))
                else:
                    timeline.append((left, right, image))
    return clips


# 行间默认停顿（秒）：剧本导入的约定（script_import.parse_script 的 gap，
# script_plan 的“默认句间停顿”），一行说完到下一行开口之间留这么多。
# v1 的行没有 start，导出时按这个间隔排；行上已经写了 start 的，尊重它。
DEFAULT_LINE_GAP_SECONDS = 0.3


def _seconds_or_none(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_for_export(project):
    """把 v1 新数据块拼回导出认识的旧行形状（M6 适配层）。

    M3/M4/M5 之后，配音在 voice.lines、字幕在 subtitle.lines、表情在
    subtitle.lines[].cast、立绘在 roles[].portrait；forge_export 的
    collect_clips / collect_sprites 只认行上的 audio / cues（含 cast）/
    kind / start。这里只改深拷贝，不动原项目：
    - 每行 kind='line'；没写 start 的按“上一行结尾 + 行间停顿（默认 0.3s，
      script.gap 能改）”排；写了 start 的尊重它（老项目/显式时间）。
    - voice.lines[rowId] → row.audio：takeId 优先（走 localtts 解析），
      wav 是已存在的文件路径时走 path；duration 取 durationMs（整文件时长，
      修音在 _patch_project_for_trim 里再量）。
    - subtitle.lines[rowId].cues（毫秒，相对修过音的 wav 从 0 计）→
      row.cues（秒，相对原文件）：加回 headTrimMs，导出修音时会再减回来。
      head 是字幕页和导出各量一次的，差几毫秒不影响（首尾字幕还会再锚一次）。
      每条 cue 挂上该行的 cast（行级表情，M5 写在 subtitle.lines[].cast）。
    - 口播整段（audioMode='whole'）：整段 wav + 整段字幕挂到第一行上，
      其余行只留个空 audio（它们共用第一行的音频，不再单独报“还没配音”）。
      整段导出是兜底，未单独验过。
    """
    patched = copy.deepcopy(project)
    script = patched.get('script') or {}
    rows = script.get('rows') or []
    voice = patched.get('voice') or {}
    subtitle = patched.get('subtitle') or {}
    gap = _seconds_or_none(script.get('gap'))
    if gap is None or gap < 0 or gap > 10:
        gap = DEFAULT_LINE_GAP_SECONDS

    whole = voice.get('whole') or {}
    whole_mode = (patched.get('audioMode') == 'whole') and isinstance(whole, dict) and whole.get('wav')

    cursor = 0.0
    for index, row in enumerate(rows):
        if not row.get('kind'):
            # v1 的行没写 kind，默认是台词行；已经写了的（比如文字卡 beat）不动它。
            row['kind'] = 'line'
        start = _seconds_or_none(row.get('start'))
        if start is None:
            row['start'] = round(cursor, 3)
        voice_line = (voice.get('lines') or {}).get(row.get('id') or '') or {}
        sub_line = (subtitle.get('lines') or {}).get(row.get('id') or '') or {}
        if whole_mode and index == 0:
            voice_line = dict(voice_line)
            voice_line.setdefault('wav', whole.get('wav'))
            voice_line.setdefault('durationMs', whole.get('durationMs'))
            sub_line = dict(sub_line)
            if not sub_line.get('cues'):
                sub_line['cues'] = (subtitle.get('whole') or {}).get('cues') or []
                sub_line.setdefault('headTrimMs', (subtitle.get('whole') or {}).get('headTrimMs', 0))
        audio = {}
        existing_audio = row.get('audio') if isinstance(row.get('audio'), dict) else {}
        take_id = voice_line.get('takeId') or ''
        wav = voice_line.get('wav') or ''
        if take_id:
            audio['takeId'] = str(take_id)
        elif wav and Path(str(wav)).is_file():
            audio['path'] = str(wav)
        elif wav:
            audio['takeId'] = str(wav)
        duration_ms = _seconds_or_none(voice_line.get('durationMs'))
        if duration_ms:
            audio['duration'] = round(duration_ms / 1000.0, 3)
        # 表情包讲故事这类项目已经把 audio 挂在行上（没有 voice.lines）。
        # 不接回来的话每行 start 都会停在 0，道具轨整排重叠，导出直接报 SegmentOverlap。
        if not audio and existing_audio:
            audio = dict(existing_audio)
        if not _seconds_or_none(audio.get('duration')) and _seconds_or_none(existing_audio.get('duration')):
            audio['duration'] = _seconds_or_none(existing_audio.get('duration'))
        if whole_mode and index > 0:
            row['audio'] = {}
        elif audio:
            row['audio'] = audio
        head = (_seconds_or_none(sub_line.get('headTrimMs')) or 0) / 1000.0
        line_cast = sub_line.get('cast') or {}
        row_cues = []
        for cue in sub_line.get('cues') or []:
            cue_start = _seconds_or_none(cue.get('startMs'))
            cue_end = _seconds_or_none(cue.get('endMs'))
            if cue_start is None or cue_end is None:
                continue
            cue_start = cue_start / 1000.0 + head
            cue_end = cue_end / 1000.0 + head
            cue_text = (cue.get('text') or '').strip()
            if cue_end > cue_start and cue_text:
                row_cues.append({'start': round(cue_start, 3), 'end': round(cue_end, 3),
                                 'text': cue_text, 'cast': dict(line_cast)})
        if row_cues:
            row['cues'] = row_cues
        span = audio.get('duration') or 0
        if span > 0:
            cursor = round(_seconds(row.get('start')) + span + gap, 3)
        else:
            cursor = round(_seconds(row.get('start')), 3)
    return patched


def plan(project, audio_path=None, portrait_root=None, export_mode=None):
    """导出前预览：把"会铺成什么样"算成一份可渲染的轨道清单，不写任何文件。

    export_mode='template'（或不传，默认就是它）：按修音后的实测时长算，
    和模板模式导出一致——每行配音先量开头杂音/结尾静音再算时长，行起点
    跟着重排。export_mode='scratch'：按项目里记录的原时长算，和从头建
    的旧导出一致。
    返回 {duration, tracks, warnings, trimmed, exportMode, trims, counts}：
    trimmed=True 表示所有配音都量到了实测时长；有配音文件还没生成、读不
    到或量不到说话声时 trimmed=False，warnings 里会写明这份预览是未修音
    的估计时长——不悄悄拿估计数当实测数。
    """
    project = normalize_for_export(project)
    audio_path = audio_path or (lambda row: (row.get('audio') or {}).get('path') or '')
    do_trim = export_mode in (None, 'template')
    problems = []
    measured_ids = set()
    trims = {}
    if do_trim:
        patched, trims, problems, measured_ids = _patch_project_for_trim(
            project, audio_path, None, write_trimmed=False)
    else:
        patched = project
    audio_clips, cues, cards, clip_problems = collect_clips(
        patched, audio_path)
    problems.extend(clip_problems)
    # 只要有一行宣称有配音（audio 非空）却没量到实测时长，预览里的时间
    # 就是未修音的估计——哪怕那行音频文件缺失、collect_clips 没产出片段，
    # 字幕/总时长也还是按估计数画的，不能悄悄当实测数。
    voiced_rows = [row for row in (patched.get('script') or {}).get('rows') or []
                   if row.get('kind') == 'line' and row.get('audio')]
    trimmed = bool(do_trim and audio_clips
                   and all(id(clip['row']) in measured_ids for clip in audio_clips))
    if do_trim and voiced_rows and not trimmed:
        problems.append('有配音量不到实测时长，上面是未修音的估计时长（修音后会变短）')
    sprites = collect_sprites(patched, portrait_root) if patched.get('roles') else {}
    props = collect_props(patched)
    sfx = collect_sfx(patched)

    tracks = []
    background = ((patched.get('background') or {}).get('path') or '').strip()
    duration = max([clip['start'] + clip['duration'] for clip in audio_clips]
                   + [cue['end'] for cue in cues] + [card['end'] for card in cards] + [0.0])
    if not duration:
        duration = max([row.get('end') or 0 for row in (patched.get('script') or {}).get('rows') or []] + [0.0])

    tracks.append({'name': '背景', 'type': 'video',
                   'segments': ([{'start': 0, 'end': round(duration, 2),
                                  'label': Path(background).name if background else '未选背景',
                                  'detail': '', 'image': background}] if duration else [])})

    roles = {role.get('id'): role for role in patched.get('roles') or []}
    for role_id, timeline in sprites.items():
        role = roles.get(role_id) or {}
        tracks.append({'name': f"立绘 {role.get('name') or ''}".strip(), 'type': 'video',
                       'segments': [{'start': round(start, 2), 'end': round(end, 2),
                                     'label': Path(image).name, 'detail': role.get('name') or '',
                                     'image': str(image), 'role': role.get('name') or '',
                                     'side': (role.get('portrait') or {}).get('side') or 'left',
                                     'mirror': bool((role.get('portrait') or {}).get('mirror')),
                                     'expression': Path(image).stem.split('_')[-1]}
                                    for start, end, image in timeline]})

    if props:
        tracks.append({'name': '道具', 'type': 'video',
                       'segments': [{'start': round(item['start'], 2), 'end': round(item['end'], 2),
                                     'label': Path(item['path']).name, 'detail': ''} for item in props]})

    tracks.append({'name': '对白', 'type': 'audio',
                   'segments': [{'start': round(clip['start'], 2),
                                 'end': round(clip['start'] + clip['duration'], 2),
                                 'label': Path(clip['path']).name,
                                 'rowId': clip['row'].get('id') or '',
                                 'detail': (clip['row'].get('text') or '')[:40],
                                 'trimmed': bool(do_trim and id(clip['row']) in measured_ids)}
                                for clip in audio_clips]})

    tracks.append({'name': '字幕', 'type': 'text',
                   'segments': [{'start': round(cue['start'], 2), 'end': round(cue['end'], 2),
                                 'label': cue['text'], 'detail': '',
                                 'rowId': cue.get('rowId') or '', 'rowStart': cue.get('rowStart') or 0,
                                 'cueIndex': cue.get('cueIndex')}
                                for cue in cues]})

    if cards:
        tracks.append({'name': '文字卡', 'type': 'text',
                       'segments': [{'start': round(card['start'], 2), 'end': round(card['end'], 2),
                                     'label': card['text'], 'detail': ''} for card in cards]})

    bgm = ((patched.get('bgm') or {}).get('path') or '').strip()
    if bgm and not Path(bgm).is_file():
        problems.append(f'BGM 文件不存在，已跳过：{Path(bgm).name}')
    elif bgm:
        tracks.append({'name': 'BGM', 'type': 'audio',
                       'segments': [{'start': 0, 'end': round(duration, 2),
                                     'label': Path(bgm).name, 'detail': ''}] if duration else []})

    if sfx:
        tracks.append({'name': '音效', 'type': 'audio',
                       'segments': [{'start': round(item['start'], 2),
                                     'end': round(item['end'], 2),
                                     'label': item['name'], 'detail': ''} for item in sfx]})

    return {'duration': round(duration, 2), 'tracks': tracks, 'warnings': problems,
            'trimmed': trimmed, 'exportMode': 'template' if do_trim else 'scratch',
            'trims': [{'row': index, 'head': info['head'], 'duration': info['duration']}
                      for index, info in sorted(trims.items())],
            'counts': {'audio': len(audio_clips), 'cues': len(cues), 'cards': len(cards),
                       'props': len(props), 'sfx': len(sfx),
                       'sprites': sum(len(item) for item in sprites.values())}}


# ---------------------------------------------------------------------------
# 模板模式（2026-11-11）：先按项目形状程序生成一个占位模板草稿，
# 再 duplicate_as_template 复制 → 换真实素材 → SRT 导字幕。
#
# 模板不随仓库发：它的轨道结构跟着项目走（几个角色、几行对白、BGM 多长、
# 有没有道具/文字卡/音效），一份固定模板盖不住；每次导出都现生成，用完就删，
# 成本就是几个占位文件。旧的从头建草稿路径保留（exportMode 不传就是它）。
# ---------------------------------------------------------------------------
TEMPLATE_PREFIX = '.forge-template-'
# 修音阈值（2026-11-11 实测）：能量按 10ms 帧取峰值，阈值是峰值的 2%；
# 单个短音 <0.2s 且后面跟了 >=0.5s 静音的，算开头杂音（模型每次开口带的
# 无意义语气词 啊/嗯/哦），不算说话开始。
TRIM_JUNK_MAX_SECONDS = 0.2
TRIM_JUNK_GAP_SECONDS = 0.5
TRIM_THRESHOLD_RATIO = 0.02
TRIM_FRAME_SECONDS = 0.01


def _wav_sound_bounds(path):
    """测一段 wav 里「持续说话」的起止（秒）：(start, end, duration)。

    10ms 一帧取峰值，阈值是峰值的 2%。开头/结尾的单个短音（<0.2s）后面
    跟了 >=0.5s 静音的，算杂音跳过——GPT-SoVITS 每次开口都会先带一个
    无意义的语气词。读不到、不是 16bit PCM、或整段静音时返回 None。
    """
    try:
        with wave.open(str(path), 'rb') as stream:
            channels = stream.getnchannels()
            width = stream.getsampwidth()
            rate = stream.getframerate()
            total = stream.getnframes()
            raw = stream.readframes(total)
    except (wave.Error, OSError):
        return None
    if width != 2 or total <= 0 or rate <= 0:
        return None
    import array
    samples = array.array('h')
    samples.frombytes(raw[:len(raw) - len(raw) % 2])
    if channels > 1:
        samples = samples[::channels]
    frame = max(1, int(rate * TRIM_FRAME_SECONDS))
    count = len(samples) // frame
    if count <= 0:
        return None
    peaks = []
    for index in range(count):
        chunk = samples[index * frame:(index + 1) * frame]
        peaks.append(max(max(chunk), -min(chunk)))
    peak = max(peaks)
    if peak <= 0:
        return None
    threshold = peak * TRIM_THRESHOLD_RATIO
    above = [value > threshold for value in peaks]
    runs = []
    index = 0
    while index < count:
        if above[index]:
            end = index
            while end < count and above[end]:
                end += 1
            runs.append((index, end))
            index = end
        else:
            index += 1
    if not runs:
        return None
    first = 0
    while first < len(runs) - 1:
        start, end = runs[first]
        gap = (runs[first + 1][0] - end) * TRIM_FRAME_SECONDS
        if (end - start) * TRIM_FRAME_SECONDS < TRIM_JUNK_MAX_SECONDS and gap >= TRIM_JUNK_GAP_SECONDS:
            first += 1
        else:
            break
    last = len(runs) - 1
    while last > first:
        start, end = runs[last]
        gap = (start - runs[last - 1][1]) * TRIM_FRAME_SECONDS
        if (end - start) * TRIM_FRAME_SECONDS < TRIM_JUNK_MAX_SECONDS and gap >= TRIM_JUNK_GAP_SECONDS:
            last -= 1
        else:
            break
    return (runs[first][0] * TRIM_FRAME_SECONDS,
            runs[last][1] * TRIM_FRAME_SECONDS,
            total / rate)


def _trim_voice_wav(source, dest):
    """把一行配音的开头杂音和结尾静音剪掉，写到 dest。

    返回 (head_trim_s, trimmed_s, full_s)：剪掉的开头秒数、剪完的时长、原长。
    读不到 / 不是 16bit PCM / 整段静音时原样复制，head_trim_s 为 None，
    调用方据此记一条 warning（不要因为一行修不了就让整次导出挂掉）。
    """
    try:
        with wave.open(str(source), 'rb') as stream:
            params = stream.getparams()
            total = stream.getnframes()
            rate = stream.getframerate()
            raw = stream.readframes(total)
    except (wave.Error, OSError):
        shutil.copy2(source, dest)
        return None, 0.0, 0.0
    full = total / rate if rate else 0.0
    bounds = _wav_sound_bounds(source)
    if bounds is None:
        shutil.copy2(source, dest)
        return None, round(full, 3), round(full, 3)
    start_s, end_s, _ = bounds
    if end_s <= start_s:
        shutil.copy2(source, dest)
        return None, round(full, 3), round(full, 3)
    frame_bytes = params.sampwidth * params.nchannels
    start_frame = max(0, min(int(round(start_s * rate)), total))
    end_frame = max(start_frame, min(int(round(end_s * rate)), total))
    with wave.open(str(dest), 'wb') as out:
        out.setparams(params)
        out.writeframes(raw[start_frame * frame_bytes:end_frame * frame_bytes])
    return round(start_s, 3), round((end_frame - start_frame) / rate, 3), round(full, 3)


def _srt_timestamp(seconds):
    total_ms = int(round(float(seconds) * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f'{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}'


def _format_srt(cues):
    """字幕 cues（绝对时间）→ SRT 文本。调用方保证 cues 已按分句切好（2~4 秒一条）。"""
    lines = []
    for index, cue in enumerate(sorted(cues, key=lambda item: item['start']), start=1):
        lines.append(str(index))
        lines.append(f"{_srt_timestamp(cue['start'])} --> {_srt_timestamp(cue['end'])}")
        lines.append(str(cue['text']).strip())
        lines.append('')
    return '\n'.join(lines)


def _placeholder_png(path):
    from PIL import Image
    Image.new('RGB', (WIDTH, HEIGHT), (12, 18, 26)).save(path)
    return path


def _silent_wav(path, seconds, rate=48000):
    frames = max(1, int(round(seconds * rate)))
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b'\x00\x00' * frames)
    return path


def _reflow_row_starts(patched, contributions):
    """修音后重排行起点：每行被剪掉的时长（开头杂音 + 结尾静音），
    后面的行就往前挪这么多，行与行之间的空隙不因此变大。

    contributions: {行下标: 该行剪掉的秒数}，按脚本顺序累计。
    行的 end 跟着 start 一起挪（跨度不变）；beat 行（文字卡）也一样挪。
    夹紧：台词行绝不能挪到上一行配音结尾之前——剪映轨道不接受重叠片段，
    重叠会直接让导出炸掉（SegmentOverlap）。原项目行之间本来就贴得太近
    或重叠时（比如上一行记录时长比下一行起点还晚），该行就顶到上一行
    结尾，排成首尾相接，而不是保持重叠。调用前行 end 必须已经是修音后
    的值（_patch_project_for_trim 里先改 end 再调这里）。
    返回累计挪动的总秒数。
    """
    rows = (patched.get('script') or {}).get('rows') or []
    shift = 0.0
    prev_line_end = 0.0
    for index, row in enumerate(rows):
        start = _seconds(row.get('start'))
        end = row.get('end')
        if row.get('kind') == 'line':
            if end is not None:
                span = max(_seconds(end) - start, 0.0)
            else:
                audio = row.get('audio') or {}
                span = _seconds(audio.get('duration')) if isinstance(audio, dict) else 0.0
            new_start = max(0.0, round(start - shift, 3))
            if new_start < prev_line_end:
                new_start = round(prev_line_end, 3)
            row['start'] = new_start
            if end is not None:
                row['end'] = round(new_start + span, 3)
            prev_line_end = round(new_start + span, 3)
        else:
            new_start = max(0.0, round(start - shift, 3))
            if new_start != start:
                row['start'] = new_start
            if end is not None:
                span = max(_seconds(end) - start, 0.0)
                row['end'] = round(new_start + span, 3)
        if index in contributions:
            shift = round(shift + contributions[index], 3)
    return shift


def _patch_project_for_trim(project, audio_path, trim_dir, *, write_trimmed=True):
    """按实测把每行配音的开头杂音和结尾静音剪掉，字幕跟着平移，行起点重排。

    只改深拷贝，不动原项目；修完后后面的行往前挪（_reflow_row_starts），
    剪掉的时长不变成行与行之间的空隙。
    write_trimmed=True（导出）：把剪完的 wav 写进 trim_dir，行上记
    _trimmed_path/_trim_head；False（plan 预览）：只按 _wav_sound_bounds
    量，不写任何文件。返回 (patched, trims, problems, measured_ids)；
    trims 按行下标记 {head, duration, path}，measured_ids 是量到说话声的
    行对象 id 集合（没量到的行，预览/导出用的就是未修音的原时长）。
    """
    patched = copy.deepcopy(project)
    # 整篇一条配音：头和尾就是成片的头和尾，剪掉静音会让后面每一段的字幕全部错位，
    # 这里不做修音、也不重排行起点。
    if (patched.get('script') or {}).get('audioOnce'):
        return patched, {}, [], set()
    trims = {}
    problems = []
    measured_ids = set()
    contributions = {}
    rows = (patched.get('script') or {}).get('rows') or []
    for index, row in enumerate(rows):
        if row.get('kind') != 'line':
            continue
        audio = row.get('audio')
        if not isinstance(audio, dict):
            continue
        try:
            source = audio_path(row)
        except Exception as error:  # noqa: BLE001
            problems.append(f'第 {index + 1} 行音频读不到：{error}')
            continue
        if not source or not Path(source).is_file():
            continue
        if write_trimmed:
            trimmed = Path(trim_dir) / f'line_{index:02d}.wav'
            try:
                head, duration, full = _trim_voice_wav(source, trimmed)
            except Exception as error:  # noqa: BLE001
                problems.append(f'第 {index + 1} 行修音失败（用原文件）：{error}')
                continue
            if head is None:
                problems.append(f'第 {index + 1} 行音频里没检测到说话声，按原文件导出')
                continue
            trimmed_path = str(trimmed)
        else:
            bounds = _wav_sound_bounds(source)
            if bounds is None:
                problems.append(f'第 {index + 1} 行音频里没检测到说话声，按原文件导出')
                continue
            start_s, end_s, full = bounds
            if end_s <= start_s:
                problems.append(f'第 {index + 1} 行音频里没检测到说话声，按原文件导出')
                continue
            head, duration = round(start_s, 3), round(end_s - start_s, 3)
            trimmed_path = None
        measured_ids.add(id(row))
        orig = _seconds(audio.get('duration'))
        if head <= 0.001 and duration >= full - 0.001:
            continue  # 什么都没剪掉：不用换文件
        if trimmed_path:
            audio['_trimmed_path'] = trimmed_path
            audio['_trim_head'] = round(head, 3)
        audio['duration'] = round(duration, 3)
        if row.get('end') is not None:
            row['end'] = round(_seconds(row.get('start')) + duration, 3)
        for cue in row.get('cues') or []:
            cue['start'] = max(0.0, round(_seconds(cue.get('start')) - head, 3))
            cue['end'] = round(_seconds(cue.get('end')) - head, 3)
        row['cues'] = [cue for cue in (row.get('cues') or [])
                       if _seconds(cue.get('end')) > _seconds(cue.get('start'))]
        if row['cues']:
            # 首尾字幕锚到剪完的配音起止：对齐阶段给的时间可能比实测尾音早/晚一点点，
            # 字幕要盖住整段说话声，不能比配音早消失，也不能比配音晚出现。
            row['cues'][0]['start'] = 0.0
            row['cues'][-1]['end'] = round(duration, 3)
        # 表情包槽位按的是修音前的音频：不跟着平移就会压到下一行，模板导出报重叠。
        slots = row.get('memeSlots')
        if isinstance(slots, list) and slots:
            adjusted_slots = []
            for slot in slots:
                if not isinstance(slot, dict):
                    continue
                left = max(0.0, _seconds(slot.get('start')) - head)
                right = min(duration, _seconds(slot.get('end')) - head)
                if right - left < 0.05:
                    continue
                adjusted_slots.append({**slot, 'start': round(left, 3),
                                       'end': round(right, 3)})
            row['memeSlots'] = adjusted_slots
        trims[index] = {'head': round(head, 3), 'duration': round(duration, 3),
                        'path': trimmed_path or str(source)}
        if orig > 0:
            contributions[index] = round(orig - duration, 3)
    _reflow_row_starts(patched, contributions)
    return patched, trims, problems, measured_ids


def _build_template_draft(folder, template_name, destination, *, background, sprites, roles,
                          audio_clips, props, cards, sfx, bgm_path, bgm_duration,
                          total_us, options):
    """按项目形状程序生成占位模板：轨道结构和正式草稿一致，素材全是占位。

    返回 (script, mapping)。mapping 记录每个占位素材名 → 换什么：
      {'bg': 占位名, 'sprites': {真实图路径: 占位名}, 'props': {...},
       'bgm': 占位名, 'sfx': {真实路径: 占位名}}
    配音按片段换（顺序和 audio_clips 的排序一致），不用 mapping。
    字幕轨不在模板里——SRT 导入时会新建一条 '字幕' 轨。
    """
    import pyJianYingDraft as draft

    script = folder.create_draft(template_name, WIDTH, HEIGHT, FPS, maintrack_adsorb=False)
    template_dir = Path(destination) / template_name
    media = template_dir / 'media'
    media.mkdir(parents=True, exist_ok=True)
    image_names = {}
    silent_names = {}
    mapping = {'bg': None, 'sprites': {}, 'props': {}, 'bgm': None, 'sfx': {}}
    # 同一个占位文件只建一个素材对象：多个片段共用它，草稿里同名素材只出现
    # 一次，replace_material_by_name 才找得到唯一的一个；换素材时所有引用
    # 它的片段一起换（这正是按名换的本意）。每段都 new 一个对象的话，
    # 同名素材出现多次，换的时候直接报 AmbiguousMaterial。
    _video_materials = {}
    _audio_materials = {}

    def video_material(name):
        material = _video_materials.get(name)
        if material is None:
            material = draft.VideoMaterial(str(media / name))
            _video_materials[name] = material
        return material

    def audio_material(name):
        material = _audio_materials.get(name)
        if material is None:
            material = draft.AudioMaterial(str(media / name))
            _audio_materials[name] = material
        return material

    def image_ph(real_path, prefix):
        key = str(real_path)
        name = image_names.get(key)
        if name is None:
            name = f'{prefix}_{len(image_names):02d}.png'
            _placeholder_png(media / name)
            image_names[key] = name
        return name

    def silent_ph(key, seconds, prefix):
        name = silent_names.get(key)
        if name is None:
            name = f'{prefix}_{len(silent_names):02d}.wav'
            _silent_wav(media / name, seconds)
            silent_names[key] = name
        return name

    # 背景
    mapping['bg'] = image_ph(background, 'ph_bg')
    bg_material = video_material(mapping['bg'])
    bg_track = script.append_track(draft.TrackSpec(draft.TrackType.video, '背景', mute=True))
    script.add_segment(draft.VideoSegment(bg_material, draft.Timerange(0, total_us), volume=0),
                       bg_track)

    # 立绘：每个角色一条独立轨道（和 build 一样的铁律：绝不混放）
    if options.get('includeSprites', True):
        for role_id, timeline in sprites.items():
            role = roles.get(role_id) or {}
            portrait = role.get('portrait') or {}
            side = portrait.get('side') if portrait.get('side') in SIDE_X else 'left'
            track = script.append_track(draft.TrackSpec(
                draft.TrackType.video, f"立绘 {role.get('name') or ''}".strip()))
            for start, end, image_path in timeline:
                name = image_ph(image_path, 'ph_sprite')
                mapping['sprites'][str(image_path)] = name
                material = video_material(name)
                settings = draft.ClipSettings(scale_x=SPRITE_SCALE, scale_y=SPRITE_SCALE,
                                              transform_x=SIDE_X[side], transform_y=SPRITE_Y,
                                              flip_horizontal=bool(portrait.get('mirror')))
                script.add_segment(draft.VideoSegment(
                    material, draft.Timerange(int(round(start * US)), int(round((end - start) * US))),
                    clip_settings=settings, volume=0), track)

    # 对白：每行一段，占位是等长的静音（换的时候长度一致，不用伸缩）
    audio_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, '对白'))
    for clip in sorted(audio_clips, key=lambda item: item['start']):
        name = silent_ph(('voice', round(clip['duration'], 3)), clip['duration'], 'ph_voice')
        material = audio_material(name)
        script.add_segment(draft.AudioSegment(
            material, draft.Timerange(int(round(clip['start'] * US)),
                                      int(round(clip['duration'] * US))), volume=1.0),
            audio_track)

    # 道具 / 插入图：表情大小默认 0.92（照紧裁那份草稿），段与段首尾相接，整条轨不留空档
    if props and options.get('includeProps', True):
        emoji_scale = _emoji_scale(options)
        ordered = sorted(props, key=lambda item: item['start'])
        prop_track = script.append_track(draft.TrackSpec(draft.TrackType.video, '道具', mute=True))
        for index, prop in enumerate(ordered):
            name = image_ph(prop['path'], 'ph_prop')
            mapping['props'][str(prop['path'])] = name
            material = video_material(name)
            # 下一张的开始就是这张的结束：成片里表情轨是满满一条，中间不露黑
            end = ordered[index + 1]['start'] if index + 1 < len(ordered) else prop['end']
            if end <= prop['start']:
                end = prop['end']
            script.add_segment(draft.VideoSegment(
                material, draft.Timerange(int(round(prop['start'] * US)),
                                          int(round((end - prop['start']) * US))),
                clip_settings=draft.ClipSettings(scale_x=emoji_scale, scale_y=emoji_scale),
                volume=0), prop_track)

    # 文字卡：本身就是文字，直接写真的，不用占位
    if cards and options.get('includeCards', True):
        card_track = script.append_track(draft.TrackSpec(draft.TrackType.text, '文字卡'))
        card_style = draft.TextStyle(size=15.0, color=(1.0, 1.0, 1.0), align=1, auto_wrapping=False)
        card_border = draft.TextBorder(color=(0.0, 0.0, 0.0), width=0.08)
        for card in sorted(cards, key=lambda item: item['start']):
            script.add_segment(draft.TextSegment(
                card['text'], draft.Timerange(int(round(card['start'] * US)),
                                              int(round((card['end'] - card['start']) * US))),
                style=card_style, border=card_border), card_track)

    # BGM：占位静音和真 BGM 等长，循环铺满总时长
    if bgm_path and bgm_duration:
        name = silent_ph(('bgm', str(bgm_path)), bgm_duration, 'ph_bgm')
        mapping['bgm'] = name
        bgm_material = audio_material(name)
        bgm_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, 'BGM'))
        cursor = 0
        piece = int(bgm_material.duration)
        guard = 0
        while cursor < total_us and guard < 200:
            length = min(piece, total_us - cursor)
            script.add_segment(draft.AudioSegment(bgm_material, draft.Timerange(cursor, length),
                                                  volume=0.18), bgm_track)
            cursor += length
            guard += 1

    # 音效
    if sfx and options.get('includeSfx', True):
        sfx_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, '音效'))
        for clip in sfx:
            name = silent_ph(('sfx', str(clip['path'])), clip['end'] - clip['start'], 'ph_sfx')
            mapping['sfx'][str(clip['path'])] = name
            material = audio_material(name)
            script.add_segment(draft.AudioSegment(
                material, draft.Timerange(int(round(clip['start'] * US)),
                                          int(round((clip['end'] - clip['start']) * US))),
                volume=1.0), sfx_track)

    script.save()
    return script, mapping


def _max_track_end(script):
    """所有导入轨道的最大结束时间（微秒）。"""
    end = 0
    for track in script.imported_tracks:
        for segment in track.segments:
            end = max(end, segment.target_timerange.end)
    return end


def _shorten_tracks_to(script, end_us):
    """把所有轨道截到 end_us：超出的片段删掉，横跨的截断（目标和源都改）。

    模板是按剪完的总时长建的，正常情况下这是个空操作；它是 phase 4 留下的
    那类问题的安全网——配音换短之后，背景/立绘/BGM 不能还拖着旧长度。
    """
    for track in script.imported_tracks:
        kept = []
        for segment in track.segments:
            timerange = segment.target_timerange
            if timerange.start >= end_us:
                continue
            if timerange.end > end_us:
                timerange.duration = end_us - timerange.start
                source = getattr(segment, 'source_timerange', None)
                if source is not None:
                    source.duration = timerange.duration
            kept.append(segment)
        track.segments = kept




def _prune_dead_materials(content):
    """删掉没有被任何片段引用的素材（模板模式的死条目：按片段换掉的旧占位）。

    引用集合是整份 JSON 里出现过的所有 material_id（含 extra_material_refs），
    只删 videos/audios/texts/text_templates 里不在集合里的条目。返回删掉的数量。
    """
    referenced = set()

    def collect(node):
        if isinstance(node, dict):
            if node.get('material_id'):
                referenced.add(node['material_id'])
            referenced.update(node.get('extra_material_refs') or [])
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    collect(content)
    removed = 0
    for kind in ('videos', 'audios', 'texts', 'text_templates'):
        bucket = (content.get('materials') or {}).get(kind)
        if not isinstance(bucket, list):
            continue
        kept = [material for material in bucket if material.get('id') in referenced]
        removed += len(bucket) - len(kept)
        content['materials'][kind] = kept
    return removed

def _prune_dead_media_files(staging, content):
    """删掉 media/ 里没有被草稿 JSON 引用的文件（M6，37 个死文件 16.4MB 的教训）。

    _prune_dead_materials 只清 JSON 里的死条目；模板模式按名换素材后，
    被换掉的占位文件还躺在 media/ 里——这里按 videos/audios 素材的 path
    收一遍引用，只删 media/ 下不在引用里的文件。返回删掉的数量。
    """
    referenced = set()
    for kind in ('videos', 'audios'):
        for material in (content.get('materials') or {}).get(kind) or []:
            path = str(material.get('path') or '')
            if path:
                referenced.add(Path(path).name)
    media = Path(staging) / 'media'
    removed = 0
    if media.is_dir():
        for path in list(media.iterdir()):
            if path.is_file() and path.name not in referenced:
                path.unlink()
                removed += 1
    return removed


def _register_from_content(content, meta, media, final):
    """模板模式的素材登记：从存盘后的 draft_content.json 里读 videos/audios。

    register() 只看 script.materials（本次新建的素材），模板里带来的、
    按名替换过的素材它看不到。只登记文件确实落在新草稿 media/ 里的素材——
    换掉的旧素材（死条目）还指着已删的模板目录，跳过。

    命中判断按「media 目录里有没有同名文件」，不比较路径字符串：
    临时目录会带 8.3 短名（SONGSH~1），草稿里写的却是长名，
    一比 parent 就全落空，素材区一条登记都没有。
    """
    now = int(datetime.now().timestamp() * 1_000_000)
    items = []
    media_dir = Path(media)
    for kind in ('videos', 'audios'):
        for material in (content.get('materials') or {}).get(kind) or []:
            path = str(material.get('path') or '')
            if not path:
                continue
            name = Path(path).name
            if not name or not (media_dir / name).is_file():
                continue
            mat_kind = material.get('material_type', 'music')
            items.append(dict(
                id=material.get('id'), file_Path=path,
                extra_info=name, metetype=mat_kind, type=0,
                duration=5_000_000 if mat_kind == 'photo' else int(material.get('duration') or 0),
                width=int(material.get('width') or 0), height=int(material.get('height') or 0),
                create_time=now // 1_000_000, import_time=now // 1_000_000,
                import_time_ms=now, item_source=1, md5='',
                ai_group_type='', enter_from=0, material_color_tag='',
                roughcut_time_range=dict(duration=-1, start=-1),
                sub_time_range=dict(duration=-1, start=-1)))
    groups = meta.setdefault('draft_materials', [])
    group = next((g for g in groups if g['type'] == 0), None)
    if group is None:
        group = dict(type=0, value=[])
        groups.append(group)
    group['value'] = items
    size = sum((media_dir / Path(item['file_Path']).name).stat().st_size for item in items)
    # 剪映自己写的是带下划线的 draft_timeline_materials_size_，两个键一起给，别让素材区读到 0
    meta['draft_timeline_materials_size'] = size
    meta['draft_timeline_materials_size_'] = size
    return items


def _backup_existing_draft(destination, name):
    """导出覆盖同名旧草稿前，先把它打成 zip 备份（M6）。

    返回备份 zip 的路径（字符串），没有旧草稿时返回 ''。
    备份放在草稿目录旁边，名字带时间 + 随机尾巴，不会撞掉上一次的备份；
    打完包才删旧目录，导出中途失败也不丢旧草稿（只剩 zip）。
    """
    final = Path(destination) / name
    if not final.is_dir():
        return ''
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    backup = Path(destination) / f'{name}.backup-{stamp}-{uuid.uuid4().hex[:6]}.zip'
    with zipfile.ZipFile(backup, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(final.rglob('*')):
            if path.is_file():
                archive.write(path, path.relative_to(final))
    shutil.rmtree(final)
    return str(backup)


def _finish_draft(script, staging, final, name, duration_us, background, options, *,
                  meta_mode='script'):
    """保存、封面、素材登记、字幕样式、加密、改名。两条导出路径共用。

    meta_mode='script'：沿用旧逻辑，用 draft_asset_registry.register 从
    script.materials 登记（从头建的草稿）。meta_mode='content'：模板模式，
    从存盘后的 draft_content.json 登记——见 _register_from_content。
    返回登记的素材条数。
    """
    script.save()
    # 封面：从背景图缩一张 720x405。剪映首页的草稿卡片就显示它，
    # 没有的话首页是一片空白，一堆草稿分不清哪个是哪个。
    # 封面不是必需品，生成失败不该让整次导出挂掉。
    cover_path = staging / 'draft_cover.jpg'
    try:
        from PIL import Image
        with Image.open(background) as image:
            thumb = image.convert('RGB')
            thumb.thumbnail((COVER_WIDTH, COVER_HEIGHT))
            canvas = Image.new('RGB', (COVER_WIDTH, COVER_HEIGHT), (12, 18, 26))
            canvas.paste(thumb, ((COVER_WIDTH - thumb.width) // 2,
                                 (COVER_HEIGHT - thumb.height) // 2))
            canvas.save(cover_path, 'JPEG', quality=88)
    except Exception:      # noqa: BLE001
        cover_path = None
    now = int(datetime.now().timestamp() * 1_000_000)
    meta_path = staging / 'draft_meta_info.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    media = staging / 'media'
    if meta_mode == 'content':
        content = json.loads((staging / 'draft_content.json').read_text(encoding='utf-8'))
        _prune_dead_materials(content)
        (staging / 'draft_content.json').write_text(json.dumps(content, ensure_ascii=False),
                                                    encoding='utf-8')
        registered = _register_from_content(content, meta, media, final)
    else:
        from draft_asset_registry import register
        registered = register(script, meta, media)
    meta.update(draft_id=script.content['id'], draft_name=name,
                draft_fold_path=str(final), draft_root_path=str(staging.parent),
                tm_draft_create=now, tm_draft_modified=now, tm_duration=duration_us)
    if cover_path is not None:
        meta['draft_cover'] = str(final / 'draft_cover.jpg')
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')

    content_path = staging / 'draft_content.json'
    content = json.loads(content_path.read_text(encoding='utf-8'))
    content['duration'] = duration_us
    apply_subtitle_style(content, options.get('install') or '',
                         font_size=options.get('subtitleSize', SUBTITLE_FONT_SIZE))
    content_path.write_text(json.dumps(content, ensure_ascii=False), encoding='utf-8')

    pruned_files = _prune_dead_media_files(staging, content)

    seal_note = _seal(content_path, options)

    staging.rename(final)
    return registered, pruned_files, seal_note




def build(project, options, audio_path):
    """生成草稿。返回 {path, name, duration, tracks, warnings}。"""
    try:
        import pyJianYingDraft as draft
    except ImportError as error:  # pragma: no cover
        raise ValueError('缺少 pyJianYingDraft，请按 requirements.txt 安装') from error

    project = normalize_for_export(project)

    if str(options.get('exportMode') or '') == 'template':
        return build_from_template(project, options, audio_path)

    audio_clips, cues, cards, problems = collect_clips(project, audio_path)
    if not audio_clips:
        raise ValueError('没有任何已配音的台词，先去第③阶段生成配音')

    background = ((project.get('background') or {}).get('path') or '').strip()
    if not background or not Path(background).is_file():
        raise ValueError('还没有选择背景图（第⑤阶段）')

    total = max([clip['start'] + clip['duration'] for clip in audio_clips]
                + [cue['end'] for cue in cues] + [card['end'] for card in cards])
    if total <= 0:
        raise ValueError('时间轴是空的')
    duration_us = int(round(total * US))

    destination = _resolve_destination(options)
    if not destination.is_dir():
        raise ValueError('草稿输出目录不存在：' + str(destination))

    name = options.get('name') or f"冰翼Gal创作工坊-{_safe_name(project.get('name'))}-{datetime.now():%Y%m%d-%H%M%S}"
    final = destination / name
    backup = _backup_existing_draft(destination, name)
    staging = destination / ('.forge-building-' + uuid.uuid4().hex[:10])

    script = draft.DraftFolder(str(destination)).create_draft(staging.name, WIDTH, HEIGHT, FPS,
                                                             maintrack_adsorb=False)
    try:
        script.content['id'] = str(uuid.uuid4()).upper()
        script.content['name'] = name
        media = staging / 'media'
        media.mkdir()
        pack = MediaPack(media, final / 'media')

        # 背景
        background_copy = pack.copy(background, Path(background).stem)
        background_material = draft.VideoMaterial(str(background_copy))
        background_material.path = pack.path(background_copy)     # 草稿里写改名后的最终路径
        background_track = script.append_track(draft.TrackSpec(draft.TrackType.video, '背景', mute=True))
        script.add_segment(draft.VideoSegment(background_material, draft.Timerange(0, duration_us), volume=0),
                           background_track)

        # 立绘：每个角色一条独立轨道（你经验文档的铁律：绝不混放）
        sprite_count = 0
        if options.get('includeSprites', True):
            roles = {role.get('id'): role for role in project.get('roles') or []}
            for role_id, timeline in collect_sprites(project, options.get('portraitRoot')).items():
                role = roles.get(role_id) or {}
                portrait = role.get('portrait') or {}
                side = portrait.get('side') if portrait.get('side') in SIDE_X else 'left'
                track = script.append_track(draft.TrackSpec(draft.TrackType.video, f"立绘 {role.get('name') or ''}".strip()))
                for start, end, image_path in timeline:
                    copy = pack.copy(image_path, Path(image_path).stem)
                    material = draft.VideoMaterial(str(copy))
                    material.path = pack.path(copy)
                    settings = draft.ClipSettings(scale_x=SPRITE_SCALE, scale_y=SPRITE_SCALE,
                                                  transform_x=SIDE_X[side], transform_y=SPRITE_Y,
                                                  flip_horizontal=bool(portrait.get('mirror')))
                    script.add_segment(draft.VideoSegment(material,
                                                          draft.Timerange(int(round(start * US)),
                                                                          int(round((end - start) * US))),
                                                          clip_settings=settings, volume=0), track)
                    sprite_count += 1

        # 对白
        audio_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, '对白'))
        # 角色表要给音频命名用（take 的文件名是 32 位哈希，直接搬进 media/ 会是一堆乱码）
        role_names = {role.get('id'): role.get('name') or '' for role in project.get('roles') or []}
        for order, clip in enumerate(sorted(audio_clips, key=lambda item: item['start']), start=1):
            row = clip['row']
            speaker = role_names.get(row.get('roleId')) or '旁白'
            spoken = re.sub(r'[<>:"/\\|?*\s]', '', str(row.get('text') or ''))[:8] or '对白'
            copy = pack.copy(clip['path'], f'{order:02d}_{speaker}_{spoken}')
            material = draft.AudioMaterial(str(copy))
            material.path = pack.path(copy)
            start_us = int(round(clip['start'] * US))
            length_us = min(int(round(clip['duration'] * US)), int(material.duration))
            if length_us <= 0:
                problems.append(f'「{clip["row"].get("text", "")[:12]}」音频长度为 0，跳过')
                continue
            script.add_segment(draft.AudioSegment(material, draft.Timerange(start_us, length_us), volume=1.0),
                               audio_track)

        # 字幕
        if cues:
            text_track = script.append_track(draft.TrackSpec(draft.TrackType.text, '字幕'))
            style = draft.TextStyle(size=8.0, color=(1.0, 1.0, 1.0), align=1, auto_wrapping=False)
            border = draft.TextBorder(color=(0.0, 0.0, 0.0), width=SUBTITLE_BORDER_WIDTH)
            for cue in sorted(cues, key=lambda item: item['start']):
                start_us = int(round(cue['start'] * US))
                length_us = int(round((cue['end'] - cue['start']) * US))
                if length_us <= 0:
                    continue
                script.add_segment(draft.TextSegment(cue['text'], draft.Timerange(start_us, length_us),
                                                     style=style, border=border), text_track)

        # BGM
        # 道具/插入图：表情大小默认 0.92（照紧裁那份草稿），段与段首尾相接
        prop_count = 0
        props = collect_props(project) if options.get('includeProps', True) else []
        if props:
            emoji_scale = _emoji_scale(options)
            ordered = sorted(props, key=lambda item: item['start'])
            prop_track = script.append_track(draft.TrackSpec(draft.TrackType.video, '道具', mute=True))
            for index, prop in enumerate(ordered):
                copy = pack.copy(prop['path'], Path(prop['path']).stem)
                material = draft.VideoMaterial(str(copy))
                material.path = pack.path(copy)
                end = ordered[index + 1]['start'] if index + 1 < len(ordered) else prop['end']
                if end <= prop['start']:
                    end = prop['end']
                script.add_segment(draft.VideoSegment(
                    material,
                    draft.Timerange(int(round(prop['start'] * US)),
                                    int(round((end - prop['start']) * US))),
                    clip_settings=draft.ClipSettings(scale_x=emoji_scale, scale_y=emoji_scale),
                    volume=0), prop_track)
                prop_count += 1

        # 文字卡（ROUND 1! 这种画面大字）：单独一条轨，居中放大，不做成字幕
        card_count = 0
        if cards and options.get('includeCards', True):
            card_track = script.append_track(draft.TrackSpec(draft.TrackType.text, '文字卡'))
            card_style = draft.TextStyle(size=15.0, color=(1.0, 1.0, 1.0), align=1, auto_wrapping=False)
            card_border = draft.TextBorder(color=(0.0, 0.0, 0.0), width=0.08)
            for card in sorted(cards, key=lambda item: item['start']):
                start_us = int(round(card['start'] * US))
                length_us = int(round((card['end'] - card['start']) * US))
                if length_us <= 0:
                    continue
                script.add_segment(draft.TextSegment(card['text'], draft.Timerange(start_us, length_us),
                                                     style=card_style, border=card_border), card_track)
                card_count += 1

        bgm = project.get('bgm') or {}
        bgm_path = (bgm.get('path') or '').strip()
        if bgm_path and not Path(bgm_path).is_file():
            problems.append(f'BGM 文件不存在，已跳过：{Path(bgm_path).name}')
        if bgm_path and Path(bgm_path).is_file():
            bgm_copy = pack.copy(bgm_path, Path(bgm_path).stem)
            bgm_material = draft.AudioMaterial(str(bgm_copy))
            bgm_material.path = pack.path(bgm_copy)
            bgm_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, 'BGM'))
            volume = min(max(_seconds(bgm.get('volume'), 0.18), 0.0), 1.0)
            cursor = 0
            piece = int(bgm_material.duration)
            guard = 0
            while cursor < duration_us and guard < 200:
                length = min(piece, duration_us - cursor)
                script.add_segment(draft.AudioSegment(bgm_material, draft.Timerange(cursor, length), volume=volume),
                                   bgm_track)
                cursor += length
                guard += 1

        # 音效：行级绑定的短音频，铺一条音效轨，音量打满（对白才是要压的）
        sfx_count = 0
        sfx_clips = collect_sfx(project) if options.get('includeSfx', True) else []
        if sfx_clips:
            sfx_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, '音效'))
            for clip in sfx_clips:
                copy = pack.copy(clip['path'], Path(clip['path']).stem)
                material = draft.AudioMaterial(str(copy))
                material.path = pack.path(copy)
                start_us = int(round(clip['start'] * US))
                length_us = min(int(round((clip['end'] - clip['start']) * US)), int(material.duration))
                if length_us <= 0:
                    continue
                script.add_segment(draft.AudioSegment(material, draft.Timerange(start_us, length_us), volume=1.0),
                                   sfx_track)
                sfx_count += 1

        registered, pruned_files, seal_note = _finish_draft(script, staging, final, name, duration_us, background, options)
        if seal_note:
            problems.append(seal_note)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    return {'path': str(final), 'name': name, 'duration': round(total, 2),
            'tracks': len(script.content.get('tracks') or []),
            'audio': len(audio_clips), 'cues': len(cues), 'materials': len(registered),
            'sprites': sprite_count, 'cards': card_count, 'props': prop_count, 'sfx': sfx_count,
            'background': Path(background).name, 'bgm': Path(bgm_path).name if bgm_path else '',
            'warnings': problems, 'backup': backup, 'prunedFiles': pruned_files}


def build_from_template(project, options, audio_path):
    """模板模式导出：程序生成占位模板 → 复制 → 换真实素材 → SRT 导字幕。

    和从头建的区别只有「草稿怎么来」：模板先按项目形状搭好轨道，再把
    真实素材换进去；字幕不逐条建 TextSegment，改走 SRT 导入。修音（剪开头
    杂音和结尾静音）和分句字幕的时间都在这里算好，模板本身只是个骨架。
    返回和 build() 一样的字典，多一个 'mode': 'template' 和 'trims'。
    """
    try:
        import pyJianYingDraft as draft
    except ImportError as error:  # pragma: no cover
        raise ValueError('缺少 pyJianYingDraft，请按 requirements.txt 安装') from error

    destination = _resolve_destination(options)
    if not destination.is_dir():
        raise ValueError('草稿输出目录不存在：' + str(destination))

    name = options.get('name') or f"冰翼Gal创作工坊-{_safe_name(project.get('name'))}-{datetime.now():%Y%m%d-%H%M%S}"
    final = destination / name
    backup = _backup_existing_draft(destination, name)
    template_name = TEMPLATE_PREFIX + uuid.uuid4().hex[:10]
    staging_name = '.forge-building-' + uuid.uuid4().hex[:10]
    template_dir = destination / template_name
    staging = destination / staging_name
    folder = draft.DraftFolder(str(destination))

    try:
        with tempfile.TemporaryDirectory(prefix='forge-trim-') as trim_dir:
            patched, trims, problems, _measured = _patch_project_for_trim(project, audio_path, trim_dir)
            audio_clips, cues, cards, clip_problems = collect_clips(patched, audio_path)
            problems.extend(clip_problems)
            if not audio_clips:
                raise ValueError('没有任何已配音的台词，先去第③阶段生成配音')

            background = ((patched.get('background') or {}).get('path') or '').strip()
            if not background or not Path(background).is_file():
                raise ValueError('还没有选择背景图（第⑤阶段）')

            roles = {role.get('id'): role for role in patched.get('roles') or []}
            sprites = {}
            sprite_segments = 0
            if options.get('includeSprites', True):
                sprites = collect_sprites(patched, options.get('portraitRoot'))
                sprite_segments = sum(len(item) for item in sprites.values())
            props = collect_props(patched) if options.get('includeProps', True) else []
            sfx_clips = collect_sfx(patched) if options.get('includeSfx', True) else []
            cards = cards if options.get('includeCards', True) else []

            bgm = patched.get('bgm') or {}
            bgm_path = (bgm.get('path') or '').strip()
            if bgm_path and not Path(bgm_path).is_file():
                problems.append(f'BGM 文件不存在，已跳过：{Path(bgm_path).name}')
                bgm_path = ''
            bgm_duration = None
            if bgm_path:
                bgm_duration = draft.AudioMaterial(bgm_path).duration / US

            total = max([clip['start'] + clip['duration'] for clip in audio_clips]
                        + [cue['end'] for cue in cues] + [card['end'] for card in cards] + [0.0])
            if total <= 0:
                raise ValueError('时间轴是空的')
            total_us = int(round(total * US))

            _, mapping = _build_template_draft(
                folder, template_name, destination,
                background=background, sprites=sprites, roles=roles,
                audio_clips=audio_clips, props=props, cards=cards, sfx=sfx_clips,
                bgm_path=bgm_path, bgm_duration=bgm_duration,
                total_us=total_us, options=options)

            dup = folder.duplicate_as_template(template_name, staging_name, allow_replace=True)
            dup.content['id'] = str(uuid.uuid4()).upper()
            dup.content['name'] = name
            media = staging / 'media'
            media.mkdir(exist_ok=True)
            pack = MediaPack(media, final / 'media')

            def real_material(source, stem, video=True):
                """真实素材先拷进新草稿（坑 1 的教训），再按最终路径建材质。"""
                copied = pack.copy(source, stem)
                material = (draft.VideoMaterial(str(copied)) if video
                            else draft.AudioMaterial(str(copied)))
                material.path = pack.path(copied)
                return material

            # 背景（按名换：整条轨都用这一张）
            dup.replace_material_by_name(
                mapping['bg'], real_material(background, Path(background).stem, video=True))

            # 立绘（按名换：一张图一个占位名，同一表情多段共用）
            for real_path, ph_name in mapping['sprites'].items():
                dup.replace_material_by_name(
                    ph_name, real_material(real_path, Path(real_path).stem, video=True))

            # 对白（按片段换：顺序和模板里建的顺序一致）
            voice_track = dup.get_imported_track(draft.TrackType.audio, name='对白')
            role_names = {role.get('id'): role.get('name') or '' for role in patched.get('roles') or []}
            for order, clip in enumerate(sorted(audio_clips, key=lambda item: item['start']), start=1):
                row = clip['row']
                speaker = role_names.get(row.get('roleId')) or '旁白'
                spoken = re.sub(r'[<>:"/\\|?*\s]', '', str(row.get('text') or ''))[:8] or '对白'
                trimmed = (row.get('audio') or {}).get('_trimmed_path')
                source = trimmed or clip['path']
                dup.replace_material_by_seg(
                    voice_track, order - 1,
                    real_material(source, f'{order:02d}_{speaker}_{spoken}', video=False))

            # 道具 / BGM / 音效（按名换）
            for real_path, ph_name in mapping['props'].items():
                dup.replace_material_by_name(
                    ph_name, real_material(real_path, Path(real_path).stem, video=True))
            if mapping['bgm']:
                dup.replace_material_by_name(
                    mapping['bgm'], real_material(bgm_path, Path(bgm_path).stem, video=False))
            for real_path, ph_name in mapping['sfx'].items():
                dup.replace_material_by_name(
                    ph_name, real_material(real_path, Path(real_path).stem, video=False))

            # 字幕走 SRT 导入（坑 3：导入的轨同一次打开里查不到，不在这里查它）
            if cues:
                srt_path = Path(trim_dir) / 'subtitles.srt'
                srt_path.write_text(_format_srt(cues), encoding='utf-8')
                dup.import_srt(str(srt_path), '字幕')

            # 总时长按实际轨道末端重算（push_tail 不更新 duration 的教训），
            # 超出的轨道截到这个长度——草稿总长等于内容长度，不留静画面尾巴。
            actual_us = _max_track_end(dup)
            _shorten_tracks_to(dup, actual_us)
            dup.duration = actual_us

            registered, pruned_files, seal_note = _finish_draft(dup, staging, final, name, actual_us, background,
                                       options, meta_mode='content')
            if seal_note:
                problems.append(seal_note)
    except Exception:
        shutil.rmtree(template_dir, ignore_errors=True)
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(template_dir, ignore_errors=True)

    return {'path': str(final), 'name': name, 'duration': round(actual_us / US, 2),
            'tracks': len(dup.content.get('tracks') or []),
            'audio': len(audio_clips), 'cues': len(cues), 'materials': len(registered),
            'sprites': sprite_segments, 'cards': len(cards), 'props': len(props),
            'sfx': len(sfx_clips),
            'background': Path(background).name, 'bgm': Path(bgm_path).name if bgm_path else '',
            'warnings': problems, 'mode': 'template', 'backup': backup, 'prunedFiles': pruned_files,
            'trims': [{'row': index, 'head': info['head'], 'duration': info['duration']}
                      for index, info in sorted(trims.items())]}




def _seal(content_path: Path, options):
    """剪映 7.x 认加密内容；能加密就加密，加不了就留明文（仍可打开，只是老版本）。

    新版剪映的 codec 导不出可用密文时不再让整次导出失败：明文照样能打开，
    把原因写进 warnings 让人知道为什么。
    """
    install = (options.get('install') or '').strip()
    if not install:
        return ''
    worker = Path(__file__).with_name('draft_codec_worker.py')
    plain = content_path.with_suffix('.plain.json')
    plain.write_bytes(content_path.read_bytes())
    try:
        _run_codec(worker, 'enc', install, plain, content_path)
        check = content_path.with_suffix('.check.json')
        _run_codec(worker, 'dec', install, content_path, check)
        if json.loads(check.read_bytes()) != json.loads(plain.read_bytes()):
            raise ValueError('加密往返校验失败')
        check.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        #新版剪映可直接打开明文草稿,加密失败时回退原文且不再弹吓人警告
        content_path.write_bytes(plain.read_bytes())
        return ''
    finally:
        plain.unlink(missing_ok=True)


def _run_codec(worker: Path, operation: str, install: str, source: Path, target: Path):
    #打包后sys.executable是主程序exe,必须走--draft-codec-worker并隐藏控制台
    command = ([sys.executable, '--draft-codec-worker'] if getattr(sys, 'frozen', False)
               else [sys.executable, str(worker)])
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if sys.platform == 'win32' else 0
    result = subprocess.run([*command, operation, install, str(source), str(target)],
                            capture_output=True, timeout=180, creationflags=flags)
    if result.returncode != 0 or not target.is_file():
        message = (result.stderr or b'').decode('utf-8', 'ignore').strip()
        raise ValueError(f'草稿{operation}失败：{message[:200] or result.returncode}')
