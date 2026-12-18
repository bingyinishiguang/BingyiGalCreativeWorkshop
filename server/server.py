#!/usr/bin/env python3
"""BGCW 联网服务端（R34，VPS 侧）：更新提醒 + 反馈接收。

只用 Python 标准库，不装任何依赖。
- GET  /latest.json  → 返回同目录的 latest.json（版本号 + 下载地址 + 说明）
- POST /feedback     → 收一条数据，校验后追加写进 feedback.jsonl（一行一条）
- GET  /health       → {"ok": true}，部署后验活用

/feedback 收两种：
1. 匿名计数：appVersion、counts、sentAt，多一个字段都拒收
2. 用户手写：appVersion、kind、text、contact、env、sentAt、id；kind 是 bug/idea，
   text 4–2000 字，contact 最多 80 字，env 只认 version/system/page/screen，
   id 是客户端生成的单条标识，同 id 再来一次只回 duplicate、不重复落盘

两条都只落 jsonl，不回显、不外发。

运行（开发时只绑 127.0.0.1）：
    python3 server.py [--host 127.0.0.1] [--port 8788] [--dir .]
部署到 xiaoyizhuji.top 见根目录 README 第18节；客户端默认查
https://xiaoyizhuji.top/bgcw/latest.json，Nginx 片段在 nginx-bgcw.conf。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY_BYTES = 65536
FEEDBACK_KEYS = ("appVersion", "counts", "sentAt")
NOTE_KEYS = ("appVersion", "kind", "text", "contact", "env", "sentAt", "id")
NOTE_KINDS = ("bug", "idea")
NOTE_MAX_TEXT = 2000
NOTE_MIN_TEXT = 4
NOTE_MAX_CONTACT = 80
NOTE_ENV_KEYS = ("version", "system", "page", "screen")
NOTE_ENV_VALUE_MAX = 120
NOTE_ID_MAX = 64


def _allowed_keys(payload):
    """两种形状各自的字段白名单；都不沾就报错。"""
    keys = set(payload)
    if "counts" in keys:
        extra = keys - set(FEEDBACK_KEYS)
        return set(FEEDBACK_KEYS), extra, "counts"
    extra = keys - set(NOTE_KEYS)
    return set(NOTE_KEYS), extra, "note"

BASE_DIR = Path(__file__).resolve().parent


def _now():
    return datetime.now(timezone.utc).isoformat()


def _read_latest(directory: Path):
    path = directory / "latest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("latest.json 不是 JSON 对象")
    version = data.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("latest.json 里没有 version")
    size = data.get("size")
    size = int(size) if isinstance(size, (int, float)) and not isinstance(size, bool) and size > 0 else None
    sha256 = data.get("sha256")
    sha256 = sha256.strip().lower() if isinstance(sha256, str) else None
    mirrors = []
    for mirror in data.get("mirrors") or []:
        if isinstance(mirror, str) and mirror.startswith(("http://", "https://")) and mirror not in mirrors:
            mirrors.append(mirror)
    return {
        "version": version.strip(),
        "url": data.get("url") if isinstance(data.get("url"), str) else "",
        "notes": data.get("notes") if isinstance(data.get("notes"), str) else "",
        # 新字段必须透传，否则 server.py 部署时客户端永远拿不到强制/校验信息。
        "size": size,
        "sha256": sha256 if sha256 and len(sha256) == 64 else None,
        "mandatory": bool(data.get("mandatory")),
        "minVersion": data.get("minVersion") if isinstance(data.get("minVersion"), str) else None,
        "mirrors": mirrors[:5],
    }


def _validate_feedback(payload):
    """计数或手写两种都认，返回 'counts' / 'note'；不对就抛 ValueError。"""
    if not isinstance(payload, dict):
        raise ValueError("反馈必须是 JSON 对象")
    _allowed, extra, shape = _allowed_keys(payload)
    if extra:
        raise ValueError(f"反馈里多了不收的字段：{', '.join(sorted(extra))}")
    if not isinstance(payload.get("appVersion"), str):
        raise ValueError("反馈里没有 appVersion")
    if not isinstance(payload.get("sentAt"), str):
        raise ValueError("反馈里没有 sentAt")

    if shape == "counts":
        if not payload["appVersion"].strip():
            raise ValueError("反馈里没有 appVersion")
        counts = payload.get("counts")
        if not isinstance(counts, dict):
            raise ValueError("反馈里没有 counts")
        for key, value in counts.items():
            if not isinstance(key, str) or not isinstance(value, int) or isinstance(value, bool):
                raise ValueError("counts 必须是 {事件名: 次数}")
        return "counts"

    if payload.get("kind") not in NOTE_KINDS:
        raise ValueError("kind 只能是 bug 或 idea")
    text = payload.get("text")
    if not isinstance(text, str) or not (NOTE_MIN_TEXT <= len(text.strip()) <= NOTE_MAX_TEXT):
        raise ValueError(f"text 要 {NOTE_MIN_TEXT}-{NOTE_MAX_TEXT} 字")
    contact = payload.get("contact") or ""
    if not isinstance(contact, str) or len(contact) > NOTE_MAX_CONTACT:
        raise ValueError("contact 太长")
    env = payload.get("env") or {}
    if not isinstance(env, dict):
        raise ValueError("env 必须是对象")
    for key, value in env.items():
        if key not in NOTE_ENV_KEYS or not isinstance(value, str) or len(value) > NOTE_ENV_VALUE_MAX:
            raise ValueError("env 字段不对")
    note_id = payload.get("id")
    if note_id is not None and (not isinstance(note_id, str) or not note_id.strip() or len(note_id) > NOTE_ID_MAX):
        raise ValueError("id 不对")
    return "note"


def _seen_ids(directory: Path) -> set[str]:
    """启动时把已落盘的 id 读进来，用于压掉重复提交。"""
    seen: set[str] = set()
    path = directory / "feedback.jsonl"
    if not path.is_file():
        return seen
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            note_id = record.get("id") if isinstance(record, dict) else None
            if isinstance(note_id, str) and note_id:
                seen.add(note_id)
    except OSError:
        pass
    return seen


def make_handler(directory: Path):
    seen = _seen_ids(directory)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/latest.json":
                try:
                    self._send_json(200, _read_latest(directory))
                except Exception as error:
                    self._send_json(500, {"error": str(error)[:200]})
            elif self.path == "/health":
                self._send_json(200, {"ok": True})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/feedback":
                self._send_json(404, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self._send_json(400, {"error": "Content-Length 不合法"})
                return
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(400, {"error": "反馈太长"})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                shape = _validate_feedback(payload)
            except Exception as error:
                self._send_json(400, {"error": str(error)[:200]})
                return
            record = dict(payload)
            record["shape"] = shape
            record["receivedAt"] = _now()
            note_id = payload.get("id") if shape == "note" else None
            log_path = directory / "feedback.jsonl"
            with lock:
                # 同一条重复发上来（超时重试、用户连点）只留一份。
                if isinstance(note_id, str) and note_id and note_id in seen:
                    self._send_json(200, {"ok": True, "duplicate": True})
                    return
                with open(log_path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                if isinstance(note_id, str) and note_id:
                    seen.add(note_id)
            self._send_json(200, {"ok": True})

        def log_message(self, *args):
            pass

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description="BGCW 联网服务端：latest.json + 反馈接收")
    parser.add_argument("--host", default=os.environ.get("BGCW_SERVER_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("BGCW_SERVER_PORT", "8788")))
    parser.add_argument("--dir", default=str(BASE_DIR), help="latest.json / feedback.jsonl 所在目录")
    args = parser.parse_args(argv)
    directory = Path(args.dir)
    directory.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(directory))
    print(f"BGCW server on http://{args.host}:{args.port}/ (dir={directory})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
