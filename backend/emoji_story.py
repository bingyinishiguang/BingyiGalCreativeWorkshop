"""导出 v1「表情包讲故事」：只读表情包库与固定 16:9 画面素材。

故事、配音和字幕仍由上层现有能力提供。本模块只负责扫描图片、限制读取范围、
生成黑底/透明居中画面，以及把前端段落整理成 forge_export 认识的项目形状。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path, PurePosixPath

from PIL import Image

import media_paths

# 开发机上的表情库位置；设置里选过就用设置里的（见 media_paths）。
DEFAULT_LIBRARY_ROOT = Path(r'F:\Tools\SourceTools\tool-douyin-emoji\emoji-download')
GALGAME_DIR = 'galgame表情包'
OTHER_DIR = '不属于galgame的表情包'
ALLOWED_EXTENSIONS = {'.png', '.webp', '.gif', '.jpg', '.jpeg'}
AUDIO_EXTENSIONS = {'.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.wma',
                    '.opus', '.aiff', '.aif', '.mp4', '.mov'}
AUDIO_ID_PATTERN = re.compile(r'[0-9a-f]{16}\.wav')
AUDIO_MAX_SECONDS = 600
WIDTH, HEIGHT = 1920, 1080
# 与剪映字幕 x=0、y=-788 配套的画面安全区（像素坐标，原点为左上）。
# 字幕顶部保守按 840px 预留，图片最下只能到 740px，至少留 100px 呼吸空间。
SUBTITLE_REFERENCE_X, SUBTITLE_REFERENCE_Y = 0, -788
SUBTITLE_SAFE_TOP = 840
SUBTITLE_GAP = 100
EMOJI_TOP, EMOJI_BOTTOM = 275, SUBTITLE_SAFE_TOP - SUBTITLE_GAP
# 画面里只放表情，不抢字幕。对照成片《纸片人心事01》量过：表情基本落在画面正中
# （中心约 505px），高的约 430 到 465px，宽的不到 460px；不再顶在上半屏。
EMOJI_MAX_WIDTH, EMOJI_MAX_HEIGHT = 460, 465
CANVAS_LAYOUT_VERSION = 4
EMOJI_LIBRARY_SUBDIR = '抖音下载'
_THUMB_LOCK = threading.Lock()
# 分页浏览时同一目录的元数据快照最多复用30秒；增删/切库/刷新都会主动失效。
_SCAN_CACHE_TTL = 30.0


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def _safe_label(value: str, limit: int = 20) -> str:
    text = re.sub(r'[^\w\u4e00-\u9fff-]+', '_', str(value or '')).strip('_')
    text = re.sub(r'_+', '_', text)[:limit].strip('_')
    return text or '表情'


def _is_hash_name(stem: str) -> bool:
    text = str(stem or '')
    return bool(
        re.fullmatch(r'[0-9a-f]{16,}', text, re.IGNORECASE)
        or re.fullmatch(r'sticker_[0-9a-f]+', text, re.IGNORECASE)
    )


def _short_suffix(stem: str) -> str:
    cleaned = re.sub(r'[^0-9a-z]', '', str(stem or '').lower())
    return cleaned[-4:] or '0000'


NAME_PATTERN = re.compile(r'^(?P<emotion>[\u4e00-\u9fff]{1,4})-(?P<body>[^-]{1,40})(?:-(?P<index>\d{1,4}))?$')
NAMELESS_PREFIX = '无字'


def parse_sticker_name(stem: str):
    """认 `情绪-文字-序号` 这种命名，返回情绪、正文和序号。

    新库按情绪前缀归档，前缀“无字”说明图上没有字；这两条不用识图就能用。
    旧库的 sticker_xxx 与普通名字认不出来，返回 None，仍走 AI 认图。
    """
    match = NAME_PATTERN.match(str(stem or '').strip())
    if not match:
        return None
    emotion = match.group('emotion')
    body = match.group('body').strip()
    if not body:
        return None
    has_text = emotion != NAMELESS_PREFIX
    return {
        'emotion': emotion,
        'body': body,
        'index': match.group('index') or '',
        'hasText': has_text,
        'text': body if has_text else '',
        'tags': [emotion] if has_text else [emotion, body],
        'desc': body if has_text else f'{emotion}，{body}',
    }


def name_knowledge(item):
    """把命名转成和 AI 认图同形的条目，供排表情直接用。"""
    derived = item.get('derived') if isinstance(item, dict) else None
    if not derived:
        return None
    return {
        'version': 'name',
        'hasText': bool(derived['hasText']),
        'text': derived['text'],
        'tags': list(derived['tags']),
        'desc': derived['desc'],
        'from': 'name',
    }


class EmojiStory:
    def __init__(self, data_root, library_root=None):
        self.root = Path(data_root)
        self.settings_path = self.root / 'settings.json'
        self._explicit_root = Path(library_root) if library_root else None
        self._scan_cache = None
        self._scan_cache_root = ''
        self._scan_cache_at = 0.0
        self._scan_lock = threading.Lock()

    def _library_root(self, saved=None):
        """表情库根：构造时传的 > 设置里的素材目录 > 本页存过的 > 开发机老路径。"""
        if self._explicit_root:
            return self._explicit_root
        shared = media_paths.get('emojiLibrary')
        if shared:
            return Path(shared)
        if saved:
            return Path(str(saved))
        return DEFAULT_LIBRARY_ROOT

    def settings(self):
        try:
            value = json.loads(self.settings_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            value = {}
        root = self._library_root(value.get('libraryRoot'))
        favorites = value.get('favorites') if isinstance(value.get('favorites'), list) else []
        return {'libraryRoot': str(root), 'favorites': list(dict.fromkeys(map(str, favorites)))[:2000]}

    def set_root(self, value):
        target = Path(str(value or '')).expanduser()
        if not target.is_dir():
            raise ValueError('表情包目录不存在')
        settings = self.settings()
        settings['libraryRoot'] = str(target.resolve())
        _atomic_json(self.settings_path, settings)
        # 和设置页的素材目录共用一份，别让两处各记一个
        try:
            media_paths.save({'emojiLibrary': str(target)})
        except ValueError:
            pass
        self._invalidate_scan_cache()
        return self.scan(limit=60)

    @property
    def library_root(self):
        return Path(self.settings()['libraryRoot'])

    def _invalidate_scan_cache(self):
        with self._scan_lock:
            self._scan_cache = None
            self._scan_cache_root = ''
            self._scan_cache_at = 0.0

    def _raw_items(self, refresh=False):
        """返回全库元数据；同一目录30秒内复用快照，避免每翻一页重扫一万个文件。"""
        root = self.library_root
        if not root.is_dir():
            raise ValueError('表情包目录不存在，请重新选择')
        key = str(root)
        now = time.monotonic()
        with self._scan_lock:
            cached = self._scan_cache
            if (not refresh and cached is not None and self._scan_cache_root == key
                    and now - self._scan_cache_at < _SCAN_CACHE_TTL):
                return list(cached), root
        favorites = set(self.settings()['favorites'])
        items = []
        #Windows遇到不受信任的挂载点时rglob会抛WinError448,用os.walk忽略异常目录
        for dirpath, _dirnames, filenames in os.walk(root, onerror=lambda _err: None):
            parent = Path(dirpath)
            for filename in filenames:
                path = parent / filename
                if not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
                    continue
                relative = path.relative_to(root).as_posix()
                first = PurePosixPath(relative).parts[0] if PurePosixPath(relative).parts else ''
                item_category = 'galgame' if first == GALGAME_DIR else 'other'
                stem = path.stem
                if _is_hash_name(stem):
                    parent_name = path.parent.name
                    if parent_name and parent_name not in (GALGAME_DIR, OTHER_DIR):
                        stem = f'{parent_name}表情'
                    else:
                        label = 'Galgame' if item_category == 'galgame' else '其他角色'
                        stem = f'{label}表情{_short_suffix(stem)}'
                # “带字”需要可靠的图像识别；没有识别结果时不伪造标签。
                # 新库命名自带情绪和字面，先按命名填一版，AI 认过的再覆盖。
                derived = parse_sticker_name(stem)
                items.append({
                    'id': relative,
                    'name': stem,
                    'category': item_category,
                    'categoryLabel': 'Galgame' if item_category == 'galgame' else '其他角色',
                    'hasText': derived['hasText'] if derived else None,
                    'emotion': derived['emotion'] if derived else '',
                    'derived': derived,
                    'favorite': relative in favorites,
                    'url': '/api/emoji-story/image?id=' + __import__('urllib.parse', fromlist=['quote']).quote(relative),
                    'thumbUrl': '/api/emoji-story/thumb?id=' + __import__('urllib.parse', fromlist=['quote']).quote(relative),
                })
        items.sort(key=lambda item: (
            0 if item['favorite'] else 1,
            0 if item['category'] == 'galgame' else 1,
            item['id'].lower(),
        ))
        with self._scan_lock:
            self._scan_cache = list(items)
            self._scan_cache_root = key
            self._scan_cache_at = time.monotonic()
        return items, root

    def scan(self, offset=0, limit=None, search='', category='all', favorite=False, refresh=False, ids=None):
        """扫表情包库；带分页时只返回一页，前端不必一次渲染整库。

        不带 offset/limit 的旧调用仍然返回全量，导出页的图片选择器继续可用。
        同一目录30秒内复用元数据快照；refresh=True 用于“刷新表情包”强制重扫。
        ids 用来按已知图片ID批量取元数据，恢复旧草稿时不必读整库。
        """
        items, root = self._raw_items(refresh=refresh)
        all_total = len(items)
        if ids:
            wanted = {str(item) for item in ids if str(item).strip()}
            items = [item for item in items if item['id'] in wanted]
        # AI 认过的表情带上“带字/字面/标签/画面”；新库命名自带这四样，AI 结果优先覆盖。
        knowledge = self.ai_knowledge()
        detected = named = 0
        enriched = []
        for item in items:
            entry = knowledge.get(item['id'])
            if isinstance(entry, dict) and entry.get('version'):
                detected += 1
                item = dict(item, hasText=bool(entry.get('hasText')), text=str(entry.get('text') or ''),
                            tags=list(entry.get('tags') or []), desc=str(entry.get('desc') or ''))
            elif item.get('derived'):
                named += 1
                derived = item['derived']
                item = dict(item, text=derived['text'], tags=list(derived['tags']), desc=derived['desc'])
            enriched.append(item)
        items = enriched
        needle = str(search or '').strip().lower()
        if category in ('galgame', 'other'):
            items = [item for item in items if item['category'] == category]
        if favorite:
            items = [item for item in items if item['favorite']]
        if needle:
            items = [
                item for item in items
                if needle in item['name'].lower()
                or needle in item['id'].lower()
                or needle in item['categoryLabel'].lower()
                or needle in item.get('text', '').lower()
                or needle in item.get('desc', '').lower()
                or any(needle in str(tag).lower() for tag in item.get('tags') or [])
            ]
        total = len(items)
        start = max(0, int(offset or 0))
        page_size = max(1, min(int(limit), 500)) if limit else None
        page = items[start:start + page_size] if page_size else items[start:]
        return {
            'root': str(root),
            'items': page,
            'total': total,
            'allTotal': all_total,
            'offset': start,
            'limit': page_size or total,
            'hasMore': start + len(page) < total,
            'galgame': sum(item['category'] == 'galgame' for item in items),
            'other': sum(item['category'] == 'other' for item in items),
            'textDetection': 'ai' if detected else ('name' if named else 'unavailable'),
        }

    def ai_knowledge(self):
        """AI 认图结果（带字、字面、标签、画面）；文件不存在或损坏时返回空字典。"""
        try:
            from emoji_arrange import load_knowledge
            return load_knowledge(self)
        except Exception:
            return {}

    def resolve(self, item_id):
        relative = PurePosixPath(str(item_id or ''))
        if not relative.parts or relative.is_absolute() or '..' in relative.parts or '\\' in str(item_id):
            raise ValueError('表情包路径不正确')
        root = self.library_root.resolve()
        target = (root / Path(*relative.parts)).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError('表情包不存在')
        if target.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError('不支持这种图片格式')
        return target

    def image(self, item_id):
        return self.resolve(item_id)

    def thumb(self, item_id, size=160):
        """表情包缩略图：按源文件修改时间落盘缓存，列表不再直接加载原图。"""
        source = self.resolve(item_id)
        side = max(48, min(int(size or 160), 480))
        stat = source.stat()
        digest = hashlib.sha1(
            f'{source}|{stat.st_mtime_ns}|{stat.st_size}|{side}'.encode('utf-8')
        ).hexdigest()
        target = self.root / 'thumb-cache' / f'{digest}.png'
        if target.is_file():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        with _THUMB_LOCK:
            if target.is_file():
                return target
            with Image.open(source) as opened:
                try:
                    opened.seek(0)
                except EOFError:
                    pass
                image = opened.convert('RGBA')
            image.thumbnail((side, side), Image.Resampling.LANCZOS)
            temporary = tempfile.NamedTemporaryFile(
                dir=target.parent, prefix='.thumb-', suffix='.png', delete=False
            )
            temporary.close()
            try:
                image.save(temporary.name, 'PNG')
                os.replace(temporary.name, target)
            finally:
                if os.path.exists(temporary.name):
                    os.unlink(temporary.name)
        return target

    def favorite(self, item_id, value):
        target = self.resolve(item_id)
        relative = target.relative_to(self.library_root.resolve()).as_posix()
        settings = self.settings()
        favorites = set(settings['favorites'])
        if value:
            favorites.add(relative)
        else:
            favorites.discard(relative)
        settings['favorites'] = sorted(favorites)
        _atomic_json(self.settings_path, settings)
        self._invalidate_scan_cache()
        return {'id': relative, 'favorite': bool(value)}

    def black_background(self):
        target = self.root / 'black-1920x1080.png'
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (WIDTH, HEIGHT), (0, 0, 0)).save(target, 'PNG')
        return target

    def canvas(self, item_id):
        """生成透明 16:9 画布，表情包居中；GIF 静态取第一帧，不假装支持动图。"""
        source = self.resolve(item_id)
        stat = source.stat()
        relative = source.relative_to(self.library_root.resolve())
        parent = relative.parent.name if len(relative.parts) > 1 else ''
        label = source.stem if not _is_hash_name(source.stem) else ''
        if parent and parent not in (GALGAME_DIR, OTHER_DIR):
            label = f'{parent}_{label}' if label else parent
        if not label:
            first = relative.parts[0] if relative.parts else ''
            category_label = 'Galgame' if first == GALGAME_DIR else '其他'
            label = f'{category_label}{_short_suffix(source.stem)}'
        label = _safe_label(label)
        digest = hashlib.sha1(f'v{CANVAS_LAYOUT_VERSION}|{source}|{stat.st_mtime_ns}|{stat.st_size}'.encode('utf-8')).hexdigest()
        # 剪映素材列表直接显示文件名；不再用纯 hash 命名。
        target = self.root / 'canvas' / f'表情_{label}_{digest[:8]}.png'
        if target.is_file():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(source) as opened:
            try:
                opened.seek(0)
            except EOFError:
                pass
            image = opened.convert('RGBA')
        # 小图也放大、大图缩小，始终等比例填入同一安全框；不沿用原图像素大小。
        scale = min(EMOJI_MAX_WIDTH / image.width, EMOJI_MAX_HEIGHT / image.height)
        resized = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(resized, Image.Resampling.LANCZOS)
        canvas = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
        # 在字幕上方的安全区居中，任何图片底边都不越过 EMOJI_BOTTOM。
        x = (WIDTH - image.width) // 2
        y = EMOJI_TOP + (EMOJI_BOTTOM - EMOJI_TOP - image.height) // 2
        canvas.alpha_composite(image, (x, y))
        canvas.save(target, 'PNG')
        return target

    def import_files(self, files, subdir=EMOJI_LIBRARY_SUBDIR):
        """把下载好的表情收进表情包讲故事库，按序号命名，避免剪映里出现纯 hash。

        files 可以是路径，也可以是 douyin_emoji.download() 返回的 {path, file, id}。
        同一张图重复导入会复用已有文件；不同图同名时顺延编号。
        """
        root = self.library_root
        if not root.is_dir():
            raise ValueError('表情包目录不存在，请先设置表情包讲故事素材库')
        target_dir = root / OTHER_DIR / _safe_label(subdir, 30)
        target_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for serial, entry in enumerate(files or [], start=1):
            raw = entry.get('path') if isinstance(entry, dict) else entry
            source = Path(str(raw or '')).expanduser()
            if not source.is_file() or source.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue
            suffix = source.suffix.lower()
            stem = source.stem
            if _is_hash_name(stem) or stem.startswith('sticker_'):
                stem = f'抖音表情_{serial:03d}'
            base = _safe_label(stem, 28)
            target = target_dir / f'{base}{suffix}'
            counter = 2
            while target.is_file():
                try:
                    if target.read_bytes() == source.read_bytes():
                        break
                except OSError:
                    pass
                target = target_dir / f'{base}_{counter}{suffix}'
                counter += 1
            else:
                shutil.copy2(source, target)
            relative = target.relative_to(root.resolve()).as_posix()
            results.append({
                'id': relative,
                'name': target.stem,
                'path': str(target),
                'url': '/api/emoji-story/image?id=' + __import__('urllib.parse', fromlist=['quote']).quote(relative),
            })
        if results:
            self._invalidate_scan_cache()
        return {
            'folder': str(target_dir),
            'imported': len(results),
            'items': results,
            'total': len(results),
        }

    @property
    def audio_root(self):
        target = self.root / 'imported-audio'
        target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _wav_duration(path):
        try:
            with wave.open(str(path), 'rb') as stream:
                rate = stream.getframerate()
                return stream.getnframes() / rate if rate else 0.0
        except (wave.Error, EOFError, OSError):
            return 0.0

    @staticmethod
    def _is_pcm16_wav(path):
        try:
            with wave.open(str(path), 'rb') as stream:
                # 立体声不在这里放行：后面切整篇配音按单声道写，会把时长切半。
                return (stream.getcomptype() == 'NONE' and stream.getsampwidth() == 2
                        and stream.getnchannels() == 1)
        except (wave.Error, EOFError, OSError):
            return False

    def import_audio(self, filename, content):
        """把外部配音收进自己的目录，并统一转成 16-bit PCM WAV。

        不存原始路径，只回 audioId；分析、试听、导出都按这个 id 找文件。
        """
        name = Path(str(filename or '')).name
        suffix = Path(name).suffix.lower()
        if not name or suffix not in AUDIO_EXTENSIONS:
            raise ValueError('这个音频格式不认，换 WAV、MP3、M4A 这类常用的')
        if not content:
            raise ValueError('音频文件是空的')
        digest = hashlib.sha256(content).hexdigest()[:16]
        audio_id = f'{digest}.wav'
        target = self.audio_root / audio_id
        if target.is_file() and self._wav_duration(target) > 0:
            return {'id': audio_id, 'name': name, 'duration': round(self._wav_duration(target), 3),
                    'size': target.stat().st_size,
                    'mediaUrl': '/api/emoji-story/audio?id=' + audio_id}

        temporary = self.audio_root / f'.{digest}{suffix}'
        temporary.write_bytes(content)
        try:
            if suffix == '.wav' and self._is_pcm16_wav(temporary):
                shutil.move(str(temporary), str(target))
            else:
                ffmpeg = shutil.which('ffmpeg')
                if not ffmpeg:
                    try:
                        from media_ffmpeg import ffmpeg as bundled_ffmpeg
                        ffmpeg = bundled_ffmpeg()
                    except Exception as error:
                        raise ValueError('这个格式需要 FFmpeg 转成 WAV 才能导入；也可以先在配音工具里导出 WAV') from error
                result = subprocess.run(
                    [str(ffmpeg), '-nostdin', '-y', '-v', 'error', '-i', str(temporary),
                     '-vn', '-ac', '1', '-ar', '44100', '-acodec', 'pcm_s16le', str(target)],
                    capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0)
                if result.returncode != 0 or not target.is_file():
                    try:
                        if target.is_file():
                            target.unlink()
                    except OSError:
                        pass
                    raise ValueError('音频转 WAV 失败，请换一个文件或检查 FFmpeg')
        finally:
            try:
                temporary.unlink()
            except OSError:
                pass
        duration = self._wav_duration(target)
        if not 0 < duration <= AUDIO_MAX_SECONDS:
            try:
                target.unlink()
            except OSError:
                pass
            raise ValueError('单段配音须在 0 到 10 分钟之间')
        return {'id': audio_id, 'name': name, 'duration': round(duration, 3),
                'size': target.stat().st_size,
                'mediaUrl': '/api/emoji-story/audio?id=' + audio_id}

    def synthesize_edge_tts(self, text, voice='zh-CN-YunxiNeural', rate='+0%', pitch='+0Hz'):
        #免费联网微软Edge语音,合成mp3后复用import_audio转16-bit单声道WAV
        content_text = str(text or '').strip()
        if not content_text:
            raise ValueError('缺少要合成的文字')
        if len(content_text) > 6000:
            raise ValueError('单次配音文字太长，建议控制在6000字以内')
        voice_name = str(voice or 'zh-CN-YunxiNeural').strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{3,80}', voice_name):
            raise ValueError('Edge音色名格式不正确')
        rate_str = str(rate or '+0%').strip()
        if not re.fullmatch(r'[+-]\d{1,3}%', rate_str):
            raise ValueError('语速格式应为 +10% 或 -10%')
        pitch_str = str(pitch or '+0Hz').strip()
        if not re.fullmatch(r'[+-]\d{1,3}Hz', pitch_str):
            raise ValueError('音调格式应为 +5Hz 或 -5Hz')
        try:
            import asyncio
            import edge_tts
        except ImportError as error:
            raise ValueError('还没安装 edge-tts 组件') from error

        async def _run():
            communicator = edge_tts.Communicate(content_text, voice_name, rate=rate_str, pitch=pitch_str)
            chunks = []
            async for chunk in communicator.stream():
                if chunk.get('type') == 'audio':
                    chunks.append(chunk['data'])
            return b''.join(chunks)

        try:
            audio_bytes = asyncio.run(asyncio.wait_for(_run(), timeout=120))
        except Exception as error:
            raise ValueError(f'Edge联网配音失败（微软接口偶尔不稳，检查网络后重试）：{error}') from error
        if not audio_bytes:
            raise ValueError('Edge配音没有返回音频内容，稍后再试')
        return self.import_audio(f'edge-{voice_name}.mp3', audio_bytes)

    def audio_path(self, audio_id):
        value = str(audio_id or '').strip()
        if not AUDIO_ID_PATTERN.fullmatch(value):
            raise ValueError('音频编号不正确')
        target = self.audio_root / value
        if not target.is_file():
            raise ValueError('导入的音频不存在，请重新导入')
        return target

    @staticmethod
    def _cut_wav(source, target, start, end):
        """从一条 PCM16 WAV 里截 [start, end) 写进 target，不重采样。"""
        with wave.open(str(source), 'rb') as reader:
            rate = reader.getframerate()
            begin = max(0, int(round(start * rate)))
            count = max(1, int(round((end - start) * rate)))
            reader.setpos(min(begin, reader.getnframes()))
            frames = reader.readframes(count)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.part')
        with wave.open(str(temporary), 'wb') as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(rate)
            writer.writeframes(frames)
        os.replace(temporary, target)

    @staticmethod
    def _row_boundaries(path, duration, texts):
        """整篇配音切成 N 段：语音段刚好对上段数就直接用语音段，
        否则按每段字数比例分，再把切点吸到最近的真停顿上。"""
        from forge_subtitle import speech_segments
        try:
            segments = speech_segments(path)
        except Exception as error:  # noqa: BLE001
            raise ValueError('这段配音读不出波形，换一条试试') from error
        if len(segments) == len(texts):
            return [(max(0.0, seg[0] - 0.02), min(duration, seg[1] + 0.06))
                    for seg in segments]
        speech_start, speech_end = segments[0][0], segments[-1][1]
        if speech_end - speech_start < 0.3:
            raise ValueError('这段配音里没听到声音，检查文件')
        pauses = sorted((segments[index][1] + segments[index + 1][0]) / 2
                        for index in range(len(segments) - 1))
        weights = [max(1, len(text)) for text in texts]
        total = sum(weights)
        span = speech_end - speech_start
        edges = [speech_start]
        cursor = speech_start
        for weight in weights[:-1]:
            cursor += span * weight / total
            near = [point for point in pauses if abs(point - cursor) <= 0.6]
            chosen = min(near, key=lambda point: abs(point - cursor)) if near else cursor
            chosen = max(chosen, edges[-1] + 0.25)
            edges.append(min(chosen, speech_end - 0.2))
        edges.append(speech_end)
        for index in range(1, len(edges) - 1):
            edges[index] = max(edges[index], edges[index - 1] + 0.25)
        for index in range(len(edges) - 2, 0, -1):
            edges[index] = min(edges[index], edges[index + 1] - 0.25)
        return [(max(0.0, edges[index] - 0.02), min(duration, edges[index + 1] + 0.06))
                for index in range(len(edges) - 1)]

    def split_rows(self, audio_id, texts):
        """整篇一条配音 → 每段一条配音 + 对齐好的字幕。

        段文字由前端给（就是已经拆好的段落）；切点按停顿和字数比例找，
        切完直接跑一遍字幕对齐，返回的形状和导入一条音频后前端拿到的一样。
        """
        if not isinstance(texts, list) or not texts:
            raise ValueError('请先拆出故事段落')
        if len(texts) > 200:
            raise ValueError('单次最多导出 200 段')
        cleaned = []
        for index, text in enumerate(texts, start=1):
            value = str(text or '').strip()
            if not value:
                raise ValueError(f'第{index}段没有文字')
            cleaned.append(value)
        source = self.audio_path(audio_id)
        if not self._is_pcm16_wav(source):
            raise ValueError('这段配音不是标准 WAV，先重新导入')
        duration = self._wav_duration(source)
        if not 0 < duration <= AUDIO_MAX_SECONDS:
            raise ValueError('整篇配音须在 0 到 10 分钟之间')
        bounds = self._row_boundaries(source, duration, cleaned)
        from forge_subtitle import analyze
        results = []
        for index, (text, (start, end)) in enumerate(zip(cleaned, bounds), start=1):
            digest = hashlib.sha256(
                f'{audio_id}|{index}|{start:.3f}|{end:.3f}'.encode('utf-8')).hexdigest()[:16]
            target = self.audio_root / f'{digest}.wav'
            if not target.is_file():
                self._cut_wav(source, target, start, end)
            segment_duration = self._wav_duration(target)
            if segment_duration < 0.2:
                raise ValueError(f'第{index}段太短，检查这条配音')
            cues = analyze(str(target), text)['cues']
            results.append({
                'text': text,
                'audioId': target.name,
                'audioName': f'整篇{index:02d}',
                'duration': round(segment_duration, 3),
                'cues': [{'start': cue['start'], 'end': cue['end'], 'text': cue['text']}
                         for cue in cues],
                'slot': [round(start, 3), round(end, 3)],
            })
        return {'rows': results, 'duration': round(duration, 3)}

    @staticmethod
    def _paragraphs(cues, max_chars=60, gap=0.8):
        """把识别出来的短字幕并成段落：停顿够长或字数够了就另起一段。"""
        groups, current, chars = [], [], 0
        for cue in cues:
            text = str(cue.get('text') or '').strip()
            if not text:
                continue
            if current:
                between = float(cue['start']) - float(current[-1]['end'])
                if between >= gap or chars >= max_chars:
                    groups.append(current)
                    current, chars = [], 0
            current.append(cue)
            chars += len(text)
        if current:
            groups.append(current)
        return groups

    def transcribe_rows(self, audio_id):
        """没写故事只给了整篇配音：先认出中文，再按停顿分段落切段。

        识别模型缺失或装不上时直接报可读的原因，不拿比例估计充数。
        """
        source = self.audio_path(audio_id)
        if not self._is_pcm16_wav(source):
            raise ValueError('这段配音不是标准 WAV，先重新导入')
        from subtitle_asr import ASRError, recognize
        try:
            data = recognize(str(source), self.root.parent / 'SubtitleAlign')
        except ASRError as error:
            raise ValueError(str(error)) from error
        cues = data['cues']
        groups = self._paragraphs(cues)
        if not groups:
            raise ValueError('没认出中文台词，检查这条配音')
        duration = self._wav_duration(source)
        cuts = [0.0]
        for previous, following in zip(groups, groups[1:]):
            cuts.append((float(previous[-1]['end']) + float(following[0]['start'])) / 2)
        cuts.append(duration)
        results = []
        for index, group in enumerate(groups, start=1):
            text = ''.join(str(cue.get('text') or '') for cue in group).strip()
            start, end = cuts[index - 1], cuts[index]
            digest = hashlib.sha256(
                f'{audio_id}|asr|{index}|{start:.3f}|{end:.3f}'.encode('utf-8')).hexdigest()[:16]
            target = self.audio_root / f'{digest}.wav'
            if not target.is_file():
                self._cut_wav(source, target, start, end)
            segment_duration = self._wav_duration(target)
            if segment_duration < 0.2:
                continue
            adjusted = []
            for cue in group:
                cue_start = max(0.0, min(segment_duration, float(cue['start']) - start))
                cue_end = max(0.0, min(segment_duration, float(cue['end']) - start))
                if cue_end - cue_start >= 0.05:
                    adjusted.append({'start': round(cue_start, 3),
                                     'end': round(cue_end, 3), 'text': cue['text']})
            if not adjusted:
                continue
            results.append({
                'text': text,
                'audioId': target.name,
                'audioName': f'整篇{index:02d}',
                'duration': round(segment_duration, 3),
                'cues': adjusted,
                'slot': [round(start, 3), round(end, 3)],
            })
        if not results:
            raise ValueError('认出来的句子都太短，检查这条配音')
        return {
            'rows': results,
            'text': '\n'.join(row['text'] for row in results),
            'duration': round(duration, 3),
            # 原始语音句时间：前端按句切好段落后再拿它对齐，识别只跑这一遍
            'segments': [{'start': float(item['start']), 'end': float(item['end']),
                          'text': str(item.get('text') or '')}
                         for item in (data.get('segments') or [])],
            'device': data.get('device'),
            'model': data.get('model'),
        }

    def align_whole(self, texts, audio_id, segments=None):
        """整篇配音 + 拆好的段落 → 每段的起止和每段字幕，音频一刀不切。

        段边界来自识别出的真实语音句，字幕文字仍用原稿；35 分钟以内一条
        配音进来，导出的草稿也只有这一条音频轨。

        segments 传了就当天识别结果直接用，不再跑第二遍识别：先听写拿文本、
        再按句切段的流程，识别只该花一次时间。
        """
        if not isinstance(texts, list) or not texts:
            raise ValueError('请先拆出故事段落')
        if len(texts) > 200:
            raise ValueError('单次最多导出 200 段')
        source = self.audio_path(audio_id)
        if not self._is_pcm16_wav(source):
            raise ValueError('这段配音不是标准 WAV，先重新导入')
        duration = self._wav_duration(source)
        if not 0 < duration <= AUDIO_MAX_SECONDS:
            raise ValueError('整篇配音须在 0 到 10 分钟之间')
        reused = [item for item in (segments or [])
                  if isinstance(item, dict) and str(item.get('text') or '').strip()]
        from subtitle_asr import ASRError, align_paragraphs, recognize
        try:
            if reused:
                aligned = align_paragraphs([str(text or '') for text in texts], reused, duration)
            else:
                data = recognize(str(source), self.root.parent / 'SubtitleAlign')
                aligned = align_paragraphs([str(text or '') for text in texts],
                                           data['segments'], data['duration'])
        except ASRError as error:
            raise ValueError(str(error)) from error
        rows = []
        for row in aligned['rows']:
            rows.append({
                'text': row['text'],
                'audioId': audio_id,
                'audioName': '整篇配音',
                'start': row['start'],
                'end': row['end'],
                'duration': row['duration'],
                'cues': row['cues'],
                'whole': True,
            })
        return {'rows': rows, 'duration': aligned['duration'],
                'issues': aligned['issues'], 'whole': True}

    def project_whole(self, rows, audio_id):
        """整篇配音导出：音频只铺一条，每段只给起止、字幕和表情。"""
        if not isinstance(rows, list) or not rows:
            raise ValueError('请先拆出故事段落')
        if len(rows) > 200:
            raise ValueError('单次最多导出 200 段')
        source = self.audio_path(audio_id)
        if not self._is_pcm16_wav(source):
            raise ValueError('这段配音不是标准 WAV，先重新导入')
        total = self._wav_duration(source)
        if not 0 < total <= AUDIO_MAX_SECONDS:
            raise ValueError('整篇配音须在 0 到 10 分钟之间')
        output = []
        cursor = 0.0
        for index, item in enumerate(rows, start=1):
            if not isinstance(item, dict):
                raise ValueError(f'第 {index} 段格式不正确')
            text = str(item.get('text') or '').strip()
            if not text:
                raise ValueError(f'第 {index} 段没有文字')
            try:
                start = float(item.get('start', cursor))
                end = float(item.get('end', start + 0.2))
            except (TypeError, ValueError):
                raise ValueError(f'第 {index} 段的时间不正确')
            start = max(cursor, min(total, start))
            end = min(total, max(start + 0.05, end))
            span = round(end - start, 3)
            raw_slots = item.get('memeSlots')
            meme_slots = []
            if isinstance(raw_slots, list) and raw_slots:
                for slot in raw_slots:
                    if not isinstance(slot, dict):
                        continue
                    slot_image_id = str(slot.get('imageId') or item.get('imageId') or '').strip()
                    if not slot_image_id:
                        continue
                    try:
                        slot_start = float(slot.get('start') or 0)
                        slot_end = float(slot.get('end') or 0)
                    except (TypeError, ValueError):
                        continue
                    slot_start = max(0.0, min(span, slot_start))
                    slot_end = max(0.0, min(span, slot_end))
                    if slot_end - slot_start < 0.05:
                        continue
                    meme_slots.append({
                        'imageId': slot_image_id,
                        'start': round(slot_start, 3),
                        'end': round(slot_end, 3),
                        'path': str(self.canvas(slot_image_id)),
                    })
                meme_slots.sort(key=lambda slot: (slot['start'], slot['end']))
            if not meme_slots:
                image_id = str(item.get('imageId') or '').strip()
                if not image_id:
                    raise ValueError(f'第 {index} 段还没选表情包')
                meme_slots = [{'imageId': image_id, 'start': 0, 'end': span,
                               'path': str(self.canvas(image_id))}]
            cues = []
            for cue in item.get('cues') or []:
                try:
                    cue_start = float(cue.get('start'))
                    cue_end = float(cue.get('end'))
                except (TypeError, ValueError, AttributeError):
                    continue
                cue_text = str(cue.get('text') or '').strip()
                if cue_text and 0 <= cue_start < cue_end <= span + 0.2:
                    cues.append({'start': round(cue_start, 3),
                                 'end': round(min(cue_end, span), 3), 'text': cue_text})
            if not cues:
                raise ValueError(f'第 {index} 段还没对齐字幕')
            cues.sort(key=lambda cue: cue['start'])
            output.append({
                'id': f'whole{index:03d}',
                'kind': 'line',
                # 只有第一行挂整条音频，其余行为空：导出时音频只铺一次
                'audio': ({'path': str(source), 'audioId': audio_id,
                           'duration': round(total, 3)} if index == 1 else {}),
                'text': text,
                'cues': cues,
                'meme': {'path': meme_slots[0]['path']},
                'memeSlots': meme_slots,
                'start': round(start, 3),
                'end': round(end, 3),
            })
            cursor = end
        return {
            'name': '表情包讲故事',
            'kind': 'monologue',
            'script': {'mode': 'monologue', 'gap': 0, 'rows': output, 'audioOnce': True},
            'roles': [],
            'background': {'path': str(self.black_background())},
        }

    def project(self, rows):
        if not isinstance(rows, list) or not rows:
            raise ValueError('请先拆出故事段落')
        if len(rows) > 200:
            raise ValueError('单次最多导出 200 段')
        output = []
        for index, item in enumerate(rows, start=1):
            if not isinstance(item, dict):
                raise ValueError(f'第 {index} 段格式不正确')
            text = str(item.get('text') or '').strip()
            take_id = str(item.get('takeId') or '').strip()
            audio_id = str(item.get('audioId') or '').strip()
            if not text:
                raise ValueError(f'第 {index} 段没有文字')
            if not take_id and not audio_id:
                raise ValueError(f'第 {index} 段还没配音')
            try:
                duration = float(item.get('duration') or 0)
            except (TypeError, ValueError):
                duration = 0
            imported_audio = None
            if audio_id:
                imported_audio = self.audio_path(audio_id)
                duration = self._wav_duration(imported_audio)
            if not 0 < duration <= 600:
                raise ValueError(f'第 {index} 段配音时长不正确')
            if not str(item.get('imageId') or '').strip() and not item.get('memeSlots'):
                raise ValueError(f'第 {index} 段还没选表情包')
            raw_slots = item.get('memeSlots')
            meme_slots = []
            if isinstance(raw_slots, list) and raw_slots:
                for slot in raw_slots:
                    if not isinstance(slot, dict):
                        continue
                    slot_image_id = str(slot.get('imageId') or item.get('imageId') or '').strip()
                    if not slot_image_id:
                        continue
                    try:
                        slot_start = float(slot.get('start') or 0)
                        slot_end = float(slot.get('end') or 0)
                    except (TypeError, ValueError):
                        continue
                    slot_start = max(0.0, min(duration, slot_start))
                    slot_end = max(0.0, min(duration, slot_end))
                    if slot_end - slot_start < 0.05:
                        continue
                    meme_slots.append({
                        'imageId': slot_image_id,
                        'start': round(slot_start, 3),
                        'end': round(slot_end, 3),
                        'path': str(self.canvas(slot_image_id)),
                    })
                if not meme_slots:
                    raise ValueError(f'第 {index} 段还没选表情包')
                meme_slots.sort(key=lambda slot: (slot['start'], slot['end']))
            if not meme_slots:
                image_id = str(item.get('imageId') or '').strip()
                image = self.canvas(image_id)
                meme_slots = [{'imageId': image_id, 'start': 0, 'end': round(duration, 3), 'path': str(image)}]
            image = meme_slots[0]['path']
            audio = {'takeId': take_id, 'duration': round(duration, 3)} if take_id else {
                'path': str(imported_audio), 'audioId': audio_id, 'duration': round(duration, 3)}
            cues = []
            for cue in item.get('cues') or []:
                try:
                    start = float(cue.get('start'))
                    end = float(cue.get('end'))
                except (TypeError, ValueError, AttributeError):
                    continue
                cue_text = str(cue.get('text') or '').strip()
                if cue_text and 0 <= start < end <= duration + 0.2:
                    cues.append({'start': round(start, 3), 'end': round(min(end, duration), 3), 'text': cue_text})
            if not cues:
                raise ValueError(f'第 {index} 段还没对齐字幕')
            cues.sort(key=lambda cue: cue['start'])
            output.append({
                'id': f'emoji{index:03d}',
                'kind': 'line',
                'text': text,
                'audio': audio,
                'cues': cues,
                'meme': {'path': str(image)},
                'memeSlots': meme_slots,
                'end': round(duration, 3),
            })
        return {
            'name': '表情包讲故事',
            'kind': 'monologue',
            'script': {'mode': 'monologue', 'gap': 0.1, 'rows': output},
            'roles': [],
            'background': {'path': str(self.black_background())},
        }
