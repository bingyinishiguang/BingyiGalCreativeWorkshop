"""素材档案：旁挂元数据的读写、合并、损坏降级与路径边界。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import asset_archive
import forge_assets


@pytest.fixture()
def archive(tmp_path, monkeypatch):
    target = tmp_path / '素材档案.json'
    monkeypatch.setattr(asset_archive, 'default_path', lambda: target)
    return target


@pytest.fixture()
def roots(tmp_path, monkeypatch):
    """把素材根目录指到临时目录，别碰真实的 F:\\Assets。"""
    background = tmp_path / '背景'
    (background / '教室').mkdir(parents=True)
    (background / '天台').mkdir(parents=True)
    (background / '教室' / '教室A.png').write_bytes(b'png')
    (background / '天台' / '天台黄昏.png').write_bytes(b'png')
    bgm = tmp_path / 'bgm'
    bgm.mkdir()
    (bgm / 'BGM05.wav').write_bytes(b'wav')
    monkeypatch.setitem(forge_assets.ROOTS, 'background', (background, {'.png'}))
    monkeypatch.setitem(forge_assets.ROOTS, 'bgm', (bgm, {'.wav'}))
    return tmp_path


def test_update_merges_only_given_fields(archive):
    asset_archive.update('background', '教室/教室A.png', {'favorite': True})
    asset_archive.update('background', '教室/教室A.png', {'tags': '教室，秋天、教室'})
    card = asset_archive.cards('background')['教室/教室A.png']
    assert card['favorite'] is True          # 第二次只改标签，收藏不能被冲掉
    assert card['tags'] == ['教室', '秋天']   # 去重 + 中文分隔符
    assert 'displayName' not in card


def test_tags_are_capped(archive):
    asset_archive.update('bgm', 'a.wav', {'tags': [f'标签{i}' for i in range(30)]})
    card = asset_archive.cards('bgm')['a.wav']
    assert len(card['tags']) == asset_archive.MAX_TAGS


def test_rejects_unknown_kind(archive):
    with pytest.raises(ValueError):
        asset_archive.update('不存在', 'x.png', {'favorite': True})
    with pytest.raises(ValueError):
        asset_archive.update('background', '   ', {'favorite': True})


def test_archive_is_written_atomically(archive):
    asset_archive.update('background', 'a.png', {'favorite': True})
    assert archive.is_file()
    assert not archive.with_suffix('.tmp').exists()
    assert json.loads(archive.read_text('utf-8'))['background']['a.png']['favorite'] is True


def test_broken_archive_degrades_and_keeps_a_copy(archive):
    archive.write_text('{ 这不是 json', 'utf-8')
    assert asset_archive.load() == {}
    assert archive.with_suffix('.broken.json').is_file()
    # 坏档之后还能正常写
    asset_archive.update('background', 'a.png', {'favorite': True})
    assert asset_archive.cards('background')['a.png']['favorite'] is True


def test_list_assets_carries_metadata(archive, roots):
    asset_archive.update('background', '教室/教室A.png',
                         {'favorite': True, 'tags': ['常用'], 'displayName': '教室·秋'})
    data = forge_assets.list_assets('background')
    assert data['count'] == 2
    by_key = {item['key']: item for item in data['items']}
    picked = by_key['教室/教室A.png']
    assert picked['favorite'] is True
    assert picked['tags'] == ['常用']
    assert picked['displayName'] == '教室·秋'
    # 没写档案的素材要有安全的默认值，前端不用判空
    other = by_key['天台/天台黄昏.png']
    assert other['favorite'] is False and other['tags'] == [] and other['displayName'] == ''


def test_resolve_key_stays_inside_root(roots):
    target = forge_assets.resolve_key('background', '教室/教室A.png')
    assert target.name == '教室A.png'
    for bad in ('../外面.png', '../../etc/passwd', '不存在.png', ''):
        with pytest.raises(ValueError):
            forge_assets.resolve_key('background', bad)
    # 类型也要对得上
    with pytest.raises(ValueError):
        forge_assets.resolve_key('background', 'BGM05.wav')


def test_missing_root_raises_but_does_not_crash_import(tmp_path, monkeypatch):
    monkeypatch.setitem(forge_assets.ROOTS, 'sfx', (tmp_path / '不存在的目录', {'.wav'}))
    with pytest.raises(ValueError):
        forge_assets.list_assets('sfx')


def test_list_assets_accepts_stand_in_root(tmp_path, archive):
    """M5：Box / 工作区没有 F:\\Assets 时，传替身根目录（同样的子目录结构）。"""
    bg = tmp_path / '通用素材' / '背景' / '教室'
    bg.mkdir(parents=True)
    (bg / '教室A.png').write_bytes(b'png')
    bgm = tmp_path / '音频素材' / '背景音乐'
    bgm.mkdir(parents=True)
    (bgm / 'BGM05.wav').write_bytes(b'wav')

    data = forge_assets.list_assets('background', tmp_path)
    assert data['count'] == 1
    assert data['items'][0]['key'] == '教室/教室A.png'
    assert data['items'][0]['path'].endswith('教室A.png')

    music = forge_assets.list_assets('bgm', tmp_path)
    assert music['count'] == 1
    assert music['items'][0]['key'] == 'BGM05.wav'

    # 替身目录里的文件能取，目录外的挡住
    target = forge_assets.resolve_media(data['items'][0]['path'], tmp_path)
    assert target.name == '教室A.png'
    with pytest.raises(ValueError):
        forge_assets.resolve_media(str(tmp_path / '外面.png'), tmp_path)
    # 不存在的替身根目录要报错
    with pytest.raises(ValueError):
        forge_assets.list_assets('background', tmp_path / '不存在')


def test_sprite_kind_is_supported(archive):
    """立绘也走这份档案，key 是「作品/角色/文件名」。"""
    key = '作品甲/角色甲/角色甲_姿势A_衣服_害羞.png'
    asset_archive.update('sprite', key, {'favorite': True})
    asset_archive.update('sprite', key, {'tags': ['常用', '害羞']})
    card = asset_archive.cards('sprite')[key]
    assert card['favorite'] is True
    assert card['tags'] == ['常用', '害羞']
    # 不能和别的类型串味
    assert asset_archive.cards('background') == {}


def test_update_many_writes_all_keys_in_one_pass(archive):
    """批量打标签：79 张背景要一次写完，不能一张一次写盘。"""
    keys = ['bg/01.png', 'bg/02.png', 'bg/03.png']
    result = asset_archive.update_many('background', keys, {'tags': ['校园', '白天']})
    assert result['count'] == 3
    table = asset_archive.cards('background')
    for key in keys:
        assert table[key]['tags'] == ['校园', '白天']


def test_update_many_add_and_remove_tags_keep_existing(archive):
    """addTags 是追加不是覆盖，removeTags 只摘掉指定的那几个。"""
    key = 'bg/01.png'
    asset_archive.update('background', key, {'tags': ['校园', '白天']})
    asset_archive.update_many('background', [key], {'addTags': ['常用', '白天']})
    # 白天 已经在里面了，不该出现两次
    assert asset_archive.cards('background')[key]['tags'] == ['校园', '白天', '常用']

    asset_archive.update_many('background', [key], {'removeTags': ['白天', '不存在的']})
    assert asset_archive.cards('background')[key]['tags'] == ['校园', '常用']


def test_update_many_dedupes_keys_and_rejects_empty(archive):
    result = asset_archive.update_many('bgm', ['a.mp3', 'a.mp3', ' b.mp3 '],
                                       {'favorite': True})
    assert result['count'] == 2
    assert set(asset_archive.cards('bgm')) == {'a.mp3', 'b.mp3'}
    for bad in ([], [''], ['   ']):
        with pytest.raises(ValueError):
            asset_archive.update_many('bgm', bad, {'favorite': True})
    with pytest.raises(ValueError):
        asset_archive.update_many('bgm', ['a.mp3'], {})          # 没有字段可改
    with pytest.raises(ValueError):
        asset_archive.update_many('不存在', ['a'], {'favorite': True})


def test_update_many_never_leaves_partial_archive(archive):
    """批量中途出错时档案要么全写要么不写，不能留下半截。"""
    asset_archive.update('sfx', 'old.wav', {'tags': ['旧']})
    before = archive.read_text(encoding='utf-8')
    with pytest.raises(ValueError):
        asset_archive.update_many('sfx', ['a.wav'], {})
    assert archive.read_text(encoding='utf-8') == before


def test_update_many_writes_all_keys_in_one_pass(archive):
    """批量打标签：79 张背景要一次写完，不能一张一次写盘。"""
    keys = ['bg/01.png', 'bg/02.png', 'bg/03.png']
    result = asset_archive.update_many('background', keys, {'tags': ['校园', '白天']})
    assert result['count'] == 3
    table = asset_archive.cards('background')
    for key in keys:
        assert table[key]['tags'] == ['校园', '白天']


def test_update_many_add_and_remove_tags_keep_existing(archive):
    """addTags 是追加不是覆盖，removeTags 只摘掉指定的那几个。"""
    key = 'bg/01.png'
    asset_archive.update('background', key, {'tags': ['校园', '白天']})
    asset_archive.update_many('background', [key], {'addTags': ['常用', '白天']})
    # 白天 已经在里面了，不该出现两次
    assert asset_archive.cards('background')[key]['tags'] == ['校园', '白天', '常用']

    asset_archive.update_many('background', [key], {'removeTags': ['白天', '不存在的']})
    assert asset_archive.cards('background')[key]['tags'] == ['校园', '常用']


def test_update_many_dedupes_keys_and_rejects_empty(archive):
    result = asset_archive.update_many('bgm', ['a.mp3', 'a.mp3', ' b.mp3 '],
                                       {'favorite': True})
    assert result['count'] == 2
    assert set(asset_archive.cards('bgm')) == {'a.mp3', 'b.mp3'}
    for bad in ([], [''], ['   ']):
        with pytest.raises(ValueError):
            asset_archive.update_many('bgm', bad, {'favorite': True})
    with pytest.raises(ValueError):
        asset_archive.update_many('bgm', ['a.mp3'], {})          # 没有字段可改
    with pytest.raises(ValueError):
        asset_archive.update_many('不存在', ['a'], {'favorite': True})


def test_update_many_never_leaves_partial_archive(archive):
    """批量中途出错时档案要么全写要么不写，不能留下半截。"""
    asset_archive.update('sfx', 'old.wav', {'tags': ['旧']})
    before = archive.read_text(encoding='utf-8')
    with pytest.raises(ValueError):
        asset_archive.update_many('sfx', ['a.wav'], {})
    assert archive.read_text(encoding='utf-8') == before
