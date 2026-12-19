"""项目存档：新建 / 保存 / 读回 / 列表 / 边界校验。"""
import json
import time

import pytest
from forge_project import ForgeProject


@pytest.fixture
def store(tmp_path):
    return ForgeProject(tmp_path / 'Projects')


def sample(store, name='EP05 测试'):
    project = store.new({'name': name, 'kind': 'drama'})
    project['roles'].append({'id': 'r1', 'name': '天音'})
    project['roles'].append({'id': 'r2', 'name': '七海'})
    project['script']['rows'].append({'id': 'k1', 'roleId': 'r1', 'text': '呐，欧尼', 'emotion': '认真'})
    project['script']['rows'].append({'id': 'k2', 'roleId': 'r2', 'text': '等一下！', 'emotion': '惊讶'})
    return project


def test_new_save_load_roundtrip(store):
    project = sample(store)
    saved = store.save({'project': project})['project']
    loaded = store.load(project['id'])
    assert [row['text'] for row in loaded['script']['rows']] == ['呐，欧尼', '等一下！']
    assert [row['roleId'] for row in loaded['script']['rows']] == ['r1', 'r2']
    assert [role['name'] for role in loaded['roles']] == ['天音', '七海']
    assert loaded['name'] == 'EP05 测试' and loaded['stage'] == 1
    assert saved['updatedAt'] == loaded['updatedAt']


def test_row_text_survives_json_roundtrip_in_chinese(store):
    project = sample(store)
    project['script']['rows'][0]['text'] = '你肯定喜欢被一抹多叫杂口吧？'
    store.save({'project': project})
    raw = (store.root / (project['id'] + '.json')).read_text('utf-8')
    assert '杂口' in raw  # 落盘不是 \u 转义，方便人工排查
    assert store.load(project['id'])['script']['rows'][0]['text'].endswith('吧？')


def test_unknown_stage_fields_are_preserved(store):
    project = sample(store)
    project['voice'] = {'tracks': [{'id': 'a', 'voiceId': 'x'}]}
    project['subtitle'] = {'cues': []}
    project['futureThing'] = {'keep': True}
    project['script']['rows'][0]['ttsId'] = 'abc123'
    saved = store.save({'project': project})['project']
    assert saved['voice']['tracks'][0]['voiceId'] == 'x'
    assert saved['futureThing'] == {'keep': True}
    assert saved['script']['rows'][0]['ttsId'] == 'abc123'


def test_dangling_speaker_falls_back_to_narration(store):
    project = sample(store)
    project['roles'] = [{'id': 'r1', 'name': '天音'}]
    saved = store.save({'project': project})['project']
    assert saved['script']['rows'][1]['roleId'] == ''  # 七海被删了，那行变旁白，存档不报错


def test_duplicate_role_ids_rejected(store):
    project = sample(store)
    project['roles'].append({'id': 'r1', 'name': '又想来一个天音'})
    with pytest.raises(ValueError, match='角色编号重复'):
        store.save({'project': project})


def test_path_traversal_and_bad_ids_rejected(store):
    for ident in ('../outside', '..', '', 'x' * 32, 'a' * 31):
        with pytest.raises(ValueError):
            store.load(ident)


def test_list_is_newest_first_and_last_returns_it(store):
    first = sample(store, '第一条')
    store.save({'project': first})
    time.sleep(1.05)  # 存档时间戳精度到秒
    second = sample(store, '第二条')
    store.save({'project': second})
    items = store.list()['items']
    assert [item['name'] for item in items] == ['第二条', '第一条']
    assert items[0]['rows'] == 2 and items[0]['roles'] == 2 and items[0]['stage'] == 1
    assert store.last()['project']['name'] == '第二条'


def test_created_at_cannot_be_overwritten(store):
    project = sample(store)
    first = store.save({'project': project})['project']
    project['createdAt'] = '2000-01-01 00:00:00'
    second = store.save({'project': project})['project']
    assert second['createdAt'] == first['createdAt']


def test_stage_is_clamped_and_name_is_required(store):
    project = sample(store)
    project['stage'] = 99
    project['name'] = '   '
    saved = store.save({'project': project})['project']
    assert saved['stage'] == 5  # 重建后五阶段，越界夹到 5（原来是 6）
    assert saved['name'] == '未命名项目'


def test_delete_moves_to_trash(store):
    project = sample(store)
    store.save({'project': project})
    store.delete(project['id'])
    assert store.list()['items'] == []
    assert list(store.trash.glob('*.json'))
    with pytest.raises(ValueError):
        store.load(project['id'])


def test_oversized_script_text_rejected(store):
    project = sample(store)
    project['script']['rows'][0]['text'] = '啊' * 4001
    with pytest.raises(ValueError, match='台词'):
        store.save({'project': project})


def test_no_project_returns_empty_last(store):
    assert store.last() == {'project': None}
    assert store.list() == {'items': []}


def test_audio_mode_defaults_follow_kind(store):
    dialogue = store.new({'name': '对话', 'kind': 'drama'})
    monologue = store.new({'name': '口播', 'kind': 'monologue'})
    assert dialogue['audioMode'] == 'perLine'
    assert monologue['audioMode'] == 'whole'
    # 老项目没有 audioMode 字段时按类型推
    legacy = store.new({'name': '老项目', 'kind': 'monologue'})
    legacy.pop('audioMode')
    assert store.save({'project': legacy})['project']['audioMode'] == 'whole'


def test_audio_mode_rejects_unknown_value(store):
    project = sample(store)
    project['audioMode'] = '乱写的'
    saved = store.save({'project': project})['project']
    assert saved['audioMode'] == 'perLine'     # drama 默认


def test_background_and_bgm_roundtrip(store):
    project = sample(store)
    project['background'] = {'path': 'F:/Assets/背景/教室.png', 'fit': 'contain'}
    project['bgm'] = {'path': 'F:/Assets/BGM/主题.wav', 'volume': 0.35, 'fadeIn': 2, 'fadeOut': 3}
    saved = store.save({'project': project})['project']
    assert saved['background'] == {'path': 'F:/Assets/背景/教室.png', 'fit': 'contain'}
    assert saved['bgm']['volume'] == 0.35
    assert saved['bgm']['fadeIn'] == 2 and saved['bgm']['fadeOut'] == 3
    assert store.load(project['id'])['background']['path'].endswith('教室.png')


def test_background_and_bgm_are_clamped(store):
    project = sample(store)
    project['background'] = {'path': 'x', 'fit': '随便'}
    project['bgm'] = {'path': 'y', 'volume': 9, 'fadeIn': -5, 'fadeOut': 999}
    saved = store.save({'project': project})['project']
    assert saved['background']['fit'] == 'cover'
    assert saved['bgm']['volume'] == 1.0
    assert saved['bgm']['fadeIn'] == 0.0
    assert saved['bgm']['fadeOut'] == 10.0


def test_bad_asset_blocks_do_not_crash(store):
    project = sample(store)
    project['background'] = '不是字典'
    project['bgm'] = [1, 2, 3]
    saved = store.save({'project': project})['project']
    assert saved['background'] == {'path': '', 'fit': 'cover'}
    assert saved['bgm']['path'] == ''


def test_cue_insert_passes_through(store):
    """⑤ 的道具/文字卡挂在字幕条上，存档必须原样保留。"""
    project = sample(store)
    project['script']['rows'][0]['cues'] = [
        {'text': '呐，欧尼', 'start': 0, 'end': 1.7,
         'cast': {'r1': '害羞'},
         'insert': {'type': 'image', 'path': 'F:/Assets/道具/信封.png'}},
    ]
    saved = store.save({'project': project})['project']
    cue = saved['script']['rows'][0]['cues'][0]
    assert cue['cast'] == {'r1': '害羞'}
    assert cue['insert']['path'].endswith('信封.png')


def _steps_of(store, project):
    store.save({'project': project})
    items = store.list()['items']
    assert len(items) == 1
    return items[0]['steps']


def test_list_steps_empty_project_is_all_todo(store):
    project = store.new({'name': '空项目', 'kind': 'drama'})
    steps = _steps_of(store, project)
    assert [s['label'] for s in steps] == ['剧本', '配音', '字幕', '立绘', '导出']
    assert [s['state'] for s in steps] == ['todo'] * 5
    assert steps[0]['missing'] == '还没有台词'
    assert steps[1]['missing'] == '先写好剧本'
    assert steps[3]['missing'] == '先在剧本里加角色'
    assert steps[4]['missing'] == '还没导出过'


def test_list_steps_partial_voice_subtitle_cast(store):
    project = sample(store)
    steps = _steps_of(store, project)
    assert steps[0] == {'id': 1, 'label': '剧本', 'state': 'done',
                        'detail': '2 行 · 2 个角色', 'missing': None, 'progress': None}
    assert steps[1]['state'] == 'todo' and steps[1]['detail'] == '配音 0/2'
    assert steps[1]['missing'] == '还有 2 行没生成语音'
    assert steps[1]['progress'] == {'done': 0, 'total': 2}
    assert steps[2]['missing'] == '先去配音'  # 没配音的行对不了字幕
    assert steps[3]['missing'] == '还有 2 个角色没配立绘'
    project['voice'] = {'lines': {'k1': {'wav': 'x.wav'}}}
    project['subtitle'] = {'lines': {'k1': {'cues': [{'startMs': 0, 'endMs': 1000}]}}}
    project['assets'] = {'cast': {'r1': {'portraitDir': 'F:/Assets/丛雨'}}}
    steps = _steps_of(store, project)
    assert steps[1]['state'] == 'partial' and steps[1]['detail'] == '配音 1/2'
    assert steps[1]['missing'] == '还有 1 行没生成语音'
    assert steps[2]['state'] == 'done' and steps[2]['detail'] == '字幕 1/1'
    assert steps[3]['state'] == 'partial' and steps[3]['detail'] == '立绘 1/2'
    assert steps[3]['missing'] == '还有 1 个角色没配立绘'


def test_list_steps_whole_mode_and_export(store):
    project = store.new({'name': '口播', 'kind': 'monologue'})
    project['script']['rows'].append({'id': 'w1', 'roleId': '', 'text': '大家好'})
    project['voice'] = {'mode': 'whole', 'whole': {'wav': 'whole.wav'}}
    project['subtitle'] = {'whole': {'cues': [{'startMs': 0, 'endMs': 1000}]}}
    project['export'] = {'draftDir': 'C:/草稿/口播', 'lastExportAt': '2026-11-13 21:00:00'}
    steps = _steps_of(store, project)
    assert steps[1]['state'] == 'done' and steps[1]['detail'] == '整段语音已生成'
    assert steps[1]['progress'] == {'done': 1, 'total': 1}
    assert steps[2]['state'] == 'done' and steps[2]['detail'] == '整段字幕已生成'
    assert steps[4]['state'] == 'done' and steps[4]['detail'] == '已导出'
    project['voice'] = {'mode': 'whole', 'whole': {}}
    project['subtitle'] = {'whole': {'cues': []}}
    steps = _steps_of(store, project)
    assert steps[1]['missing'] == '整段语音还没生成'
    assert steps[2]['missing'] == '整段字幕还没生成'
