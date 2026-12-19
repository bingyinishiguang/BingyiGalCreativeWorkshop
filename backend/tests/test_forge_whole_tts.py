"""整段配音：文案切块 + 拼接。用假生成器测，不跑真 TTS。"""
import wave
from pathlib import Path

import pytest

import forge_whole_tts as whole


def make_wav(path: Path, seconds: float, rate: int = 22050):
    frames = int(rate * seconds)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b'\x00\x00' * frames)
    return path


def test_split_prefers_sentence_end():
    text = '第一句话。第二句话！第三句话？' * 40          # 每句 6 字，共 240 字
    chunks = whole.split_text(text, limit=50)
    assert all(len(chunk) <= 50 for chunk in chunks)
    assert ''.join(chunks) == text
    # 每块都该以句末标点结尾（除了最后一块）
    assert all(chunk.rstrip()[-1] in '。！？' for chunk in chunks[:-1])


def test_split_hard_cuts_overlong_sentence():
    text = '啊' * 2000
    chunks = whole.split_text(text, limit=300)
    assert len(chunks) == 7
    assert all(len(chunk) <= 300 for chunk in chunks)
    assert sum(len(chunk) for chunk in chunks) == 2000


def test_split_empty():
    assert whole.split_text('') == []
    assert whole.split_text('   ') == []


def test_stitch_adds_gaps_and_sums_duration(tmp_path):
    first = make_wav(tmp_path / 'a.wav', 1.0)
    second = make_wav(tmp_path / 'b.wav', 2.0)
    result = whole.stitch([first, second], tmp_path / 'all.wav', silence=0.06)
    assert result['chunks'] == 2
    # 1.0 + 0.06 + 2.0
    assert abs(result['duration'] - 3.06) < 0.02
    assert Path(result['path']).is_file()


def test_stitch_rejects_mismatched_params(tmp_path):
    first = make_wav(tmp_path / 'a.wav', 1.0, rate=22050)
    second = make_wav(tmp_path / 'b.wav', 1.0, rate=16000)
    with pytest.raises(ValueError, match='参数不一致'):
        whole.stitch([first, second], tmp_path / 'all.wav')


def test_stitch_rejects_missing(tmp_path):
    with pytest.raises(ValueError, match='不存在'):
        whole.stitch([tmp_path / '没有.wav'], tmp_path / 'all.wav')


def test_synthesize_whole_calls_generator_in_order(tmp_path):
    calls = []

    def fake_generate(chunk, index, chunk_dir):
        calls.append((index, chunk))
        return make_wav(chunk_dir / f'{index}.wav', 0.5)

    text = '第一句。第二句。第三句。'
    result = whole.synthesize_whole(text, fake_generate, tmp_path / 'out' / 'whole.wav', limit=4)
    assert [index for index, _ in calls] == list(range(len(calls)))
    assert ''.join(chunk for _, chunk in calls) == text
    assert result['chunks'] == len(calls) >= 2
    assert result['textLength'] == len(text)
    assert Path(result['path']).is_file()


def test_synthesize_whole_rejects_empty(tmp_path):
    with pytest.raises(ValueError, match='空'):
        whole.synthesize_whole('  ', lambda chunk, index, base: make_wav(base / 'x.wav', 1.0),
                               tmp_path / 'x.wav')


def test_chunk_limit_follows_device():
    # CPU 上一块 900 字会跑十几分钟，必须切小
    assert whole.chunk_limit_for('cpu') <= 300
    assert whole.chunk_limit_for('cuda') == 900
    assert whole.chunk_limit_for('gpu') == 900      # gpu 和 cuda 都算 GPU
    assert whole.chunk_limit_for('') == whole.CHUNK_LIMIT


def test_device_controls_chunk_count(tmp_path):
    calls = []

    def fake(chunk, index, chunk_dir):
        calls.append(chunk)
        return make_wav(chunk_dir / f'{index}.wav', 0.2)

    text = '这是一句测试文案。' * 80          # 720 字
    whole.synthesize_whole(text, fake, tmp_path / 'gpu.wav', device='gpu')
    gpu_chunks = len(calls)
    calls.clear()
    whole.synthesize_whole(text, fake, tmp_path / 'cpu.wav', device='cpu')
    cpu_chunks = len(calls)
    assert gpu_chunks < cpu_chunks          # CPU 切得更碎
    assert gpu_chunks >= 1 and cpu_chunks >= 3


def test_estimate_seconds_warns_about_cpu():
    # 实测：GPU 约 3.8 字/秒、CPU 约 0.5 字/秒
    assert whole.estimate_seconds(1500, 'cuda') < 500
    assert whole.estimate_seconds(1500, 'cpu') > 2000
