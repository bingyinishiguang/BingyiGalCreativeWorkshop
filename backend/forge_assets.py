"""素材目录索引（背景 / 道具 / BGM / 音效）。

素材不在工坊自己的库里，在「素材库」根目录下按用途分好的目录：
    通用素材\\背景\\<分类>\\*.png
    通用素材\\道具\\*.png
    音频素材\\背景音乐\\*.wav
    音频素材\\音效\\*.wav

根目录在设置里的素材目录选（见 media_paths）；没选时退回开发机上的 F:\\Assets。
只做只读索引；文件不复制，项目里存绝对路径（和设备一样，认路径不搬家）。
"""
from __future__ import annotations

import os
from pathlib import Path

import media_paths

# 开发机上那套素材根目录；每种素材是根目录下的一个相对子目录。
# root 参数只给测试用：Box / 工作区没有 F:\Assets 时，传一个替身根目录
# （里面按同样的子目录结构放几张测试素材），PC 上不传就走默认。
_ASSETS_BASE = Path(r'F:\Assets')
_KINDS = {
    'background': (Path('通用素材') / '背景', {'.png', '.jpg', '.jpeg', '.webp'}),
    'prop': (Path('通用素材') / '道具', {'.png', '.jpg', '.jpeg', '.webp'}),
    'bgm': (Path('音频素材') / '背景音乐', {'.wav', '.mp3', '.m4a', '.ogg', '.flac'}),
    'sfx': (Path('音频素材') / '音效', {'.wav', '.mp3', '.m4a', '.ogg', '.flac'}),
}
_DEFAULT_ROOTS = {kind: (_ASSETS_BASE / subdir, extensions) for kind, (subdir, extensions) in _KINDS.items()}
ROOTS = dict(_DEFAULT_ROOTS)


def _overridden() -> bool:
    """测试里 monkeypatch 过 ROOTS 就认它，不再去读设置。"""
    return any(ROOTS.get(kind) != _DEFAULT_ROOTS.get(kind) for kind in _KINDS)


def roots():
    if _overridden():
        return ROOTS
    base = media_paths.get('assets')
    if base:
        return {kind: (Path(base) / subdir, extensions)
                for kind, (subdir, extensions) in _KINDS.items()}
    return ROOTS


def _root(kind, root=None):
    if kind not in _KINDS:
        raise ValueError('素材类型不正确')
    subdir, extensions = _KINDS[kind]
    if root:
        # 测试用替身根目录：按同样的子目录结构放素材
        root_path = Path(str(root)) / subdir
    else:
        root_path, extensions = roots()[kind]
    if not root_path.is_dir():
        raise ValueError(f'素材目录不存在：{root_path}（去设置里的素材目录重新选一个）')
    return root_path, extensions


def list_assets(kind, root=None):
    root, extensions = _root(kind, root)
    items = []
    paths = []
    #os.walk+onerror跳过特殊挂载点/无权限子目录,防rglob抛OSError导致500
    for dirpath, _dirnames, filenames in os.walk(root, onerror=lambda _err: None):
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() in extensions:
                paths.append(p)
    for path in sorted(paths):
        try:
            if not path.is_file():
                continue
        except OSError:
            continue
        relative = path.relative_to(root)
        group = relative.parent.as_posix()
        items.append({'kind': kind, 'name': path.stem, 'group': '' if group == '.' else group,
                      'key': relative.as_posix(),
                      'path': str(path), 'ext': path.suffix.lower(),
                      'size': path.stat().st_size})
    # 旁挂的收藏/标签/显示名（纯增量字段，老调用方不受影响）
    import asset_archive
    asset_archive.annotate(items, kind)
    return {'kind': kind, 'root': str(root), 'items': items, 'count': len(items)}


def resolve_key(kind, key, root=None):
    """把档案里的相对 key 还原成真实文件，顺便挡掉跳出素材目录的路径。"""
    root, extensions = _root(kind, root)
    key = str(key or '').replace('\\', '/').strip()
    if not key:
        raise ValueError('缺少素材标识')
    target = (root / key).resolve()
    if not target.is_relative_to(root.resolve()) or not target.is_file():
        raise ValueError('素材不存在：' + key)
    if target.suffix.lower() not in extensions:
        raise ValueError('这个文件不是该类型的素材')
    return target


def resolve_media(path, root=None):
    """只允许取上面几个目录里的文件（防止被当成任意文件读取器）。
    传了 root 就只认那个替身根目录下的子目录（测试用），不传就认设置里的素材库。"""
    target = Path(str(path)).resolve()
    table = roots()
    for kind in _KINDS:
        if root:
            allowed = (Path(str(root)) / _KINDS[kind][0]).resolve()
        else:
            allowed = table[kind][0].resolve()
        try:
            if target.is_relative_to(allowed) and target.is_file():
                return target
        except (OSError, ValueError):
            continue
    raise ValueError('这个文件不在素材目录里')


if __name__ == '__main__':
    for kind in roots():
        try:
            data = list_assets(kind)
            print(kind, data['count'], '个 |', data['root'])
        except ValueError as error:
            print(kind, '不可用:', error)
