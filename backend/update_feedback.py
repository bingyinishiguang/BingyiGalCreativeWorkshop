"""M7 联网客户端：启动更新 + 反馈发送。

更新检查默认走冰翼自己的服务器（DEFAULT_UPDATE_URL），只 GET 一个
latest.json，跟本地版本比大小。服务器确认有新版、且 mandatory=true 时，
客户端会下载安装包、校验 size/sha256、再启动安装程序；断网/清单拿不到
仍然放行，不能把离线用户锁死。

数据范围（提案，未定）：只发匿名使用计数，不发内容、文件名、文本、音频。
同意文案也没定——不要在这里编文案：CONSENT_TEXT 留空，status() 里
consentPending=True，等欧尼拍板数据范围和文案后再填。

两条铁律：
- 更新：只有服务器明确返回新版才强制；下载失败可重试/退出，不给跳过；
  离线/挂了/JSON 坏了静默放行，别弹错、别卡启动。
- 反馈发送：失败了就静默放过（离线也不报错），计数留着下次再发，不丢也不刷屏。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from rough_cut import atomic_json

# TODO(待欧尼定): 反馈同意文案。数据范围和文案都要他拍板，在那之前这里保持 None，
# status() 会把 consentPending=True 告诉前端（设置页以后在这里挂文案）。
CONSENT_TEXT = None

# 更新检查默认走冰翼自己的服务器（VPS 上 server/ 提供 latest.json）。
# 只读版本信息，不碰 GitHub 或第三方接口；换地址时用 POST /api/feedback/settings
# 写 updateUrl，不用改代码。
DEFAULT_UPDATE_URL = "https://xiaoyispace.top/bgcw/latest.json"

FEEDBACK_ENABLED_DEFAULT = True  # 2026-11-11 他定的：反馈默认开启
MAX_EVENT_NAME = 64
MAX_EVENT_TYPES = 64
MAX_BODY_BYTES = 65536
TIMEOUT_SECONDS = 10
DOWNLOAD_TIMEOUT_SECONDS = 30
DOWNLOAD_CHUNK_BYTES = 262144
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

# 反馈只发这三项：应用版本 + 匿名使用计数 + 发送时间。
# 绝不发内容、文件名、文本、音频——这是提案范围，未定之前不加字段。
FEEDBACK_PAYLOAD_KEYS = ("appVersion", "counts", "sentAt")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _version_tuple(value):
    """'1.10.2' -> (1, 10, 2)；空/非法 -> (0,)。非数字后缀只取前面的数字。"""
    parts = []
    for segment in str(value or "").strip().split("."):
        digits = ""
        for char in segment:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts) if parts else (0,)


def compare_versions(local, remote):
    """版本号比大小：-1 本地旧 / 0 一样 / 1 本地新。'1.0' 和 '1.0.0' 算一样。"""
    left = _version_tuple(local)
    right = _version_tuple(remote)
    width = max(len(left), len(right))
    left += (0,) * (width - len(left))
    right += (0,) * (width - len(right))
    if left < right:
        return -1
    if left > right:
        return 1
    return 0


def _http_url(value):
    """只接受 http/https 绝对地址；其它协议/空串回 None。"""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    parsed = urllib.parse.urlparse(value)
    return value if parsed.scheme in ("http", "https") and parsed.netloc else None


def parse_latest(data):
    """校验 latest.json 的形状：必须是 dict，version 必须是非空字符串。

    新版字段（size/sha256/mandatory/minVersion/mirrors）都做宽松解析：
    老清单没有这些字段也能读；真正下载时再要求 sha256。
    """
    if not isinstance(data, dict):
        raise ValueError("latest.json 不是 JSON 对象")
    version = data.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("latest.json 里没有 version")
    size = data.get("size")
    if isinstance(size, bool) or not isinstance(size, (int, float)) or size <= 0:
        size = None
    else:
        size = int(size)
    sha256 = data.get("sha256")
    sha256 = sha256.strip().lower() if isinstance(sha256, str) and SHA256_RE.match(sha256.strip()) else None
    min_version = data.get("minVersion")
    min_version = min_version.strip() if isinstance(min_version, str) and min_version.strip() else None
    mirrors = []
    for mirror in data.get("mirrors") or []:
        url = _http_url(mirror)
        if url and url not in mirrors:
            mirrors.append(url)
    return {
        "version": version.strip(),
        "url": _http_url(data.get("url")),
        "notes": data.get("notes").strip() if isinstance(data.get("notes"), str) else "",
        "size": size,
        "sha256": sha256,
        "mandatory": bool(data.get("mandatory")),
        "minVersion": min_version,
        "mirrors": mirrors[:5],
    }


def fetch_latest(url, timeout=TIMEOUT_SECONDS, attempts=2):
    """GET latest.json，返回 parse 过的 dict。

    服务器在国外，偶尔 TLS 握手就超时，所以网络层失败重试一次；
    404、JSON 坏了这类重试也没用，直接抛。
    """
    last_error = None
    for _ in range(max(1, attempts)):
        try:
            return _fetch_latest_once(url, timeout)
        except ValueError as error:
            last_error = error
            cause = error.__cause__
            transient = isinstance(cause, urllib.error.URLError) and not isinstance(cause, urllib.error.HTTPError)
            if not transient:
                raise
    raise last_error


def _fetch_latest_once(url, timeout=TIMEOUT_SECONDS):
    request = urllib.request.Request(url, headers={"User-Agent": "BingyiGalCreativeWorkshop"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise ValueError(f"latest.json 返回 HTTP {response.status}")
            body = response.read(MAX_BODY_BYTES + 1)
    except urllib.error.HTTPError as error:
        # 404 是最常见的情况：服务器还没放 latest.json；别把英文 Not Found 丢给用户。
        if error.code == 404:
            raise ValueError("服务器上还没有版本文件（404）") from error
        raise ValueError(f"latest.json 返回 HTTP {error.code}") from error
    except urllib.error.URLError as error:
        raise ValueError(f"更新地址连不上：{error.reason}") from error
    if len(body) > MAX_BODY_BYTES:
        raise ValueError("latest.json 太大")
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise ValueError("latest.json 不是合法 JSON") from error
    return parse_latest(data)


def check_update(local_version, url, fetch=fetch_latest):
    """查一次更新，永不抛错。失败/未配置都回 available=False + error 原因。"""
    result = {
        "available": False,
        "localVersion": str(local_version or ""),
        "remoteVersion": None,
        "url": None,
        "notes": "",
        "size": None,
        "sha256": None,
        "mandatory": False,
        "minVersion": None,
        "mirrors": [],
        "checkedAt": _now(),
        "error": None,
    }
    if not url or not str(url).strip():
        result["error"] = "not_configured"  # 地址为空时才到这，默认已指向自己的服务器
        return result
    try:
        latest = fetch(str(url).strip())
    except Exception as error:  # 离线、挂了、JSON 坏了：静默失败，不弹错
        result["error"] = str(error)[:200]
        return result
    result["remoteVersion"] = latest["version"]
    result["url"] = latest.get("url")
    result["notes"] = latest.get("notes") or ""
    result["size"] = latest.get("size")
    result["sha256"] = latest.get("sha256")
    result["minVersion"] = latest.get("minVersion")
    result["mirrors"] = list(latest.get("mirrors") or [])
    result["available"] = compare_versions(local_version, latest["version"]) < 0
    # 清单自己标 mandatory，或本地低于最低可运行版本，都按强制更新处理。
    result["mandatory"] = bool(latest.get("mandatory") or (
        latest.get("minVersion") and compare_versions(local_version, latest["minVersion"]) < 0))
    return result


class UpdateDownloader:
    """下载最新安装包、校验后启动；状态放内存，服务重启就重来。

    只认 tracker.lastUpdateCheck 里的 URL，不接前端传地址；只允许 http/https，
    文件名由版本号生成，避免路径穿越。主安装包限定 2GB 上限，GB 级组件不走这里。
    """

    MAX_BYTES = 2 * 1024 * 1024 * 1024

    def __init__(self, root, tracker):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.tracker = tracker
        self.lock = threading.Lock()
        self._thread = None
        self._state = self._idle()

    @staticmethod
    def _idle():
        return {
            "state": "idle", "version": None, "fileName": None, "url": None,
            "downloaded": 0, "total": None, "percent": 0,
            "error": None, "startedAt": None, "finishedAt": None,
        }

    def status(self):
        with self.lock:
            return dict(self._state)

    def _set(self, **fields):
        with self.lock:
            self._state.update(fields)

    def _fail(self, message):
        self._set(state="error", error=str(message)[:300], finishedAt=_now())

    def start(self):
        with self.lock:
            if self._state["state"] in ("downloading", "verifying", "ready", "installing"):
                return dict(self._state)
            last = self.tracker.state.get("lastUpdateCheck")
            if not isinstance(last, dict) or not last.get("available"):
                return {**self._state, "state": "error", "error": "没有可用的新版信息"}
            url = _http_url(last.get("url"))
            if not url:
                return {**self._state, "state": "error", "error": "清单没有给出下载地址"}
            sha256 = last.get("sha256")
            if not isinstance(sha256, str) or not SHA256_RE.match(sha256):
                return {**self._state, "state": "error", "error": "清单缺少 sha256，不能下载"}
            size = last.get("size")
            if size and int(size) > self.MAX_BYTES:
                return {**self._state, "state": "error", "error": "安装包超过 2GB，不能在这里更新"}
            candidates = []
            for item in [url, *(last.get("mirrors") or [])]:
                candidate = _http_url(item)
                if candidate and candidate not in candidates:
                    candidates.append(candidate)
            version = str(last.get("remoteVersion") or "unknown")
            safe = re.sub(r"[^0-9A-Za-z._-]", "_", version)[:64] or "unknown"
            name = f"BGCW-{safe}-setup.exe"
            self._state = {
                **self._idle(),
                "state": "downloading", "version": version, "fileName": name,
                "total": int(size) if size else None, "startedAt": _now(),
            }
            self._thread = threading.Thread(target=self._run, args=(candidates, name, sha256, size), daemon=True)
            self._thread.start()
            return dict(self._state)

    def _download(self, url, target, expected_size=None):
        part = target.with_name(target.name + ".part")
        existing = part.stat().st_size if part.is_file() else 0
        headers = {"User-Agent": "BingyiGalCreativeWorkshop"}
        if existing:
            headers["Range"] = f"bytes={existing}-"
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
            if response.status not in (200, 206):
                raise ValueError(f"下载返回 HTTP {response.status}")
            if response.status == 206 and existing:
                total = None
                content_range = response.headers.get("Content-Range") or ""
                if "/" in content_range:
                    suffix = content_range.rsplit("/", 1)[-1].strip()
                    if suffix.isdigit():
                        total = int(suffix)
                mode, downloaded = "ab", existing
            else:
                mode, downloaded = "wb", 0
                length = response.headers.get("Content-Length")
                total = int(length) if length and length.isdigit() else None
            if expected_size and total and total != int(expected_size):
                raise ValueError("下载文件大小和清单不一致")
            with part.open(mode) as output:
                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    output.write(chunk)
                    downloaded += len(chunk)
                    if downloaded > self.MAX_BYTES:
                        raise ValueError("安装包超过 2GB，已停止下载")
                    self._set(downloaded=downloaded, total=total,
                              percent=round(downloaded / total * 100, 1) if total else 0)
        if expected_size and part.stat().st_size != int(expected_size):
            raise ValueError("下载文件大小和清单不一致")
        os.replace(part, target)
        return target

    def _verify(self, target, expected_sha):
        self._set(state="verifying", percent=100)
        hasher = hashlib.sha256()
        with target.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
        if hasher.hexdigest() != expected_sha.lower():
            try:
                target.unlink()
            except OSError:
                pass
            raise ValueError("安装包 sha256 校验失败，文件已删除")

    def _run(self, candidates, name, sha256, size):
        target = self.root / name
        last_error = None
        for url in candidates:
            try:
                self._set(url=url, error=None)
                self._download(url, target, expected_size=size)
                self._verify(target, sha256)
                self._set(state="ready", url=url, downloaded=target.stat().st_size,
                          total=target.stat().st_size, percent=100, finishedAt=_now())
                return
            except urllib.error.HTTPError as error:
                last_error = ValueError(
                    "下载地址返回 404，安装包还没上传" if error.code == 404
                    else f"下载地址返回 HTTP {error.code}")
                part = target.with_name(target.name + ".part")
                try:
                    if part.is_file():
                        part.unlink()
                except OSError:
                    pass
            except Exception as error:
                last_error = error
                part = target.with_name(target.name + ".part")
                try:
                    if part.is_file():
                        part.unlink()
                except OSError:
                    pass
        self._fail(last_error or "下载失败")

    def install(self, opener=None):
        with self.lock:
            if self._state["state"] != "ready":
                return {"installed": False, "reason": "not_ready", "state": dict(self._state)}
            target = self.root / self._state["fileName"]
        if not target.is_file():
            self._fail("安装包不在了，请重新下载")
            return {"installed": False, "reason": "missing"}
        self._set(state="installing")
        try:
            if opener:
                opener(str(target))
            elif os.name == "nt":
                os.startfile(str(target))  # type: ignore[attr-defined]
            else:
                subprocess.Popen([str(target)])
        except Exception as error:
            self._fail(f"启动安装程序失败：{error}")
            return {"installed": False, "reason": "error", "error": str(error)[:200]}
        self._set(state="installed", finishedAt=_now())
        return {"installed": True, "fileName": target.name}


def post_json(url, payload, timeout=TIMEOUT_SECONDS):
    """POST 一个 JSON，2xx 算成功，否则抛错（由 flush 接住）。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8",
                 "User-Agent": "BingyiGalCreativeWorkshop"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if not 200 <= response.status < 300:
                raise ValueError(f"反馈接口返回 HTTP {response.status}")
    except urllib.error.URLError as error:
        raise ValueError(f"反馈地址连不上：{error.reason}") from error
    return True


class FeedbackTracker:
    """更新 + 反馈的状态存在数据目录的 update-feedback.json 里。

    读写模式复用 settings.json 那套：atomic_json（临时文件 + os.replace），
    坏文件改名备份后回默认值，不让一次写坏拖垮启动。
    """

    def __init__(self, root, app_version):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.file = self.root / "update-feedback.json"
        self.app_version = str(app_version or "0.0.0")
        self.state = self._load()
        self.downloader = UpdateDownloader(self.root / "downloads", self)

    def _defaults(self):
        return {
            "feedbackEnabled": FEEDBACK_ENABLED_DEFAULT,
            "updateUrl": DEFAULT_UPDATE_URL,  # 默认查冰翼自己的服务器
            "feedbackUrl": "",  # 反馈地址还没定，定了再填
            "counts": {},
            "lastUpdateCheck": None,
            "lastFeedbackSentAt": None,
        }

    def _load(self):
        if not self.file.is_file():
            return self._defaults()
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("反馈状态文件格式不正确")
        except Exception:
            try:
                backup = self.file.with_name(
                    f"{self.file.name}.broken-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
                os.replace(self.file, backup)
            except OSError:
                pass
            return self._defaults()
        defaults = self._defaults()
        counts = data.get("counts")
        update_url = data.get("updateUrl")
        return {
            "feedbackEnabled": bool(data.get("feedbackEnabled", defaults["feedbackEnabled"])),
            # 老状态文件里 updateUrl 是空串（当时服务器还没接线）；空就回默认服务器，
            # 不然已经装好的客户端永远查不到更新。
            "updateUrl": update_url.strip() if isinstance(update_url, str) and update_url.strip()
            else defaults["updateUrl"],
            "feedbackUrl": data.get("feedbackUrl") if isinstance(data.get("feedbackUrl"), str) else "",
            "counts": {str(k): int(v) for k, v in counts.items()}
            if isinstance(counts, dict) else {},
            "lastUpdateCheck": data.get("lastUpdateCheck"),
            "lastFeedbackSentAt": data.get("lastFeedbackSentAt"),
        }

    def _save(self):
        atomic_json(self.file, self.state)

    def record(self, event):
        """记一次匿名使用计数。event 是事件名（如 'export'），不是内容。"""
        if not isinstance(event, str) or not event.strip():
            raise ValueError("事件名不能为空")
        name = event.strip()[:MAX_EVENT_NAME]
        counts = self.state["counts"]
        if name not in counts and len(counts) >= MAX_EVENT_TYPES:
            return dict(counts)
        counts[name] = int(counts.get(name, 0)) + 1
        self._save()
        return dict(counts)

    def set_enabled(self, enabled):
        self.state["feedbackEnabled"] = bool(enabled)
        self._save()
        return self.status()

    def set_urls(self, update_url=None, feedback_url=None):
        """VPS 接线时填地址用（今晚不填，等他定）。"""
        if update_url is not None:
            self.state["updateUrl"] = str(update_url).strip()
        if feedback_url is not None:
            self.state["feedbackUrl"] = str(feedback_url).strip()
        self._save()
        return self.status()

    def check(self, fetch=None):
        """查一次更新并记下结果，永不抛错。"""
        result = check_update(self.app_version, self.state["updateUrl"],
                              fetch=fetch or fetch_latest)
        self.state["lastUpdateCheck"] = result
        self._save()
        return result

    def open_download(self, opener=None):
        """打开上次检查结果里的新版下载页。

        只认上一次检查真实拿到、且判定有新版的 url；不从前端随手传一个地址，
        免得把“打开网页”变成任意 URL 启动器。没有新版、没配 url 就回 no_url。
        """
        last = self.state.get("lastUpdateCheck")
        if not isinstance(last, dict) or not last.get("available"):
            return {"opened": False, "reason": "no_update"}
        url = last.get("url")
        if not isinstance(url, str) or not url.strip():
            return {"opened": False, "reason": "no_url"}
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {"opened": False, "reason": "bad_url"}
        (opener or webbrowser.open)(url.strip())
        return {"opened": True, "url": url.strip()}

    def flush(self, send=post_json):
        """把攒着的计数发出去。成功就清掉，失败就留着下次再发，永不抛错。"""
        if not self.state["feedbackEnabled"]:
            return {"sent": False, "reason": "disabled"}
        counts = dict(self.state["counts"])
        if not counts:
            return {"sent": False, "reason": "empty"}
        url = self.state["feedbackUrl"]
        if not url:
            return {"sent": False, "reason": "not_configured"}  # VPS 端还没接线
        payload = {"appVersion": self.app_version, "counts": counts, "sentAt": _now()}
        try:
            send(url, payload)
        except Exception as error:  # 离线/挂了：计数留着，不丢也不刷屏
            return {"sent": False, "reason": "error", "error": str(error)[:200]}
        self.state["counts"] = {}
        self.state["lastFeedbackSentAt"] = payload["sentAt"]
        self._save()
        return {"sent": True, "sentCounts": counts}

    def status(self):
        """给前端/设置页看的状态：地址配没配、同意文案待定、攒了多少计数。"""
        return {
            "localVersion": self.app_version,
            "updateUrlConfigured": bool(self.state["updateUrl"]),
            "feedbackUrlConfigured": bool(self.state["feedbackUrl"]),
            "lastUpdateCheck": self.state["lastUpdateCheck"],
            "download": self.downloader.status(),
            "feedback": {
                "enabled": bool(self.state["feedbackEnabled"]),
                "consentPending": CONSENT_TEXT is None,  # True = 文案待定，别当成已同意来展示
                "consentText": CONSENT_TEXT,
                "pendingCounts": dict(self.state["counts"]),
                "lastSentAt": self.state["lastFeedbackSentAt"],
            },
        }
