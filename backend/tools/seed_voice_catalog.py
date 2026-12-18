"""把 GPT-SoVITS 的 v4 权重批量接进音色库。

背景：`F:\\AI\\Models\\GPT-SoVITS` 里躺着 15 对训练好的音色权重，但 `工作数据/音色库`
只填了 2 份（天音、七海），其余 13 对因为没人写 voice.json 而用不上。

这个脚本按「拼音权重名 → 中文角色名」的映射表，把每对的 ckpt / pth / 参考音频 / 参考台词
写成一份 voice.json。**只写配置，不动任何模型文件。**

幂等：已经存在同名文件夹的直接跳过，不会覆盖你手改过的内容。
跑完会实际调用一次 VoiceCatalog.scan()，按程序自己的校验规则报「就绪 / 缺什么」。

跑法：
    python tools/seed_voice_catalog.py            # 生成
    python tools/seed_voice_catalog.py --dry-run  # 只看会写哪些，不落盘
"""
from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CATALOG = ROOT / '工作数据' / '音色库'
SERVICE = Path(r'F:/AI/Models/GPT-SoVITS')
GPT_DIR = SERVICE / 'GPT_weights_v4'
SOVITS_DIR = SERVICE / 'SoVITS_weights_v4'
REFERENCE = Path(r'F:/AI/参考音频')

# 拼音 id → (中文显示名, 作品, 参考音频目录, 训练数据集目录)
# 中文名取自立绘库（`forge_cast.works()`），保证「⑤ 选立绘」和「③ 选音色」看到的是同一个名字。
VOICES = {
    'baiyu':         ('白羽',     'Summer Pockets',    REFERENCE / 'Summer Pockets RB' / 'baiyu', None),
    'chou':          ('紬',       'Summer Pockets',    REFERENCE / 'Summer Pockets RB' / 'chou', None),
    'jiudaoou':      ('久岛鸥',   'Summer Pockets',    REFERENCE / 'Summer Pockets RB' / 'jiudaoou', None),
    'kongmencang':   ('空门苍',   'Summer Pockets',    REFERENCE / 'Summer Pockets RB' / 'kongmencang', None),
    'shenshanshi':   ('神山识',   'Summer Pockets',    REFERENCE / 'Summer Pockets RB' / 'shenshanshi', None),
    'yumo':          ('羽末',     'Summer Pockets',    REFERENCE / 'Summer Pockets RB' / 'yumo', None),
    'congyu':        ('丛雨',     '千恋万花',          REFERENCE / 'qianlianwanhua' / 'congyu', None),
    'feiai':         ('妃爱',     '常轨脱离',          REFERENCE / 'changguituoli' / 'feiai', None),
    'xiaotianshi':   ('小天使',   '常轨脱离',          REFERENCE / 'changguituoli' / 'xiaotianshi', None),
    'meigulu':       ('美咕噜',   '魔女的夜宴',        REFERENCE / 'monvdeyeyan' / 'meigulu', None),
    'ningning':      ('宁宁',     '魔女的夜宴',        REFERENCE / 'monvdeyeyan' / 'ningning', None),
    # 这两个在「参考音频」里没有现成目录，从训练数据集的切片里取（清单见 _pick_from_dataset）
    'sansilinglai':  ('三司绫赖', 'Riddle Joker',      None,
                      Path(r'F:/AI/训练数据集/RiddleJocker/sansilinglai')),
    'xiamu':         ('夏目',     '星光咖啡馆与死神之蝶', None,
                      Path(r'F:/AI/训练数据集/xingguangkafeiguan/xiamu')),
}

# 训练数据集里挑参考音频的规则：先把 list 里语言是 JA、文本干净的挑出来，
# 再取时长最接近 5 秒的那条（5 秒是 GPT-SoVITS 参考音频的常用长度）。
REF_TARGET_SECONDS = 5.0
REF_MIN_SECONDS, REF_MAX_SECONDS = 3.0, 8.0


def _gpt(name: str) -> Path:
    hits = sorted(GPT_DIR.glob(f'{name}-*.ckpt'))
    return hits[0] if hits else Path()


def _sovits(name: str) -> Path:
    hits = sorted(SOVITS_DIR.glob(f'{name}-*.pth'))
    return hits[0] if hits else Path()


def _pick_from_dataset(folder: Path):
    """从训练数据集挑一条切分音频当参考，返回 (wav, 日语文本)。"""
    listing = folder / 'shibie' / 'qiefen.list'
    if not listing.is_file():
        return None, ''
    picks = []
    for line in listing.read_text(encoding='utf-8', errors='replace').splitlines():
        parts = line.split('|')
        if len(parts) < 4:
            continue
        old_path, lang, text = parts[0], parts[2].strip().upper(), '|'.join(parts[3:]).strip()
        if lang != 'JA' or not (10 <= len(text) <= 45):
            continue
        if any(tag in text for tag in ('[', ']', '（', '）')):
            continue
        wav = folder / 'qiefen' / Path(old_path).name
        if not wav.is_file():
            continue
        try:
            with wave.open(str(wav), 'rb') as stream:
                seconds = stream.getnframes() / stream.getframerate()
        except Exception:
            continue
        if REF_MIN_SECONDS <= seconds <= REF_MAX_SECONDS:
            picks.append((abs(seconds - REF_TARGET_SECONDS), seconds, wav, text))
    if not picks:
        return None, ''
    picks.sort()
    return picks[0][2], picks[0][3]


def build(key: str, entry: tuple) -> dict | None:
    """组装一份 voice.json 的内容；缺模型或参考音频就返回 None。"""
    cn, work, ref_folder, dataset = entry
    gpt, sovits = _gpt(key), _sovits(key)
    if not gpt.is_file() or not sovits.is_file():
        return None

    reference = prompt_file = prompt_text = None
    if ref_folder is not None:
        wavs = sorted(ref_folder.glob('*.wav'))
        prompt = ref_folder / '句意.txt'
        if wavs and prompt.is_file():
            reference, prompt_file = wavs[0], prompt
    if reference is None and dataset is not None:
        reference, prompt_text = _pick_from_dataset(dataset)
        if reference is None:
            return None

    config = {
        'id': key,
        'name': cn,
        'work': work,
        'gpt': gpt.as_posix(),
        'sovits': sovits.as_posix(),
        'reference': Path(reference).as_posix(),
        # 用户主要用日语 TTS 出声音、配中文字幕，所以新台词的默认语言给 ja。
        # 想默认说中文，把这里改成 zh 即可；界面里也能临时切换。
        'promptLanguage': 'ja',
        'textLanguage': 'ja',
        'speed': 1.0,
        'sampleSteps': 32,
        'fragmentInterval': 0.1,
        'serviceRoot': SERVICE.as_posix(),
    }
    if prompt_file is not None:
        config['promptFile'] = prompt_file.as_posix()
    elif prompt_text:
        config['prompt'] = prompt_text           # 训练数据集的文本直接内嵌，不留外部依赖
    else:
        return None
    return config


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true', help='只看会写哪些，不落盘')
    args = parser.parse_args()

    CATALOG.mkdir(parents=True, exist_ok=True)
    written, skipped, failed = [], [], []

    for key, entry in VOICES.items():
        cn = entry[0]
        folder = CATALOG / cn
        target = folder / 'voice.json'
        if target.is_file():
            skipped.append(f'{cn}（已有配置，未覆盖）')
            continue
        config = build(key, entry)
        if config is None:
            failed.append(f'{cn}（{key}）缺模型或参考音频')
            continue
        if args.dry_run:
            written.append(f'{cn} → {target}')
            print(json.dumps(config, ensure_ascii=False, indent=2))
            continue
        folder.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
        written.append(f'{cn} → {target.name}')

    print(f'\n写入 {len(written)} 个：')
    for row in written:
        print('  +', row)
    if skipped:
        print(f'跳过 {len(skipped)} 个：')
        for row in skipped:
            print('  =', row)
    if failed:
        print(f'失败 {len(failed)} 个：')
        for row in failed:
            print('  ✗', row)
    if args.dry_run:
        return 1 if failed else 0

    # 用程序自己的校验规则复查，避免「文件写好了但其实扫不出来」
    from audio_library import AudioLibrary
    from local_tts import LocalTTS
    tts = LocalTTS(ROOT / '工作数据' / 'LocalTTS', AudioLibrary(ROOT / '工作数据' / 'Audio'))
    report = tts.voices.scan()
    print(f'\n音色库自检：{len(report["items"])} 个音色，{len(report["errors"])} 个配置错误')
    for item in report['items']:
        flag = '✓' if item['ready'] else '✗'
        print(f'  {flag} {item["name"]:<10} {item["work"]:<20} {item["message"]}')
    for error in report['errors']:
        print(f'  ✗ {error["file"]}: {error["message"]}')
    ready = sum(1 for item in report['items'] if item['ready'])
    print(f'\n可用音色 {ready} / {len(report["items"])}')
    return 0 if not report['errors'] and ready == len(report['items']) else 1


if __name__ == '__main__':
    sys.exit(main())
