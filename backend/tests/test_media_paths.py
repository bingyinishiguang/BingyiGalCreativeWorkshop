"""素材目录：三处根路径的读写、老位置回退、校验与三个模块的接入。"""
from __future__ import annotations

import json

import pytest

import emoji_story
import forge_assets
import forge_cast
import media_paths


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """把配置文件指到临时目录，老位置清空，缓存丢掉。"""
    target = tmp_path / '素材目录.json'
    monkeypatch.setattr(media_paths, 'path', lambda: target)
    monkeypatch.setattr(media_paths, '_cache', {})
    monkeypatch.setattr(media_paths, '_cache_key', None)
    monkeypatch.setattr(media_paths, 'LEGACY', {key: '' for key in media_paths.KEYS})
    return target


def test_save_and_read(store, tmp_path):
    emoji = tmp_path / '表情库'
    emoji.mkdir()
    data = media_paths.save({'emojiLibrary': str(emoji)})
    resolved = str(emoji.resolve())
    assert data['paths']['emojiLibrary']['value'] == resolved
    assert media_paths.get('emojiLibrary') == resolved
    assert json.loads(store.read_text(encoding='utf-8'))['emojiLibrary'] == resolved


def test_blank_goes_back_to_default(store):
    data = media_paths.save({'assets': ''})
    assert data['paths']['assets']['value'] == ''
    assert media_paths.get('assets') == ''


def test_legacy_used_when_nothing_configured(store, tmp_path, monkeypatch):
    legacy = tmp_path / '老素材'
    legacy.mkdir()
    monkeypatch.setitem(media_paths.LEGACY, 'assets', str(legacy))
    assert media_paths.get('assets') == str(legacy)
    assert media_paths.snapshot()['paths']['assets']['exists'] is True


def test_rejects_relative_missing_and_drive_root(store, tmp_path):
    with pytest.raises(ValueError):
        media_paths.save({'cast': '不算绝对路径'})
    with pytest.raises(ValueError):
        media_paths.save({'cast': str(tmp_path / '没有这个目录')})
    with pytest.raises(ValueError):
        media_paths.save({'cast': tmp_path.anchor})
    with pytest.raises(ValueError):
        media_paths.save('不是字典')


def test_assets_roots_follow_settings(store, tmp_path):
    base = tmp_path / '素材根'
    background = base / '通用素材' / '背景' / '教室'
    background.mkdir(parents=True)
    (background / '教室A.png').write_bytes(b'png')
    media_paths.save({'assets': str(base)})
    data = forge_assets.list_assets('background')
    assert data['root'] == str((base / '通用素材' / '背景').resolve())
    assert data['count'] == 1


def test_assets_roots_keep_test_stand_in(store, tmp_path, monkeypatch):
    """测试里 monkeypatch 过 ROOTS 就认替身，不被机器上的设置盖掉。"""
    stand = tmp_path / '替身'
    monkeypatch.setitem(forge_assets.ROOTS, 'background', (stand, {'.png'}))
    media_paths.save({'assets': str(tmp_path)})
    assert forge_assets.roots()['background'][0] == stand


def test_cast_root_follows_settings(store, tmp_path):
    base = tmp_path / '立绘'
    base.mkdir()
    media_paths.save({'cast': str(base)})
    assert forge_cast.default_root() == base.resolve()


def test_emoji_story_reads_shared_setting(store, tmp_path):
    lib = tmp_path / '表情库'
    lib.mkdir()
    (lib / 'a.png').write_bytes(b'png')
    media_paths.save({'emojiLibrary': str(lib)})
    story = emoji_story.EmojiStory(tmp_path / 'data')
    assert story.library_root == lib.resolve()


def test_emoji_story_keeps_own_setting_when_shared_empty(store, tmp_path):
    lib = tmp_path / '老表情库'
    lib.mkdir()
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'settings.json').write_text(
        json.dumps({'libraryRoot': str(lib)}, ensure_ascii=False), encoding='utf-8')
    story = emoji_story.EmojiStory(data)
    assert story.library_root == lib.resolve()


def test_emoji_story_set_root_writes_shared_setting(store, tmp_path, monkeypatch):
    lib = tmp_path / '新表情库'
    lib.mkdir()
    story = emoji_story.EmojiStory(tmp_path / 'data')
    monkeypatch.setattr(story, 'scan', lambda **kwargs: {'items': []})
    story.set_root(str(lib))
    assert media_paths.get('emojiLibrary') == str(lib.resolve())
    assert story.library_root == lib.resolve()
