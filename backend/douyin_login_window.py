"""抖音登录窗口：用系统 Edge 的应用窗口打开抖音网页，CDP 取 Cookie。

原来用 pywebview 的 WebView2 无边框窗口，实测在这台机器上会黑屏，进程很快
变成“未响应”——渲染器没有出画面，GUI 循环还在等它。换成 Edge 的 --app 模式：
页面渲染交给浏览器本身，登录窗口只负责开窗、读 Cookie、关窗。
只在本机跑，不上传 Cookie。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import douyin_cdp

LOGIN_URL = 'https://www.douyin.com/'
LOGIN_COOKIES = {'sessionid', 'sessionid_ss', 'sid_guard', 'sid_tt', 'uid_tt'}
TIMEOUT_SECONDS = 12 * 60
WINDOW_SIZE = (980, 720)

EDGE_CANDIDATES = (
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files (x86)\Microsoft\EdgeCore\msedge.exe',
)


def edge_path() -> str:
    """找本机 Edge。先看常见安装位置，再问注册表和 PATH。"""
    for candidate in EDGE_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    try:
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                key = winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe')
            except OSError:
                continue
            try:
                value = winreg.QueryValue(key, None)
            except OSError:
                continue
            if value and Path(value).is_file():
                return value
    except Exception:
        pass
    import shutil

    return shutil.which('msedge') or ''


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def _window_position() -> tuple[int, int]:
    """主屏居中偏上，扣掉任务栏。"""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        user32 = ctypes.windll.user32
        user32.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        user32.SystemParametersInfoW.restype = ctypes.c_int
        if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            work_w, work_h = rect.right - rect.left, rect.bottom - rect.top
            return (rect.left + max(0, (work_w - WINDOW_SIZE[0]) // 2),
                    rect.top + max(0, (work_h - WINDOW_SIZE[1]) // 3))
    except Exception:
        pass
    return 320, 80


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)


def _cookie_rows(raw):
    """兼容 pywebview 时代的 SimpleCookie 结构；CDP 直接给字典。"""
    for item in raw:
        if isinstance(item, dict) and 'name' in item and 'value' in item:
            yield item
            continue
        if hasattr(item, 'items'):
            for name, morsel in item.items():
                if not hasattr(morsel, 'value'):
                    continue
                domain = ''
                path = '/'
                try:
                    domain = morsel['domain'] or ''
                    path = morsel['path'] or '/'
                except Exception:
                    pass
                yield {'name': name, 'value': morsel.value, 'domain': domain, 'path': path}


def _filter_cookies(raw):
    result = []
    for cookie in _cookie_rows(raw):
        name = str(cookie.get('name') or '').strip()
        value = str(cookie.get('value') or '')
        domain = str(cookie.get('domain') or '').lower()
        if not name or not value:
            continue
        if domain and not domain.endswith('douyin.com'):
            continue
        result.append({'name': name, 'value': value,
                       'domain': domain or '.douyin.com',
                       'path': str(cookie.get('path') or '/')})
    return result


def _cookies(window):
    """旧接口保留给测试：从 pywebview 窗口读 Cookie。新链路不再使用。"""
    try:
        gui = getattr(window, 'gui', None)
        if gui is None:
            getter = getattr(window, 'get_cookies', None)
            raw = getter() if callable(getter) else []
        else:
            raw = gui.get_cookies(window.uid) or []
    except Exception:
        return []
    return _filter_cookies(raw)


def _kill(process) -> None:
    """连同 Edge 的子进程一起收掉，别留下占着配置目录的残窗。"""
    if process is None or process.poll() is not None:
        return
    if os.name == 'nt':
        try:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                           capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            return
        except Exception:
            pass
    try:
        process.terminate()
    except Exception:
        pass


def launch(edge: str, port: int, profile: Path, position: tuple[int, int]) -> subprocess.Popen:
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        edge,
        f'--app={LOGIN_URL}',
        f'--remote-debugging-port={port}',
        #Edge113+默认拒绝非本源WS连接,CDP直连必须放开
        '--remote-allow-origins=*',
        f'--user-data-dir={profile}',
        # 登录窗口不碰用户自己那份 Edge 数据：独立配置目录，关掉同步与账号气泡，
        # 免得开窗先弹“正在同步你的浏览数据”挡住二维码。
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-sync',
        '--no-service-autorun',
        '--disable-background-networking',
        '--disable-features=msEdgeSidebarV2,msEdgeCollections,msEdgeWorkspaces,msEdgeSyncConsent,msImplicitSignin,msEdgeIdentityBubble',
        f'--window-size={WINDOW_SIZE[0]},{WINDOW_SIZE[1]}',
        f'--window-position={position[0]},{position[1]}',
        '--lang=zh-CN',
    ]
    creation_flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    return subprocess.Popen(args, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=creation_flags)


def _cdp_alive(port: int) -> bool:
    try:
        targets = douyin_cdp._http_json(port, '/json/list', timeout=2) or []
        return any(item.get('type') == 'page' for item in targets)
    except Exception:
        return False


def _close_cdp(port: int) -> None:
    #单靠process.terminate关不掉复用进程时,用Browser.close兜底关窗
    try:
        ws_url = douyin_cdp._browser_ws_url(port, timeout=2)
        if ws_url:
            with douyin_cdp.CDPSession(ws_url, timeout=2) as session:
                session.call('Browser.close', {}, timeout=2)
    except Exception:
        pass


def main(argv=None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if not args:
        return 2
    output = Path(args[0])
    edge = edge_path()
    if not edge:
        print('edge not found', flush=True)
        _write(output, {'ok': False, 'error': '没找到系统里的 Edge 浏览器，装好 Edge 再打开登录窗口。'})
        return 1

    port = _free_port()
    profile = output.parent / 'edge-profile' / output.stem
    print(f'launching edge {edge} port {port} profile {profile}', flush=True)
    try:
        process = launch(edge, port, profile, _window_position())
    except Exception as error:
        print(f'launch failed: {error}', flush=True)
        _write(output, {'ok': False, 'error': f'登录窗口打不开：{error}'})
        return 1

    started_at = time.time()
    deadline = started_at + TIMEOUT_SECONDS
    last_count = -1
    last_cdp_error = ''
    try:
        while time.time() < deadline:
            #Edge启动>5s且无page target才算真关窗,防单实例复用秒退误判
            if process.poll() is not None and (time.time() - started_at) > 5 and not _cdp_alive(port):
                print('edge exited before login', flush=True)
                _write(output, {'ok': False, 'error': '登录窗口已关闭，还没检测到登录。'})
                return 0
            try:
                cookies = _filter_cookies(douyin_cdp.get_cookies(port))
                last_cdp_error = ''
            except Exception as error:
                cookies = []
                err_text = str(error)
                if err_text != last_cdp_error:
                    print(f'cdp error: {err_text}', flush=True)
                    last_cdp_error = err_text
            if len(cookies) != last_count:
                print(f'cookies={len(cookies)}', flush=True)
                last_count = len(cookies)
            if any(cookie['name'] in LOGIN_COOKIES and len(cookie['value']) >= 10 for cookie in cookies):
                print('login cookie detected', flush=True)
                _write(output, {'ok': True, 'cookies': cookies})
                return 0
            time.sleep(1.0)
        print('login timeout', flush=True)
        _write(output, {'ok': False, 'error': '登录超时，请重新打开登录窗口。'})
        return 0
    finally:
        _close_cdp(port)
        _kill(process)


if __name__ == '__main__':
    sys.exit(main())
