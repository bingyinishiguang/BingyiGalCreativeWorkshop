"""独立工具页后端：语音合成（复用 localtts takes）+ 字幕对齐（复用 _trimmed_wav + analyze）。

只测不用 GPT-SoVITS 的部分：adopt 校验、media 穿越防护、analyze 校验、
pick-audio 的 paths 直通；不启动推理服务、不动项目流程。
"""
import io
import json
import struct
import wave
from pathlib import Path
from urllib.parse import quote

import pytest

from production_api import POST_PATHS, ProductionAPI
from sprite_library import SpriteLibrary

JP = 'ご主人は、何年もひとりの人を好きでいて、ずっと優しくしていたら、いつか恋人になれると思う？'
TAKE = '1' * 32
AUDIO_ID = '2' * 32


def make_wav_with_gaps(path, segments, rate=16000):
    """合成 wav：segments=[(start, end)] 是有声段，其余是底噪。"""
    total = segments[-1][1] + 0.5
    frames = bytearray()
    for index in range(int(total * rate)):
        moment = index / rate
        loud = any(start <= moment < end for start, end in segments)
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
        self.error = None
        self.status = None
        self.wfile = io.BytesIO()
        self.headers = {}

    def send_json(self, obj):
        self.json = obj

    def send_error(self, code):
        self.error = code

    def send_response(self, code):
        self.status = code

    def send_header(self, *args):
        pass

    def end_headers(self):
        pass


@pytest.fixture()
def api(tmp_path):
    data_dir = tmp_path / 'data'
    out_root = tmp_path / 'out'
    out_root.mkdir()
    service = ProductionAPI(data_dir, out_root, SpriteLibrary(out_root / 'Sprites'))
    takes = data_dir / 'LocalTTS' / 'takes'
    takes.mkdir(parents=True, exist_ok=True)
    make_wav_with_gaps(takes / (TAKE + '.wav'),
                       [(0, 0.9), (1.6, 3.0), (3.5, 5.0), (5.5, 7.0)])
    (takes / (TAKE + '.json')).write_text(json.dumps({
        'id': TAKE, 'audioId': AUDIO_ID, 'name': '测试', 'text': JP,
        'character': '丛雨', 'duration': 7.5, 'created': '2026-11-13',
        'preset': {}, 'fingerprints': [], 'audioHash': '', 'filename': TAKE + '.wav',
    }), encoding='utf-8')
    return service, data_dir


def test_routes_are_registered():
    assert {'/api/voice-synth/adopt', '/api/subtitle-align/pick-audio',
            '/api/subtitle-align/analyze', '/api/localtts/close'} <= POST_PATHS
    import sprite_composer
    assert '/api/voice-synth/list'.startswith(sprite_composer.GET_API_PREFIXES)
    assert '/api/voice-synth/media'.startswith(sprite_composer.GET_API_PREFIXES)
    assert '/api/subtitle-align/media'.startswith(sprite_composer.GET_API_PREFIXES)


def test_close_route_releases_managed_service(api, monkeypatch):
    service, _ = api
    called = []
    monkeypatch.setattr(service.localtts, 'close', lambda: called.append(True))
    handler = FakeHandler()
    assert service.post(handler, '/api/localtts/close', {}) is not False
    assert handler.json == {'ok': True}
    assert called == [True]


def test_adopt_bad_take_id_raises(api):
    service, _ = api
    handler = FakeHandler()
    with pytest.raises(ValueError):
        service.post(handler, '/api/voice-synth/adopt', {'takeId': '../outside'})
    with pytest.raises(ValueError):
        service.post(handler, '/api/voice-synth/adopt', {'takeId': 'not-hex'})
    with pytest.raises(ValueError):
        service.post(handler, '/api/voice-synth/adopt', {'takeId': '3' * 32})


def test_adopt_copies_take_and_lists_it(api):
    service, data_dir = api
    handler = FakeHandler()
    assert service.post(handler, '/api/voice-synth/adopt', {'takeId': TAKE}) is not False
    result = handler.json
    assert result['name'].startswith('测试-')
    assert result['name'].endswith('.wav')
    assert '/' not in result['name'] and '\\' not in result['name']
    dest = Path(result['path'])
    assert dest.parent == data_dir / 'LocalTTS' / 'standalone'
    assert dest.is_file()
    assert dest.read_bytes() == (data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav')).read_bytes()
    assert result['duration'] == pytest.approx(7.5, abs=0.1)
    assert result['size'] == dest.stat().st_size
    assert result['url'] == '/api/voice-synth/media?name=' + quote(result['name'])
    handler2 = FakeHandler()
    assert service.get(handler2, '/api/voice-synth/list', {}) is not False
    assert [item['name'] for item in handler2.json['items']] == [result['name']]
    assert handler2.json['items'][0]['duration'] == result['duration']
    assert handler2.json['items'][0]['created']


def test_adopt_sanitizes_name(api):
    service, data_dir = api
    handler = FakeHandler()
    service.post(handler, '/api/voice-synth/adopt',
                 {'takeId': TAKE, 'name': '../evil/x:y|z'})
    assert '/' not in handler.json['name'] and '\\' not in handler.json['name']
    assert ':' not in handler.json['name'] and '|' not in handler.json['name']
    assert Path(handler.json['path']).parent == data_dir / 'LocalTTS' / 'standalone'


def test_voice_synth_media_blocks_traversal(api):
    service, _ = api
    handler = FakeHandler()
    assert service.get(handler, '/api/voice-synth/media', {'name': ['../outside.wav']}) is not False
    assert handler.error == 404
    handler = FakeHandler()
    assert service.get(handler, '/api/voice-synth/media', {'name': ['/etc/passwd']}) is not False
    assert handler.error == 404


def test_picker_status_route_answers_without_launching(api, monkeypatch):
    # 更多功能页只问取用精灵能不能用：不启动任何进程，查到什么就回什么。
    import picker_runtime
    import sprite_composer
    service, _ = api
    monkeypatch.setattr(picker_runtime, 'companion_status', lambda: (True, '可用'))
    handler = FakeHandler()
    assert service.get(handler, '/api/picker/status', {}) is not False
    assert handler.json == {'ok': True, 'available': True, 'detail': '可用'}
    assert '/api/picker/status'.startswith(sprite_composer.GET_API_PREFIXES)

    monkeypatch.setattr(picker_runtime, 'companion_status', lambda: (False, '没找到带PySide6的Python'))
    handler = FakeHandler()
    assert service.get(handler, '/api/picker/status', {}) is not False
    assert handler.json['available'] is False
    assert handler.json['detail'] == '没找到带PySide6的Python'
    handler = FakeHandler()
    assert service.get(handler, '/api/voice-synth/media', {'name': ['不存在.wav']}) is not False
    assert handler.error == 404


def test_voice_synth_media_streams_adopted_file(api):
    service, data_dir = api
    handler = FakeHandler()
    service.post(handler, '/api/voice-synth/adopt', {'takeId': TAKE})
    name = handler.json['name']
    stream = FakeHandler()
    assert service.get(stream, '/api/voice-synth/media', {'name': [name]}) is not False
    assert stream.status == 200
    assert stream.wfile.getvalue() == (data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav')).read_bytes()


def test_pick_audio_passes_paths_through(api):
    service, data_dir = api
    handler = FakeHandler()
    wav = str(data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav'))
    assert service.post(handler, '/api/subtitle-align/pick-audio', {'paths': [wav]}) is not False
    assert handler.json == {'path': wav}
    with pytest.raises(ValueError):
        service.post(handler, '/api/subtitle-align/pick-audio',
                     {'paths': [str(data_dir / '不存在.wav')]})
    txt = data_dir / 'note.txt'
    txt.write_text('不是音频', encoding='utf-8')
    with pytest.raises(ValueError):
        service.post(handler, '/api/subtitle-align/pick-audio', {'paths': [str(txt)]})


def test_pick_audio_without_paths_is_cancelled(api, monkeypatch):
    service, _ = api
    handler = FakeHandler()
    # Never open a real desktop dialog in automated tests (Windows would hang).
    monkeypatch.setattr('production_api.file_dialog.browse_for_images',
                        lambda *args, **kwargs: [])
    assert service.post(handler, '/api/subtitle-align/pick-audio', {}) is not False
    assert handler.json == {'cancelled': True}


def test_analyze_validation_errors(api):
    service, data_dir = api
    handler = FakeHandler()
    with pytest.raises(ValueError):
        service.post(handler, '/api/subtitle-align/analyze', {})
    with pytest.raises(ValueError):
        service.post(handler, '/api/subtitle-align/analyze',
                     {'path': str(data_dir / '不存在.wav'), 'text': '你好'})
    txt = data_dir / 'note.txt'
    txt.write_text('不是音频', encoding='utf-8')
    with pytest.raises(ValueError):
        service.post(handler, '/api/subtitle-align/analyze', {'path': str(txt), 'text': '你好'})


def test_analyze_jp_branch_trims_and_mints_token(api):
    # 第 3 阶段（2026-11-22）：给了日文 + 中文，走新管线 subtitle_align2，
    # 不再是旧的 forge_subtitle + align_cues 路子——结果里没有 jpCues /
    # segmentSpans / finePauses，取而代之的是带置信度的 cues + SRT + 耳检清单。
    service, data_dir = api
    handler = FakeHandler()
    wav = str(data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav'))
    assert service.post(handler, '/api/subtitle-align/analyze',
                        {'path': wav, 'jpText': JP, 'text': '主人，'}) is not False
    result = handler.json
    assert result['timingSource'] == 'EST'  # 工具里不跑 MFA，只有 EST 回退
    assert len(result['cues']) == 1
    assert result['cues'][0]['text'] == '主人'
    assert result['cues'][0]['start'] == pytest.approx(0.0)
    assert result['cues'][0]['end'] == pytest.approx(7.0, abs=0.1)
    assert result['srt'] == '1\n00:00:00,000 --> 00:00:07,000\n主人\n'
    assert result['violations'] == []
    assert len(result['earCheck']) == 1
    assert result['earCheck'][0]['kind'] == 'duration'
    assert result['trim']['trimmedMs'] == pytest.approx(7000, abs=100)
    assert result['mediaUrl'].startswith('/api/subtitle-align/media?token=')
    # 修音缓存落在数据目录新建的 SubtitleAlign/trim/ 下
    trim_dir = data_dir / 'SubtitleAlign' / 'trim'
    assert list(trim_dir.glob('*.wav')) != []
    assert list(trim_dir.glob('*.trim.json')) != []
    # token 能播出修过音的 wav；未知 token 404
    token = result['mediaUrl'].split('token=', 1)[1]
    stream = FakeHandler()
    assert service.get(stream, '/api/subtitle-align/media', {'token': [token]}) is not False
    assert stream.status == 200
    assert stream.wfile.getvalue() == list(trim_dir.glob('*.wav'))[0].read_bytes()
    missing = FakeHandler()
    assert service.get(missing, '/api/subtitle-align/media', {'token': ['0' * 32]}) is not False
    assert missing.error == 404


CN_CONGYU = '主人，如果喜欢一个人很多年，一直对她温柔，总有一天能成为恋人吗？'
CONGYU_SRT = (
    '1\n00:00:00,000 --> 00:00:01,210\n主人\n\n'
    '2\n00:00:01,210 --> 00:00:03,910\n如果喜欢一个人很多年\n\n'
    '3\n00:00:03,910 --> 00:00:05,940\n一直对她温柔\n\n'
    '4\n00:00:05,940 --> 00:00:08,020\n总有一天能成为恋人吗？\n'
)
CONGYU_CUES = [
    (0.0, 1.21, '主人'),
    (1.21, 3.91, '如果喜欢一个人很多年'),
    (3.91, 5.94, '一直对她温柔'),
    (5.94, 8.03, '总有一天能成为恋人吗？'),
]


def test_analyze_jp_text_congyu_exact_srt(api):
    """第 3 阶段验收：丛雨 4 条 cue 走工具接口（选音频 → 填日文 + 中文 →
    分析），SRT 逐字逐毫秒就是标准答案；置信度、耳检、violations 都在
    响应里。音频是真实的修过音 丛雨 wav（draft-test/materials）。"""
    service, _ = api
    wav = Path(__file__).resolve().parent.parent.parent.parent \
        / 'draft-test' / 'materials' / 'voice_congyu_trimmed.wav'
    if not wav.is_file():
        pytest.skip(f'missing reference data: {wav}')
    handler = FakeHandler()
    assert service.post(handler, '/api/subtitle-align/analyze',
                        {'path': str(wav), 'jpText': JP, 'text': CN_CONGYU}) is not False
    result = handler.json
    assert result['timingSource'] == 'EST'
    assert result['srt'] == CONGYU_SRT
    assert len(result['cues']) == 4
    for cue, (start, end, text) in zip(result['cues'], CONGYU_CUES):
        assert cue['text'] == text, cue
        assert abs(cue['start'] - start) <= 0.05, cue
        assert abs(cue['end'] - end) <= 0.05, cue
        assert cue['conf'] in ('LINE_START', 'SNAPPED', 'EST', 'MFA')
    assert result['violations'] == []
    assert result['earCheck'] == []
    assert result['mediaUrl'].startswith('/api/subtitle-align/media?token=')


def test_analyze_without_jp_text_uses_zh_branch(api):
    service, data_dir = api
    handler = FakeHandler()
    wav = str(data_dir / 'LocalTTS' / 'takes' / (TAKE + '.wav'))
    assert service.post(handler, '/api/subtitle-align/analyze',
                        {'path': wav, 'text': '第一句，第二句。'}) is not False
    result = handler.json
    assert result['cues']
    assert 'trim' in result and 'mediaUrl' in result
