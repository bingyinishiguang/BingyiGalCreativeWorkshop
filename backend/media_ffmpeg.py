"""共用的 FFmpeg 定位：PATH 里没有就退到随包 ffmpeg\bin\ffmpeg.exe。"""
from __future__ import annotations

import shutil

from app_paths import resource_root


def ffmpeg():
    path = shutil.which('ffmpeg')
    if not path:
        candidate = resource_root() / 'ffmpeg' / 'bin' / 'ffmpeg.exe'
        if candidate.is_file(): path = str(candidate)
    if not path:
        raise ValueError('未找到 FFmpeg。请安装 FFmpeg 并加入 PATH，重启工坊后可导出 MP4；项目仍可编辑和保存。')
    return path