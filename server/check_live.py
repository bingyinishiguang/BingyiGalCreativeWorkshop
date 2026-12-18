#!/usr/bin/env python3
"""验收 BGCW 的 latest.json：线上清单、安装包大小/sha256、下载地址是否可读。

只用标准库。默认查生产地址；--exe 传本地安装包时顺手核对 size/sha256。
--probe-downloads 会 HEAD 主地址和 mirrors；HEAD 不行再用 Range 取 1 字节。

示例：
    python check_live.py --exe BGCW-1.1.0-setup.exe --probe-downloads
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_URL = "https://xiaoyizhuji.top/bgcw/latest.json"
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
CHUNK_BYTES = 1024 * 1024


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def http_url(value) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return value


def fetch_manifest(url: str, timeout: float) -> dict:
    parsed = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query.append(("verify", str(int(time.time()))))
    cache_busted = urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), parsed.fragment)
    )
    request = urllib.request.Request(
        cache_busted,
        headers={"User-Agent": "BGCW-release-check", "Cache-Control": "no-cache", "Pragma": "no-cache"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f"清单返回 HTTP {response.status}")
        body = response.read(65537)
    if len(body) > 65536:
        raise ValueError("清单超过 64KB")
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise ValueError(f"清单不是合法 JSON：{error}") from error
    if not isinstance(data, dict):
        raise ValueError("清单不是 JSON 对象")
    return data


def validate_manifest(data: dict) -> list[str]:
    problems = []
    version = data.get("version")
    if not isinstance(version, str) or not re.match(r"^[0-9]+(?:\.[0-9]+){1,3}$", version.strip()):
        problems.append("version 不是数字点号格式，例如 1.1.0")
    url = data.get("url")
    if url:
        if not http_url(url):
            problems.append("url 不是 http/https 绝对地址")
    size = data.get("size")
    if size is not None and (isinstance(size, bool) or not isinstance(size, int) or size <= 0):
        problems.append("size 不是正整数或 null")
    sha256 = data.get("sha256")
    if sha256 and (not isinstance(sha256, str) or not SHA256_RE.match(sha256)):
        problems.append("sha256 不是 64 位十六进制")
    if url and (not size or not sha256):
        problems.append("有下载地址但缺 size/sha256，客户端不会开始下载")
    if data.get("mandatory") and not url:
        problems.append("mandatory 清单没有下载地址，客户端会卡在更新页")
    mirrors = data.get("mirrors") or []
    if not isinstance(mirrors, list):
        problems.append("mirrors 不是数组")
    else:
        for item in mirrors:
            if not http_url(item):
                problems.append(f"mirror 不是 http/https 地址：{item}")
        if len(mirrors) > 5:
            problems.append("mirrors 超过 5 个")
    published_at = data.get("publishedAt")
    if published_at is not None and not isinstance(published_at, str):
        problems.append("publishedAt 不是字符串")
    return problems


def probe_url(url: str, timeout: float) -> dict:
    """先 HEAD；HEAD 不通就 Range GET 1 字节。返回状态和长度信息。"""
    result = {"url": url}
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "BGCW-release-check"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result.update(status=response.status, length=response.headers.get("Content-Length"))
            if 200 <= response.status < 300:
                return result
    except Exception as error:
        result["headError"] = str(error)[:120]
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "BGCW-release-check", "Range": "bytes=0-0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(1)
            result.update(
                status=response.status,
                contentRange=response.headers.get("Content-Range"),
                length=response.headers.get("Content-Length"),
            )
    except Exception as error:
        result.update(error=str(error)[:160])
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="验收 BGCW latest.json")
    parser.add_argument("--url", default=DEFAULT_URL, help="latest.json 地址")
    parser.add_argument("--exe", type=Path, help="本地安装包，核对 size/sha256")
    parser.add_argument("--probe-downloads", action="store_true", help="HEAD 主地址和 mirrors")
    parser.add_argument("--timeout", type=float, default=15.0)
    args = parser.parse_args(argv)

    try:
        manifest = fetch_manifest(args.url, args.timeout)
    except Exception as error:
        print(f"FAIL 拉取清单失败：{error}")
        return 2

    problems = validate_manifest(manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    if problems:
        print("FAIL 清单有问题：")
        for item in problems:
            print(f" - {item}")
        return 1

    if args.exe:
        exe = args.exe
        if not exe.is_file():
            print(f"FAIL 安装包不存在：{exe}")
            return 1
        size = exe.stat().st_size
        sha256 = sha256_file(exe)
        if manifest.get("size") != size:
            problems.append(f"size 不一致：清单 {manifest.get('size')}，本地 {size}")
        if str(manifest.get("sha256") or "").lower() != sha256:
            problems.append("sha256 不一致")
        if problems:
            print("FAIL 本地安装包和清单不一致：")
            for item in problems:
                print(f" - {item}")
            return 1

    if args.probe_downloads:
        urls = [manifest.get("url")] if manifest.get("url") else []
        urls += list(manifest.get("mirrors") or [])
        if not urls:
            print("FAIL 清单没有下载地址，无法探测")
            return 1
        for url in urls:
            probe = probe_url(url, args.timeout)
            print(json.dumps(probe, ensure_ascii=False))
            if probe.get("status") not in (200, 206):
                print(f"FAIL 下载地址不可读：{url}")
                return 1

    print("OK 清单可用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
