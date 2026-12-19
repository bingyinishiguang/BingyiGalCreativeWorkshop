import io
import json
import wave
from pathlib import Path

import pytest
from audio_library import AudioLibrary
from local_tts import LocalTTS, endpoint


@pytest.fixture
def studio(tmp_path, monkeypatch):
    import tts_bundle
    monkeypatch.setattr(tts_bundle,'bundle_root',lambda:tmp_path/'no-bundled-voices')
    t=LocalTTS(tmp_path/'tts',AudioLibrary(tmp_path/'audio'))
    files={}
    for key,suffix in [('gpt','.ckpt'),('sovits','.pth'),('reference','.wav')]:
        p=tmp_path/(key+suffix);p.write_bytes(b'fixture');files[key]=str(p)
    t.save(dict(**files,prompt='参考台词',promptLanguage='ja',character='测试角色',serviceMode='external'))
    stream=io.BytesIO()
    with wave.open(stream,'wb') as w:
        w.setparams((1,2,16000,0,'NONE','not compressed'));w.writeframes(b'\0\0'*16000)
    calls=[]
    def call(base,route,payload=None,limit=None):
        calls.append((route,payload))
        if route=='/openapi.json':return json.dumps({'paths':{p:{} for p in ['/tts','/set_gpt_weights','/set_sovits_weights']}}).encode()
        if route=='/tts':return stream.getvalue()
        return b'{"message":"success"}'
    t.call=call
    return t,calls


def test_connection_does_not_switch_or_generate(studio):
    t,calls=studio;t.test();assert [r for r,p in calls]==['/openapi.json']


def test_history_trash_and_restore_preserve_shared_audio(studio):
    t, _ = studio
    first = t.generate({'text': '第一句'})
    second = t.generate({'text': '第二句'})
    before = t.file(first['id']).read_bytes()
    t.trash_take(first['id'])
    assert [item['id'] for item in t.history()['items']] == [second['id']]
    assert [item['id'] for item in t.history(True)['items']] == [first['id']]
    assert t.file(first['id']).read_bytes() == before
    assert t.library.file(first['audioId']).is_file()
    t.trash_take(first['id'], restore=True)
    assert len(t.history()['items']) == 2
    assert t.history(True)['items'] == []
    with pytest.raises(ValueError):
        t.trash_take('../outside')


def test_audio_work_and_tags_save_search_and_legacy_records(studio):
    t, _ = studio
    take = t.generate({'text': '台词'})
    item = t.library.update({'id': take['audioId'], 'kind': 'bgm', 'work': '测试作品',
                             'tags': [' 清晨 ', '清晨', '校园']})
    assert item['tags'] == ['清晨', '校园']
    assert t.library.list(search='校园')['total'] == 1
    assert t.library.list(search='测试作品', kind='bgm')['total'] == 1
    assert item['text'] == '台词'


def test_versions_and_duplicate_keep_previous_metadata(studio):
    t,calls=studio
    a=t.generate({'text':'第一句','name':'第一版'})
    b=t.generate({'text':'第二句','name':'第二版'})
    assert a['id']!=b['id'] and a['audioId']==b['audioId']
    assert t.library.file(a['audioId']).is_file()
    assert t.file(a['id']).is_file() and len(t.history()['items'])==2
    assert t.library.list()['items'][0]['text']=='第一句'
    request=[p for r,p in calls if r=='/tts'][0]
    assert request['streaming_mode'] is False and request['prompt_lang']=='ja'
    assert request['sample_steps']==32 and request['fragment_interval']==.1
    # 凑50字一切：api_v2 里就是 'cut2'（之前写死的 'cut5' 会把 50 字以下的短句也切开）。
    assert request['text_split_method']=='cut2'
    assert calls[1][0].startswith('/set_gpt_weights?') and calls[2][0].startswith('/set_sovits_weights?')


def test_failed_generation_preserves_history(studio):
    t,_=studio;a=t.generate({'text':'旧台词'})
    original=t.call
    t.call=lambda base,route,payload=None,limit=None: b'bad audio' if route=='/tts' else original(base,route,payload,limit)
    with pytest.raises(ValueError):t.generate({'text':'新台词'})
    assert len(t.history()['items'])==1 and t.file(a['id']).is_file()
    assert len(list(t.records.glob('*.wav')))==1
    assert not t.lock.locked()


def test_busy_and_invalid_preset(studio):
    t,_=studio;t.lock.acquire()
    try:
        with pytest.raises(ValueError,match='等待'):t.generate({'text':'你好'})
    finally:t.lock.release()
    with pytest.raises(ValueError):t.save({'speed':'nan'})
    with pytest.raises(ValueError):endpoint('https://example.com')
    with pytest.raises(ValueError):t.file('../preset')
    t.save({'reference':''})
    with pytest.raises(ValueError,match='参考音频'):t.generate({'text':'你好'})


def test_sampling_speed_pause_are_saved_and_frozen(studio):
    t,calls=studio
    t.save({'sampleSteps':16,'fragmentInterval':.8,'speed':1.2})
    take=t.generate({'text':'第一句。第二句。'})
    request=next(p for r,p in calls if r=='/tts')
    assert request['sample_steps']==16 and request['fragment_interval']==.8 and request['speed_factor']==1.2
    assert take['preset']['sampleSteps']==16 and take['preset']['fragmentInterval']==.8
    assert t.settings()['sampleSteps']==16
    t.save({'sampleSteps':32,'fragmentInterval':0})
    assert t.history()['items'][0]['preset']['fragmentInterval']==.8
    for value in (2,33,True,16.5,'unknown'):
        with pytest.raises(ValueError,match='4—32'):t.save({'sampleSteps':value})
    t.save({'sampleSteps':8})
    assert t.settings()['sampleSteps']==8
    for value in (-1,4,float('nan'),float('inf'),'unknown'):
        with pytest.raises(ValueError):t.save({'fragmentInterval':value})


def test_generation_options_are_per_take_and_do_not_change_voice_preset(studio):
    t,calls=studio
    take=t.generate({'text':'第一句。第二句。','textLanguage':'ja','textSplitMethod':'cut1',
                     'speed':1.25,'fragmentInterval':0,'sampleSteps':16})
    request=next(p for r,p in calls if r=='/tts')
    assert request['text_lang']=='ja' and request['text_split_method']=='cut1'
    assert request['speed_factor']==1.25 and request['fragment_interval']==0
    assert request['sample_steps']==16
    assert take['preset']['textLanguage']=='ja' and take['preset']['textSplitMethod']=='cut1'
    assert t.settings()['textLanguage']=='zh' and t.settings()['textSplitMethod']=='cut2'
    with pytest.raises(ValueError,match='合成语种'):
        t.generate({'text':'第三句','textLanguage':'unknown'})
    with pytest.raises(ValueError,match='切句方式'):
        t.generate({'text':'第三句','textSplitMethod':'cut9'})
    assert len(t.history()['items'])==1


def test_legacy_preset_missing_language_and_pause_uses_safe_defaults(studio):
    t,calls=studio
    raw=json.loads(t.config.read_text('utf-8'))
    raw.pop('textLanguage')
    raw.pop('fragmentInterval')
    t.config.write_text(json.dumps(raw,ensure_ascii=False),encoding='utf-8')
    settings=t.settings()
    assert settings['textLanguage']=='zh' and settings['fragmentInterval']==.1
    take=t.generate({'text':'第一句。第二句。'})
    request=next(p for r,p in calls if r=='/tts')
    assert request['text_lang']=='zh' and request['fragment_interval']==.1
    assert take['preset']['textLanguage']=='zh'
