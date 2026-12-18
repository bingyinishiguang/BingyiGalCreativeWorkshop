"""AI 聊天代理：把使用者的消息转发给 DeepSeek，Key 随请求传入、不落盘。

设计原则：
- 不保存、不缓存、不记录 API Key；仅在一次请求的生命周期内使用。
- 模型、温度、系统提示均可由前端传入，默认使用 deepseek-chat。
- 网络失败/Key 无效时返回中文错误信息，不抛出堆栈。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

API_URL = 'https://api.deepseek.com/chat/completions'
DEFAULT_MODEL = 'deepseek-chat'
TIMEOUT = 120
MAX_REPLY_CHARS = 8000


class AIChat:
    """无状态转发器；实例只持有配置，不持有任何会话。"""

    def send(self, payload: dict) -> dict:
        key = str(payload.get('apiKey') or '').strip()
        if not key:
            return {'ok': False, 'error': '请先在页面上填入你自己的 DeepSeek API Key（sk- 开头）'}
        messages = payload.get('messages')
        if not isinstance(messages, list) or not messages:
            return {'ok': False, 'error': '消息不能为空'}
        cleaned = []
        for item in messages[:40]:
            if not isinstance(item, dict):
                continue
            role = str(item.get('role') or 'user')
            content = str(item.get('content') or '')
            if not content.strip():
                continue
            if role not in ('system', 'user', 'assistant'):
                role = 'user'
            cleaned.append({'role': role, 'content': content[:20000]})
        if not cleaned:
            return {'ok': False, 'error': '消息不能为空'}
        body = {
            'model': str(payload.get('model') or DEFAULT_MODEL),
            'messages': cleaned,
            'temperature': min(max(float(payload.get('temperature', 1.0)), 0), 2),
            'stream': False,
        }
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {key}'},
            method='POST')
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                data = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            detail = ''
            try:
                detail = json.loads(error.read().decode('utf-8')).get('error', {}).get('message', '')
            except (ValueError, AttributeError):
                pass
            if error.code in (401, 403):
                return {'ok': False, 'error': f'Key 无效或没有权限（{error.code}）{("：" + detail) if detail else ""}'}
            if error.code == 402:
                return {'ok': False, 'error': '账户余额不足，请先在 DeepSeek 平台充值'}
            return {'ok': False, 'error': f'请求失败（HTTP {error.code}）{("：" + detail) if detail else ""}'}
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            return {'ok': False, 'error': f'网络错误：{error}'}
        except ValueError as error:
            return {'ok': False, 'error': f'返回内容解析失败：{error}'}
        try:
            reply = data['choices'][0]['message']['content']
        except (KeyError, IndexError, TypeError) as error:
            return {'ok': False, 'error': f'返回格式异常：{error}'}
        return {'ok': True, 'reply': str(reply)[:MAX_REPLY_CHARS],
                'usage': data.get('usage') or {}}
