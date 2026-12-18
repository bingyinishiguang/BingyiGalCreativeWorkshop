"""抖音表情下载：登录态、列表、下载与图片代理。

协议层来自 Bro 本机已有的 `tool-douyin-emoji`（ABogus + curl_cffi）。
这个模块只做本工坊需要的部分：本地登录态、按账号拉最近表情、勾选下载到指定目录。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

from PIL import Image, ImageSequence

TTWID_URL = "https://ttwid.bytedance.com/ttwid/union/register/"
STICKER_URL = "https://www.douyin.com/aweme/v1/web/im/resource/list/aggregation"
PROFILE_URL = "https://www.douyin.com/aweme/v1/web/user/profile/self/"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/90.0.4430.212 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Referer": "https://www.douyin.com/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
PAGE_SIZE = 100
MAX_ITEMS = 500
# 登录窗口：超过这么久还没结果就当卡住，允许直接重开；后台等 15 分钟硬超时。
LOGIN_WINDOW_STALE_SECONDS = 90
LOGIN_WINDOW_TIMEOUT_SECONDS = 15 * 60
IMAGE_HOST_SUFFIXES = (
    ".douyin.com",
    ".douyinpic.com",
    ".douyinstatic.com",
    ".byteimg.com",
    ".iesdouyin.com",
)


def _ms_token() -> str:
    import random
    import string

    return "".join(random.choices(string.ascii_letters + string.digits, k=126)) + "=="


def _verify_fp() -> str:
    """生成 verifyFp / s_v_web_id，和原工具同一套格式。"""
    import random

    base = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    t = len(base)
    n = int(round(time.time() * 1000))
    base36 = ""
    while n > 0:
        rem = n % 36
        base36 = (str(rem) if rem < 10 else chr(ord("a") + rem - 10)) + base36
        n = int(n / 36)
    out = [""] * 36
    for index in (8, 13, 18, 23):
        out[index] = "_"
    out[14] = "4"
    for index in range(36):
        if not out[index]:
            value = int(random.random() * t)
            if index == 19:
                value = 3 & value | 8
            out[index] = base[value]
    return "verify_" + base36 + "_" + "".join(out)


def _signed_url(base: str, params: dict, method: str = "GET") -> str:
    from douyin_abogus import ABogus

    values = dict(params)
    values["msToken"] = ""
    signature = ABogus().get_value(values, method)
    return f"{base}?{urlencode(values)}&a_bogus={quote(signature, safe='')}"


def _cookie_dict(raw: str) -> dict:
    result = {}
    for part in raw.split(";"):
        part = part.strip()
        if "=" in part:
            key, value = part.split("=", 1)
            if key.strip():
                result[key.strip()] = value.strip()
    return result


def _safe_filename(value: str) -> str:
    text = re.sub(r"[^0-9A-Za-z_-]+", "", str(value or ""))
    return text[:80] or hashlib.sha1(str(value).encode("utf-8")).hexdigest()[:16]


class DouyinEmoji:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.session_file = self.root / "session.json"
        self.meta_file = self.root / "meta.json"
        self.cache_dir = self.root / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._items: list[dict] = []
        self._items_at = 0.0
        self._lock = threading.RLock()
        self._login_jobs: dict[str, dict] = {}

    def capability(self) -> dict:
        try:
            import curl_cffi  # noqa: F401
            import gmssl  # noqa: F401
        except Exception:
            return {"ok": False, "message": "下载组件没装好，重装一次应用再试。"}
        return {"ok": True, "message": ""}

    def _meta(self) -> dict:
        try:
            return json.loads(self.meta_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_meta(self, data: dict):
        self.meta_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def status(self) -> dict:
        capability = self.capability()
        has_session = self.session_file.is_file()
        meta = self._meta()
        return {
            "capability": capability,
            "hasSession": has_session,
            "loggedIn": bool(has_session and meta.get("nickname")),
            "nickname": meta.get("nickname") or "",
            "defaultFolder": str(self.default_folder()),
        }

    def default_folder(self) -> Path:
        return Path.home() / "Downloads" / "冰翼抖音表情"

    def _new_session(self, *, bootstrap: bool = True):
        from curl_cffi import requests

        session = requests.Session(impersonate="chrome124")
        session.headers.update(HEADERS)
        if bootstrap:
            self._bootstrap(session)
        return session

    def _bootstrap(self, session):
        payload = (
            '{"region":"cn","aid":1128,"needFid":false,"service":"www.douyin.com",'
            '"migrate_info":{"ticket":"","source":"node"},'
            '"cbUrlProtocol":"https","union":true}'
        )
        try:
            response = session.post(
                TTWID_URL,
                data=payload,
                headers={**HEADERS, "Content-Type": "application/json"},
                timeout=8,
            )
            ttwid = response.cookies.get("ttwid", "")
            if ttwid:
                session.cookies.set("ttwid", ttwid, domain=".douyin.com")
        except Exception:
            pass
        session.cookies.set("verifyFp", _verify_fp(), domain=".douyin.com")
        session.cookies.set("s_v_web_id", _verify_fp(), domain=".douyin.com")
        session.cookies.set("msToken", _ms_token(), domain=".douyin.com")

    def _load_session(self):
        if not self.session_file.is_file():
            raise ValueError("还没登录抖音：先在网页版登录，再把 Cookie 粘进来。")
        try:
            saved = json.loads(self.session_file.read_text(encoding="utf-8"))
        except Exception as error:
            raise ValueError("登录信息读不出来，请重新登录。") from error
        session = self._new_session(bootstrap=False)
        if isinstance(saved, list):
            for cookie in saved:
                name = str(cookie.get("name") or "").strip()
                if not name:
                    continue
                session.cookies.set(
                    name, cookie.get("value", ""),
                    # curl_cffi 不接受 domain=None；网页通过 JSON 回写的
                    # 主站 cookie 往往没有 Domain 字段，这里统一按 .douyin.com 恢复。
                    domain=str(cookie.get("domain") or "").strip() or ".douyin.com",
                    path=cookie.get("path") or "/",
                )
        elif isinstance(saved, dict):
            session.cookies.update(saved)
        else:
            raise ValueError("登录信息格式不对，请重新登录。")
        return session

    @staticmethod
    def _save_cookies(session) -> list[dict]:
        jar = getattr(session.cookies, "jar", None)
        if jar is not None:
            return [
                {"name": cookie.name, "value": cookie.value,
                 "domain": cookie.domain or "", "path": cookie.path or "/"}
                for cookie in jar
            ]
        return [{"name": name, "value": value, "domain": "", "path": "/"}
                for name, value in dict(session.cookies).items()]

    def _profile(self, session) -> dict:
        endpoint = _signed_url(PROFILE_URL, {"device_platform": "webapp", "aid": "6383"})
        response = session.get(endpoint, timeout=8)
        if response.status_code == 403:
            raise ValueError("抖音没认这次登录：Cookie 可能过期了，重新复制一次。")
        try:
            data = response.json()
        except Exception as error:
            raise ValueError("抖音没返回登录信息，Cookie 可能不完整，重新复制一次。") from error
        if data.get("status_code") != 0:
            raise ValueError("抖音登录已失效，请重新复制 Cookie。")
        user = data.get("user") or {}
        return {
            "nickname": str(user.get("nickname") or "").strip(),
            "uid": str(user.get("uid") or "").strip(),
        }

    def _clear_cache(self):
        for path in self.cache_dir.glob("*.img"):
            try:
                path.unlink()
            except OSError:
                pass

    def login_with_cookies(self, cookies) -> dict:
        """网页登录窗口拿到的 Cookie 列表：只留 douyin.com，再走普通登录校验。"""
        pairs = []
        for cookie in cookies or []:
            if not isinstance(cookie, dict):
                continue
            name = str(cookie.get('name') or '').strip()
            value = str(cookie.get('value') or '')
            domain = str(cookie.get('domain') or '').lower()
            if not name or not value or (domain and not domain.endswith('douyin.com')):
                continue
            pairs.append(f'{name}={value}')
        if not pairs:
            raise ValueError('登录窗口没拿到抖音 Cookie，请重试')
        return self.login('; '.join(pairs))

    def start_login_window(self) -> dict:
        """拉起独立登录窗口；主应用继续留在浏览器里。

        窗口是系统 Edge 的应用窗口（pywebview 的 WebView2 窗口在这台机器上会黑屏
        并卡成未响应）。上一次的窗口卡住（进程还活着、结果文件一直没出来）时不复用：
        直接掐掉重开，否则用户点几次都是同一扇打不开的窗。
        """
        with self._lock:
            for job_id, existing in list(self._login_jobs.items()):
                if existing['state'] != 'waiting':
                    continue
                if existing['process'].poll() is not None:
                    continue
                if time.time() - existing['startedAt'] < LOGIN_WINDOW_STALE_SECONDS:
                    return {'job': job_id, 'state': 'waiting'}
                self._kill_job(job_id, '上次的登录窗口卡住了，已关掉重开')
            job_id = uuid.uuid4().hex[:12]
            output = self.root / 'login-window' / f'{job_id}.json'
            output.parent.mkdir(parents=True, exist_ok=True)
            try:
                output.unlink()
            except OSError:
                pass
            helper = Path(__file__).with_name('douyin_login_window.py')
            if getattr(sys, 'frozen', False):
                command = [sys.executable, '--douyin-login-window', str(output)]
            else:
                command = [sys.executable, str(helper), str(output)]
            creation_flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
            # 登录窗口是独立进程；保留 stderr，窗口打不开或 WebView2 初始化失败时能查原因。
            log_path = output.parent / 'helper.log'
            log_handle = open(log_path, 'ab', buffering=0)
            log_handle.write(
                f'\n[{time.strftime("%Y-%m-%d %H:%M:%S")}] login job {job_id}\n'.encode('utf-8'))
            env = dict(os.environ, PYTHONUNBUFFERED='1')
            try:
                process = subprocess.Popen(
                    command, cwd=str(Path(__file__).parent), stdin=subprocess.DEVNULL,
                    stdout=log_handle, stderr=subprocess.STDOUT, env=env,
                    creationflags=creation_flags)
            finally:
                log_handle.close()
            self._login_jobs[job_id] = {
                'state': 'waiting', 'output': output, 'process': process,
                'startedAt': time.time(), 'message': '',
            }
            return {'job': job_id, 'state': 'waiting'}

    def _kill_job(self, job_id: str, message: str) -> None:
        """掐掉登录窗口子进程。调用方自己持锁。

        窗口进程自己会拉起 Edge，所以按进程树杀，不然会留下一扇占着配置目录的残窗。
        """
        job = self._login_jobs.get(job_id)
        if not job:
            return
        process = job['process']
        killed = False
        if os.name == 'nt':
            try:
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                               capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                killed = True
            except Exception:
                killed = False
        if not killed:
            try:
                process.terminate()
            except Exception:
                pass
        job['state'] = 'closed'
        job['message'] = message

    def _complete_login(self, job: dict, cookies) -> None:
        """窗口拿到 Cookie 之后的校验放后台跑。

        这一步要连抖音（最多几次 8 秒超时），放在 status 请求里同步做，
        前端一秒一次的轮询会一起堵住，看着就是“卡住”。
        """
        try:
            self.login_with_cookies(cookies)
        except ValueError as error:
            state, message = 'error', str(error)
        except Exception as error:
            state, message = 'error', f'登录校验没走通：{error or type(error).__name__}'
        else:
            state, message = 'ok', ''
        with self._lock:
            job['state'] = state
            job['message'] = message

    def cancel_login_window(self, job_id: str) -> dict:
        with self._lock:
            job = self._login_jobs.get(str(job_id or ''))
            if not job:
                return {'state': 'closed', 'message': '登录窗口已经不在', 'loggedIn': False}
            if job['state'] == 'waiting':
                self._kill_job(str(job_id), '已关掉登录窗口')
            return {'state': job['state'], 'message': job['message'], 'loggedIn': False}

    def login_window_status(self, job_id: str) -> dict:
        with self._lock:
            job = self._login_jobs.get(str(job_id or ''))
            if not job:
                raise ValueError('登录窗口任务不存在，请重新打开')
            if job['state'] in ('ok', 'error', 'closed'):
                return {'state': job['state'], 'message': job['message'],
                        'loggedIn': job['state'] == 'ok', 'nickname': self._meta().get('nickname') or ''}
            if job['state'] == 'verifying':
                return {'state': 'verifying', 'message': '正在核对登录', 'loggedIn': False, 'nickname': ''}
            output = job['output']
            if output.is_file():
                try:
                    result = json.loads(output.read_text(encoding='utf-8'))
                except Exception:
                    result = {'ok': False, 'error': '登录窗口返回的数据读不出来，请重试'}
                try:
                    output.unlink()
                except OSError:
                    pass
                if result.get('ok'):
                    job['state'] = 'verifying'
                    job['message'] = '正在核对登录'
                    threading.Thread(target=self._complete_login, args=(job, result.get('cookies')),
                                     name='bgcw-douyin-verify', daemon=True).start()
                    return {'state': 'verifying', 'message': job['message'],
                            'loggedIn': False, 'nickname': ''}
                job['state'] = 'error'
                job['message'] = str(result.get('error') or '登录窗口没能完成登录')
                return {'state': 'error', 'message': job['message'], 'loggedIn': False, 'nickname': ''}
            if job['process'].poll() is not None:
                job['state'] = 'closed'
                job['message'] = '登录窗口已关闭，还没检测到登录'
                return {'state': 'closed', 'message': job['message'], 'loggedIn': False, 'nickname': ''}
            if time.time() - job['startedAt'] > LOGIN_WINDOW_TIMEOUT_SECONDS:
                job['state'] = 'error'
                job['message'] = '登录等待超时，请重新打开登录窗口'
                self._kill_job(str(job_id), job['message'])
                job['state'] = 'error'
                return {'state': 'error', 'message': job['message'], 'loggedIn': False, 'nickname': ''}
            waited = int(time.time() - job['startedAt'])
            return {'state': 'waiting', 'message': '请在弹出的登录窗口里扫码或登录',
                    'waited': waited, 'loggedIn': False, 'nickname': ''}

    def login(self, raw_cookie: str) -> dict:
        raw_cookie = str(raw_cookie or "").strip()
        if not raw_cookie:
            raise ValueError("还差 Cookie：登录抖音网页后，把请求头里的整段 Cookie 粘进来。")
        if len(raw_cookie) > 20_000:
            raise ValueError("Cookie 太长了，只复制请求头里的 Cookie 这一段。")
        cookies = _cookie_dict(raw_cookie)
        if not cookies:
            raise ValueError("这段不是 Cookie：要 key=value; key2=value2 这种格式。")
        session = self._new_session()
        session.cookies.update(cookies)
        profile = self._profile(session)
        self.session_file.write_text(
            json.dumps(self._save_cookies(session), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._save_meta({
            "nickname": profile.get("nickname") or "抖音账号",
            "uid": profile.get("uid") or "",
            "savedAt": int(time.time()),
        })
        with self._lock:
            self._items = []
            self._items_at = 0
        self._clear_cache()
        return {"ok": True, **self.status()}

    def logout(self) -> dict:
        for path in (self.session_file, self.meta_file):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        self._clear_cache()
        with self._lock:
            self._items = []
            self._items_at = 0
        return {"ok": True, **self.status()}

    def _fetch_page(self, session, cursor: int) -> dict:
        params = {
            "device_platform": "webapp",
            "aid": "1128",
            "channel": "channel_pc_web",
            "scenes": "CUSTOM_STICKER_PAGE",
            "custom_cursor": str(cursor),
            "custom_page_size": str(PAGE_SIZE),
            "version_code": "170400",
            "version_name": "17.4.0",
            "cookie_enabled": "true",
            "screen_width": "1536",
            "screen_height": "864",
            "browser_language": "zh-CN",
            "browser_platform": "Win32",
            "browser_name": "Chrome",
            "browser_version": "90.0.4430.212",
            "browser_online": "true",
            "engine_name": "Blink",
            "engine_version": "90.0.4430.212",
            "os_name": "Windows",
            "os_version": "10",
            "cpu_core_num": "12",
            "device_memory": "8",
            "platform": "PC",
        }
        endpoint = _signed_url(STICKER_URL, params)
        response = session.get(endpoint, timeout=15)
        if response.status_code == 403:
            raise ValueError("抖音拒绝了这次请求：先确认网页还能打开，再重新登录。")
        if response.status_code != 200:
            raise ValueError(f"抖音接口返回 {response.status_code}，稍后再试。")
        try:
            data = response.json()
        except Exception as error:
            raise ValueError("抖音返回的内容看不懂，稍后再试。") from error
        if data.get("status_code") not in (0, None):
            raise ValueError("抖音列表没拉下来：登录可能过期了，重新复制一次 Cookie。")
        return data.get("custom_sticker_page_list") or {}

    def fetch(self) -> dict:
        session = self._load_session()
        self._profile(session)
        items = []
        cursor = 0
        seen = set()
        has_more = True
        while has_more and len(items) < MAX_ITEMS:
            page = self._fetch_page(session, cursor)
            for resource in page.get("resources") or []:
                for sticker in resource.get("stickers") or []:
                    info = sticker.get("animate_url") or sticker.get("static_url") or {}
                    urls = info.get("url_list") or []
                    if not urls:
                        continue
                    best = urls[0]
                    for url in urls:
                        if "origin" in str(url).lower():
                            best = url
                            break
                    item_id = _safe_filename(sticker.get("id_str") or sticker.get("id") or "")
                    if item_id in seen:
                        continue
                    seen.add(item_id)
                    items.append({
                        "id": item_id,
                        "url": best,
                        "proxyUrl": "/api/douyin-emoji/image?url=" + quote(best, safe=""),
                    })
            has_more = bool(page.get("has_more"))
            next_cursor = page.get("next_cursor", cursor)
            if not has_more or next_cursor == cursor:
                break
            cursor = next_cursor
        with self._lock:
            self._items = items
            self._items_at = time.time()
        return {
            "items": items,
            "count": len(items),
            "limited": len(items) >= 75,
            "note": "只显示最近 79 张，更早的不会出现。",
        }

    def _resolve_ids(self, ids) -> list[dict]:
        with self._lock:
            cached = list(self._items)
        if not cached or (time.time() - self._items_at) > 600:
            cached = self.fetch()["items"]
        wanted = [str(item) for item in (ids or []) if str(item).strip()]
        if not wanted:
            return cached
        allowed = {item["id"]: item for item in cached}
        missing = [item for item in wanted if item not in allowed]
        if missing:
            raise ValueError("有表情已经不在列表里了，刷新一下再下。")
        return [allowed[item] for item in wanted]

    def download(self, ids, destination: str = "") -> dict:
        items = self._resolve_ids(ids)
        if not items:
            raise ValueError("没有可下载的表情，先拉一次列表。")
        folder = Path(str(destination or "").strip() or self.default_folder()).expanduser()
        if folder.exists() and not folder.is_dir():
            raise ValueError("保存位置是个文件，换一个文件夹。")
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ValueError("这个文件夹写不进去，换一个位置试试。") from error
        results, failures = [], []

        def work(item):
            data, ext = self._download_one(item["url"])
            name = f"sticker_{item['id']}.{ext}"
            path = folder / name
            path.write_bytes(data)
            return {"id": item["id"], "file": name, "bytes": len(data), "path": str(path)}

        with ThreadPoolExecutor(max_workers=min(15, max(1, len(items)))) as pool:
            futures = {pool.submit(work, item): item for item in items}
            for future in as_completed(futures):
                item = futures[future]
                try:
                    results.append(future.result())
                except Exception as error:
                    failures.append({"id": item["id"], "message": str(error)})

        results.sort(key=lambda item: item["id"])
        try:
            (folder / "manifest.json").write_text(
                json.dumps({"folder": str(folder), "files": results, "failed": failures},
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            # 清单只是附带记录；图片已经落盘，不能让一次清单写入失败把整次下载判成失败。
            pass
        if not results:
            raise ValueError("一张都没下下来：网络或 CDN 暂时不通，稍后重试。")
        return {
            "ok": True,
            "folder": str(folder),
            "count": len(results),
            "failed": failures,
            "files": results,
        }

    def _download_one(self, url: str) -> tuple[bytes, str]:
        from curl_cffi import requests

        last_error = None
        for _ in range(3):
            try:
                response = requests.get(
                    url, timeout=15, impersonate="chrome124",
                    headers={**HEADERS, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"},
                )
                response.raise_for_status()
                return self._convert(response.content)
            except Exception as error:
                last_error = error
                time.sleep(0.4)
        raise ValueError(f"下载失败：{last_error}")

    @staticmethod
    def _convert(content: bytes) -> tuple[bytes, str]:
        ext = {
            "image/gif": "gif",
            "image/png": "png",
            "image/jpeg": "jpg",
            "image/webp": "webp",
        }.get(DouyinEmoji.image_type(content), "webp")
        try:
            image = Image.open(io.BytesIO(content))
            if getattr(image, "is_animated", False):
                frames, durations = [], []
                for frame in ImageSequence.Iterator(image):
                    rgba = frame.convert("RGBA")
                    alpha = rgba.getchannel("A")
                    mask = Image.eval(alpha, lambda value: 255 if value <= 128 else 0)
                    paletted = rgba.convert("RGB").convert(
                        "P", palette=Image.ADAPTIVE, colors=255
                    )
                    paletted.paste(255, mask)
                    frames.append(paletted)
                    durations.append(frame.info.get("duration", 100))
                out = io.BytesIO()
                frames[0].save(
                    out, format="GIF", save_all=True, append_images=frames[1:],
                    duration=durations, loop=0, transparency=255, disposal=2, optimize=True,
                )
                return out.getvalue(), "gif"
        except Exception:
            pass
        return content, ext

    def image(self, url: str) -> bytes:
        url = str(url or "").strip()
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("图片地址不对。")
        host = parsed.hostname or ""
        if not any(host == suffix.lstrip(".") or host.endswith(suffix) for suffix in IMAGE_HOST_SUFFIXES):
            raise ValueError("不支持的图片来源。")
        key = hashlib.sha1(url.encode("utf-8")).hexdigest()
        cache = self.cache_dir / (key + ".img")
        if cache.is_file():
            return cache.read_bytes()
        from curl_cffi import requests

        response = requests.get(
            url, timeout=15, impersonate="chrome124",
            headers={**HEADERS, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"},
        )
        response.raise_for_status()
        content = response.content
        if len(content) > 12 * 1024 * 1024:
            raise ValueError("这张图太大了，超过 12 MB。")
        try:
            cache.write_bytes(content)
        except OSError:
            # 预览缓存写不进去也不该挡住这次预览。
            pass
        return content

    @staticmethod
    def image_type(content: bytes) -> str:
        if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
            return "image/gif"
        if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            return "image/webp"
        if content.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if content.startswith(b"\x89PNG"):
            return "image/png"
        return "application/octet-stream"

    def open_folder(self, folder: str) -> dict:
        path = Path(str(folder or "").strip() or self.default_folder()).expanduser()
        if not path.is_dir():
            raise ValueError("文件夹还不存在，先下载一次。")
        if os.name == "nt":
            os.startfile(str(path))
        return {"ok": True, "folder": str(path)}

    def open_login(self) -> dict:
        import webbrowser

        webbrowser.open("https://www.douyin.com/")
        return {"ok": True}
