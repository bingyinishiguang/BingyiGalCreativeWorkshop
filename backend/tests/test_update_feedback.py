"""M7 联网客户端脚手架：更新提醒（只提醒不自动装）+ 反馈发送（只发匿名计数）。

铁律：离线/挂了/JSON 坏了/没配地址，都静默失败不抛错；反馈绝不发内容、
文件名、文本、音频——payload 只有 appVersion/counts/sentAt 三项。
"""
import hashlib
import json
import urllib.error

import pytest

from production_api import POST_PATHS, ProductionAPI
from sprite_library import SpriteLibrary
from update_feedback import (
    CONSENT_TEXT,
    DEFAULT_UPDATE_URL,
    FeedbackTracker,
    check_update,
    compare_versions,
    fetch_latest,
    parse_latest,
)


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
    return ProductionAPI(data_dir, out_root, SpriteLibrary(out_root / 'Sprites'))


def test_compare_versions():
    assert compare_versions('1.0', '1.1') == -1
    assert compare_versions('1.1', '1.0') == 1
    assert compare_versions('1.10', '1.9') == 1  # 数字比，不是字典序
    assert compare_versions('1.0', '1.0.0') == 0
    assert compare_versions('2.0', '1.9.9') == 1
    assert compare_versions('', '1.0') == -1
    assert compare_versions('1.0', '1.0') == 0


def test_parse_latest_shape():
    assert parse_latest({'version': '1.1'}) == {
        'version': '1.1', 'url': None, 'notes': '', 'size': None, 'sha256': None,
        'mandatory': False, 'minVersion': None, 'mirrors': [],
    }
    full = parse_latest({'version': ' 1.2 ', 'url': 'https://example.invalid/x.exe',
                         'notes': '修了导出'})
    assert full == {'version': '1.2', 'url': 'https://example.invalid/x.exe', 'notes': '修了导出',
                    'size': None, 'sha256': None, 'mandatory': False,
                    'minVersion': None, 'mirrors': []}
    with pytest.raises(ValueError):
        parse_latest({'url': 'https://example.invalid/x.exe'})
    with pytest.raises(ValueError):
        parse_latest({'version': ''})
    with pytest.raises(ValueError):
        parse_latest(['1.1'])


def test_check_update_newer_same_older():
    newer = lambda url: {'version': '1.1', 'url': 'https://example.invalid/x.exe', 'notes': ''}
    result = check_update('1.0', 'https://example.invalid/latest.json', fetch=newer)
    assert result['available'] is True and result['remoteVersion'] == '1.1'
    assert result['url'] == 'https://example.invalid/x.exe' and result['error'] is None
    same = lambda url: {'version': '1.0', 'url': None, 'notes': ''}
    assert check_update('1.0', 'https://example.invalid/latest.json', fetch=same)['available'] is False
    older = lambda url: {'version': '0.9', 'url': None, 'notes': ''}
    assert check_update('1.0', 'https://example.invalid/latest.json', fetch=older)['available'] is False


def test_parse_latest_full_fields():
    sha = 'a' * 64
    parsed = parse_latest({
        'version': '1.1.0', 'url': 'https://example.invalid/x.exe', 'notes': '说明',
        'size': 123, 'sha256': sha.upper(), 'mandatory': True,
        'minVersion': '1.0.0',
        'mirrors': ['https://example.invalid/mirror.exe', 'javascript:alert(1)', 'https://example.invalid/mirror.exe'],
    })
    assert parsed['size'] == 123 and parsed['sha256'] == sha
    assert parsed['mandatory'] is True and parsed['minVersion'] == '1.0.0'
    assert parsed['mirrors'] == ['https://example.invalid/mirror.exe']


def test_min_version_forces_update_even_without_flag():
    latest = lambda url: {'version': '1.1', 'url': 'https://example.invalid/x.exe',
                          'notes': '', 'mandatory': False, 'minVersion': '1.1'}
    result = check_update('1.0', 'https://example.invalid/latest.json', fetch=latest)
    assert result['available'] is True and result['mandatory'] is True


class FakeResponse:
    def __init__(self, data, status=200, headers=None):
        self._data = data
        self.status = status
        self.headers = headers or {'Content-Length': str(len(data))}

    def read(self, size=-1):
        if not self._data:
            return b''
        if size < 0:
            size = len(self._data)
        chunk, self._data = self._data[:size], self._data[size:]
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _prepare_download(tracker, data, url='https://example.invalid/build.exe', mirrors=None):
    tracker.state['lastUpdateCheck'] = {
        'available': True, 'localVersion': '1.0', 'remoteVersion': '1.1.0',
        'url': url, 'notes': '', 'size': len(data),
        'sha256': hashlib.sha256(data).hexdigest(), 'mirrors': mirrors or [],
        'mandatory': True, 'error': None,
    }


def test_download_verify_and_install_with_opener(tmp_path, monkeypatch):
    data = b'new-installer-bytes'
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    _prepare_download(tracker, data)
    monkeypatch.setattr('urllib.request.urlopen', lambda *_a, **_k: FakeResponse(data))
    status = tracker.downloader.start()
    assert status['state'] in ('downloading', 'ready')
    tracker.downloader._thread.join(3)
    final = tracker.downloader.status()
    assert final['state'] == 'ready' and final['percent'] == 100
    assert (tracker.downloader.root / final['fileName']).read_bytes() == data
    opened = []
    assert tracker.downloader.install(opener=opened.append)['installed'] is True
    assert opened and opened[0].endswith('BGCW-1.1.0-setup.exe')
    assert tracker.downloader.status()['state'] == 'installed'


def test_download_falls_back_to_mirror(tmp_path, monkeypatch):
    data = b'from-mirror'
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    _prepare_download(tracker, data, url='https://example.invalid/primary.exe',
                      mirrors=['https://example.invalid/mirror.exe'])

    def urlopen(request, timeout=0):
        if 'primary' in request.full_url:
            raise urllib.error.URLError('primary down')
        return FakeResponse(data)

    monkeypatch.setattr('urllib.request.urlopen', urlopen)
    tracker.downloader.start()
    tracker.downloader._thread.join(3)
    final = tracker.downloader.status()
    assert final['state'] == 'ready' and final['url'].endswith('mirror.exe')


def test_download_requires_sha_and_url(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    tracker.state['lastUpdateCheck'] = {
        'available': True, 'remoteVersion': '1.1', 'url': 'https://example.invalid/x.exe',
        'sha256': None, 'size': None, 'mirrors': [],
    }
    assert tracker.downloader.start()['error'].startswith('清单缺少 sha256')
    tracker.state['lastUpdateCheck']['sha256'] = 'a' * 64
    tracker.state['lastUpdateCheck']['url'] = None
    assert tracker.downloader.start()['error'] == '清单没有给出下载地址'


def test_check_update_never_raises():
    def boom(url):
        raise ConnectionError('断网了')
    result = check_update('1.0', 'https://example.invalid/latest.json', fetch=boom)
    assert result['available'] is False and '断网' in result['error']


def test_fetch_latest_404_speaks_chinese(monkeypatch):
    """服务器还没部署时最常见的 404，不要把英文 Not Found 直接甩到页面上。"""
    url = 'https://xiaoyizhuji.top/bgcw/latest.json'

    def missing(*_args, **_kwargs):
        raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)

    monkeypatch.setattr('urllib.request.urlopen', missing)
    with pytest.raises(ValueError, match='服务器上还没有版本文件'):
        fetch_latest(url)


def test_fetch_latest_retries_transient_network_error(monkeypatch):
    """服务器在国外，偶发 TLS 握手超时；网络层失败重试一次就够。"""
    calls = {'n': 0}

    def flaky(url, timeout=10):
        calls['n'] += 1
        if calls['n'] == 1:
            try:
                raise urllib.error.URLError('handshake timed out')
            except urllib.error.URLError as error:
                raise ValueError('更新地址连不上：handshake timed out') from error
        return {'version': '1.0.0'}

    monkeypatch.setattr('update_feedback._fetch_latest_once', flaky)
    assert fetch_latest('https://example.invalid/latest.json') == {'version': '1.0.0'}
    assert calls['n'] == 2


def test_fetch_latest_does_not_retry_404(monkeypatch):
    calls = {'n': 0}

    def missing(url, timeout=10):
        calls['n'] += 1
        try:
            raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)
        except urllib.error.HTTPError as error:
            raise ValueError('服务器上还没有版本文件（404）') from error

    monkeypatch.setattr('update_feedback._fetch_latest_once', missing)
    with pytest.raises(ValueError, match='404'):
        fetch_latest('https://example.invalid/latest.json')
    assert calls['n'] == 1


def test_check_update_not_configured_does_not_fetch():
    calls = []
    result = check_update('1.0', '', fetch=lambda url: calls.append(url))
    assert result['available'] is False and result['error'] == 'not_configured'
    assert calls == []


def test_tracker_defaults_and_persistence(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    assert tracker.state['feedbackEnabled'] is True  # 他定的：默认开启
    assert tracker.state['updateUrl'] == DEFAULT_UPDATE_URL  # 默认查冰翼自己的服务器
    assert tracker.state['feedbackUrl'] == ''
    assert tracker.state['counts'] == {}
    tracker.record('export')
    tracker.record('export')
    tracker.record('voice_generate')
    reloaded = FeedbackTracker(tmp_path / 'state', '1.0')
    assert reloaded.state['counts'] == {'export': 2, 'voice_generate': 1}
    with pytest.raises(ValueError):
        tracker.record('  ')
    status = tracker.status()
    assert status['feedback']['consentPending'] is True
    assert status['feedback']['consentText'] is None
    assert CONSENT_TEXT is None  # 文案待定，别在这里编
    assert status['updateUrlConfigured'] is True


def test_tracker_empty_legacy_url_falls_back_to_default(tmp_path):
    """老状态文件里 updateUrl 是空串：读出来要回默认服务器，不能永远 not_configured。"""
    root = tmp_path / 'state'
    root.mkdir()
    (root / 'update-feedback.json').write_text(json.dumps({
        'feedbackEnabled': True, 'updateUrl': '', 'feedbackUrl': '', 'counts': {},
    }), encoding='utf-8')
    tracker = FeedbackTracker(root, '1.0')
    assert tracker.state['updateUrl'] == DEFAULT_UPDATE_URL


def test_tracker_custom_url_still_wins(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    tracker.set_urls(update_url='http://127.0.0.1:8788/latest.json')
    assert tracker.state['updateUrl'] == 'http://127.0.0.1:8788/latest.json'
    assert tracker.status()['updateUrlConfigured'] is True


def test_tracker_broken_file_resets_with_backup(tmp_path):
    root = tmp_path / 'state'
    root.mkdir()
    (root / 'update-feedback.json').write_text('{坏掉的 json', encoding='utf-8')
    tracker = FeedbackTracker(root, '1.0')
    assert tracker.state['counts'] == {} and tracker.state['feedbackEnabled'] is True
    assert len(list(root.glob('update-feedback.json.broken-*'))) == 1


def test_flush_disabled_empty_and_unconfigured(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    tracker.set_enabled(False)
    tracker.record('export')
    calls = []
    assert tracker.flush(send=lambda url, payload: calls.append(payload)) == {
        'sent': False, 'reason': 'disabled'}
    assert calls == []  # 关了就一分钱都不发
    tracker.set_enabled(True)
    tracker2 = FeedbackTracker(tmp_path / 'empty', '1.0')
    assert tracker2.flush() == {'sent': False, 'reason': 'empty'}
    assert tracker.flush() == {'sent': False, 'reason': 'not_configured'}


def test_flush_sends_only_counts_and_clears_on_success(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    tracker.set_urls(feedback_url='https://example.invalid/feedback')
    tracker.record('export')
    tracker.record('voice_generate')
    sent = {}

    def fake_send(url, payload):
        sent['url'] = url
        sent['payload'] = payload
        return True

    result = tracker.flush(send=fake_send)
    assert result == {'sent': True, 'sentCounts': {'export': 1, 'voice_generate': 1}}
    assert sent['url'] == 'https://example.invalid/feedback'
    assert set(sent['payload']) == {'appVersion', 'counts', 'sentAt'}
    assert sent['payload']['appVersion'] == '1.0'
    assert sent['payload']['counts'] == {'export': 1, 'voice_generate': 1}
    assert tracker.state['counts'] == {}
    assert tracker.state['lastFeedbackSentAt'] is not None


def test_flush_failure_keeps_counts(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    tracker.set_urls(feedback_url='https://example.invalid/feedback')
    tracker.record('export')

    def boom(url, payload):
        raise ConnectionError('断网了')

    result = tracker.flush(send=boom)
    assert result['sent'] is False and result['reason'] == 'error'
    assert tracker.state['counts'] == {'export': 1}  # 留着下次再发，不丢


def test_tracker_check_records_last_result(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    tracker.set_urls(update_url='https://example.invalid/latest.json')
    result = tracker.check(fetch=lambda url: {'version': '1.1', 'url': None, 'notes': ''})
    assert result['available'] is True
    assert tracker.state['lastUpdateCheck']['remoteVersion'] == '1.1'
    assert tracker.status()['lastUpdateCheck']['available'] is True


def test_open_download_only_uses_checked_url(tmp_path):
    tracker = FeedbackTracker(tmp_path / 'state', '1.0')
    opened = []
    # 没查过 / 没新版：不开任何地址
    assert tracker.open_download(opener=opened.append) == {'opened': False, 'reason': 'no_update'}
    tracker.state['lastUpdateCheck'] = {
        'available': True, 'url': 'https://xiaoyizhuji.top/downloads/bgcw-1.1.zip'}
    assert tracker.open_download(opener=opened.append) == {
        'opened': True, 'url': 'https://xiaoyizhuji.top/downloads/bgcw-1.1.zip'}
    assert opened == ['https://xiaoyizhuji.top/downloads/bgcw-1.1.zip']
    # 只认 http/https；javascript: 之类一律不打开
    tracker.state['lastUpdateCheck']['url'] = 'javascript:alert(1)'
    assert tracker.open_download(opener=opened.append)['reason'] == 'bad_url'
    assert len(opened) == 1


def test_open_download_route(api):
    handler = FakeHandler()
    assert api.post(handler, '/api/update/open', {}) is not False
    assert handler.json == {'opened': False, 'reason': 'no_update'}


def test_routes_are_registered():
    assert {'/api/update/check', '/api/update/open', '/api/update/download/start',
            '/api/update/install', '/api/feedback/record', '/api/feedback/flush',
            '/api/feedback/settings'} <= POST_PATHS


def test_update_download_routes(api):
    handler = FakeHandler()
    assert api.get(handler, '/api/update/download/status', {}) is not False
    assert handler.json['state'] == 'idle'
    assert api.post(handler, '/api/update/download/start', {}) is not False
    assert handler.json['state'] == 'error'  # 没有上次检查结果，不能凭空下载
    assert api.post(handler, '/api/update/install', {}) is not False
    assert handler.json['installed'] is False


def test_feedback_settings_urls(api):
    """R34：接线时能把 VPS 地址填进 update-feedback.json；不填还是空串。"""
    handler = FakeHandler()
    assert api.post(handler, '/api/feedback/settings',
                    {'updateUrl': 'http://127.0.0.1:9/latest.json',
                     'feedbackUrl': 'http://127.0.0.1:9/feedback'}) is not False
    assert handler.json['updateUrlConfigured'] is True
    assert handler.json['feedbackUrlConfigured'] is True
    # 三个键一个都不传才报错；只传 enabled 的老用法不变。
    with pytest.raises(ValueError):
        api.post(FakeHandler(), '/api/feedback/settings', {})
    assert api.post(handler, '/api/feedback/settings', {'enabled': False}) is not False
    assert handler.json['feedback']['enabled'] is False
    assert handler.json['updateUrlConfigured'] is True


def _brand_version() -> str:
    import json
    from pathlib import Path
    brand_path = Path(__file__).resolve().parent.parent / 'ui' / 'brand.json'
    return json.loads(brand_path.read_text(encoding='utf-8'))['version']


def test_update_status_route(api):
    handler = FakeHandler()
    assert api.get(handler, '/api/update/status', {}) is not False
    status = handler.json
    assert status['localVersion'] == _brand_version()
    assert status['feedback']['enabled'] is True
    assert status['feedback']['consentPending'] is True
    assert status['updateUrlConfigured'] is True
    assert status['feedbackUrlConfigured'] is False


def test_feedback_routes(api):
    handler = FakeHandler()
    assert api.post(handler, '/api/feedback/record', {'event': 'export'}) is not False
    assert handler.json == {'counts': {'export': 1}}
    assert api.post(handler, '/api/feedback/record', {'event': 'export'}) is not False
    assert handler.json == {'counts': {'export': 2}}
    # 没配 VPS 地址：发送回 not_configured，不抛错、不发请求
    assert api.post(handler, '/api/feedback/flush', {}) is not False
    assert handler.json == {'sent': False, 'reason': 'not_configured'}
    assert api.post(handler, '/api/feedback/settings', {'enabled': False}) is not False
    assert handler.json['feedback']['enabled'] is False
    assert api.post(handler, '/api/feedback/flush', {}) is not False
    assert handler.json == {'sent': False, 'reason': 'disabled'}
    assert api.post(handler, '/api/feedback/settings', {'enabled': True}) is not False
    assert handler.json['feedback']['enabled'] is True
    assert api.post(handler, '/api/feedback/unknown', {}) is False


def test_update_check_route_without_url(api):
    api.update_feedback.set_urls(update_url='')  # 测试里显式关掉地址，别真去联网
    handler = FakeHandler()
    assert api.post(handler, '/api/update/check', {}) is not False
    result = handler.json
    assert result['available'] is False and result['error'] == 'not_configured'
    assert result['localVersion'] == _brand_version()


def test_update_status_forwarded_by_dispatcher():
    # 路由在 production_api.get() 里存在还不够：_do_get 只把 GET_API_PREFIXES
    # 里的前缀转发给 production.get()，漏了就会 404（2026-11-14 PC 实测）。
    import sprite_composer
    assert '/api/update/status'.startswith(sprite_composer.GET_API_PREFIXES)
