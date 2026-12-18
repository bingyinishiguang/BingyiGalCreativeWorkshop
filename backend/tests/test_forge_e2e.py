"""端到端数据流：灵感→脚本→配音→字幕→素材→导出，六阶段共用一份项目 JSON。

不起 HTTP（避开 SQLite 并发坑），直接在函数层串：
  ForgeProject 建项目/存盘/载入 → forge_subtitle.analyze 切字幕 → 回写行 →
  绑音效/立绘 → forge_export.plan 汇总。证明数据真的在六阶段间流动，不只是各阶段自说自话。
"""
from __future__ import annotations

import wave
from pathlib import Path

import pytest

import forge_export
import forge_project
import forge_subtitle


def make_speech_wav(path: Path, segments, rate: int = 16000):
    """按 (开始秒, 结束秒) 造一段有声音/静音的 wav，字幕分析要能检出停顿。"""
    total = max(end for _, end in segments) + 0.2
    frames = int(rate * total)
    samples = bytearray()
    for index in range(frames):
        moment = index / rate
        loud = any(start <= moment < end for start, end in segments)
        samples += int(9000 if loud else 300).to_bytes(2, 'little', signed=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(samples))
    return path


def make_png(path: Path):
    from PIL import Image
    Image.new('RGB', (64, 36), (20, 30, 40)).save(path)
    return path


@pytest.fixture
def store(tmp_path):
    return forge_project.ForgeProject(tmp_path / 'projects')


def test_six_stage_dataflow_end_to_end(tmp_path, store):
    # ① 灵感：建项目 + 一段对话原文
    created = store.new({'name': '冰翼验收', 'kind': 'drama'})
    project_id = created['id']

    # ② 脚本：两个角色、两行台词，逐句配音模式
    project = store.load(project_id)
    # 直接往脚本里塞两行（跳过 UI，模拟编辑后的内存态）
    project['roles'] = [
        {'id': 'r1', 'name': '七海', 'color': '#5bc5ff', 'voiceId': 'v1'},
        {'id': 'r2', 'name': '天音', 'color': '#f0b860', 'voiceId': 'v2'},
    ]
    wav_a = make_speech_wav(tmp_path / 'line_a.wav', [(0, 1.7), (2.9, 5.7)])
    wav_b = make_speech_wav(tmp_path / 'line_b.wav', [(0, 4.0)])
    sfx = make_speech_wav(tmp_path / 'door.wav', [(0, 0.4)])
    project['script']['rows'] = [
        {
            'id': 'k1', 'kind': 'line', 'roleId': 'r1', 'text': '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？',
            'start': 0.0,
            'audio': {'path': str(wav_a), 'duration': 5.7},
            'cues': [
                {'text': '呐，欧尼，', 'start': 0.0, 'end': 1.7},
                {'text': '你肯定喜欢被一抹多叫杂鱼吧？', 'start': 2.9, 'end': 5.7},
            ],
            'sfx': {'path': str(sfx), 'name': '开门', 'seconds': 0.5},
        },
        {
            'id': 'k2', 'kind': 'line', 'roleId': 'r2', 'text': '杂鱼闭嘴，听我说。',
            'start': 6.0,
            'audio': {'path': str(wav_b), 'duration': 4.0},
            'cues': [{'text': '杂鱼闭嘴，听我说。', 'start': 0.0, 'end': 4.0}],
        },
    ]
    store.save({'project': project})

    # 重新载入：验证存盘后字段没丢（尤其行级 sfx / cues / 角色 voiceId）
    reloaded = store.load(project_id)
    assert len(reloaded['script']['rows']) == 2
    assert reloaded['script']['rows'][0]['sfx']['name'] == '开门'
    assert reloaded['script']['rows'][0]['audio']['path'].endswith('line_a.wav')
    assert reloaded['roles'][0]['voiceId'] == 'v1'

    # ③→④ 配音→字幕：真实跑一次 analyze，结果回写回行（和 UI 的 analyzeAll 一致）
    result = forge_subtitle.analyze(wav_a, reloaded['script']['rows'][0]['text'])
    assert result['cues'], 'analyze 应该切出字幕'
    row0 = reloaded['script']['rows'][0]
    row0['cues'] = [{'text': cue['text'], 'start': cue['start'], 'end': cue['end']} for cue in result['cues']]
    # cue 里挂一条立绘引用（⑤阶段：这条字幕说话人有表情）
    row0['cues'][0]['cast'] = {'r1': '开心'}
    store.save({'project': reloaded})

    # ⑤→⑥ 素材→导出：设背景 + 给角色绑立绘，然后 plan 汇总
    background = make_png(tmp_path / 'bg.png')
    sprite = make_png(tmp_path / 'sprite.png')
    after = store.load(project_id)
    after['background'] = {'fit': 'cover', 'path': str(background)}
    after['roles'][0]['portrait'] = {'work': '作品A', 'role': '七海', 'group': '', 'side': 'left'}
    # 立绘 resolve 需要真实文件名，这里直接让 image_for 命中：临时造一张按命名规则的文件
    # （collect_sprites 用 forge_cast.resolve，找不到就跳过——为测试稳定性，只验证 plan 不崩、
    #   且对白/字幕/音效轨都在。立绘轨单独在 test_forge_cast.py 覆盖。）
    store.save({'project': after})

    plan = forge_export.plan(after, audio_path=lambda row: (row.get('audio') or {}).get('path') or '')
    names = [track['name'] for track in plan['tracks']]
    assert '背景' in names
    assert '对白' in names
    assert '字幕' in names
    assert '音效' in names, '绑了音效就该有音效轨'
    counts = plan['counts']
    assert counts['audio'] == 2, '两行都配音了'
    assert counts['cues'] >= 2, '第一条至少两条字幕'
    assert counts['sfx'] == 1, '只有第一行绑了音效'

    # 音效片段的时间要对上：第一行 start=0，seconds=0.5 → 0→0.5
    sfx_track = next(t for t in plan['tracks'] if t['name'] == '音效')
    seg = sfx_track['segments'][0]
    assert round(seg['start'], 2) == 0.0
    assert round(seg['end'], 2) == 0.5


def test_save_keeps_unknown_row_fields(tmp_path, store):
    """行级扩展字段（sfx 等）存盘后不能被 normalize 剥掉——UI 靠它往返。"""
    created = store.new({'name': '字段保留', 'kind': 'drama'})
    project = store.load(created['id'])
    wav = make_speech_wav(tmp_path / 'a.wav', [(0, 1.0)])
    project['script']['rows'] = [{
        'id': 'k1', 'kind': 'line', 'text': '你好', 'start': 0.0,
        'audio': {'path': str(wav), 'duration': 1.0},
        'cues': [],
        'sfx': {'path': str(wav), 'name': '叮', 'seconds': 0.3},
        'emotion': '开心',
    }]
    store.save({'project': project})
    back = store.load(created['id'])['script']['rows'][0]
    assert back['sfx'] == {'path': str(wav), 'name': '叮', 'seconds': 0.3}
    assert back['emotion'] == '开心'
    assert back['audio']['duration'] == 1.0


def test_plan_skips_missing_sfx_file(tmp_path, store):
    """音效文件不在了就跳过，不能让整次导出挂掉。"""
    created = store.new({'name': '缺音效', 'kind': 'drama'})
    project = store.load(created['id'])
    wav = make_speech_wav(tmp_path / 'a.wav', [(0, 1.0)])
    project['script']['rows'] = [{
        'id': 'k1', 'kind': 'line', 'text': '你好', 'start': 0.0,
        'audio': {'path': str(wav), 'duration': 1.0},
        'cues': [],
        'sfx': {'path': str(tmp_path / '不存在.wav'), 'name': '空', 'seconds': 0.5},
    }]
    plan = forge_export.plan(project, audio_path=lambda row: (row.get('audio') or {}).get('path') or '')
    names = [track['name'] for track in plan['tracks']]
    assert '音效' not in names, '音效文件不存在就不该排音效轨'
    assert plan['counts']['sfx'] == 0
