import hashlib
import json
import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))

from make_latest import build_manifest, write_manifest  # noqa: E402
from check_live import validate_manifest  # noqa: E402


def test_manifest_has_size_and_sha256(tmp_path):
    exe = tmp_path / "BGCW-1.1.0-setup.exe"
    exe.write_bytes(b"fake-installer")
    manifest = build_manifest(
        exe=exe,
        version="1.1.0",
        url="https://example.com/BGCW-1.1.0-setup.exe",
        mirrors=("https://xiaoyizhuji.top/bgcw/downloads/BGCW-1.1.0-setup.exe",),
        mandatory=True,
        min_version="1.0.0",
        published_at="2026-11-24T12:00:00+00:00",
    )
    assert manifest["size"] == len(b"fake-installer")
    assert manifest["sha256"] == hashlib.sha256(b"fake-installer").hexdigest()
    assert manifest["mandatory"] is True
    assert manifest["mirrors"] == ["https://xiaoyizhuji.top/bgcw/downloads/BGCW-1.1.0-setup.exe"]
    assert validate_manifest(manifest) == []


def test_empty_manifest_is_allowed_only_explicitly():
    manifest = build_manifest(exe=None, version="1.0.0", allow_empty_url=True)
    assert manifest["url"] == "" and manifest["size"] is None and manifest["sha256"] is None
    with pytest.raises(ValueError):
        build_manifest(exe=None, version="1.0.0")
    with pytest.raises(ValueError):
        build_manifest(exe=None, version="1.0.0", allow_empty_url=True, mandatory=True)


def test_release_requires_exe_and_url(tmp_path):
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"x")
    with pytest.raises(ValueError):
        build_manifest(exe=exe, version="1.1.0")
    with pytest.raises(ValueError):
        build_manifest(exe=None, version="1.1.0", url="https://example.com/setup.exe")
    with pytest.raises(ValueError):
        build_manifest(exe=exe, version="1.1", url="ftp://example.com/setup.exe")


def test_bad_version_and_too_many_mirrors(tmp_path):
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"x")
    with pytest.raises(ValueError):
        build_manifest(exe=exe, version="1.1.0-beta", url="https://example.com/setup.exe")
    with pytest.raises(ValueError):
        build_manifest(
            exe=exe,
            version="1.1.0",
            url="https://example.com/setup.exe",
            mirrors=tuple(f"https://example.com/{i}.exe" for i in range(6)),
        )


def test_write_manifest_is_valid_json(tmp_path):
    path = tmp_path / "latest.json"
    manifest = build_manifest(exe=None, version="1.0.0", allow_empty_url=True)
    write_manifest(path, manifest)
    assert json.loads(path.read_text(encoding="utf-8")) == manifest
