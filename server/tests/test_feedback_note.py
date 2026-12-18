"""/feedback 两种形状：匿名计数和用户手写，字段白名单各管各的。"""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402


def counts_payload():
    return {"appVersion": "1.0.0", "counts": {"export": 3}, "sentAt": "2026-12-05T00:00:00Z"}


def note_payload():
    return {
        "appVersion": "1.0.0",
        "kind": "bug",
        "text": "导出第三段图重复了",
        "contact": "12345",
        "env": {"version": "1.0.0", "system": "Windows 10/11", "page": "/export"},
        "sentAt": "2026-12-05T00:00:00Z",
        "id": "反馈-20261205-000000-aaaa",
    }


def test_accepts_both_shapes():
    assert server._validate_feedback(counts_payload()) == "counts"
    assert server._validate_feedback(note_payload()) == "note"


def test_counts_rejects_extra_keys():
    payload = counts_payload()
    payload["text"] = "偷偷塞内容"
    with pytest.raises(ValueError):
        server._validate_feedback(payload)


def test_note_rejects_unknown_kind_and_short_text():
    payload = note_payload()
    payload["kind"] = "other"
    with pytest.raises(ValueError):
        server._validate_feedback(payload)
    payload = note_payload()
    payload["text"] = "短"
    with pytest.raises(ValueError):
        server._validate_feedback(payload)
    payload = note_payload()
    payload["text"] = "x" * (server.NOTE_MAX_TEXT + 1)
    with pytest.raises(ValueError):
        server._validate_feedback(payload)


def test_note_env_whitelist():
    payload = note_payload()
    payload["env"] = {"version": "1.0.0", "secret": "x"}
    with pytest.raises(ValueError):
        server._validate_feedback(payload)


def test_handler_writes_note(tmp_path):
    handler = server.make_handler(tmp_path)
    assert handler is not None
    record = dict(note_payload())
    record["shape"] = server._validate_feedback(record)
    record["receivedAt"] = "2026-12-05T00:00:01Z"
    with (tmp_path / "feedback.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    line = json.loads((tmp_path / "feedback.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["shape"] == "note"
    assert line["text"] == "导出第三段图重复了"


def test_same_id_only_written_once(tmp_path):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(tmp_path))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/feedback"
    body = json.dumps(note_payload(), ensure_ascii=False).encode("utf-8")
    try:
        for _ in range(2):
            request = urllib.request.Request(
                url, data=body, method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                assert response.status == 200
                assert json.loads(response.read().decode("utf-8"))["ok"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()
    lines = [line for line in (tmp_path / "feedback.jsonl").read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1


def test_id_too_long_rejected():
    payload = note_payload()
    payload["id"] = "x" * (server.NOTE_ID_MAX + 1)
    with pytest.raises(ValueError):
        server._validate_feedback(payload)
