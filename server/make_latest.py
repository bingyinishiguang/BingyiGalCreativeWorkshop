#!/usr/bin/env python3
"""生成 BGCW 的 latest.json：算安装包大小和 sha256，并做最低限度校验。

只依赖 Python 标准库。正式发版必须给下载地址；只初始化服务器状态时，
可以不加 --exe 和 --url，加 --allow-empty-url 生成一条“无更新”清单。

示例：
    python make_latest.py --exe BGCW-1.1.0-setup.exe --version 1.1.0 \
      --url https://bucket.oss-cn-hangzhou.aliyuncs.com/bgcw/BGCW-1.1.0-setup.exe \
      --mirror https://xiaoyizhuji.top/bgcw/downloads/BGCW-1.1.0-setup.exe \
      --notes "修了字幕对齐与导出稳定性。" --mandatory --out latest.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}$")
URL_SCHEMES = ("http", "https")
CHUNK_BYTES = 1024 * 1024


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def normalize_url(value: str | None, field: str) -> str:
    if not value:
        return ""
    value = str(value).strip()
    parsed = urlparse(value)
    if parsed.scheme not in URL_SCHEMES or not parsed.netloc:
        raise ValueError(f"{field}必须是 http/https 绝对地址：{value}")
    return value


def build_manifest(
    *,
    exe: Path | None,
    version: str,
    url: str = "",
    notes: str = "",
    mirrors: tuple[str, ...] = (),
    mandatory: bool = False,
    min_version: str | None = None,
    published_at: str | None = None,
    allow_empty_url: bool = False,
) -> dict:
    version = str(version or "").strip()
    if not VERSION_RE.match(version):
        raise ValueError(f"版本号只支持数字点号格式，例如 1.1.0：{version}")

    size = None
    sha256 = None
    if exe is not None:
        exe = Path(exe)
        if not exe.is_file():
            raise ValueError(f"安装包不存在：{exe}")
        if exe.stat().st_size <= 0:
            raise ValueError(f"安装包是空文件：{exe}")
        size = exe.stat().st_size
        sha256 = sha256_file(exe)
    elif not allow_empty_url:
        raise ValueError("正式清单必须给 --exe，才能算 size 和 sha256")

    url = normalize_url(url, "下载地址")
    if not url:
        if not allow_empty_url:
            raise ValueError("正式清单必须给 --url；只有初始化空清单才能用 --allow-empty-url")
        if mandatory:
            raise ValueError("mandatory 清单不能没有下载地址")
        if size is not None:
            raise ValueError("给了安装包就必须给 --url")
    elif size is None:
        raise ValueError("给了 --url 就必须给 --exe")

    clean_mirrors = []
    for mirror in mirrors:
        value = normalize_url(mirror, "mirror 地址")
        if value and value not in clean_mirrors:
            clean_mirrors.append(value)
    if len(clean_mirrors) > 5:
        raise ValueError("mirrors 最多 5 个")

    if min_version:
        min_version = str(min_version).strip()
        if not VERSION_RE.match(min_version):
            raise ValueError(f"最低版本号格式不对：{min_version}")

    return {
        "version": version,
        "url": url,
        "notes": str(notes or "").strip(),
        "size": size,
        "sha256": sha256,
        "mandatory": bool(mandatory),
        "minVersion": min_version or None,
        "publishedAt": published_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mirrors": clean_mirrors,
    }


def write_manifest(path: Path, manifest: dict) -> None:
    """同目录临时文件 + os.replace，避免把线上清单写成半截。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, 0o644)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成 BGCW latest.json")
    parser.add_argument("--exe", type=Path, help="安装包路径；正式清单必填")
    parser.add_argument("--version", required=True, help="新版本号，例如 1.1.0")
    parser.add_argument("--url", default="", help="OSS 主下载地址")
    parser.add_argument("--mirror", action="append", default=[], help="VPS 备用地址，可重复，最多 5 个")
    parser.add_argument("--notes", default="", help="更新说明")
    parser.add_argument("--mandatory", action="store_true", help="有新版必须更新")
    parser.add_argument("--min-version", default=None, help="低于这个版本强制更新，例如 1.0.0")
    parser.add_argument("--published-at", default=None, help="发布时间，默认当前 UTC")
    parser.add_argument("--allow-empty-url", action="store_true", help="允许生成无下载地址的空清单")
    parser.add_argument("--out", type=Path, default=Path("latest.json"), help="输出路径")
    args = parser.parse_args(argv)

    manifest = build_manifest(
        exe=args.exe,
        version=args.version,
        url=args.url,
        notes=args.notes,
        mirrors=tuple(args.mirror),
        mandatory=args.mandatory,
        min_version=args.min_version,
        published_at=args.published_at,
        allow_empty_url=args.allow_empty_url,
    )
    write_manifest(args.out, manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    if not manifest["url"]:
        print("提示：清单没有下载地址，这是初始化状态；正式发版要补 --url。", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
