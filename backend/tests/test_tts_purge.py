"""候选音频的物理删除：take 文件、音频库副本都要真删，共享的不许误删。"""
import json
import wave
from pathlib import Path

import pytest
from audio_library import AudioLibrary
from local_tts import LocalTTS


def tone(path: Path, seconds: float = 0.3, rate: int = 8000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x00' * int(rate * seconds))
    return path


@pytest.fixture
def studio(tmp_path):
    library = AudioLibrary(tmp_path / 'Audio')
    tts = LocalTTS(tmp_path / 'LocalTTS', library)
    return tts, library


def make_take(tts, library, name, seconds=0.3, template=None):
    """造一条 take：音频入库 + take 记录。"""
    take_id = (name * 32)[:32]
    source = tone(tts.root / 'source' / f'{take_id}.wav', seconds)
    item = library.import_file(source)['item']
    (tts.records / (take_id + '.json')).write_text(json.dumps(
        dict(id=take_id, audioId=item['id'], name=name, duration=seconds,
             filename=take_id + '.wav'), ensure_ascii=False), encoding='utf-8')
    (tts.records / (take_id + '.wav')).write_bytes(source.read_bytes())
    return take_id, item['id']


def test_purge_removes_take_and_library_copy(studio):
    tts, library = studio
    take_a, audio_a = make_take(tts, library, 'a', seconds=0.3)
    take_b, audio_b = make_take(tts, library, 'b', seconds=0.7)   # 内容不同，不会被音频库去重

    assert audio_a != audio_b

    result = tts.purge_takes([take_b])

    assert result['removed'] == [take_b]
    assert not (tts.records / (take_b + '.json')).exists()
    assert not (tts.records / (take_b + '.wav')).exists()
    assert not (library.records / (audio_b + '.json')).exists()
    assert not (library.media / (audio_b + '.wav')).exists()
    # 另一条不受影响
    assert (tts.records / (take_a + '.json')).exists()
    assert (library.media / (audio_a + '.wav')).exists()


def test_purge_keeps_shared_audio(studio):
    """两条 take 共用同一份音频时，只能删 take，不能删库里的文件。"""
    tts, library = studio
    take_a, audio_a = make_take(tts, library, 'a')
    # 手动让第二条 take 指向同一个 audioId
    take_b = 'b' * 32
    (tts.records / (take_b + '.json')).write_text(json.dumps(
        dict(id=take_b, audioId=audio_a, name='b', duration=0.3), ensure_ascii=False), encoding='utf-8')
    (tts.records / (take_b + '.wav')).write_bytes(b'RIFF')

    result = tts.purge_takes([take_b])

    assert take_b in result['removed']
    assert (library.media / (audio_a + '.wav')).exists()
    assert result['audioRemoved'] == 0


def test_purge_reports_missing(studio):
    tts, _ = studio
    result = tts.purge_takes(['c' * 32])
    assert result['removed'] == []
    assert result['missing'] == ['c' * 32]


def test_purge_validates_input(studio):
    tts, _ = studio
    with pytest.raises(ValueError):
        tts.purge_takes([])
    with pytest.raises(ValueError):
        tts.purge_takes('abc')
    with pytest.raises(ValueError):
        tts.purge_takes(['../evil'])
    with pytest.raises(ValueError):
        tts.purge_takes(['d' * 32] * 51)


def test_library_purge_is_physical(tmp_path):
    library = AudioLibrary(tmp_path / 'Audio')
    source = tone(tmp_path / 'x.wav')
    item = library.import_file(source)['item']
    path = library.media / item['filename']
    assert path.exists()
    library.purge(item['id'])
    assert not path.exists()
    assert not (library.records / (item['id'] + '.json')).exists()
    with pytest.raises(ValueError):
        library.purge(item['id'])
