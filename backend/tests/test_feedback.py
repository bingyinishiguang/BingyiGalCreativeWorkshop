"""意见反馈：校验、落盘两份、断网不影响、上传地址配置。"""
from __future__ import annotations

import json

import pytest

import feedback


@pytest.fixture()
def store(tmp_path, monkeypatch):
    folder = tmp_path / '反馈'
    monkeypatch.setattr(feedback, 'directory', lambda: (folder.mkdir(parents=True, exist_ok=True) or folder))
    monkeypatch.setattr(feedback, '_last_at', 0.0)
    monkeypatch.setattr(feedback, '_upload_url', lambda: '')
    monkeypatch.setattr(feedback, '_retry_later', lambda url: None)
    return folder


def payload(**over):
    data = {
        'kind': 'bug',
        'text': '导出草稿时第3段的表情图重复了，重启还在',
        'contact': '12345',
        'env': {'version': '1.0.0', 'system': 'Windows 10/11', 'page': '/export', 'screen': '1920×1080'},
    }
    data.update(over)
    return data


def test_submit_writes_txt_and_index(store):
    result = feedback.submit(payload())
    txt = store / f"{result['id']}.txt"
    assert txt.is_file()
    body = txt.read_text(encoding='utf-8')
    assert '类型：出了问题' in body
    assert '版本：1.0.0' in body
    assert '导出草稿时第3段的表情图重复了' in body
    index = (store / 'feedback.jsonl').read_text(encoding='utf-8').splitlines()
    assert len(index) == 1
    record = json.loads(index[0])
    assert record['kind'] == 'bug'
    assert record['env']['page'] == '/export'
    assert result['uploaded'] is False


def test_rejects_bad_kind_and_short_text(store):
    with pytest.raises(ValueError):
        feedback.submit(payload(kind='其它'))
    with pytest.raises(ValueError):
        feedback.submit(payload(text='短'))


def test_trims_text_and_rejects_long_contact(store):
    result = feedback.submit(payload(text='  前后有空格的内容  '))
    body = (store / f"{result['id']}.txt").read_text(encoding='utf-8')
    assert '前后有空格的内容' in body
    assert '  前后有空格的内容' not in body
    feedback._last_at = 0.0
    with pytest.raises(ValueError):
        feedback.submit(payload(contact='x' * 90))


def test_env_whitelist(store):
    result = feedback.submit(payload(env={'version': '9.9.9', 'secret': '不该带出去', 'page': '/assets'}))
    record = json.loads((store / 'feedback.jsonl').read_text(encoding='utf-8').splitlines()[0])
    assert record['env'] == {'version': '9.9.9', 'page': '/assets'}
    assert result['uploaded'] is False


def test_upload_failure_still_saves(store, monkeypatch):
    monkeypatch.setattr(feedback, '_upload_url', lambda: 'http://127.0.0.1:1/feedback')
    monkeypatch.setattr(feedback, '_upload', lambda url, note, timeout=5: (False, '连不上', False))
    result = feedback.submit(payload())
    assert (store / f"{result['id']}.txt").is_file()
    assert result['uploadConfigured'] is True
    assert result['uploaded'] is False
    assert result['uploadError'] == '连不上'
    assert result['pending'] is True
    queued = (store / feedback.OUTBOX_NAME).read_text(encoding='utf-8').splitlines()
    assert len(queued) == 1
    assert json.loads(queued[0])['id'] == result['id']


def test_upload_success_marks(store, monkeypatch):
    seen = {}
    monkeypatch.setattr(feedback, '_upload_url', lambda: 'https://example.com/feedback')
    monkeypatch.setattr(feedback, '_upload', lambda url, note, timeout=5: (seen.update(note) or True, '', False))
    result = feedback.submit(payload())
    assert result['uploaded'] is True
    assert result['pending'] is False
    assert seen['id'] == result['id']
    assert seen['kind'] == 'bug'
    assert seen['env']['page'] == '/export'
    assert not (store / feedback.OUTBOX_NAME).exists()


def test_flush_pending_clears_sent(store, monkeypatch):
    monkeypatch.setattr(feedback, '_upload_url', lambda: 'https://example.com/feedback')
    attempts = {'n': 0}

    def fake_upload(url, note, timeout=5):
        attempts['n'] += 1
        return (attempts['n'] > 1, '' if attempts['n'] > 1 else '挂了', False)

    monkeypatch.setattr(feedback, '_upload', fake_upload)
    result = feedback.submit(payload())
    assert result['pending'] is True
    assert feedback.pending_count() == 1
    assert feedback.flush_pending() == 1
    assert feedback.pending_count() == 0


def test_flush_pending_stops_on_failure(store, monkeypatch):
    monkeypatch.setattr(feedback, '_upload_url', lambda: 'https://example.com/feedback')
    monkeypatch.setattr(feedback, '_upload', lambda url, note, timeout=5: (False, '挂', False))
    feedback._retry_later = lambda url: None
    feedback._outbox_add({'id': 'a-1', 'text': '一', 'kind': 'bug', 'env': {}, 'contact': '', 'sentAt': 'x', 'appVersion': '1'})
    feedback._outbox_add({'id': 'a-2', 'text': '二', 'kind': 'bug', 'env': {}, 'contact': '', 'sentAt': 'x', 'appVersion': '1'})
    feedback._outbox_add({'id': 'a-2', 'text': '二', 'kind': 'bug', 'env': {}, 'contact': '', 'sentAt': 'x', 'appVersion': '1'})
    assert feedback.pending_count() == 2
    assert feedback.flush_pending() == 0
    assert feedback.pending_count() == 2


def test_flush_pending_drops_rejected(store, monkeypatch):
    monkeypatch.setattr(feedback, '_upload_url', lambda: 'https://example.com/feedback')
    monkeypatch.setattr(feedback, '_upload', lambda url, note, timeout=5: (False, '反馈接口返回 HTTP 400', True))
    feedback._outbox_add({'id': 'b-1', 'text': '一', 'kind': 'bug', 'env': {}, 'contact': '', 'sentAt': 'x', 'appVersion': '1'})
    assert feedback.flush_pending() == 0
    assert feedback.pending_count() == 0


def test_gap_blocks_double_submit(store, monkeypatch):
    monkeypatch.setattr(feedback, 'MIN_GAP_SECONDS', 30)
    feedback.submit(payload())
    with pytest.raises(ValueError):
        feedback.submit(payload())


def test_summary_counts_and_recent(store):
    first = feedback.submit(payload())
    feedback._last_at = 0.0
    second = feedback.submit(payload(kind='idea', text='希望导出时能选竖版比例'))
    data = feedback.summary()
    assert data['count'] == 2
    assert data['lastAt']
    assert data['recent'][0]['id'] == second['id']
    assert data['recent'][1]['id'] == first['id']
    assert data['uploadConfigured'] is False


def test_upload_url_defaults_to_live(tmp_path, monkeypatch):
    monkeypatch.setattr(feedback.app_paths, 'resolve_data_dir', lambda: tmp_path)
    assert feedback._upload_url() == feedback.DEFAULT_NOTE_URL


def test_upload_url_reads_config(tmp_path, monkeypatch):
    monkeypatch.setattr(feedback.app_paths, 'resolve_data_dir', lambda: tmp_path)
    state = tmp_path / 'update-feedback.json'
    state.write_text(json.dumps({'noteFeedbackUrl': ''}), encoding='utf-8')
    assert feedback._upload_url() == ''
    state.write_text(json.dumps({'noteFeedbackUrl': 'http://127.0.0.1:9/feedback', 'feedbackUrl': ''}), encoding='utf-8')
    assert feedback._upload_url() == 'http://127.0.0.1:9/feedback'
    state.write_text(json.dumps({'feedbackUrl': ''}), encoding='utf-8')
    assert feedback._upload_url() == feedback.DEFAULT_NOTE_URL
    state.write_text('{坏文件', encoding='utf-8')
    assert feedback._upload_url() == ''


def test_recent_skips_broken_lines(store):
    feedback.submit(payload())
    with (store / 'feedback.jsonl').open('a', encoding='utf-8') as handle:
        handle.write('这不是 JSON\n')
    assert len(feedback.recent()) == 1
