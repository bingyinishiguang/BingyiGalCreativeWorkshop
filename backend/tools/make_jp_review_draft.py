"""导出一份「日语语音 + 中文字幕」的验收草稿。

这才是你的真实工作流：模型是日语训练的，TTS 说日语，字幕配中文翻译。
和 `make_review_draft.py` 的区别是那边直接用现成 take（内容是中文），
这边会**真跑一次日语 TTS**（天音/七海各一段），再拿中文翻译去切字幕。

字幕切分靠日语的波形，但文本用中文——这正是要验证的地方：
中文的字数-时长比和日语不一样，切点会不会撕开一个词。

用法：python tools/make_jp_review_draft.py [草稿名]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import forge_cast
import forge_export
import forge_subtitle

DRAFT_ROOT = Path(r'F:\JianyingProProjects\draft\JianyingPro Drafts')
ASSETS = Path(r'F:\Assets')

# 每段：谁念、日语原文（喂给 TTS）、中文翻译（做成字幕）
LINES = [
    ('天音', 'お兄ちゃん、最近全然ゲームしてないよね。もしかして、もう飽きちゃったの？'
             '私はまだ、あの話の続きが聞きたいんだけどな。',
     '哥哥，最近你完全没在玩游戏了吧。难道是已经玩腻了吗？我还想听那个故事的后续呢。'),
    ('七海', 'そんなこと言われても困るよ。忙しいのは本当なんだから。'
             'でも、たまには一緒にやってあげてもいいけど。',
     '你这么说我也很为难啊。我是真的很忙。不过，偶尔陪你玩一下也可以。'),
    ('天音', 'ほんと？じゃあ、今週末は空けといてね。絶対だからね、約束だよ。',
     '真的吗？那这周末你要空出来哦。说好了，不许反悔。'),
]

FACES = {'天音': ['平静', '害羞', '生气'], '七海': ['惊讶', '微笑']}


def build_roles() -> dict:
    roles = {}
    for name, work, role, side, mirror in (
            ('天音', '天使纷扰', '天音', 'left', True),
            ('七海', 'Riddle Joker', '七海', 'right', False)):
        data = forge_cast.expressions(work, role)
        group = next((g for g in data['groups'] if '制服' in g), data['groups'][0])
        roles[name] = {
            'id': f'role-{role}', 'name': name,
            'portrait': {'work': work, 'role': role, 'group': group,
                         'side': side, 'mirror': mirror},
            '_faces': [f for f in FACES[name] if f in data['grid'][group]] or data['grid'][group][:1],
        }
    return roles


def pick_background() -> Path | None:
    for folder in (ASSETS / '通用素材' / '背景' / 'Campus_校园', ASSETS / '通用素材' / '背景'):
        for item in sorted(folder.rglob('*.png')):
            return item
    return None


def pick_bgm() -> Path | None:
    folder = ASSETS / '音频素材' / '背景音乐'
    if not folder.is_dir():
        return None
    for item in sorted(folder.rglob('*.wav')) + sorted(folder.rglob('*.mp3')):
        return item
    return None


def speak_all() -> list:
    """把每段日语都生成出来。同一个音色连着用不会重复加载权重，所以很快。"""
    from audio_library import AudioLibrary
    from local_tts import LocalTTS

    audio = AudioLibrary(ROOT / '工作数据' / 'Audio')
    tts = LocalTTS(ROOT / '工作数据' / 'LocalTTS', audio)
    preset = dict(tts.settings())
    preset['textLanguage'] = 'ja'
    print(f'音色 {preset.get("name")} · 语言 ja · 设备 {preset.get("device")}')

    produced = []
    for index, (who, jp, zh) in enumerate(LINES, start=1):
        started = time.time()
        record = tts.generate({'text': jp, 'name': f'日语验收{index}'}, preset=preset)
        path = Path(tts.file(record['id']))
        print(f'  {index}. {who} {record["duration"]:.2f}s（生成 {time.time() - started:.0f}s）')
        produced.append((who, jp, zh, path, round(float(record['duration']), 2)))
    return produced


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else '验收-日语语音配中文字幕'
    roles = build_roles()
    background = pick_background()
    bgm = pick_bgm()
    if background is None:
        print('✗ 找不到背景图')
        return 1

    clips = speak_all()

    rows, cursor, face_index = [], 0.0, {'天音': 0, '七海': 0}
    print('\n切字幕（用中文翻译切日语音频）：')
    issues = 0
    for index, (who, jp, zh, path, seconds) in enumerate(clips):
        result = forge_subtitle.analyze(str(path), zh)
        cues = []
        for cue in result.get('cues') or []:
            cues.append({'start': round(cue['start'], 3), 'end': round(cue['end'], 3),
                         'text': cue['text']})
        if not cues:
            cues = [{'start': 0, 'end': seconds, 'text': zh}]
        role = roles[who]
        face = role['_faces'][face_index[who] % len(role['_faces'])]
        face_index[who] += 1
        for cue in cues:
            cue['cast'] = {role['id']: face}
        # 相邻字幕重叠就是"撕开一个词"，这里当场报出来
        for left, right in zip(cues, cues[1:]):
            if right['start'] < left['end'] - 1e-6:
                issues += 1
        rows.append({
            'id': f'line{index + 1}', 'kind': 'line', 'text': zh, 'roleId': role['id'],
            'start': round(cursor, 3),
            'audio': {'path': str(path), 'name': path.name, 'duration': seconds},
            'cues': cues,
        })
        print(f'  {index + 1}. {who}（{face}）{seconds}s → {len(cues)} 条：'
              + ' / '.join(c['text'][:10] for c in cues))
        cursor += seconds + 0.35

    project = {
        'name': name, 'kind': 'drama', 'audioMode': 'perLine',
        'roles': [{k: v for k, v in role.items() if not k.startswith('_')} for role in roles.values()],
        'background': {'path': str(background)},
        'bgm': {'path': str(bgm) if bgm else '', 'volume': 0.18},
        'script': {'mode': 'drama', 'rows': rows},
    }

    install = forge_export.detect_install()
    result = forge_export.build(project, {'draftDirectory': str(DRAFT_ROOT), 'name': name,
                                          'install': install},
                                lambda row: row['audio']['path'])
    print(f'\n✓ 草稿已导出：{result["name"]}')
    print(f'  位置：{result["path"]}')
    print(f'  时长 {result["duration"]}s | 轨道 {result["tracks"]} 条 | 对白 {result["audio"]} 段'
          f' | 字幕 {result["cues"]} 条 | 立绘 {result["sprites"]} 段')
    if issues:
        print(f'  ⚠ 有 {issues} 处字幕区间重叠（说明切点撕开了词），需要回头看')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
