"""草稿列表只做「读剪映自己记的那份索引」，所以测试全在假的 LOCALAPPDATA 里跑。"""
import json

import pytest

import forge_draft


@pytest.fixture()
def fake_local(tmp_path, monkeypatch):
    """造一个只有 root_meta_info.json 的假剪映目录。"""
    local = tmp_path / "LocalAppData"
    folder = local / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"
    folder.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(forge_draft, "_install_cache", {})
    return folder


def write_meta(folder, store):
    (folder / "root_meta_info.json").write_text(
        json.dumps({"all_draft_store": store}, ensure_ascii=False), encoding="utf-8")


def make_draft(root, name, encrypted=True):
    folder = root / name
    folder.mkdir(parents=True)
    target = folder / "draft_content.json"
    target.write_bytes(b"\x8f\x12encrypted" if encrypted else b'{"tracks":[]}')
    return target


def test_drafts_are_sorted_newest_first_and_flagged(fake_local, tmp_path):
    root = tmp_path / "Drafts"
    old = make_draft(root, "旧草稿")
    new = make_draft(root, "新草稿", encrypted=False)
    write_meta(fake_local, [
        {"draft_name": "旧草稿", "draft_json_file": str(old),
         "draft_root_path": str(root), "tm_draft_modified": 1_700_000_000_000_000,
         "tm_duration": 170_300_000},
        {"draft_name": "新草稿", "draft_json_file": str(new),
         "draft_root_path": str(root), "tm_draft_modified": 1_800_000_000_000_000,
         "tm_duration": 60_000_000},
    ])
    rows = forge_draft.drafts()
    assert [row["name"] for row in rows] == ["新草稿", "旧草稿"]
    assert rows[0]["encrypted"] is False      # 明文草稿以 { 开头
    assert rows[1]["encrypted"] is True
    assert rows[0]["duration"] == 60.0        # 微秒 -> 秒
    assert rows[0]["root"] == str(root)


def test_invisible_and_missing_files_are_skipped(fake_local, tmp_path):
    root = tmp_path / "Drafts"
    good = make_draft(root, "正常")
    write_meta(fake_local, [
        {"draft_name": "隐藏的", "draft_json_file": str(good), "draft_is_invisible": True},
        {"draft_name": "已经删了", "draft_json_file": str(root / "不存在" / "draft_content.json")},
        {"draft_name": "没有路径", "draft_json_file": ""},
        {"draft_name": "正常", "draft_json_file": str(good)},
        {"draft_name": "正常（重复条目）", "draft_json_file": str(good)},
    ])
    rows = forge_draft.drafts()
    assert len(rows) == 1
    assert rows[0]["name"] == "正常"


def test_broken_meta_degrades_to_empty_list(fake_local):
    (fake_local / "root_meta_info.json").write_text("这不是 JSON", encoding="utf-8")
    assert forge_draft.drafts() == []
    assert forge_draft.overview()["drafts"] == []
    assert "空" in forge_draft.overview()["cryptoNote"]


def test_no_jianying_means_no_drafts(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "空目录"))
    monkeypatch.setattr(forge_draft, "_install_cache", {})
    assert forge_draft.meta_path() is None
    data = forge_draft.overview()
    assert data["drafts"] == []
    assert "没找到剪映的草稿索引" in data["cryptoNote"]


def test_install_result_is_cached(fake_local, monkeypatch):
    """detect_install 要翻几个 Program Files，慢；同一进程里只该跑一次。"""
    counter = {"n": 0}

    def fake_detect(self, payload=None):
        counter["n"] += 1
        return {"path": "C:/Fake/JianyingPro/Apps/9.9"}

    from existing_draft import ExistingDraftEditor
    monkeypatch.setattr(ExistingDraftEditor, "detect_install", fake_detect)
    first = forge_draft.find_install()
    second = forge_draft.find_install()
    assert first == second == "C:/Fake/JianyingPro/Apps/9.9"
    assert counter["n"] == 1


def test_detect_failure_is_not_fatal(fake_local, monkeypatch):
    from existing_draft import ExistingDraftEditor

    def boom(self, payload=None):
        raise OSError("没有权限")

    monkeypatch.setattr(ExistingDraftEditor, "detect_install", boom)
    assert forge_draft.find_install() == ""


def test_custom_draft_path_from_global_setting_wins(fake_local, tmp_path):
    """把草稿盘改到 D: 的人，草稿不在 LOCALAPPDATA 里，得读剪映自己的设置。"""
    custom = tmp_path / "D盘草稿"
    custom.mkdir()
    config = fake_local.parent.parent / "Config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "globalSetting").write_text(
        f"themeDark=1\ncurrentCustomDraftPath={custom}\n", encoding="utf-8-sig")
    assert forge_draft.custom_root() == custom
    assert forge_draft.draft_root() == custom


def test_draft_root_falls_back_to_meta_folder(fake_local):
    # 没有 globalSetting：退到草稿索引所在目录
    write_meta(fake_local, [])
    assert forge_draft.custom_root() is None
    assert forge_draft.draft_root() == fake_local
    # 连索引都没有：还是剪映的常规位置，不能返回空
    (fake_local / "root_meta_info.json").unlink()
    assert forge_draft.draft_root() == fake_local


def test_no_jianying_means_no_draft_root(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "空目录"))
    assert forge_draft.custom_root() is None
    assert forge_draft.draft_root() is None
