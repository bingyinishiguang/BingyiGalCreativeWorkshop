"""旧项目迁移：v1 六阶段 → v2 五阶段，减一映射，读一次写回新格式。"""
import json
import uuid

import pytest
from forge_project import ForgeProject, PROJECT_VERSION


@pytest.fixture
def store(tmp_path):
    return ForgeProject(tmp_path / 'Projects')


def write_old(store, stage, version=1, **extra):
    """直接写一个 v1 老文件（绕过 new/save，不经过迁移）。"""
    ident = uuid.uuid4().hex
    payload = {
        'version': version,
        'id': ident,
        'name': '老项目',
        'kind': 'drama',
        'stage': stage,
        'createdAt': '2026-11-10 21:35:02',
        'updatedAt': '2026-11-10 21:35:02',
        'roles': [{'id': 'r1', 'name': '丛雨'}],
        'script': {'mode': 'drama', 'rows': [
            {'id': 'k1', 'roleId': 'r1', 'text': '主人，'}]},
        'inspiration': {'messages': [{'role': 'user', 'text': '旧灵感'}],
                        'conclusion': '旧结论'},
        **extra,
    }
    (store.root / (ident + '.json')).write_text(
        json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    return ident


def test_new_project_is_version_2_stage_1(store):
    project = store.new({'name': '新项目', 'kind': 'drama'})
    assert project['version'] == PROJECT_VERSION == 2
    assert project['stage'] == 1


@pytest.mark.parametrize('old_stage,new_stage', [
    (1, 1),  # 旧 1（灵感）当新 1（剧本）
    (2, 1),
    (3, 2),
    (4, 3),
    (5, 4),
    (6, 5),
])
def test_old_stages_shift_down_by_one(store, old_stage, new_stage):
    ident = write_old(store, old_stage)
    loaded = store.load(ident)
    assert loaded['stage'] == new_stage
    assert loaded['version'] == PROJECT_VERSION


def test_old_file_without_version_field_also_migrates(store):
    ident = write_old(store, 5)
    raw = json.loads((store.root / (ident + '.json')).read_text('utf-8'))
    del raw['version']
    (store.root / (ident + '.json')).write_text(
        json.dumps(raw, ensure_ascii=False), encoding='utf-8')
    assert store.load(ident)['stage'] == 4


def test_old_content_survives_migration(store):
    ident = write_old(store, 6)
    loaded = store.load(ident)
    assert loaded['name'] == '老项目'
    assert [role['name'] for role in loaded['roles']] == ['丛雨']
    assert [row['text'] for row in loaded['script']['rows']] == ['主人，']
    assert loaded['inspiration']['conclusion'] == '旧结论'  # 旧块忽略但不删除


def test_list_shows_migrated_stages(store):
    write_old(store, 5)
    write_old(store, 3)
    write_old(store, 2)
    assert sorted(item['stage'] for item in store.list()['items']) == [1, 2, 4]


def test_migration_is_idempotent(store):
    ident = write_old(store, 5)
    migrated = store.load(ident)
    assert migrated['stage'] == 4
    store.save({'project': migrated})
    assert store.load(ident)['stage'] == 4  # 再读一次不再减一


def test_v2_stage_is_not_shifted(store):
    ident = write_old(store, 5, version=PROJECT_VERSION)
    assert store.load(ident)['stage'] == 5
    ident2 = write_old(store, 9, version=PROJECT_VERSION)
    assert store.load(ident2)['stage'] == 5  # 越界夹住，不报错
