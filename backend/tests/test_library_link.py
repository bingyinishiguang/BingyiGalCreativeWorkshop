"""链接模式（方案 B 一期）+ 失联重新定位（方案 B 二期）：外部文件只记路径，不拷不搬。

覆盖：链接入库 / 路径去重 / 内容去重 / 回收站往返 / 失联 / 发现 /
老库迁移 / 跨盘搬移回退 / 重新定位。全部用临时目录夹具，不碰真实用户文件。
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image, ImageDraw

from sprite_library import (
    LINK_PLACEHOLDER_PREFIX,
    SOURCE_LINK,
    SOURCE_OWNED,
    SpriteLibrary,
    validate_import_candidate,
)


def _sprite(path: Path, size=(400, 600), fill=(240, 200, 220, 255)) -> Path:
    """画一张真·透明立绘：全透明底 + 中间一个不透明主体。"""
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((size[0] // 4, size[1] // 6, size[0] * 3 // 4, size[1] * 5 // 6),
                 fill=fill)
    image.save(path)
    return path


def _opaque_png(path: Path, size=(400, 600)) -> Path:
    Image.new("RGBA", size, (200, 180, 160, 255)).save(path)
    return path


def test_link_import_keeps_file_in_place(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = tmp_path / "forge" / "作品" / "角色" / "角色_姿势A_微笑.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    _sprite(source)
    result = lib.link_import(source, "角色", tags=["常用"], game="作品")
    assert result["status"] == "linked", result
    assert source.is_file(), "链接绝不能搬走原文件"
    assert not list((tmp_path / "Library" / "images").rglob("*.png")), "链接不能拷副本进库"

    item = result["item"]
    assert item["source"] == SOURCE_LINK
    assert item["externalPath"] == str(source.resolve())
    assert item["path"] == str(source.resolve())
    assert item["missing"] is False
    assert item["body"] == "manual" and item["face"] == source.stem

    listed = lib.list(False)
    assert listed["total"] == 1
    assert listed["items"][0]["source"] == SOURCE_LINK
    assert lib.file(item["id"], False) == source.resolve()
    assert lib.thumbnail_bytes(item["id"]) is not None, "链接行也要能现生成缩略图"
    assert lib.head_bytes(item["id"]) is not None
    assert lib.metadata(item["id"])["id"] == item["id"]


def test_link_import_records_group_and_expression(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    result = lib.link_import(source, "角色", game="作品", body="姿势A", face="微笑")
    assert result["status"] == "linked", result
    assert result["item"]["body"] == "姿势A"
    assert result["item"]["face"] == "微笑"


def test_link_same_path_twice_is_duplicate_and_merges_tags(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    first = lib.link_import(source, "角色", tags=["甲"], game="作品")
    second = lib.link_import(source, "角色", tags=["乙"], game="作品")
    assert first["status"] == "linked"
    assert second["status"] == "duplicate"
    assert second["id"] == first["id"]
    assert lib.list(False)["total"] == 1
    tags = lib.list(False)["items"][0]["tags"]
    assert "甲" in tags and "乙" in tags, f"重复链接要合并标签：{tags}"


def test_link_same_content_as_owned_row_is_duplicate(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    owned = lib.import_image(source, "角色", game="作品")
    assert owned["status"] == "imported"
    linked = lib.link_import(source, "角色", game="作品")
    assert linked["status"] == "duplicate", linked
    assert linked["id"] == owned["id"], "同内容只能有一行，不分 owned/link"
    assert lib.list(False)["total"] == 1
    assert lib.list(False)["items"][0]["source"] == SOURCE_OWNED


def test_link_trash_moves_file_to_library_trash_and_restore_returns_it(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = tmp_path / "forge" / "立绘.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    _sprite(source)
    linked = lib.link_import(source, "角色", game="作品")
    item_id = linked["id"]

    moved = lib.move_to_trash(item_id, False)
    assert moved["deletedAt"], moved
    assert moved["source"] == SOURCE_LINK
    assert not source.exists(), "进回收站必须把原位置的文件搬走"
    trash_file = tmp_path / "Library" / "trash" / f"{item_id}.png"
    assert trash_file.is_file(), "链接行进回收站也要落在数据目录的 trash/ 里"
    assert lib.list(False)["total"] == 0
    assert lib.list(False, trash=True)["total"] == 1

    restored = lib.restore(item_id, False)
    assert restored is not None
    assert source.is_file(), "恢复必须把文件搬回记录的原位置"
    assert not trash_file.exists()
    assert lib.list(False)["total"] == 1
    assert lib.file(item_id, False) == source.resolve()

    lib.move_to_trash(item_id, False)
    assert lib.delete_permanently(item_id, False)
    assert not trash_file.exists()
    assert lib.list(False, trash=True)["total"] == 0


def test_link_trash_when_file_already_gone(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    linked = lib.link_import(source, "角色", game="作品")
    source.unlink()
    moved = lib.move_to_trash(linked["id"], False)
    assert moved["wasMissing"] is True
    assert moved["deletedAt"]
    with pytest.raises(FileNotFoundError):
        lib.restore(linked["id"], False)


def test_broken_link_reports_missing_but_keeps_metadata(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    linked = lib.link_import(source, "角色", tags=["常用"], game="作品")
    item_id = linked["id"]
    source.unlink()  # 用户在资源管理器里删了

    item = lib.list(False)["items"][0]
    assert item["missing"] is True, "失联要报出来，不能假装还在"
    assert item["tags"] == ["常用"] and item["source"] == SOURCE_LINK
    assert lib.file(item_id, False) is None
    assert lib.thumbnail_bytes(item_id) is None
    assert lib.head_bytes(item_id) is None
    assert lib.metadata(item_id)["missing"] is True


def test_linked_rows_share_search_favorite_and_update(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    first = lib.link_import(_sprite(tmp_path / "一.png", fill=(240, 200, 220, 255)), "角色甲", game="作品甲")
    second = lib.link_import(_sprite(tmp_path / "二.png", fill=(200, 220, 240, 255)), "角色乙", game="作品乙")
    assert first["status"] == "linked" and second["status"] == "linked"

    updated = lib.update(first["id"], False, "主角立绘", "第一集用", True, ["主角"])
    assert updated is not None and updated["favorite"] is True
    assert updated["displayName"] == "主角立绘"
    assert lib.list(False, favorite=True)["total"] == 1
    assert lib.list(False, search="第一集")["total"] == 1
    assert lib.list(False, tag="主角")["total"] == 1
    assert lib.list(False, search="角色乙")["total"] == 1
    assert lib.list(False, game="作品甲")["total"] == 1


def test_discover_lists_only_unlinked_images(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    forge = tmp_path / "forge"
    (forge / "作品" / "角色").mkdir(parents=True)
    first = _sprite(forge / "作品" / "角色" / "角色_姿势A_微笑.png", fill=(240, 200, 220, 255))
    second = _sprite(forge / "作品" / "角色" / "角色_姿势A_大笑.png", fill=(200, 220, 240, 255))
    (forge / "说明.txt").write_text("不是图", encoding="utf-8")
    (forge / "作品" / "角色" / "音频.mp3").write_bytes(b"ID3" + b"\x00" * 100)

    found = lib.discover([forge])
    assert found["total"] == 2, found
    assert found["truncated"] is False
    assert {c["name"] for c in found["candidates"]} == {first.name, second.name}
    assert found["roots"] == [str(forge)]
    assert found["unavailable"] == []

    linked = lib.link_import(first, "角色", game="作品")
    assert linked["status"] == "linked"
    found = lib.discover([forge])
    assert found["total"] == 1
    assert found["candidates"][0]["name"] == second.name

    found = lib.discover([forge], limit=1)
    assert found["total"] == 1 and found["truncated"] is False
    found = lib.discover([forge / "不存在", forge], limit=1)
    assert str(forge / "不存在") in found["unavailable"]
    assert found["total"] == 1

    # 库自己目录下的文件不是“外部文件”，发现时要排除。
    owned = lib.import_image(_sprite(tmp_path / "拷进来.png", fill=(220, 240, 200, 255)), "角色", game="作品")
    assert owned["status"] == "imported"
    found = lib.discover([tmp_path / "Library"])
    assert found["total"] == 0, found


def test_legacy_database_gains_link_columns_and_owned_defaults(tmp_path):
    root = Path(tmp_path) / "Library"
    root.mkdir(parents=True)
    item_id = "c" * 32
    image_dir = root / "images" / "cc"
    image_dir.mkdir(parents=True)
    Image.new("RGBA", (8, 12), (1, 2, 3, 255)).save(image_dir / f"{item_id}.png")
    connection = sqlite3.connect(root / "library.sqlite3")
    connection.execute("""CREATE TABLE sprites (
        id TEXT PRIMARY KEY, game TEXT NOT NULL, character TEXT NOT NULL,
        body TEXT NOT NULL, face TEXT NOT NULL, category TEXT NOT NULL,
        relative_path TEXT NOT NULL UNIQUE, width INTEGER NOT NULL,
        height INTEGER NOT NULL, saved_at TEXT NOT NULL)""")
    connection.execute("INSERT INTO sprites VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (item_id, "旧作品", "旧角色", "旧姿势", "a0001", "normal",
                        f"images/cc/{item_id}.png", 8, 12, "2026-09-28T12:00:00+08:00"))
    connection.commit()
    connection.close()

    library = SpriteLibrary(root)
    columns = {row[1] for row in sqlite3.connect(root / "library.sqlite3").execute(
        "PRAGMA table_info(sprites)")}
    assert "source" in columns and "external_path" in columns
    item = library.list(False)["items"][0]
    assert item["source"] == SOURCE_OWNED
    assert item["externalPath"] == ""
    assert item["missing"] is False

    linked = library.link_import(_sprite(tmp_path / "新.png"), "新角色", game="新作品")
    assert linked["status"] == "linked", linked
    assert library.list(False)["total"] == 2


def test_move_file_falls_back_when_replace_fails_cross_device(tmp_path):
    from sprite_library import SpriteLibrary as _Lib

    source = tmp_path / "原.png"
    source.write_bytes(b"fake-png-bytes")
    destination = tmp_path / "trash" / "x.png"
    with mock.patch.object(os, "replace", side_effect=OSError("跨盘")):
        _Lib._move_file(source, destination)
    assert destination.is_file() and destination.read_bytes() == b"fake-png-bytes"
    assert not source.exists()


def test_link_import_rejects_opaque_without_force(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _opaque_png(tmp_path / "截图.png")
    assert lib.link_import(source, "角色", game="作品")["status"] == "rejected"
    forced = lib.link_import(source, "角色", game="作品", force=True)
    assert forced["status"] == "linked", forced
    assert lib.list(False)["total"] == 1


def test_link_row_survives_reopen(tmp_path):
    root = tmp_path / "Library"
    source = _sprite(tmp_path / "立绘.png")
    first = SpriteLibrary(root)
    linked = first.link_import(source, "角色", tags=["常用"], game="作品")
    assert linked["status"] == "linked"

    reopened = SpriteLibrary(root)
    item = reopened.list(False)["items"][0]
    assert item["id"] == linked["id"]
    assert item["source"] == SOURCE_LINK
    assert item["externalPath"] == str(source.resolve())
    assert item["tags"] == ["常用"]
    assert reopened.file(linked["id"], False) == source.resolve()


def test_link_placeholder_relative_path_is_never_a_real_file(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    linked = lib.link_import(source, "角色", game="作品")
    item_id = linked["id"]
    connection = sqlite3.connect(tmp_path / "Library" / "library.sqlite3")
    row = connection.execute(
        "SELECT relative_path, source, external_path FROM sprites WHERE id = ?",
        (item_id,)).fetchone()
    assert row[1] == SOURCE_LINK
    assert row[0] == f"{LINK_PLACEHOLDER_PREFIX}{item_id}"
    assert row[2] == str(source.resolve())
    assert not (tmp_path / "Library" / row[0]).exists(), "占位 relative_path 绝不能是真文件"


def test_validate_candidate_is_shared_by_link_and_copy(tmp_path):
    source = _sprite(tmp_path / "立绘.png")
    outcome = validate_import_candidate(source)
    assert outcome["level"] == "ok"
    assert outcome["image"] is not None


def test_relocate_moves_link_to_new_path_and_keeps_metadata(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    linked = lib.link_import(source, "角色", tags=["常用"], game="作品")
    item_id = linked["id"]
    lib.update(item_id, False, "主角立绘", "第一集用", True, ["常用"])
    moved = tmp_path / "新位置" / "立绘.png"
    moved.parent.mkdir(parents=True, exist_ok=True)
    source.rename(moved)  # 用户在资源管理器里挪了文件
    assert lib.list(False)["items"][0]["missing"] is True

    relocated = lib.relocate(item_id, False, moved)
    assert relocated is not None, "失联的链接行应该能重新定位"
    assert relocated["id"] == item_id, "定位不能换行，id 要稳住"
    assert relocated["externalPath"] == str(moved.resolve())
    assert relocated["missing"] is False
    assert relocated["tags"] == ["常用"] and relocated["favorite"] is True
    assert relocated["displayName"] == "主角立绘"
    assert lib.file(item_id, False) == moved.resolve()


def test_relocate_rejects_owned_row(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    owned = lib.import_image(_sprite(tmp_path / "立绘.png"), "角色", game="作品")
    assert owned["status"] == "imported"
    with pytest.raises(ValueError, match="只有链接的立绘才能重新定位"):
        lib.relocate(owned["id"], False, tmp_path / "立绘.png")


def test_relocate_rejects_missing_file(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    linked = lib.link_import(_sprite(tmp_path / "立绘.png"), "角色", game="作品")
    with pytest.raises(ValueError, match="没有文件"):
        lib.relocate(linked["id"], False, tmp_path / "不存在.png")


def test_relocate_rejects_already_linked_path(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    first = lib.link_import(_sprite(tmp_path / "一.png", fill=(240, 200, 220, 255)), "角色甲", game="作品甲")
    second = lib.link_import(_sprite(tmp_path / "二.png", fill=(200, 220, 240, 255)), "角色乙", game="作品乙")
    with pytest.raises(ValueError, match="已经链接入库"):
        lib.relocate(first["id"], False, tmp_path / "二.png")
    by_id = {item["id"]: item for item in lib.list(False)["items"]}
    assert by_id[first["id"]]["externalPath"] == str(first["item"]["path"])
    assert by_id[second["id"]]["externalPath"] == str(second["item"]["path"])


def test_relocate_rejects_trashed_row(tmp_path):
    lib = SpriteLibrary(tmp_path / "Library")
    source = _sprite(tmp_path / "立绘.png")
    linked = lib.link_import(source, "角色", game="作品")
    lib.move_to_trash(linked["id"], False)
    assert lib.relocate(linked["id"], False, source) is None
