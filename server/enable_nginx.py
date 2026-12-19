#!/usr/bin/env python3
"""把 BGCW 的 Nginx include 安全地插进 xiaoyi-blog 的 443 server 块。

这是给 root 执行的部署助手，不在应用启动时运行：
    sudo python3 /opt/bgcw/releases/enable_nginx.py --replace --reload

它会：
1. 备份站点配置；
2. 找到唯一的 443 server 块，在 `listen 443` 行后插入 include；已有旧路径时可用 --replace 替换；
3. 跑 `nginx -t`；失败自动用备份覆盖回去，不 reload；
4. 只有 --reload 且测试通过时才 `systemctl reload nginx`。

幂等：配置里已经有同一行 include 时不做修改，只做 nginx -t。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

DEFAULT_CONFIG = Path("/etc/nginx/sites-available/xiaoyi-blog")
DEFAULT_INCLUDE = "include /opt/bgcw/releases/nginx-bgcw-location.conf;"
INCLUDE_RE = re.compile(r"(?m)^[ \t]*include\s+[^;\n]*nginx-bgcw-location\.conf\s*;")
SERVER_BLOCK_RE = re.compile(r"server\s*\{", re.IGNORECASE)
LISTEN_443_RE = re.compile(r"listen\s+[^;]*:?443(?:[^0-9][^;]*)?;", re.IGNORECASE)
SERVER_NAME_RE = re.compile(r"server_name\s+([^;]+);", re.IGNORECASE)


def _brace_pairs(text: str) -> dict[int, int]:
    """返回 {开括号位置: 闭括号位置}，忽略注释和引号里的括号。"""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    quote: str | None = None
    escaped = False
    in_comment = False
    for index, char in enumerate(text):
        if in_comment:
            if char == "\n":
                in_comment = False
            continue
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
            continue
        if char == "#":
            in_comment = True
            continue
        if char == "{":
            stack.append(index)
        elif char == "}" and stack:
            open_index = stack.pop()
            pairs[open_index] = index
    return pairs


def find_443_server(text: str) -> tuple[int, int]:
    """返回 443 server 块的 (开括号, 闭括号)。必须唯一，避免改错站点。"""
    pairs = _brace_pairs(text)
    candidates: list[tuple[int, int]] = []
    for open_index, close_index in pairs.items():
        prefix = text[max(0, open_index - 40):open_index]
        if not re.search(r"server\s*$", prefix, re.IGNORECASE):
            continue
        body = text[open_index + 1:close_index]
        if LISTEN_443_RE.search(body):
            candidates.append((open_index, close_index))
    if not candidates:
        raise ValueError("没有找到 listen 443 的 server 块")
    if len(candidates) == 1:
        return candidates[0]
    # 多个 443 server 时，优先选 server_name 里含 xiaoyizhuji.top 的那个。
    for open_index, close_index in candidates:
        body = text[open_index + 1:close_index]
        names = " ".join(SERVER_NAME_RE.findall(body))
        if "xiaoyizhuji.top" in names:
            return open_index, close_index
    raise ValueError("找到多个 443 server 块，无法确定改哪一个")


def _line_indent(text: str, position: int) -> str:
    line_start = text.rfind("\n", 0, position) + 1
    match = re.match(r"[ \t]*", text[line_start:])
    return match.group(0) if match else ""


def insert_include(text: str, include_line: str, replace: bool = False) -> tuple[str, str]:
    """返回 (新配置, 原因)。已经存在同一行则不重复插入；replace 可替换旧路径。"""
    include_line = include_line.strip()
    matches = list(INCLUDE_RE.finditer(text))
    if matches:
        if not replace:
            return text, "already-present"
        if all(match.group(0).strip() == include_line for match in matches):
            return text, "already-present"
        updated = INCLUDE_RE.sub(lambda match: re.match(r"[ \t]*", match.group(0)).group(0) + include_line, text)
        return updated, "replaced"
    open_index, close_index = find_443_server(text)
    body = text[open_index + 1:close_index]
    match = LISTEN_443_RE.search(body)
    if not match:
        raise ValueError("443 server 块里没有 listen 443，无法定位插入点")
    listen_start = open_index + 1 + match.start()
    line_end = text.find("\n", open_index + 1 + match.end())
    if line_end < 0:
        return text[:open_index + 1] + " " + include_line + text[open_index + 1:], "inserted-inline"
    insert_at = line_end + 1
    indent = _line_indent(text, listen_start)
    return text[:insert_at] + indent + include_line + "\n" + text[insert_at:], "inserted"


def atomic_write(path: Path, text: str) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, mode)
        try:
            shutil.chown(temp_name, user=path.owner(), group=path.group())
        except (LookupError, PermissionError):
            pass
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, text=True, capture_output=True, check=False)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="给 xiaoyi-blog 的 443 server 块插入 BGCW include")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--include", default=DEFAULT_INCLUDE)
    parser.add_argument("--replace", action="store_true", help="把已有的 bgcw include 行替换成 --include 指定的新路径")
    parser.add_argument("--reload", action="store_true", help="nginx -t 通过后 reload nginx")
    args = parser.parse_args(argv)

    if os.name != "posix" or os.geteuid() != 0:
        print("FAIL 这个脚本要用 root 执行：sudo python3 ...", file=sys.stderr)
        return 2
    config = args.config
    if not config.is_file():
        print(f"FAIL 配置不存在：{config}", file=sys.stderr)
        return 2

    original = config.read_text(encoding="utf-8")
    updated, reason = insert_include(original, args.include, replace=args.replace)
    if reason == "already-present":
        print(f"OK 配置里已经有 include，不重复插入：{args.include}")
    elif reason == "replaced":
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = config.with_name(f"{config.name}.bak-bgcw-{stamp}")
        shutil.copy2(config, backup)
        atomic_write(config, updated)
        print(f"OK 已替换 include 路径，备份：{backup}")
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = config.with_name(f"{config.name}.bak-bgcw-{stamp}")
        shutil.copy2(config, backup)
        atomic_write(config, updated)
        print(f"OK 已插入 include，备份：{backup}")

    test = run(["nginx", "-t"])
    print(test.stdout.strip())
    if test.stderr.strip():
        print(test.stderr.strip())
    if test.returncode != 0:
        if reason != "already-present":
            shutil.copy2(backup, config)
            print(f"FAIL nginx -t 未通过，已回滚：{backup}", file=sys.stderr)
        else:
            print("FAIL nginx -t 未通过，配置未改", file=sys.stderr)
        return 1

    if args.reload:
        reload = run(["systemctl", "reload", "nginx"])
        if reload.returncode != 0:
            print(reload.stdout.strip())
            print(reload.stderr.strip(), file=sys.stderr)
            print("FAIL nginx -t 通过，但 reload 失败；配置已保留，可稍后手动 reload", file=sys.stderr)
            return 1
        print("OK nginx 已 reload")
    else:
        print("下一步：sudo systemctl reload nginx")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
