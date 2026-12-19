import json
from pathlib import Path
import pytest
import tts_bundle
from local_tts import LocalTTS
from audio_library import AudioLibrary


def test_portable_paths_and_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_bundle,'resource_root',lambda:tmp_path)
    file=tmp_path/'tts_bundle/voices/model.pth'
    assert tts_bundle.portable(str(file))=='@tts/voices/model.pth'
    assert tts_bundle.resolve('@tts/voices/model.pth')==str(file.resolve())
    with pytest.raises(ValueError):tts_bundle.resolve('@tts/../../outside')


def test_seed_keeps_author_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_bundle,'resource_root',lambda:tmp_path)
    source=tmp_path/'tts_bundle/voices/角色/voice.json'
    source.parent.mkdir(parents=True);source.write_text('{}')
    output=tmp_path/'user/角色/voice.json'
    tts_bundle.seed_voices(output.parents[1]);output.write_text('{"name":"自定义"}',encoding='utf-8')
    tts_bundle.seed_voices(output.parents[1])
    assert json.loads(output.read_text('utf-8'))['name']=='自定义'


def test_waits_for_startup_and_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_bundle,'resource_root',lambda:tmp_path)
    t=LocalTTS(tmp_path/'tts',AudioLibrary(tmp_path/'audio'))
    t.test=lambda base:(_ for _ in ()).throw(ValueError('offline'))
    calls=[]
    t.start=lambda config:calls.append('start')
    t.probe=lambda base:calls.append('probe')
    t.ensure_ready(t.settings());assert calls==['start','probe']
    t.process=type('Failed',(),{'poll':lambda self:1})()
    with pytest.raises(ValueError,match='启动失败'):t.ensure_ready(t.settings())


def test_cpu_default_idle_release_and_busy_protection(tmp_path,monkeypatch):
    monkeypatch.setattr(tts_bundle,'resource_root',lambda:tmp_path)
    # 默认设备现在跟着硬件走（有 N 卡就 cuda）；这个用例只关心空闲释放和占用保护
    monkeypatch.setattr('local_tts.default_device',lambda:'cpu')
    t=LocalTTS(tmp_path/'tts',AudioLibrary(tmp_path/'audio'))
    assert t.settings()['device']=='cpu'
    class Owned:
        alive=True
        def poll(self):return None if self.alive else 0
        def terminate(self):self.alive=False
        def wait(self,timeout):return 0
    proc=Owned();t.process=proc;t.last_used=0
    t.lock.acquire();t.release_idle();assert proc.alive;t.lock.release()
    t.last_used=0;t.release_idle();assert not proc.alive
    with pytest.raises(ValueError):t.save({'device':'unknown'})


def test_legacy_direct_service_root_is_connected_until_explicit_disconnect(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_bundle,'resource_root',lambda:tmp_path)
    t=LocalTTS(tmp_path/'tts',AudioLibrary(tmp_path/'audio'))
    folder=tmp_path/'legacy-gpt-sovits'
    (folder/'runtime').mkdir(parents=True)
    (folder/'runtime/python.exe').write_bytes(b'')
    (folder/'api_v2.py').write_text('# test',encoding='utf-8')
    t.save({'serviceRoot':str(folder)})
    status=t.component_status()
    assert status['connected'] is True
    assert status['directLayout'] is True
    assert status['root']==str(folder.resolve())
    t.component.disconnect()
    assert t.component_status()['connected'] is False
    t.close()


def test_cuda_start_preflights_component_torch(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_bundle,'resource_root',lambda:tmp_path)
    t=LocalTTS(tmp_path/'tts',AudioLibrary(tmp_path/'audio'))
    folder=tmp_path/'component'
    (folder/'runtime').mkdir(parents=True)
    (folder/'runtime/python.exe').write_bytes(b'')
    (folder/'api_v2.py').write_text('# test',encoding='utf-8')
    monkeypatch.setattr(t,'probe',lambda _endpoint:(_ for _ in ()).throw(ConnectionError()))
    seen=[]
    t.devices=lambda config:seen.append(config) or {'gpu':False,'message':' Torch 是 CPU 构建。'}
    config={'serviceMode':'managed','device':'cuda','endpoint':'http://127.0.0.1:9880',
            'serviceRoot':str(folder)}
    with pytest.raises(ValueError,match='CUDA.*Torch'):
        t.start(config)
    assert seen==[config]
    assert t.process is None
