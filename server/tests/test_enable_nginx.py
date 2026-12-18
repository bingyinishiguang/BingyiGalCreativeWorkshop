import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

from enable_nginx import find_443_server, insert_include  # noqa: E402


SITE = """server {
    listen 80;
    server_name xiaoyizhuji.top;
    location / { return 301 https://$host$request_uri; }
}

server {
    listen 443 ssl http2;
    server_name xiaoyizhuji.top;

    location / {
        proxy_pass http://127.0.0.1:4173;
    }
}
"""


def test_inserts_into_443_not_80():
    updated, reason = insert_include(SITE, "include /opt/bgcw-releases/nginx-bgcw-location.conf;")
    assert reason == "inserted"
    lines = updated.splitlines()
    include_index = next(i for i, line in enumerate(lines) if "bgcw-location.conf" in line)
    assert lines[include_index].strip().startswith("include /opt")
    # include 插在 443 的 listen 后面，80 的 server 块在 include 之前。
    assert lines[include_index - 1].strip() == "listen 443 ssl http2;"


def test_existing_include_is_idempotent():
    updated, reason = insert_include(SITE, "include /opt/bgcw-releases/nginx-bgcw-location.conf;")
    again, reason2 = insert_include(updated, "include /opt/bgcw-releases/nginx-bgcw-location.conf;")
    assert reason2 == "already-present"
    assert again == updated


def test_replace_moves_include_to_new_path():
    text, _ = insert_include(SITE, "include /opt/bgcw-releases/nginx-bgcw-location.conf;")
    updated, reason = insert_include(
        text,
        "include /opt/bgcw/releases/nginx-bgcw-location.conf;",
        replace=True,
    )
    assert reason == "replaced"
    assert "/opt/bgcw-releases" not in updated
    assert "/opt/bgcw/releases/nginx-bgcw-location.conf" in updated
    assert updated.count("nginx-bgcw-location.conf") == 1


def test_prefers_xiaoyizhuji_server_when_multiple_443():
    text = """server { listen 443 ssl; server_name other.example; }
server { listen 443 ssl; server_name xiaoyizhuji.top; }\n"""
    open_index, _ = find_443_server(text)
    assert "xiaoyizhuji" in text[open_index:]


def test_no_443_raises():
    with pytest.raises(ValueError):
        insert_include("server { listen 80; }\n", "include x;")
