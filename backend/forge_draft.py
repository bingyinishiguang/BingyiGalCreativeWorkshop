"""「草稿修改」页的数据源：从剪映自己的草稿索引里读出可编辑的草稿清单。

为什么不去扫草稿目录：剪映的 root_meta_info.json 里已经记了每个草稿的名字、
封面、修改时间、时长和 draft_content.json 的绝对路径。扫目录还得自己猜
哪一层算一个草稿、草稿名从哪儿取，猜错了就是「打开后一片空白」。

这里只做两件事：列草稿、找剪映装在哪。真正解开草稿是 existing_draft 的事。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

MAX_DRAFTS = 80
MAX_META_BYTES = 8_000_000

# 探测剪映安装目录要翻几个 Program Files，慢且结果几乎不变，进程内缓存一份。
_install_cache: dict = {}


def _local_app_data() -> Path | None:
    value = os.environ.get('LOCALAPPDATA') or ''
    return Path(value) if value else None


def meta_path() -> Path | None:
    """剪映维护草稿列表的那份文件。没装剪映时返回 None。"""
    local = _local_app_data()
    if local is None:
        return None
    path = local / 'JianyingPro' / 'User Data' / 'Projects' / 'com.lveditor.draft' / 'root_meta_info.json'
    return path if path.is_file() else None


def custom_root() -> Path | None:
    """剪映设置里手动改过的草稿位置（Config/globalSetting 的 currentCustomDraftPath）。

    改过草稿盘的用户，草稿并不在 LOCALAPPDATA 默认位置，只看索引会漏掉。
    """
    local = _local_app_data()
    if local is None:
        return None
    settings = local / 'JianyingPro' / 'User Data' / 'Config' / 'globalSetting'
    try:
        text = settings.read_text('utf-8-sig', errors='ignore')
    except OSError:
        return None
    for line in text.splitlines():
        key, sep, value = line.partition('=')
        if sep and key.strip() == 'currentCustomDraftPath':
            value = value.strip().strip('"')
            return Path(value) if value else None
    return None


def draft_root() -> Path | None:
    """剪映草稿根目录（导出草稿的默认落点）。

    顺序：设置里改过的地方 → 草稿索引所在目录 → 剪映的常规目录。
    都没有就返回 None，让界面提示手动指定，不瞎猜一个路径出来。
    """
    custom = custom_root()
    if custom is not None and custom.is_dir():
        return custom
    meta = meta_path()
    if meta:
        return meta.parent
    local = _local_app_data()
    if local is not None:
        usual = local / 'JianyingPro' / 'User Data' / 'Projects' / 'com.lveditor.draft'
        if usual.is_dir():
            return usual
    return None


def _stamp(entry: dict) -> float:
    """剪映的时间戳是微秒。取不到就给 0，让它排到最后。"""
    for key in ('tm_draft_modified', 'tm_draft_create'):
        try:
            value = float(entry.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value / 1_000_000
    return 0.0


def _duration(entry: dict) -> float:
    try:
        return round(float(entry.get('tm_duration') or 0) / 1_000_000, 1)
    except (TypeError, ValueError):
        return 0.0


def _looks_encrypted(path: Path) -> bool:
    """剪映 6 以后默认加密，明文 JSON 一定以 { 开头。这里只做提示，不判断能否解开。"""
    try:
        with path.open('rb') as stream:
            head = stream.read(64)
    except OSError:
        return False
    stripped = head.lstrip(b'\xef\xbb\xbf \t\r\n')
    return not stripped.startswith(b'{')


def drafts() -> list:
    """最近改过的草稿，最新的在前。"""
    meta = meta_path()
    if meta is None:
        return []
    try:
        if meta.stat().st_size > MAX_META_BYTES:
            return []
        data = json.loads(meta.read_text('utf-8-sig'))
    except (OSError, ValueError, UnicodeError):
        return []
    store = data.get('all_draft_store') if isinstance(data, dict) else None
    if not isinstance(store, list):
        return []
    items, seen = [], set()
    for entry in store:
        if not isinstance(entry, dict):
            continue
        if entry.get('draft_is_invisible'):
            continue
        raw = str(entry.get('draft_json_file') or '').strip()
        if not raw:
            continue
        path = Path(raw)
        if not path.is_file() or path.name != 'draft_content.json':
            continue
        key = str(path).casefold()
        if key in seen:
            continue
        seen.add(key)
        folder = path.parent
        modified = _stamp(entry)
        items.append({
            'name': str(entry.get('draft_name') or folder.name),
            'path': str(path),
            'folder': str(folder),
            'root': str(entry.get('draft_root_path') or folder.parent),
            'modified': (datetime.fromtimestamp(modified, timezone.utc).astimezone().isoformat(timespec='seconds')
                         if modified else ''),
            'modifiedAt': modified,
            'duration': _duration(entry),
            'encrypted': _looks_encrypted(path),
        })
    items.sort(key=lambda row: row['modifiedAt'], reverse=True)
    return items[:MAX_DRAFTS]


def forget_install() -> None:
    """丢掉缓存，下次重新探测。剪映刚装好或刚升级时用。"""
    _install_cache.clear()


def find_install() -> str:
    """剪映安装目录（含 videoeditor.dll）。找不到就返回空串，让界面提示手动指定。"""
    if _install_cache.get('value') is not None:
        return _install_cache['value']
    found = ''
    try:
        from existing_draft import ExistingDraftEditor
        # detect_install 只用实例本身，不碰磁盘上的会话目录，建个临时实例即可。
        probe = ExistingDraftEditor.__new__(ExistingDraftEditor)
        found = str((probe.detect_install({}) or {}).get('path') or '')
    except Exception:
        found = ''
    _install_cache['value'] = found
    return found


def overview() -> dict:
    """一次把「有哪些草稿、剪映装在哪」都给前端，省一次往返。"""
    rows = drafts()
    install = find_install()
    note = ''
    if not rows:
        if meta_path() is None:
            note = '没找到剪映的草稿索引。如果剪映装在其他位置，请点「手动指定草稿」选一个 draft_content.json。'
        else:
            note = '剪映的草稿索引是空的，还没建过草稿。'
    elif not install:
        note = ('找到了草稿，但没找到剪映安装目录（含 videoeditor.dll）。'
                '剪映 6 以后的草稿是加密的，必须借它的 dll 才能解开；请在下面手动填一次安装目录。')
    return {
        'drafts': rows,
        'install': install,
        'installDetected': bool(install),
        'cryptoNote': note,
        'roots': sorted({row['root'] for row in rows if row.get('root')}),
    }
