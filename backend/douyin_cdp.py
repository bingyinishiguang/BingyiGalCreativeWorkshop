"""抖音登录窗口用的最小 CDP 客户端。

WebView2 的 CookieManager 在 pywebview 里连续同步读取会卡住 GUI，
这里改走 WebView2 自带的 DevTools 端口，用标准库读 Cookie 和注入标题栏。
"""

import base64
import itertools
import json
import os
import socket
import struct
import time
import urllib.request
from urllib.parse import urlparse


class CDPError(Exception):
    pass


def _http_json(port, path='/json/list', timeout=3):
    url = f'http://127.0.0.1:{port}{path}'
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.loads(response.read().decode('utf-8'))


def _pick_page(port, timeout=8):
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            targets = _http_json(port) or []
            pages = [item for item in targets if item.get('type') == 'page']
            douyin = [item for item in pages if 'douyin.com' in (item.get('url') or '')]
            chosen = (douyin or pages or targets)
            if chosen and chosen[0].get('webSocketDebuggerUrl'):
                return chosen[0]
            last_error = 'no page target'
        except Exception as error:
            last_error = str(error)
        time.sleep(0.5)
    raise CDPError(f'CDP target not ready: {last_error}')


class CDPSession:
    def __init__(self, ws_url, timeout=3):
        parsed = urlparse(ws_url)
        self.host = parsed.hostname or '127.0.0.1'
        self.port = parsed.port or 80
        self.path = parsed.path + (f'?{parsed.query}' if parsed.query else '')
        self.timeout = timeout
        self.sock = None
        self.seq = itertools.count(1)
        self.buffer = b''

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_args):
        self.close()

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        request = (
            f'GET {self.path} HTTP/1.1\r\n'
            f'Host: {self.host}:{self.port}\r\n'
            'Upgrade: websocket\r\n'
            'Connection: Upgrade\r\n'
            f'Sec-WebSocket-Key: {key}\r\n'
            'Sec-WebSocket-Version: 13\r\n'
            '\r\n'
        )
        self.sock.sendall(request.encode('ascii'))
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError('websocket handshake closed')
            head += chunk
            if len(head) > 65536:
                raise CDPError('websocket handshake too large')
        first, self.buffer = head.split(b'\r\n\r\n', 1)
        if b' 101 ' not in first.split(b'\r\n', 1)[0]:
            raise CDPError(f'websocket handshake failed: {first[:120]!r}')

    def _send_frame(self, payload, opcode=0x1):
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x80 | opcode])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack('!H', length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack('!Q', length))
        header.extend(mask)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _read_exact(self, count):
        while len(self.buffer) < count:
            chunk = self.sock.recv(max(4096, count - len(self.buffer)))
            if not chunk:
                raise CDPError('websocket closed')
            self.buffer += chunk
        value, self.buffer = self.buffer[:count], self.buffer[count:]
        return value

    def _read_frame(self):
        first, second = self._read_exact(2)
        fin = bool(first & 0x80)
        opcode = first & 0x0f
        masked = bool(second & 0x80)
        length = second & 0x7f
        if length == 126:
            length = struct.unpack('!H', self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack('!Q', self._read_exact(8))[0]
        mask = self._read_exact(4) if masked else b''
        payload = self._read_exact(length)
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return fin, opcode, payload

    def _recv_message(self):
        fragments = []
        while True:
            fin, opcode, payload = self._read_frame()
            if opcode == 0x8:
                raise CDPError('websocket closed by peer')
            if opcode == 0x9:
                self._send_frame(payload, opcode=0xA)
                continue
            if opcode == 0xA:
                continue
            fragments.append(payload)
            if fin:
                return b''.join(fragments)

    def call(self, method, params=None, timeout=None):
        request_id = next(self.seq)
        message = {'id': request_id, 'method': method}
        if params:
            message['params'] = params
        payload = json.dumps(message, ensure_ascii=False).encode('utf-8')
        old_timeout = self.sock.gettimeout()
        if timeout:
            self.sock.settimeout(timeout)
        try:
            self._send_frame(payload)
            while True:
                raw = self._recv_message()
                data = json.loads(raw.decode('utf-8'))
                if data.get('id') == request_id:
                    if 'error' in data:
                        raise CDPError(str(data['error']))
                    return data.get('result') or {}
        finally:
            if timeout:
                self.sock.settimeout(old_timeout)

    def close(self):
        if self.sock:
            try:
                self._send_frame(b'', opcode=0x8)
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None


def evaluate(port, expression, timeout=5, return_by_value=False):
    page = _pick_page(port)
    with CDPSession(page['webSocketDebuggerUrl'], timeout=timeout) as session:
        result = session.call('Runtime.evaluate', {
            'expression': expression,
            'returnByValue': return_by_value,
            'awaitPromise': False,
        }, timeout=timeout)
        if result.get('exceptionDetails'):
            raise CDPError(str(result['exceptionDetails']))
        value = result.get('result', {}).get('value')
        return value


def _browser_ws_url(port, timeout=3):
    #优先走browser级CDP,避免页面未就绪或跨域跳转时/json/list取不到target
    try:
        info = _http_json(port, '/json/version', timeout=timeout) or {}
        ws_url = info.get('webSocketDebuggerUrl')
        if isinstance(ws_url, str) and ws_url.startswith('ws://'):
            return ws_url
    except Exception:
        pass
    return ''


def get_cookies(port, timeout=5):
    #优先browser级ws取cookie,失败再回退page级ws
    ws_url = _browser_ws_url(port, timeout=min(timeout, 3))
    if ws_url:
        try:
            with CDPSession(ws_url, timeout=timeout) as session:
                for method in ('Storage.getCookies', 'Network.getAllCookies'):
                    try:
                        result = session.call(method, {}, timeout=timeout)
                        cookies = result.get('cookies') or []
                        if cookies:
                            return cookies
                    except CDPError:
                        continue
        except Exception:
            pass
    page = _pick_page(port)
    with CDPSession(page['webSocketDebuggerUrl'], timeout=timeout) as session:
        for method in ('Storage.getCookies', 'Network.getAllCookies'):
            try:
                result = session.call(method, {}, timeout=timeout)
                cookies = result.get('cookies') or []
                if cookies:
                    return cookies
            except CDPError:
                continue
        return []
