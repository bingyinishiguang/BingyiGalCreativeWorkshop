"""素材目录：表情包库、素材库、立绘库三个根路径的读写。

老版本把这三处写死在开发机上（F:\\Tools\\...、F:\\Assets），换台电脑就全报目录不存在。
现在统一存在 工作数据/素材目录.json，没配置时只要老目录还在就继续用，不打断现有机器。
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import app_paths

NAME = '素材目录.json'
KEYS = ('emojiLibrary', 'assets', 'cast')
LABELS = {'emojiLibrary': '表情包库', 'assets': '素材库（背景道具音乐）', 'cast': '立绘库'}
LEGACY = {
    'emojiLibrary': r'F:\Tools\SourceTools\tool-douyin-emoji\emoji-download',
    'assets': r'F:\Assets',
    'cast': r'F:\Assets\人物立绘\Galgame角色',
}

_lock = threading.Lock()
_cache: dict[str, str] = {}
_cache_key = None


def path() -> Path:
    return app_paths.resolve_data_dir() / NAME


def _blank() -> dict[str, str]:
    return {key: '' for key in KEYS}


def _read() -> dict[str, str]:
    target = path()
    try:
        stat = target.stat()
    except OSError:
        return _blank()
    global _cache, _cache_key
    key = (str(target), stat.st_mtime_ns, stat.st_size)
    with _lock:
        if _cache_key == key:
            return dict(_cache)
    try:
        raw = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raw = {}
    values = _blank()
    if isinstance(raw, dict):
        for name in KEYS:
            item = raw.get(name)
            if isinstance(item, str):
                values[name] = item.strip()[:1000]
    with _lock:
        _cache = values
        _cache_key = key
    return dict(values)


def get(key: str) -> str:
    """配置值优先；没配置但老目录还在就沿用老目录；都没有返回空串。"""
    value = _read().get(key, '')
    if value:
        return value
    legacy = LEGACY.get(key, '')
    return legacy if legacy and Path(legacy).is_dir() else ''


def _clean(raw) -> str:
    if raw is None:
        return ''
    if not isinstance(raw, str):
        raise ValueError('路径必须是文字')
    text = raw.strip()
    if len(text) > 1000:
        raise ValueError('路径太长')
    if not text:
        return ''
    folder = Path(text).expanduser()
    if not folder.is_absolute():
        raise ValueError('请填完整的绝对路径')
    if not folder.is_dir():
        raise ValueError('这个目录不存在，重新选一个')
    if folder.parent == folder:
        raise ValueError('请选具体的文件夹，不要选整个磁盘')
    return str(folder.resolve())


def save(values: dict) -> dict:
    if not isinstance(values, dict):
        raise ValueError('设置格式不正确')
    updated = _read()
    for name in KEYS:
        if name in values:
            updated[name] = _clean(values.get(name))
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f'{target.name}-{os.getpid()}.tmp')
    try:
        temporary.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    global _cache, _cache_key
    with _lock:
        _cache = dict(updated)
        try:
            stat = target.stat()
            _cache_key = (str(target), stat.st_mtime_ns, stat.st_size)
        except OSError:
            _cache_key = None
    return snapshot()


def snapshot() -> dict:
    values = _read()
    paths = {}
    for name in KEYS:
        legacy = LEGACY.get(name, '')
        configured = values.get(name, '')
        effective = configured or (legacy if legacy and Path(legacy).is_dir() else '')
        paths[name] = {
            'value': configured,
            'effective': effective,
            'exists': bool(effective) and Path(effective).is_dir(),
            'legacy': legacy,
            'label': LABELS[name],
        }
    return {'file': str(path()), 'paths': paths}
