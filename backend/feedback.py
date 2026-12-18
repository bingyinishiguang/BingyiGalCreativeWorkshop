"""意见反馈：用户写的问题和建议落到数据目录，配了地址就再发一份。

本地永远先写盘，网络只是顺带——离线、服务器挂了、地址没配都算提交成功，
不能让用户写一长段话之后因为网断了白写。

存两处，都在 数据目录/反馈/：
- `反馈-20261205-113045-a1b2.txt`：一条一个文件，打开就能读
- `feedback.jsonl`：一行一条，方便以后批量看
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

import app_paths

KINDS = {"bug": "出了问题", "idea": "提个建议"}
MAX_TEXT = 2000
MIN_TEXT = 4
MAX_CONTACT = 80
MAX_ENV_VALUE = 120
ENV_KEYS = ("version", "system", "page", "screen")
DIR_NAME = "反馈"
INDEX_NAME = "feedback.jsonl"
OUTBOX_NAME = "待发.jsonl"
MIN_GAP_SECONDS = 3

# 手写反馈的上传地址。和匿名计数分开：counts 走 feedbackUrl，这里走 noteFeedbackUrl，
# 免得填了一个地址顺手把使用计数也发出去。
NOTE_URL_KEY = "noteFeedbackUrl"
DEFAULT_NOTE_URL = "https://xiaoyispace.top/bgcw/feedback"

_lock = threading.Lock()
_outbox_lock = threading.Lock()
_retry_lock = threading.Lock()
_last_at = 0.0
_retrying = False


def _now():
    return datetime.now()


def directory() -> Path:
    path = app_paths.resolve_data_dir() / DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _clean(value, limit):
    """去掉首尾空白和控制字符，超长截断。"""
    if not isinstance(value, str):
        return ""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value).strip()
    return text[:limit]


def _clean_env(env):
    if not isinstance(env, dict):
        return {}
    out = {}
    for key in ENV_KEYS:
        value = _clean(env.get(key), MAX_ENV_VALUE)
        if value:
            out[key] = value
    return out


def validate(payload):
    """校验一条反馈，返回规整后的 dict；不合格抛 ValueError（中文原因）。"""
    if not isinstance(payload, dict):
        raise ValueError("反馈内容格式不对")
    kind = str(payload.get("kind") or "").strip()
    if kind not in KINDS:
        raise ValueError("先选是出了问题还是提建议")
    text = _clean(payload.get("text"), MAX_TEXT + 1)
    if len(text) < MIN_TEXT:
        raise ValueError(f"写详细点，至少{MIN_TEXT}个字")
    if len(text) > MAX_TEXT:
        raise ValueError(f"太长了，最多{MAX_TEXT}字")
    contact = _clean(payload.get("contact"), MAX_CONTACT + 1)
    if len(contact) > MAX_CONTACT:
        raise ValueError("联系方式太长")
    return {
        "kind": kind,
        "text": text,
        "contact": contact,
        "env": _clean_env(payload.get("env")),
    }


def _render(record):
    """人看的 txt：头部几行信息，正文原样。"""
    lines = [
        f"类型：{KINDS[record['kind']]}",
        f"时间：{record['createdAt']}",
    ]
    env = record["env"]
    labels = {"version": "版本", "system": "系统", "page": "页面", "screen": "分辨率"}
    for key in ENV_KEYS:
        if env.get(key):
            lines.append(f"{labels[key]}：{env[key]}")
    if record["contact"]:
        lines.append(f"联系：{record['contact']}")
    lines += ["", record["text"], ""]
    return "\n".join(lines)


def _upload_url():
    """手写反馈发到哪：没配置文件就用默认线上地址；noteFeedbackUrl 写空串即只存本地。"""
    state_file = app_paths.resolve_data_dir() / "update-feedback.json"
    if not state_file.is_file():
        return DEFAULT_NOTE_URL
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    raw = data[NOTE_URL_KEY] if NOTE_URL_KEY in data else DEFAULT_NOTE_URL
    url = str(raw or "").strip()
    return url if url.startswith(("http://", "https://")) else ""


def _upload(url, note, timeout=4):
    """发一份到服务器。返回 (是否发出, 错误原因, 是否对方明确拒收)。

    4xx 是字段不对这类永久错误，补发多少次都没用；其余（连不上、超时、5xx）留着下次再发。
    """
    import update_feedback

    try:
        update_feedback.post_json(url, note, timeout=timeout)
        return True, "", False
    except Exception as error:
        message = str(error)
        permanent = bool(re.search(r"HTTP 4\d\d", message))
        return False, message[:160], permanent


def _payload(record):
    return {
        "id": record["id"],
        "appVersion": record["env"].get("version") or "",
        "kind": record["kind"],
        "text": record["text"],
        "contact": record["contact"],
        "env": record["env"],
        "sentAt": record["createdAt"],
    }


def _outbox_path() -> Path:
    return directory() / OUTBOX_NAME


def _outbox_read():
    """待发队列：服务器没收到的那几条，下次提交或后台补发。"""
    path = _outbox_path()
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    items = []
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("id"):
            items.append(item)
    return items


def _outbox_write(items):
    path = _outbox_path()
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _outbox_add(note):
    with _outbox_lock:
        items = _outbox_read()
        if any(item.get("id") == note.get("id") for item in items):
            return
        items.append(note)
        _outbox_write(items)


def _outbox_drop(note_id):
    with _outbox_lock:
        items = [item for item in _outbox_read() if item.get("id") != note_id]
        _outbox_write(items)


def pending_count():
    return len(_outbox_read())


def flush_pending(url="", limit=5, timeout=4):
    """补发积压反馈，成功一条删一条；网络失败就停手，被拒收的直接丢掉。返回成功条数。"""
    url = url or _upload_url()
    if not url:
        return 0
    sent = 0
    for note in _outbox_read()[:limit]:
        ok, _error, permanent = _upload(url, note, timeout=timeout)
        if ok:
            _outbox_drop(note.get("id"))
            sent += 1
            continue
        if permanent:
            _outbox_drop(note.get("id"))
            continue
        break
    return sent


def _retry_later(url):
    """后台补发，不占提交那一下的时间；同一时间只跑一个。"""
    global _retrying
    with _retry_lock:
        if _retrying:
            return
        _retrying = True

    def run():
        global _retrying
        try:
            flush_pending(url=url)
        finally:
            with _retry_lock:
                _retrying = False

    threading.Thread(target=run, daemon=True).start()


def submit(payload):
    """收一条反馈：先写盘，再尝试上传。返回 id/路径/上传结果。"""
    global _last_at

    record = validate(payload)
    now = _now()
    with _lock:
        stamp = now.timestamp()
        if stamp - _last_at < MIN_GAP_SECONDS:
            raise ValueError("刚提交过，等几秒再发")
        _last_at = stamp
        folder = directory()
        suffix = uuid.uuid4().hex[:4]
        base = f"反馈-{now.strftime('%Y%m%d-%H%M%S')}-{suffix}"
        record["id"] = base
        record["createdAt"] = now.isoformat(timespec="seconds")
        body = _render(record)
        target = folder / f"{base}.txt"
        target.write_text(body, encoding="utf-8")
        with (folder / INDEX_NAME).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    note = _payload(record)
    url = _upload_url()
    uploaded, upload_error = (False, "")
    if url:
        uploaded, upload_error, _permanent = _upload(url, note)
        if not uploaded:
            _outbox_add(note)
        _retry_later(url)
    return {
        "id": record["id"],
        "path": str(target),
        "dir": str(folder),
        "text": body,
        "uploaded": uploaded,
        "uploadError": upload_error,
        "uploadConfigured": bool(url),
        "pending": bool(url and not uploaded),
    }


def recent(limit=20):
    """最近几条，给界面看有没有人写过。坏行跳过，不让一条脏数据拖垮列表。"""
    folder = directory()
    index = folder / INDEX_NAME
    items = []
    if not index.is_file():
        return items
    try:
        lines = index.read_text(encoding="utf-8").splitlines()
    except OSError:
        return items
    for line in reversed(lines):
        if len(items) >= limit:
            break
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        items.append({
            "id": data.get("id"),
            "kind": data.get("kind"),
            "text": str(data.get("text") or "")[:200],
            "createdAt": data.get("createdAt"),
        })
    return items


def open_folder():
    if os.name != "nt":
        raise ValueError("打开文件夹目前仅支持Windows")
    folder = directory()
    os.startfile(str(folder))  # type: ignore[attr-defined]
    return {"path": str(folder)}


def summary():
    folder = directory()
    index = folder / INDEX_NAME
    count = 0
    last = None
    if index.is_file():
        try:
            for line in index.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                count += 1
                try:
                    last = json.loads(line).get("createdAt") or last
                except ValueError:
                    pass
        except OSError:
            pass
    return {
        "dir": str(folder),
        "count": count,
        "lastAt": last,
        "uploadConfigured": bool(_upload_url()),
        "uploadUrl": _upload_url(),
        "pending": pending_count(),
        "recent": recent(5),
    }
