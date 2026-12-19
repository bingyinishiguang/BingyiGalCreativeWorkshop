"""下载字幕识别用的 faster-whisper 模型（一次性，权重不进安装包）。

用法（在 backend 目录）：
    .venv\\Scripts\\python.exe download_asr_model.py
    .venv\\Scripts\\python.exe download_asr_model.py --model medium

默认下 large-v3-turbo，约 1.6GB；模型落在
工作数据/SubtitleAlign/models/<名字>/，字幕识别页会自动按优先级找。
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

MODELS = {
    'large-v3-turbo': 'deepdml/faster-whisper-large-v3-turbo-ct2',
    'medium': 'Systran/faster-whisper-medium',
    'small': 'Systran/faster-whisper-small',
}
DEFAULT_ROOT = Path(__file__).resolve().parent / '工作数据' / 'SubtitleAlign'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', choices=sorted(MODELS), default='large-v3-turbo')
    parser.add_argument('--root', default=str(DEFAULT_ROOT))
    parser.add_argument('--mirror', default='https://hf-mirror.com')
    args = parser.parse_args()

    os.environ.setdefault('HF_ENDPOINT', args.mirror)
    os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
    os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')
    from huggingface_hub import snapshot_download

    target = Path(args.root) / 'models' / ('faster-whisper-' + args.model)
    print(f'下载 {MODELS[args.model]} -> {target}')
    snapshot_download(MODELS[args.model], local_dir=str(target))
    if not (target / 'model.bin').is_file():
        raise SystemExit('下载完成但没找到 model.bin，检查目标目录')
    print('完成：' + str(target))


if __name__ == '__main__':
    main()
