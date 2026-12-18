"""立绘卡索引：文件名解析成卡片，人工修正不被重扫冲掉。"""
import json
from pathlib import Path

import pytest

forge_index = pytest.importorskip('forge_index')


def make_library(tmp_path):
    base = tmp_path / 'lib'
    folder = base / '作品' / '角色'
    folder.mkdir(parents=True)
    names = [
        '角色_姿势A_制服_差分1_平静.png',
        '角色_姿势B_制服_差分1_害羞.png',
        '角色_姿势C_私服_生气.png',
        '角色_私服_动作1_微笑.png',          # 有的素材包把动作放服装后面
        '角色_姿势A_制服_平静.png',          # 只有 3 段
    ]
    for name in names:
        (folder / name).write_bytes(b'png')
    return base


def test_split_name_handles_orders():
    assert forge_index.split_name('角色_姿势A_制服_差分1_平静.png') == ('姿势A', '制服', '差分1', '平静')
    assert forge_index.split_name('角色_姿势A_制服_平静.png') == ('姿势A', '制服', '', '平静')
    assert forge_index.split_name('角色_私服_动作1_微笑.png') == ('动作1', '私服', '', '微笑')
    # 认不出姿势代号时，第一段当姿势
    assert forge_index.split_name('角色_站姿_制服_平静.png') == ('站姿', '制服', '', '平静')


def test_facing_inference():
    assert forge_index.infer_facing('姿势A') == '正面'
    assert forge_index.infer_facing('姿势B') == '侧身'
    assert forge_index.infer_facing('姿势C') == '背面'
    assert forge_index.infer_facing('姿势01') == '其他'
    assert forge_index.infer_facing('动作1') == '其他'


def test_build_creates_cards(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    result = forge_index.build(base, index)
    assert result['total'] == 5
    data = json.loads(index.read_text(encoding='utf-8'))
    card = data['items']['作品/角色/角色_姿势B_制服_差分1_害羞.png']
    assert card['pose'] == '姿势B' and card['facing'] == '侧身'
    assert card['outfit'] == '制服' and card['variant'] == '差分1'
    assert card['expression'] == '害羞'
    assert result['faces']['characters'] == 1


def test_edits_survive_rebuild(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    forge_index.build(base, index)
    key = '作品/角色/角色_姿势A_制服_差分1_平静.png'
    forge_index.update(key, {'facing': '侧身', 'expressionLabel': '温柔', 'tags': ['常用']}, index)

    # 重新扫描（模拟重启/换项目）
    forge_index.build(base, index)
    data = json.loads(index.read_text(encoding='utf-8'))
    card = data['items'][key]
    assert card['facing'] == '侧身'            # 人工修正还在
    assert card['expressionLabel'] == '温柔'
    assert card['tags'] == ['常用']
    assert data['edits'][key]['facing'] == '侧身'


def test_derived_fields_refresh_without_edits(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    forge_index.build(base, index)
    key = '作品/角色/角色_姿势A_制服_平静.png'
    # 没人工改过 → 重建后仍按文件名算
    forge_index.build(base, index)
    card = json.loads(index.read_text(encoding='utf-8'))['items'][key]
    assert card['pose'] == '姿势A' and card['facing'] == '正面'


def test_query_filters(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    forge_index.build(base, index)
    assert len(forge_index.query(index)) == 5
    assert len(forge_index.query(index, facing='侧身')) == 1
    assert len(forge_index.query(index, expression='平静')) == 2
    forge_index.update('作品/角色/角色_姿势A_制服_差分1_平静.png', {'tags': ['封面']}, index)
    assert len(forge_index.query(index, tag='封面')) == 1


def test_update_unknown_key_raises(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    forge_index.build(base, index)
    with pytest.raises(ValueError):
        forge_index.update('没有/这张/卡.png', {'facing': '侧身'}, index)

def test_outfit_alias_shows_in_groups(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    forge_index.build(base, index)
    before = forge_index.groups(index, work='作品', role='角色')
    assert any(item['outfitLabel'] == '制服' for item in before)
    forge_index.set_outfit_name('作品', '角色', '制服', '校服', index)
    after = forge_index.groups(index, work='作品', role='角色')
    labels = [item['outfitLabel'] for item in after]
    assert '校服' in labels and '制服' not in labels
    # 原始服装代号还在，不能把文件名弄丢
    assert any(item['outfit'] == '制服' for item in after)


def test_outfit_alias_survives_rebuild(tmp_path):
    base = make_library(tmp_path)
    index = tmp_path / '索引.json'
    forge_index.build(base, index)
    forge_index.set_outfit_name('作品', '角色', '制服', '校服', index)
    forge_index.build(base, index)
    labels = [item['outfitLabel'] for item in forge_index.groups(index, work='作品', role='角色')]
    assert '校服' in labels
