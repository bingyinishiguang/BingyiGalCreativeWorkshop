"""抖音表情下载：路由、登录态、列表解析、下载落盘与图片源校验。"""
from http.cookies import SimpleCookie
from pathlib import Path

import pytest

from douyin_emoji import DouyinEmoji
from douyin_login_window import _cookies
from production_api import POST_PATHS


class FakeSession:
    def __init__(self):
        self.headers = {}
        self.cookies = FakeCookies()

    def post(self, *args, **kwargs):
        raise AssertionError('测试不应该真的请求 ttwid')


class FakeCookies(dict):
    def set(self, key, value, **kwargs):
        self[key] = value


@pytest.fixture()
def emoji(tmp_path):
    return DouyinEmoji(tmp_path / 'DouyinEmoji')


def test_routes_registered():
    assert {
        '/api/douyin-emoji/login', '/api/douyin-emoji/logout',
        '/api/douyin-emoji/list', '/api/douyin-emoji/download',
        '/api/douyin-emoji/import-library',
        '/api/douyin-emoji/open-folder',
        '/api/douyin-emoji/open-login',
        '/api/douyin-emoji/login-window/start',
        '/api/douyin-emoji/login-window/status',
    } <= POST_PATHS


def test_login_with_cookies_filters_foreign_domains(emoji, monkeypatch):
    captured = {}
    monkeypatch.setattr(emoji, 'login', lambda raw: captured.update({'raw': raw}) or {'loggedIn': True})
    emoji.login_with_cookies([
        {'name': 'sessionid', 'value': 'abc', 'domain': '.douyin.com'},
        {'name': 'evil', 'value': 'x', 'domain': '.example.com'},
    ])
    assert captured['raw'] == 'sessionid=abc'


def test_login_window_reads_pywebview_simple_cookie():
    raw = SimpleCookie()
    raw['sessionid'] = 'abc123456789'
    raw['sessionid']['domain'] = '.douyin.com'
    raw['sessionid']['path'] = '/'
    foreign = SimpleCookie()
    foreign['sid_guard'] = 'evil'
    foreign['sid_guard']['domain'] = '.example.com'
    empty = SimpleCookie()

    class Window:
        def get_cookies(self):
            return [raw, foreign, empty]

    cookies = _cookies(Window())
    assert cookies == [{'name': 'sessionid', 'value': 'abc123456789',
                        'domain': '.douyin.com', 'path': '/'}]


def test_login_window_status_consumes_cookie_file(emoji, monkeypatch):
    import json, time, threading
    done = threading.Event()

    class Process:
        def poll(self):
            return None
        def terminate(self):
            pass

    def fake_login(cookies):
        time.sleep(0.05)
        done.set()
        return {'loggedIn': True}

    output = emoji.root / 'login-window' / 'job.json'
    output.parent.mkdir(parents=True)
    output.write_text(json.dumps({'ok': True, 'cookies': [
        {'name': 'sessionid', 'value': 'abc', 'domain': '.douyin.com'}]}), encoding='utf-8')
    emoji._login_jobs['job'] = {'state': 'waiting', 'output': output, 'process': Process(),
                                'startedAt': time.time(), 'message': ''}
    monkeypatch.setattr(emoji, 'login_with_cookies', fake_login)
    # 校验放到后台：第一次查立刻回 verifying，不再让轮询卡在网络上
    assert emoji.login_window_status('job')['state'] == 'verifying'
    assert not output.exists()
    assert done.wait(2)
    for _ in range(50):
        result = emoji.login_window_status('job')
        if result['state'] != 'verifying':
            break
        time.sleep(0.02)
    assert result['state'] == 'ok' and result['loggedIn'] is True


def test_login_window_verify_failure_reports_error(emoji, monkeypatch):
    import json, time

    class Process:
        def poll(self):
            return None
        def terminate(self):
            pass

    output = emoji.root / 'login-window' / 'job.json'
    output.parent.mkdir(parents=True)
    output.write_text(json.dumps({'ok': True, 'cookies': []}), encoding='utf-8')
    emoji._login_jobs['job'] = {'state': 'waiting', 'output': output, 'process': Process(),
                                'startedAt': time.time(), 'message': ''}
    monkeypatch.setattr(emoji, 'login_with_cookies',
                        lambda cookies: (_ for _ in ()).throw(ValueError('登录已失效')))
    emoji.login_window_status('job')
    for _ in range(50):
        result = emoji.login_window_status('job')
        if result['state'] != 'verifying':
            break
        time.sleep(0.02)
    assert result['state'] == 'error' and result['message'] == '登录已失效'


def test_cancel_login_window_terminates_process(emoji):
    import time

    class Process:
        def __init__(self):
            self.killed = False
        def poll(self):
            return None
        def terminate(self):
            self.killed = True

    process = Process()
    emoji._login_jobs['job'] = {'state': 'waiting', 'output': emoji.root / 'x.json',
                                'process': process, 'startedAt': time.time(), 'message': ''}
    result = emoji.cancel_login_window('job')
    assert process.killed is True
    assert result['state'] == 'closed'
    assert emoji._login_jobs['job']['state'] == 'closed'


def test_stale_login_window_is_replaced(emoji, monkeypatch):
    """卡住超过 90 秒的旧窗口不复用，直接掐掉重开。"""
    import time
    from douyin_emoji import LOGIN_WINDOW_STALE_SECONDS

    class Process:
        def __init__(self):
            self.killed = False
        def poll(self):
            return None
        def terminate(self):
            self.killed = True

    class FreshProcess(Process):
        pass

    old = Process()
    emoji._login_jobs['old'] = {'state': 'waiting', 'output': emoji.root / 'old.json',
                                'process': old, 'message': '',
                                'startedAt': time.time() - LOGIN_WINDOW_STALE_SECONDS - 5}

    class FakePopen:
        def __init__(self, *args, **kwargs):
            self.pid = 1
        def poll(self):
            return None

    monkeypatch.setattr('douyin_emoji.subprocess.Popen', FakePopen)
    result = emoji.start_login_window()
    assert result['job'] != 'old'
    assert old.killed is True
    assert emoji._login_jobs['old']['state'] == 'closed'


def test_fresh_login_window_is_reused(emoji, monkeypatch):
    import time

    class Process:
        def poll(self):
            return None
        def terminate(self):
            pass

    emoji._login_jobs['live'] = {'state': 'waiting', 'output': emoji.root / 'live.json',
                                 'process': Process(), 'message': '',
                                 'startedAt': time.time()}
    monkeypatch.setattr('douyin_emoji.subprocess.Popen',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('不该再开一扇')))
    assert emoji.start_login_window() == {'job': 'live', 'state': 'waiting'}


def test_status_without_session(emoji):
    status = emoji.status()
    assert status['hasSession'] is False
    assert status['loggedIn'] is False
    assert status['defaultFolder'].endswith('冰翼抖音表情')


def test_login_rejects_empty_and_bad_cookie(emoji):
    with pytest.raises(ValueError, match='Cookie'):
        emoji.login('')
    with pytest.raises(ValueError, match='不是 Cookie'):
        emoji.login('not-a-cookie')


def test_login_saves_session_and_nickname(emoji, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(emoji, '_new_session', lambda **kwargs: session)
    monkeypatch.setattr(emoji, '_profile', lambda current: {'nickname': '冰翼', 'uid': '42'})
    result = emoji.login('sessionid=abc; passport_csrf_token=def')
    assert result['loggedIn'] is True
    assert result['nickname'] == '冰翼'
    assert emoji.session_file.is_file()
    assert emoji.status()['loggedIn'] is True


def test_login_failure_does_not_write_session(emoji, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(emoji, '_new_session', lambda **kwargs: session)
    monkeypatch.setattr(emoji, '_profile', lambda current: (_ for _ in ()).throw(ValueError('登录已失效')))
    with pytest.raises(ValueError, match='登录已失效'):
        emoji.login('sessionid=abc')
    assert not emoji.session_file.exists()


def test_logout_clears_files(emoji, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(emoji, '_new_session', lambda **kwargs: session)
    monkeypatch.setattr(emoji, '_profile', lambda current: {'nickname': '冰翼', 'uid': '42'})
    emoji.login('sessionid=abc')
    cached = emoji.cache_dir / 'preview.img'
    cached.write_bytes(b'preview')
    emoji.logout()
    assert not emoji.session_file.exists()
    assert not emoji.meta_file.exists()
    assert not cached.exists()


def test_load_session_restores_host_only_cookies(emoji, monkeypatch):
    class RecordingCookies:
        def __init__(self):
            self.entries = []
        def set(self, name, value, domain='', path='/'):
            self.entries.append((name, domain))

    session = FakeSession()
    session.cookies = RecordingCookies()
    monkeypatch.setattr(emoji, '_new_session', lambda **kwargs: session)
    emoji.session_file.write_text(
        '[{"name":"sessionid","value":"abc","domain":"","path":"/"}]',
        encoding='utf-8',
    )
    loaded = emoji._load_session()
    assert loaded is session
    assert session.cookies.entries == [('sessionid', '.douyin.com')]


def test_fetch_flattens_and_deduplicates(emoji, monkeypatch):
    monkeypatch.setattr(emoji, '_load_session', lambda: FakeSession())
    monkeypatch.setattr(emoji, '_profile', lambda current: {'nickname': '冰翼'})

    def page(session, cursor):
        if cursor == 0:
            return {
                'resources': [{'stickers': [
                    {'id_str': 'id-1', 'animate_url': {'url_list': ['https://a/x.webp']}},
                    {'id_str': 'id-1', 'animate_url': {'url_list': ['https://a/x2.webp']}},
                ]}],
                'has_more': True,
                'next_cursor': 10,
            }
        return {
            'resources': [{'stickers': [
                {'id_str': 'id-2', 'static_url': {'url_list': ['https://a/y.webp']}},
                {'id_str': 'bad/id', 'static_url': {'url_list': []}},
            ]}],
            'has_more': False,
            'next_cursor': 10,
        }

    monkeypatch.setattr(emoji, '_fetch_page', page)
    result = emoji.fetch()
    assert result['count'] == 2
    assert [item['id'] for item in result['items']] == ['id-1', 'id-2']
    assert result['items'][0]['proxyUrl'].startswith('/api/douyin-emoji/image?url=')


def test_download_selected_ids_writes_files_and_manifest(emoji, monkeypatch, tmp_path):
    emoji._items = [
        {'id': 'id-1', 'url': 'https://a/x.webp'},
        {'id': 'id-2', 'url': 'https://a/y.webp'},
    ]
    emoji._items_at = 9999999999

    def fake_download(url):
        return b'RIFF' + b'1234WEBP' + b'payload', 'webp'

    monkeypatch.setattr(emoji, '_download_one', fake_download)
    folder = tmp_path / '输出'
    result = emoji.download(['id-2'], str(folder))
    assert result['count'] == 1
    assert result['failed'] == []
    assert (folder / 'sticker_id-2.webp').read_bytes().startswith(b'RIFF')
    manifest = (folder / 'manifest.json').read_text(encoding='utf-8')
    assert 'id-2' in manifest and 'id-1' not in manifest


def test_download_rejects_unknown_id(emoji, monkeypatch):
    emoji._items = [{'id': 'id-1', 'url': 'https://a/x.webp'}]
    emoji._items_at = 9999999999
    with pytest.raises(ValueError, match='刷新'):
        emoji.download(['nope'], '')


def test_download_defaults_to_all(emoji, monkeypatch, tmp_path):
    emoji._items = [{'id': 'id-1', 'url': 'https://a/x.webp'}]
    emoji._items_at = 9999999999
    monkeypatch.setattr(emoji, '_download_one', lambda url: (b'GIF89a', 'gif'))
    result = emoji.download([], str(tmp_path / 'out'))
    assert result['count'] == 1


def test_image_source_allowlist(emoji):
    with pytest.raises(ValueError, match='地址不对'):
        emoji.image('http://p3.douyinpic.com/x.webp')
    with pytest.raises(ValueError, match='不支持'):
        emoji.image('https://evil.example/x.webp')
    with pytest.raises(ValueError, match='不支持'):
        emoji.image('https://douyin.com.evil.example/x.webp')


def test_image_type():
    assert DouyinEmoji.image_type(b'GIF89a....') == 'image/gif'
    assert DouyinEmoji.image_type(b'RIFF1234WEBP') == 'image/webp'
    assert DouyinEmoji.image_type(b'\xff\xd8\xffxxx') == 'image/jpeg'
    assert DouyinEmoji.image_type(b'\x89PNGxxx') == 'image/png'
    assert DouyinEmoji.image_type(b'watch out') == 'application/octet-stream'


def test_convert_keeps_static_format():
    assert DouyinEmoji._convert(b'\x89PNGxxx') == (b'\x89PNGxxx', 'png')
    assert DouyinEmoji._convert(b'\xff\xd8\xffxxx') == (b'\xff\xd8\xffxxx', 'jpg')
    assert DouyinEmoji._convert(b'GIF89a....') == (b'GIF89a....', 'gif')
