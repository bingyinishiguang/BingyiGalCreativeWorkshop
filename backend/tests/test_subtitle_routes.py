"""M4 字幕路由：修音缓存 + {project, row} 分析/波形/试听。

锁住两个 M4 接缝：
1. row_audio 要认 M3 配音页存的 voice.lines（行上不挂 audio），不然所有 M3 生成的行
   都定位不到音频，字幕页开不了工。
2. analyze/peaks 先修音再分析/画波形，修音结果进缓存（Projects/<id>/trim/），
   源音频变了才重修；path/takeId 的老路子不修音。
"""
import json
import struct
import wave

import pytest

from production_api import ProductionAPI
from sprite_library import SpriteLibrary
import forge_subtitle

JP = 'ご主人は、何年もひとりの人を好きでいて、ずっと優しくしていたら、いつか恋人になれると思う？'
TAKE = '1' * 32
AUDIO_ID = '2' * 32
PROJECT_ID = 'a' * 32


def make_wav_with_gaps(path, segments, rate=16000):
    """合成 wav：segments=[(start, end)] 是有声段，其余是底噪。停顿总长要占 20% 以上，
    speech_segments 的百分位阈值才落得下来（真实录音本来就有起伏）。"""
    total = segments[-1][1] + 0.5
    frames = bytearray()
    for index in range(int(total * rate)):
        moment = index / rate
        loud = any(start <= moment < end for start, end in segments)
        # 底噪 50：低于修音阈值（峰值 9000 的 2% = 180），尾巴才会被修掉。
        frames += struct.pack('<h', 9000 if loud else 50)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(frames))
    return path


class FakeHandler:
    def __init__(self):
        self.json = None

    def send_json(self, obj):
        self.json = obj


@pytest.fixture()
def api(tmp_path):
    data_dir = tmp_path / 'data'
    out_root = tmp_path / 'out'
    out_root.mkdir()
    service = ProductionAPI(data_dir, out_root, SpriteLibrary(out_root / 'Sprites'))
    takes = data_dir / 'LocalTTS' / 'takes'
    takes.mkdir(parents=True, exist_ok=True)
    make_wav_with_gaps(takes / (TAKE + '.wav'), [(0, 0.9), (1.6, 3.0), (3.5, 5.0), (5.5, 7.0)])
    (takes / (TAKE + '.json')).write_text(json.dumps({
        'id': TAKE, 'audioId': AUDIO_ID, 'name': '测试', 'text': JP,
        'character': '丛雨', 'duration': 7.5, 'created': '2026-11-13',
        'preset': {}, 'fingerprints': [], 'audioHash': '', 'filename': TAKE + '.wav',
    }), encoding='utf-8')
    # 行上不挂 audio：只往 voice.lines 写 take（M3 配音页的真实写法）。
    service.forge_project.save({
        'id': PROJECT_ID, 'name': 'M4 路由测试', 'kind': 'drama', 'stage': 3,
        'script': {'mode': 'drama', 'rows': [{'id': 'r1', 'text': JP, 'roleId': 'role1'}]},
        'roles': [{'id': 'role1', 'name': '丛雨'}],
        'voice': {'mode': 'line', 'lines': {'r1': {
            'wav': TAKE, 'takeId': TAKE, 'audioId': AUDIO_ID, 'durationMs': 7500,
            'tokens': 187, 'status': 'done', 'text': JP, 'voiceName': '丛雨', 'takes': []}}},
    })
    return service, data_dir


def test_analyze_row_trims_first_and_returns_spans(api):
    service, data_dir = api
    handler = FakeHandler()
    service.post(handler, '/api/forge-subtitle/analyze',
                 {'project': PROJECT_ID, 'row': 'r1', 'jpText': JP, 'text': '主人，'})
    result = handler.json
    # 合成 wav 开头就是说话声，head 修掉约 0；修过音的总长约 7.2 秒。
    assert result['trim']['headTrimMs'] == pytest.approx(0, abs=30)
    assert result['trim']['trimmedMs'] == pytest.approx(7000, abs=100)
    assert len(result['jpCues']) == 4
    assert result['segmentSpans'][1][0] == pytest.approx(1.6, abs=0.05)
    assert result['segmentSpans'][3][0] == pytest.approx(5.5, abs=0.05)
    assert len(result['finePauses']) == 3
    # 修音缓存落盘了
    assert (data_dir / 'Projects' / PROJECT_ID / 'trim' / 'r1.wav').is_file()
    assert (data_dir / 'Projects' / PROJECT_ID / 'trim' / 'r1.trim.json').is_file()


def test_trim_cache_is_reused(api):
    service, data_dir = api
    handler = FakeHandler()
    service.post(handler, '/api/forge-subtitle/analyze',
                 {'project': PROJECT_ID, 'row': 'r1', 'jpText': JP, 'text': '主人，'})
    first = handler.json['trim']
    target = data_dir / 'Projects' / PROJECT_ID / 'trim' / 'r1.wav'
    mtime = target.stat().st_mtime
    service.post(handler, '/api/forge-subtitle/analyze',
                 {'project': PROJECT_ID, 'row': 'r1', 'jpText': JP, 'text': '主人，'})
    assert target.stat().st_mtime == mtime
    assert handler.json['trim'] == first


def test_peaks_row_trimmed(api):
    service, _ = api
    handler = FakeHandler()
    service.get(handler, '/api/forge-subtitle/peaks',
                {'project': [PROJECT_ID], 'row': ['r1'], 'trimmed': ['1'], 'buckets': ['120']})
    peaks = handler.json
    assert peaks['duration'] == pytest.approx(7.0, abs=0.1)
    assert len(peaks['peaks']) == 120


def test_take_id_path_is_not_trimmed(api):
    service, _ = api
    handler = FakeHandler()
    service.post(handler, '/api/forge-subtitle/analyze',
                 {'takeId': TAKE, 'jpText': JP, 'text': '主人，'})
    assert 'trim' not in handler.json
    assert handler.json['duration'] == pytest.approx(7.5, abs=0.1)


def test_row_audio_falls_back_to_voice_lines(api):
    service, _ = api
    # 行上没挂 audio，voice.lines 里有 take：必须定位得到，否则 M4 没法开工。
    target = service.row_audio(PROJECT_ID, 'r1')
    assert target.name == TAKE + '.wav'
    assert forge_subtitle.peaks(target, 16)['duration'] == pytest.approx(7.5, abs=0.1)


def test_recognize_route_anchors_known_text(api, monkeypatch):
    """字幕识别路由：ASR 时间戳 + 原稿打轴，返回可编辑 cue 和播放地址。"""
    service, data_dir = api
    import subtitle_asr

    def fake_recognize(path, root, **kwargs):
        return {
            'cues': [{'start': 0.0, 'end': 3.0, 'text': '你号世界', 'conf': 'ASR'}],
            'text': '你号世界', 'duration': 7.0, 'model': 'fake',
            'device': 'cpu', 'computeType': 'int8',
        }

    monkeypatch.setattr(subtitle_asr, 'recognize', fake_recognize)
    handler = FakeHandler()
    service.post(handler, '/api/subtitle-align/recognize', {
        'path': str(data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav')),
        'text': '你好，世界',
    })
    result = handler.json
    assert result['timingSource'] == 'ASR-ALIGN'
    assert result['match'] == pytest.approx(0.75)
    assert result['text'] == '你好，世界'
    assert result['cues'][0]['text'] == '你好，世界'
    assert result['mediaUrl'].startswith('/api/subtitle-align/media?token=')
    assert result['trim']['trimmedMs'] == pytest.approx(7000, abs=100)


def test_upload_audio_normalizes_and_lists(api):
    """外部音频上传：收进 SubtitleAlign/uploads，列表能读回，路径不能越界。"""
    service, data_dir = api
    source = data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav')
    boundary = '----subtitle-test'
    body = (
        f'--{boundary}\r\n'
        'Content-Disposition: form-data; name="file"; filename="中文配音.wav"\r\n'
        'Content-Type: audio/wav\r\n\r\n'
    ).encode('utf-8') + source.read_bytes() + f'\r\n--{boundary}--\r\n'.encode('utf-8')
    item = service.subtitle_align_upload(
        f'multipart/form-data; boundary={boundary}', body)
    target = data_dir / 'SubtitleAlign' / 'uploads' / item['name']
    assert target.is_file()
    assert item['source'] == 'upload'
    assert item['duration'] == pytest.approx(7.5, abs=0.1)
    assert item['url'].startswith('/api/subtitle-align/upload-media?name=')
    assert '中文配音' in item['name']

    handler = FakeHandler()
    service.get(handler, '/api/subtitle-align/uploads', {})
    items = handler.json['items']
    assert len(items) == 1
    assert items[0]['name'] == item['name']
    assert service._subtitle_align_upload_file('../' + item['name']) is None
    assert service._subtitle_align_upload_file(item['name']) == target
