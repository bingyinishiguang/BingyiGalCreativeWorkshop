"""本机配音硬件探测：只用 nvidia-smi，不依赖 torch。

为什么不能直接用 torch 判断：发行组件里是 torch 2.0.0+cpu，`torch.cuda.is_available()`
永远是 False —— 拿它去问"有没有显卡"，会把有 3060 的机器判成没显卡。
所以先问 Windows 自己的 nvidia-smi，再看组件里的 torch 是不是 CUDA 构建。
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

# CUDA 11.8 需要的 Windows 驱动下限（低于它 cu118 的轮子加载不起来）
MIN_DRIVER_FOR_CUDA118 = 452.39
MIN_VRAM_MIB = 4096
COMFORT_VRAM_MIB = 6144
SMI_CANDIDATES = (
    Path(r'C:\Windows\System32\nvidia-smi.exe'),
    Path(r'C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe'),
)
CUDA_VERSION = re.compile(r'CUDA Version:\s*([0-9]+(?:\.[0-9]+)?)')
CREATE_NO_WINDOW = 0x08000000


def _run_smi(path: Path, args: list[str], timeout: int = 20) -> str:
    result = subprocess.run([str(path), *args], capture_output=True, text=True,
                            timeout=timeout, encoding='utf-8', errors='replace',
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', CREATE_NO_WINDOW))
    if result.returncode != 0:
        raise OSError((result.stderr or '').strip() or f'nvidia-smi 退出码 {result.returncode}')
    return result.stdout


def find_smi():
    found = shutil.which('nvidia-smi')
    if found:
        return Path(found)
    return next((path for path in SMI_CANDIDATES if path.is_file()), None)


def probe():
    """返回结构化的硬件结论；任何一步失败都用手册话说明，不抛异常。

    返回里的 `device` 才是能直接填进推理配置的值（只有 'cuda' / 'cpu' 两种）。
    `recommendation` 是 'gpu' / 'cpu'，那是给界面写提示语用的，别拿去当设备值——
    GPT-SoVITS 的 api_v2 只认 'cuda'，写 'gpu' 会退回 CPU 跑。
    """
    info = _probe()
    info['device'] = 'cuda' if info.get('recommendation') == 'gpu' else 'cpu'
    return info


def _probe():
    smi = find_smi()
    info = dict(hasNvidia=False, gpuName='', driver='', cudaVersion='', vramMiB=0,
                smiPath=str(smi) if smi else '', recommendation='cpu', reason='')
    if smi is None:
        info['reason'] = '没有找到 nvidia-smi：这台机器没有 NVIDIA 显卡，或者没装显卡驱动。只能用 CPU 配音。'
        return info

    try:
        listing = _run_smi(smi, ['--query-gpu=name,driver_version,memory.total',
                                 '--format=csv,noheader,nounits'])
    except (OSError, subprocess.SubprocessError) as error:
        info['reason'] = f'nvidia-smi 执行失败：{error}。如果确实有 N 卡，多半是驱动没装好。'
        return info

    line = next((item for item in listing.splitlines() if item.strip()), '')
    if not line:
        info['reason'] = 'nvidia-smi 没报出任何显卡。'
        return info
    for index, part in enumerate([piece.strip() for piece in line.split(',')]):
        if index == 0:
            info['gpuName'] = part
        elif index == 1:
            info['driver'] = part
        elif index == 2:
            try:
                info['vramMiB'] = int(float(part))
            except ValueError:
                info['vramMiB'] = 0
    info['hasNvidia'] = bool(info['gpuName'])

    try:
        header = _run_smi(smi, [])
        match = CUDA_VERSION.search(header)
        if match:
            info['cudaVersion'] = match.group(1)
    except (OSError, subprocess.SubprocessError):
        pass

    # 驱动数字 -> 至少能跑哪个 CUDA
    try:
        driver_number = float(info['driver'].split('.')[0] + '.' + info['driver'].split('.')[1])
    except (ValueError, IndexError):
        driver_number = 0.0

    cuda_supported = info['cudaVersion'] or ''
    major_minor = tuple(int(piece) for piece in cuda_supported.split('.')[:2]) if cuda_supported else (0, 0)

    if driver_number and driver_number < MIN_DRIVER_FOR_CUDA118:
        info['recommendation'] = 'cpu'
        info['reason'] = (f'驱动 {info["driver"]} 太旧（低于 {MIN_DRIVER_FOR_CUDA118}），'
                          '跑不了 CUDA 11.8 的加速包。升级显卡驱动即可，不需要装 CUDA Toolkit。')
    elif cuda_supported and major_minor < (11, 8):
        info['recommendation'] = 'cpu'
        info['reason'] = (f'驱动支持的 CUDA 上限是 {cuda_supported}，低于 11.8。'
                          '升级显卡驱动即可，不需要装 CUDA Toolkit。')
    elif info['vramMiB'] and info['vramMiB'] < MIN_VRAM_MIB:
        info['recommendation'] = 'cpu'
        info['reason'] = f'显存只有 {info["vramMiB"]} MB，装不下 v4 模型，建议用 CPU。'
    else:
        info['recommendation'] = 'gpu'
        comfort = '（显存 ≥ 6 GB，够用）' if info['vramMiB'] >= COMFORT_VRAM_MIB else '（显存偏小，可能吃紧）'
        info['reason'] = (f'检测到 {info["gpuName"]}，驱动 {info["driver"]}，'
                          f'最高支持 CUDA {cuda_supported or "未知"}，显存 {info["vramMiB"]} MB{comfort}。'
                          '可以启用 GPU 加速，但需要组件里带 CUDA 版的 torch。')
    return info


def recommend_device(info=None):
    info = info or probe()
    return info.get('device') or ('cuda' if info.get('recommendation') == 'gpu' else 'cpu')


if __name__ == '__main__':
    import json
    print(json.dumps(probe(), ensure_ascii=False, indent=2))
