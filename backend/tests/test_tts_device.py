"""本机配音硬件探测：用假的 nvidia-smi 输出覆盖三种用户情况。"""
import subprocess

import pytest
import tts_device


def fake(monkeypatch, query='', header=''):
    def run(path, args, timeout=20):
        if any(str(arg).startswith('--query-gpu') for arg in args):
            if isinstance(query, Exception):
                raise query
            return query
        return header
    monkeypatch.setattr(tts_device, 'find_smi', lambda: 'nvidia-smi')
    monkeypatch.setattr(tts_device, '_run_smi', run)


def test_no_nvidia_means_cpu(monkeypatch):
    monkeypatch.setattr(tts_device, 'find_smi', lambda: None)
    info = tts_device.probe()
    assert info['hasNvidia'] is False
    assert info['recommendation'] == 'cpu'
    assert '没有 NVIDIA 显卡' in info['reason']


def test_good_gpu_recommends_gpu(monkeypatch):
    fake(monkeypatch,
         query='NVIDIA GeForce RTX 3060 Laptop GPU, 566.07, 6144\n',
         header='| NVIDIA-SMI 566.07  Driver Version: 566.07  CUDA Version: 12.7  |')
    info = tts_device.probe()
    assert info['hasNvidia'] is True
    assert info['gpuName'].startswith('NVIDIA GeForce RTX 3060')
    assert info['driver'] == '566.07'
    assert info['cudaVersion'] == '12.7'
    assert info['vramMiB'] == 6144
    assert info['recommendation'] == 'gpu'
    assert tts_device.recommend_device(info) == 'cuda'


def test_old_driver_falls_back_to_cpu(monkeypatch):
    fake(monkeypatch,
         query='NVIDIA GeForce GTX 1050, 441.66, 4096\n',
         header='| NVIDIA-SMI 441.66  Driver Version: 441.66  CUDA Version: 10.2  |')
    info = tts_device.probe()
    assert info['recommendation'] == 'cpu'
    assert '升级显卡驱动' in info['reason']
    assert '不需要装 CUDA Toolkit' in info['reason']


def test_small_vram_falls_back_to_cpu(monkeypatch):
    fake(monkeypatch,
         query='NVIDIA GeForce GTX 1650, 566.07, 4096\n',
         header='Driver Version: 566.07  CUDA Version: 12.7')
    info = tts_device.probe()
    assert info['recommendation'] == 'gpu'   # 4 GB 刚好到下限，允许但仍提示


def test_tiny_vram_is_rejected(monkeypatch):
    fake(monkeypatch,
         query='NVIDIA GeForce GT 730, 566.07, 2048\n',
         header='CUDA Version: 12.7')
    info = tts_device.probe()
    assert info['recommendation'] == 'cpu'
    assert '装不下' in info['reason']


def test_cuda_capability_below_11_8(monkeypatch):
    fake(monkeypatch,
         query='NVIDIA GeForce RTX 2080, 511.23, 8192\n',
         header='CUDA Version: 11.6')
    info = tts_device.probe()
    assert info['recommendation'] == 'cpu'
    assert '低于 11.8' in info['reason']


def test_smi_failure_is_explained(monkeypatch):
    fake(monkeypatch, query=subprocess.SubprocessError('boom'))
    info = tts_device.probe()
    assert info['hasNvidia'] is False
    assert 'nvidia-smi 执行失败' in info['reason']


def test_empty_smi_output(monkeypatch):
    fake(monkeypatch, query='\n')
    info = tts_device.probe()
    assert info['hasNvidia'] is False
    assert '没报出任何显卡' in info['reason']
