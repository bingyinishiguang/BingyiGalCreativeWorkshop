"""造一份给人看的验收草稿：真实配音 + 真字幕 + 双角色立绘，导出到剪映草稿箱。

和 `live_export_check.py` 的区别：那个是自检（跑完就删），这个是**给人打开看的**。
所以台词用真实 TTS 音频附带的原文，字幕用 ④ 的算法从音频里切，
这样「字幕和声音对不对得上」才有意义——字幕本来就是从那句话切出来的。

立绘几何照 EP05 手工版的实测值：天音在左且镜像、七海在右不镜像。

用法：python tools/make_review_draft.py [草稿名]
"""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import forge_cast
import forge_export
import forge_subtitle

TAKES = ROOT / '工作数据' / 'LocalTTS' / 'takes'
ASSETS = Path(r'F:\Assets')
DRAFT_ROOT = Path(r'F:\JianyingProProjects\draft\JianyingPro Drafts')

# 台词挑法：手头真实的 take 里七海只有一种文本（但有两个不同 take），
# 所以让七海出现两次、各拿一条，保证角色交替够多——要验的就是「谁说话谁换表情」。
WANTED = [
    ('天音', '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？'),
    ('七海', '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？'),
    ('天音', '杂鱼杂鱼，欧尼你连基本的防御都做不到吗？'),
    ('七海', '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？'),
    ('天音', '你肯定喜欢被一抹多叫杂鱼吧？'),
    ('天音', '呐，欧尼'),
]

# 表情按「谁说话谁换」排：这两个角色的图集都有这几种
FACES = {
    '天音': ['平静', '害羞', '生气'],
    '七海': ['惊讶', '微笑'],
}


def wav_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), 'rb') as stream:
            return round(stream.getnframes() / stream.getframerate(), 2)
    except Exception:
        return 0.0


def collect_takes() -> dict:
    """按角色整理可用的 take：{角色名: [(文本, wav路径, 时长)]}

    角色字段是 `character`（不是 voiceName）；duration 元数据里记着，读不到再去量 wav。
    """
    table: dict = {}
    for meta_path in sorted(TAKES.glob('*.json')):
        wav = meta_path.with_suffix('.wav')
        if not wav.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        who = str(meta.get('character') or '').strip()
        text = str(meta.get('text') or '').strip()
        if not who or not text:
            continue
        try:
            seconds = round(float(meta.get('duration') or 0), 2)
        except (TypeError, ValueError):
            seconds = 0.0
        if seconds <= 0:
            seconds = wav_seconds(wav)
        if seconds <= 0:
            continue
        table.setdefault(who, []).append((text, wav, seconds))
    return table


def pick(table: dict) -> list:
    """按 WANTED 的顺序挑，同一句只挑一次，优先挑时长居中的那条（太短切不出字幕）。"""
    used: set = set()
    chosen = []
    for who, text in WANTED:
        options = [row for row in table.get(who, []) if row[0] == text and row[1].name not in used]
        if not options:
            continue
        options.sort(key=lambda row: row[2])
        best = options[len(options) // 2]      # 时长居中，不是最快的也不是最慢的
        used.add(best[1].name)
        chosen.append((who, best[0], best[1], best[2]))
    return chosen


def build_roles() -> dict:
    roles = {}
    # 用户指定用「制服」那一组（YES 服是校服变体，制服才是常用那套）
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
            '_group': group,
        }
    return roles


def pick_background() -> Path | None:
    for item in sorted((ASSETS / '通用素材' / '背景' / 'Campus_校园').rglob('*.png')):
        return item
    for item in sorted((ASSETS / '通用素材' / '背景').rglob('*.png')):
        return item
    return None


def pick_bgm() -> Path | None:
    folder = ASSETS / '音频素材' / '背景音乐'
    if not folder.is_dir():
        return None
    for item in sorted(folder.rglob('*.wav')) + sorted(folder.rglob('*.mp3')):
        return item
    return None


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else '验收-工坊导出-请打开看'
    table = collect_takes()
    lines = pick(table)
    if len(lines) < 3:
        print('✗ 真实配音不够（需要至少 3 句带原文的 take）')
        return 1

    roles = build_roles()
    background = pick_background()
    bgm = pick_bgm()
    if background is None:
        print('✗ 找不到背景图')
        return 1

    rows, cursor, face_index = [], 0.0, {'天音': 0, '七海': 0}
    print('台词与字幕：')
    for index, (who, text, wav, seconds) in enumerate(lines):
        result = forge_subtitle.analyze(str(wav), text)
        cues = []
        for cue in result.get('cues') or []:
            cues.append({'start': round(cue['start'], 3), 'end': round(cue['end'], 3),
                         'text': cue['text']})
        if not cues:
            cues = [{'start': 0, 'end': seconds, 'text': text}]
        role = roles[who]
        face = role['_faces'][face_index[who] % len(role['_faces'])]
        face_index[who] += 1
        # 说话的人换表情，另一个保持上一张（hold_others 默认就是这样）
        for cue in cues:
            cue['cast'] = {role['id']: face}
        rows.append({
            'id': f'line{index + 1}', 'kind': 'line', 'text': text, 'roleId': role['id'],
            'start': round(cursor, 3),
            'audio': {'path': str(wav), 'name': wav.name, 'duration': seconds},
            'cues': cues,
        })
        print(f'  {index + 1}. {who}（{face}）{seconds}s → {len(cues)} 条字幕 '
              f'{" / ".join(c["text"][:12] for c in cues)}')
        cursor += seconds + 0.35

    project = {
        'name': name, 'kind': 'drama', 'audioMode': 'perLine',
        'roles': [{k: v for k, v in role.items() if not k.startswith('_')} for role in roles.values()],
        'background': {'path': str(background)},
        'bgm': {'path': str(bgm) if bgm else '', 'volume': 0.18},
        'script': {'mode': 'drama', 'rows': rows},
    }

    install = forge_export.detect_install()
    print(f'\n剪映安装目录：{install or "（没找到，草稿会是明文）"}')
    result = forge_export.build(project, {'draftDirectory': str(DRAFT_ROOT), 'name': name,
                                          'install': install},
                                lambda row: row['audio']['path'])
    print(f'\n✓ 草稿已导出：{result["name"]}')
    print(f'  位置：{result["path"]}')
    print(f'  时长 {result["duration"]}s | 轨道 {result["tracks"]} 条 | 对白 {result["audio"]} 段'
          f' | 字幕 {result["cues"]} 条 | 立绘 {result["sprites"]} 段')
    print(f'  背景 {result["background"]} | BGM {result["bgm"] or "无"}')
    for warning in result.get('warnings') or []:
        print(f'  ⚠ {warning}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
