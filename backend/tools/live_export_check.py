"""造一个带真实素材的最小项目并跑一次导出，用来验「导出的草稿能不能直接用」。

用的都是真东西：真实 TTS 音频、F:\\Assets 里的背景和 BGM、立绘库里的图。
跑完会调 tools/verify_export.py 自检，最后删掉测试草稿。

用法：python tools/live_export_check.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import forge_cast
import forge_export

SANDBOX = ROOT / '工作数据' / '临时草稿实验' / '草稿箱'
ASSETS = Path(r'F:\Assets')


def pick_wavs(count: int) -> list[Path]:
    """挑几段长度像正常台词的音频。

    按大小排序会挑到整段口播的 take（几分钟长），那样铺出来的草稿
    一段就占满时间轴，看不出问题。这里按真实时长筛 2~12 秒的。
    """
    folder = ROOT / '工作数据' / 'LocalTTS' / 'takes'
    picked = []
    for path in sorted(folder.glob('*.wav'), key=lambda p: p.stat().st_size):
        if 2.0 <= duration_of(path) <= 12.0:
            picked.append(path)
        if len(picked) >= count:
            break
    return picked


def pick_background() -> Path | None:
    for folder in (ASSETS / '通用素材' / '背景', ASSETS / '通用素材' / '背景' / 'Campus_校园'):
        if not folder.is_dir():
            continue
        for item in sorted(folder.rglob('*.png'))[:1]:
            return item
    return None


def pick_bgm() -> Path | None:
    folder = ASSETS / '音频素材' / '背景音乐'
    if not folder.is_dir():
        return None
    for item in sorted(folder.rglob('*.wav')) + sorted(folder.rglob('*.mp3')):
        return item
    return None


def portrait(work: str, role: str) -> dict:
    data = forge_cast.expressions(work, role)
    group = data['groups'][0]
    face = data['grid'][group][0]
    return {'work': work, 'role': role, 'group': group,
            'side': 'left', 'mirror': False, 'expression': face,
            'expressions': data['grid'][group]}


def duration_of(path: Path) -> float:
    try:
        with wave.open(str(path), 'rb') as stream:
            return round(stream.getnframes() / stream.getframerate(), 3)
    except Exception:
        return 0.0


def main() -> int:
    wavs = pick_wavs(3)
    background = pick_background()
    bgm = pick_bgm()
    if len(wavs) < 2 or background is None:
        print('✗ 素材不够：需要至少 2 段真实配音和 1 张背景')
        return 1

    roles = [{'id': 'r1', 'name': '七海', 'portrait': portrait('Riddle Joker', '七海')},
             {'id': 'r2', 'name': '天音', 'portrait': portrait('天使纷扰', '天音')}]
    lines = ['呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？',
             '等一下！天音，你怎么能这么自然地替欧尼下结论啊？',
             '因为很明显吧？明明被叫杂鱼，有些欧尼不但不生气，反而还挺高兴的。']

    rows, cursor = [], 0.0
    for index, (wav, text) in enumerate(zip(wavs, lines)):
        length = duration_of(wav) or 2.0
        speaker = roles[index % 2]
        rows.append({
            'id': f'line{index + 1}', 'kind': 'line', 'text': text,
            'roleId': speaker['id'], 'start': round(cursor, 3),
            'audio': {'path': str(wav), 'name': wav.name, 'duration': length},
            'cues': [
                {'start': 0, 'end': round(length * 0.5, 3), 'text': text.split('，')[0],
                 'cast': {speaker['id']: speaker['portrait']['expression']}},
                {'start': round(length * 0.5, 3), 'end': round(length - 0.05, 3),
                 'text': text.split('，')[-1],
                 'cast': {speaker['id']: speaker['portrait']['expression'],
                          roles[(index + 1) % 2]['id']: roles[(index + 1) % 2]['portrait']['expression']}},
            ],
        })
        cursor += length + 0.25

    project = {
        'name': '导出验收-可删', 'kind': 'drama', 'audioMode': 'perLine',
        'roles': roles,
        'background': {'path': str(background)},
        'bgm': {'path': str(bgm) if bgm else '', 'volume': 0.18},
        'script': {'mode': 'drama', 'rows': rows},
    }

    if SANDBOX.exists():
        shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True, exist_ok=True)

    install = forge_export.detect_install()
    print(f'剪映安装目录：{install or "（没找到，草稿会留明文）"}')
    print(f'素材：{len(wavs)} 段配音 / 背景 {background.name} / BGM {bgm.name if bgm else "无"}')

    result = forge_export.build(
        project,
        {'draftDirectory': str(SANDBOX), 'name': '导出验收-可删', 'install': install},
        lambda row: row['audio']['path'],
    )
    print(f'\n导出完成：{result["name"]}')
    print(f'  时长 {result["duration"]}s | 轨道 {result["tracks"]} 条 | 音频 {result["audio"]} 段'
          f' | 字幕 {result["cues"]} 条 | 立绘 {result["sprites"]} 段')
    for warning in result.get('warnings') or []:
        print(f'  ⚠ {warning}')

    print('\n跑自检：')
    code = subprocess.run(
        [sys.executable, str(ROOT / 'tools' / 'verify_export.py'),
         '--draft', result['name'], '--reference', '', '--root', str(SANDBOX)],
        cwd=str(ROOT)).returncode

    # 收尾：测试草稿不留在磁盘上
    shutil.rmtree(SANDBOX, ignore_errors=True)
    shutil.rmtree(ROOT / '工作数据' / '临时草稿实验', ignore_errors=True)
    return code


if __name__ == '__main__':
    sys.exit(main())
