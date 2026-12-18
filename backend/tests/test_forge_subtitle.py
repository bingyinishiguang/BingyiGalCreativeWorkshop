"""字幕切分：短句保持 1:1，长音频（口播）要合并成接近人剪的节奏。"""
import wave
from pathlib import Path

import pytest

import forge_subtitle


def make_wav_with_gaps(path: Path, segments, rate: int = 16000):
    """按 (开始秒, 结束秒) 造一段有声音/静音的 wav，方便测停顿检测。"""
    total = max(end for _, end in segments) + 0.2
    frames = int(rate * total)
    samples = bytearray()
    for index in range(frames):
        moment = index / rate
        loud = any(start <= moment < end for start, end in segments)
        # 静音给一点底噪（真实录音也有），否则百分位阈值会误判
        samples += int(9000 if loud else 300).to_bytes(2, 'little', signed=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(samples))
    return path


def test_short_line_keeps_two_cues(tmp_path):
    # 两段语音、两个标点块 → 保持 1:1，不合并
    wav = make_wav_with_gaps(tmp_path / 'a.wav', [(0, 1.7), (2.9, 5.7)])
    result = forge_subtitle.analyze(wav, '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？')
    assert len(result['cues']) == 2
    assert result['cues'][0]['text'].startswith('呐')
    assert result['cues'][0]['end'] < 2.2            # 中间那段停顿不吞进字幕


def test_long_audio_merges_short_pieces(tmp_path):
    # 40 秒以上的长音频（口播）→ 按比例切完再把太短的并起来
    text = '第一句很短，第二句也很短，第三句稍微长一点点，第四句也不长，' * 6 + '最后再说一句。'
    wav = make_wav_with_gaps(tmp_path / 'b.wav', [(0, 42.0)])
    result = forge_subtitle.analyze(wav, text)
    lengths = [cue['end'] - cue['start'] for cue in result['cues']]
    assert result['duration'] >= forge_subtitle.LONG_AUDIO_SECONDS
    assert min(lengths) >= forge_subtitle.MIN_CUE_SECONDS - 1e-6
    assert len(result['cues']) < 20           # 确实合并过，不是原样输出


def test_short_line_is_not_merged(tmp_path):
    # 对话单句（很短）不合并，块数保持
    wav = make_wav_with_gaps(tmp_path / 'd.wav', [(0, 6.0)])
    result = forge_subtitle.analyze(wav, '第一句，第二句，第三句，第四句，第五句。')
    assert result['duration'] < forge_subtitle.LONG_AUDIO_SECONDS
    assert len(result['cues']) >= 4


def test_rejects_missing_file(tmp_path):
    with pytest.raises(ValueError):
        forge_subtitle.analyze(tmp_path / '没有.wav', '文本')


def test_speech_segments_detects_pause(tmp_path):
    wav = make_wav_with_gaps(tmp_path / 'c.wav', [(0, 1.0), (1.6, 3.0)])
    segments = forge_subtitle.speech_segments(wav)
    assert len(segments) == 2
    assert segments[0][1] < 1.3 and segments[1][0] > 1.4


def test_split_text_keeps_count():
    pieces = forge_subtitle.split_text('一，二，三，四，五，六，七，八。', 3)
    assert len(pieces) == 3
    assert ''.join(pieces).replace(' ', '') == '一，二，三，四，五，六，七，八。'


def make_wav_with_dip(path: Path, total=4.0, dip=(2.0, 2.2), rate=16000):
    """连续说话、但中间有一小段明显变轻（对应"切在谷里"）。"""
    frames = int(rate * total)
    samples = bytearray()
    for index in range(frames):
        moment = index / rate
        quiet = dip[0] <= moment < dip[1]
        samples += int(1200 if quiet else 9000).to_bytes(2, 'little', signed=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(samples))
    return path


def test_boundaries_snap_to_speech_edges(tmp_path):
    """有停顿的地方：前一条收在收声、后一条起在开口。"""
    wav = make_wav_with_gaps(tmp_path / 'e.wav', [(0, 1.7), (2.9, 5.7)])
    result = forge_subtitle.analyze(wav, '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？')
    first, second = result['cues'][0], result['cues'][1]
    assert abs(first['end'] - 1.7) < 0.15, first
    assert abs(second['start'] - 2.9) < 0.15, second
    assert result['hugged'] >= 2


def test_contiguous_speech_cuts_at_quiet_dip(tmp_path):
    """连着的说话：切点落在最安静的那一毫秒，而不是按字数硬分。"""
    wav = make_wav_with_dip(tmp_path / 'f.wav')
    result = forge_subtitle.analyze(wav, '第一句话说得挺长的，第二句话也说得挺长的。', snap=True)
    cut = result['cues'][0]['end']
    assert 1.9 < cut < 2.35, cut          # 落在 2.0~2.2 的谷附近
    assert abs(result['cues'][1]['start'] - cut) < 1e-6   # 两条接在一起，不留缝


def make_stereo_wav(path: Path, seconds: float = 2.0, rate: int = 16000):
    """两个声道样本相同的立体声 wav —— 用来盯"时长翻倍"这个坑。"""
    frames = int(rate * seconds)
    samples = bytearray()
    for index in range(frames):
        value = 9000 if (index % rate) < rate // 2 else 300
        samples += value.to_bytes(2, 'little', signed=True) * 2
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(2)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(samples))
    return path


def test_stereo_duration_is_not_doubled(tmp_path):
    """不降混的话 2 秒的立体声会算成 4 秒，所有字幕时间整体错一倍。"""
    wav = make_stereo_wav(tmp_path / 'stereo.wav', 2.0)
    _, data = forge_subtitle.read_wave(wav)
    assert len(data) == 16000 * 2
    result = forge_subtitle.peaks(wav, 100)
    assert result['duration'] == pytest.approx(2.0, abs=0.01)
    assert len(result['peaks']) == 100
    # 归一化后每根柱子都在 [-1, 1]
    assert max(abs(value) for pair in result['peaks'] for value in pair) <= 1.0


def test_peaks_degrades_on_non_pcm(tmp_path):
    """mp3/aac 波形画不了，但不能抛错 —— 界面要能降级成灰线。"""
    bad = tmp_path / 'fake.wav'
    bad.write_bytes(b'\xff\xfb\x90\x00' + b'\x00' * 128)
    result = forge_subtitle.peaks(bad, 50)
    assert result['peaks'] == []
    assert result['duration'] == 0
    assert 'PCM' in result['note']


def test_peaks_rejects_missing_file(tmp_path):
    with pytest.raises(ValueError):
        forge_subtitle.peaks(tmp_path / '没有.wav')


def test_analyze_returns_segment_spans_and_fine_pauses(tmp_path):
    # 四段语音、三处停顿：segmentSpans 是语音段，finePauses 是停顿区间，
    # 前端靠这两样拼"一条接一条"的字幕、标 SNAPPED/EST。
    # 注意：停顿总长要占 20% 以上，speech_segments 的百分位阈值才落得下来
    # （真实录音本来就有起伏，合成 wav 用恒定响度时静音占比太小会误判）。
    wav = make_wav_with_gaps(tmp_path / 'g.wav', [(0, 0.9), (1.6, 3.0), (3.5, 5.0), (5.5, 7.0)])
    result = forge_subtitle.analyze(wav, '第一句，第二句，第三句，第四句。')
    assert len(result['segmentSpans']) == 4
    assert result['segmentSpans'][1][0] == pytest.approx(1.6, abs=0.05)
    assert result['segmentSpans'][2][0] == pytest.approx(3.5, abs=0.05)
    assert result['segmentSpans'][3][0] == pytest.approx(5.5, abs=0.05)
    assert len(result['finePauses']) == 3
    # 第一处停顿在 0.9~1.6 之间
    assert result['finePauses'][0][0] == pytest.approx(0.9, abs=0.05)
    assert result['finePauses'][0][1] == pytest.approx(1.6, abs=0.05)


def test_fine_pauses_ignores_tiny_gaps(tmp_path):
    # 0.1 秒的小空隙不算停顿（阈值 0.15 秒）
    wav = make_wav_with_gaps(tmp_path / 'h.wav', [(0, 1.0), (1.1, 2.0)])
    assert forge_subtitle.fine_pauses(wav) == []



def test_short_cue_borrows_time_from_neighbour():
    # 实测踩到过：17 个字被贴波形压进 0.77 秒，根本读不完。
    cues = [{'text': '所以才对游戏里的告别记得特别清楚。', 'start': 55.0, 'end': 55.77},
            {'text': '没有人陪你把那段情绪走完，', 'start': 55.77, 'end': 58.0}]
    fixed = forge_subtitle.enforce_min_duration(cues, 60)
    first, second = fixed
    assert first['end'] - first['start'] >= 17 / forge_subtitle.MAX_READ_CPS - 0.01
    assert first['end'] == pytest.approx(second['start'])
    # 总时长不变，谁也没被压到读不完
    assert second['end'] - second['start'] >= 12 / forge_subtitle.MAX_READ_CPS - 0.01


def test_min_duration_keeps_back_to_back_cues_tidy():
    cues = [{'text': '短。', 'start': 0.0, 'end': 2.0},
            {'text': '这一句很长很长很长很长很长很长。', 'start': 2.0, 'end': 2.4}]
    fixed = forge_subtitle.enforce_min_duration(cues, 3.0)
    assert fixed[0]['end'] == pytest.approx(fixed[1]['start'])
    assert fixed[1]['end'] - fixed[1]['start'] > 0.6
