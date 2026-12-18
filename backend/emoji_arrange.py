"""AI 排表情：先认图（带字、字面、标签、画面），再按字幕逐段挑图。

认图结果落在 EmojiStory/ai-knowledge.json，按文件路径存，换库或新增图片只补没认过的。
模型配置复用字幕助手那套（models + activeModelId），密钥只留在服务端。
"""
from __future__ import annotations

import base64
import io
import ipaddress
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from emoji_story import name_knowledge

KNOWLEDGE_VERSION = 1
LEARN_BATCH = 6
LEARN_CONCURRENCY = 4
ARRANGE_CHUNK = 10
ARRANGE_CONCURRENCY = 4
SHORTLIST_SIZE = 150
MAX_IMAGE_SIDE = 512
MAX_TAGS = 6
MAX_UNITS = 400
REJECT_HIDE_AT = 2
_KNOWLEDGE_LOCK = threading.RLock()

LEARN_SYSTEM = '''你是短视频表情包标注员。逐张看图，只输出 JSON 数组，不要解释。
每张输出：{"i":序号,"hasText":true或false,"text":"图里的字，原样照抄，没有就空串","tags":["最多6个词"],"desc":"一句话描述画面里的动作和情绪"}
要求：
- hasText 只看图上印着的字，不看文件名。
- tags 写观众一眼能懂的情绪和用途，如 委屈、问号、大笑、无语、害羞、生气、点头、摆手、哭、惊吓。
- desc 不超过30字。
- 看不清的图 tags 写 ["看不清"]。'''

ARRANGE_SYSTEM = '''你是短视频表情包故事的配图师。给每一段台词挑一张最贴的表情，只输出 JSON，不要解释。
规则：
1. 图上带字的优先于无字的。Galgame 带字和其他角色带字一视同仁，看哪张更贴。
2. 带字的图，字的意思要和这句台词对得上，或者正好是这句的反差笑点。
3. 同一张不要重复用，不要选“不要选这些编号”里的。
4. 挑不了完全贴的，选情绪最接近的，不要留空。
输出：{"picks":[{"段":段编号,"编号":表情编号,"理由":"20字以内"}]}
每段都要有一条。'''


BEAT_SYSTEM = '''你是短视频表情包故事的分镜师。按台词内容决定哪几句共用一张表情，只输出 JSON，不要解释。
规则：
1. 换不换图看内容：人物、场景、情绪、话题变了才换，不按固定句数切。
2. 情绪在句子中间变，也等这一句说完再换，不要在字幕中途切图。
3. 内容没变就多顶几句，别为了勤换图硬切碎。
4. 一段最多 6 张，能一张就一张。
输出：{"cuts":[{"段":段编号,"切在第几句":句号}]}
“切在第几句”写这张表情管到的最后一句，句号从 1 数。整段一张的段不用写。'''


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _is_private_host(hostname: str) -> bool:
    """本机、局域网和 Tailscale 这类内网地址；只有这些地址放开 HTTP。"""
    host = (hostname or '').strip().lower().strip('[]')
    if host == 'localhost':
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    nets = ['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', '169.254.0.0/16', 'fc00::/7']
    return address.is_loopback or any(address in ipaddress.ip_network(net) for net in nets)


def endpoint(config) -> tuple[str, bool]:
    """校验接口地址，返回 (完整地址, 是否内网)。"""
    raw = str(config.get('baseUrl', '')).strip().rstrip('/')
    parsed = urllib.parse.urlsplit(raw)
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname:
        raise ValueError('接口地址须是不带账号和参数的 HTTP(S) 地址')
    private = _is_private_host(parsed.hostname)
    if parsed.scheme != 'https' and not (parsed.scheme == 'http' and private):
        raise ValueError('接口地址须以 https:// 开头，本机和内网服务可用 http://')
    if not str(config.get('model', '')).strip():
        raise ValueError('填一下模型名称')
    key = str(config.get('apiKey', ''))
    if '\r' in key or '\n' in key or len(key) > 8192:
        raise ValueError('API Key 格式不正确')
    return (raw if parsed.path.endswith('/chat/completions') else raw + '/chat/completions'), private


def chat(config, messages, timeout=90) -> str:
    """一次 Chat Completions 请求，返回文字内容。错误信息不带服务商返回体和密钥。"""
    url, private = endpoint(config)
    body = {'model': str(config['model']).strip(), 'messages': messages, 'stream': False, 'temperature': 0.3}
    encoded = json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded) > 4_000_000:
        raise ValueError('这次发给模型的内容太多，分批再试')
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
    if config.get('apiKey'):
        headers['Authorization'] = 'Bearer ' + str(config['apiKey'])
    request = urllib.request.Request(url, encoded, headers, method='POST')
    # 内网地址不走系统代理，免得被代理拦下。
    handlers = [_NoRedirect()] + ([urllib.request.ProxyHandler({})] if private else [])
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=timeout) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('模型回复太长')
        result = json.loads(raw)
        content = result['choices'][0]['message']['content']
        if isinstance(content, list):
            content = ''.join(str(part.get('text') or '') for part in content if isinstance(part, dict))
        if not isinstance(content, str):
            raise ValueError('模型没有返回文字')
        return content
    except urllib.error.HTTPError as error:
        code = error.code
        if code in (401, 403):
            raise ValueError('密钥无效或没有权限，检查 API Key') from None
        if code == 404:
            raise ValueError('找不到这个模型，检查模型名和接口地址') from None
        if code == 429:
            raise ValueError('模型那边限流或余额不足，等一会儿再排') from None
        if code in (400, 422):
            raise ValueError('模型接口返回 HTTP 400，多半是这个模型看不了图，或者模型名不对') from None
        raise ValueError(f'模型接口返回 HTTP {code}，检查地址、密钥和模型') from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError('模型连接失败或超时，检查接口地址和网络') from None
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, UnicodeError):
        raise ValueError('模型接口没有返回有效的 Chat Completions 响应') from None


def parse_json(text: str):
    """容忍 ```json 围栏和前后闲话，取出第一个 JSON 数组或对象。"""
    cleaned = re.sub(r'```(?:json)?', '', str(text or '')).strip()
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    for opener, closer in (('[', ']'), ('{', '}')):
        start, end = cleaned.find(opener), cleaned.rfind(closer)
        if start >= 0 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except ValueError:
                continue
    raise ValueError('模型返回的不是 JSON，再试一次')


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    temporary.replace(path)


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _one_line(value, limit: int) -> str:
    return re.sub(r'\s+', ' ', str(value or '')).strip()[:limit]


def _clean_tags(value) -> list[str]:
    if not isinstance(value, list):
        return []
    tags = []
    for tag in value:
        text = re.sub(r'\s+', '', str(tag or ''))[:12]
        if text and text not in tags:
            tags.append(text)
    return tags[:MAX_TAGS]


def image_data_url(path: Path) -> str:
    """表情压成长边 512 的 JPEG；透明底垫白，白字也看得清。"""
    with Image.open(path) as opened:
        try:
            opened.seek(0)
        except EOFError:
            pass
        image = opened.convert('RGBA')
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
    board = Image.new('RGB', image.size, (255, 255, 255))
    board.paste(image, mask=image.getchannel('A'))
    buffer = io.BytesIO()
    board.save(buffer, 'JPEG', quality=82)
    return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def _bigrams(text: str) -> set[str]:
    compact = re.sub(r'[\s\W_]+', '', str(text or '').lower())
    return {compact[i:i + 2] for i in range(len(compact) - 1)}


# 台词里的情绪词：新库文件名第一个词就是情绪，命中就该压过零散的字面重合。
EMOTION_WORDS = {
    '开心': ('开心', '高兴', '好耶', '快乐', '哈哈', '笑', '喜欢', '可爱', '太棒', '厉害', '赞', '甜', '舒服'),
    '搞笑': ('搞笑', '笑死', '离谱', '绷不住', '整活', '乐死', '哈哈哈'),
    '无语': ('无语', '算了', '随便', '麻了', '呵呵', '服了', '爱咋咋'),
    '生气': ('生气', '气死', '烦', '怒', '滚', '闭嘴', '恼火'),
    '难过': ('难过', '伤心', '委屈', '失落', '想哭', '心酸'),
    '难受': ('难受', '不舒服', '疼', '恶心', '头晕'),
    '哭': ('眼泪', '哭', '泪目', '抽泣'),
    '害羞': ('害羞', '脸红', '羞', '不好意思', '心动'),
    '惊讶': ('惊讶', '吃惊', '没想到', '居然', '竟然', '卧槽', '天啊', '哇'),
    '疑惑': ('疑惑', '问号', '为什么', '怎么回事', '什么鬼', '不懂', '纳闷'),
    '平静': ('平静', '淡定', '嗯', '好的', '知道了', '慢慢来'),
}


def caption_emotions(text: str) -> set[str]:
    """台词里出现了哪几种情绪；没命中就返回空集，只靠词组重合。"""
    raw = str(text or '')
    return {emotion for emotion, words in EMOTION_WORDS.items() if any(word in raw for word in words)}


def local_score(unit_terms: set[str], *fields) -> int:
    """本地粗排：两字词组的重合数。单个汉字不算，免得一个“笑”字把一堆无关的表情顶上来。"""
    score = 0
    for field in fields:
        score += len(unit_terms & _bigrams(field))
    return score


NO_VISION = '这个模型看不了图，在AI接口里换一个能看图的'


def is_probe(messages) -> bool:
    """这是不是“看图识字”的那次试探：一张图加一句问话。"""
    content = messages[-1].get('content') if messages else None
    if not isinstance(content, list):
        return False
    images = sum(1 for part in content if isinstance(part, dict) and part.get('type') == 'image_url')
    return images == 1 and any(isinstance(part, dict) and '图里写了什么字' in str(part.get('text') or '')
                               for part in content)


def _entry_score(terms: set[str], entry: dict, emotions=None) -> int:
    """标签最准给 3 倍，字面和画面 2 倍，文件名只算 1 倍；文件名情绪对上台词另加一笔。"""
    score = (3 * local_score(terms, *(entry.get('tags') or []))
             + 2 * local_score(terms, entry.get('text') or '', entry.get('desc') or '')
             + local_score(terms, entry.get('name') or ''))
    if emotions and entry.get('emotion') in emotions:
        score += 8
    return score


class EmojiArrange:
    def __init__(self, story, assistant, chat_func=None):
        self.story = story
        self.assistant = assistant
        self.chat = chat_func or chat
        self.knowledge_path = Path(story.root) / 'ai-knowledge.json'
        self.feedback_path = Path(story.root) / 'ai-feedback.json'

    # ---------- 配置与认图结果 ----------
    def model(self) -> dict:
        try:
            return self.assistant.model()
        except ValueError:
            raise ValueError('还没接AI模型') from None

    def load_knowledge(self) -> dict:
        with _KNOWLEDGE_LOCK:
            items = _read_json(self.knowledge_path).get('items')
        return dict(items) if isinstance(items, dict) else {}

    @staticmethod
    def _known(knowledge: dict, item_id: str) -> bool:
        entry = knowledge.get(item_id)
        return isinstance(entry, dict) and entry.get('version') == KNOWLEDGE_VERSION

    @staticmethod
    def _usable(knowledge: dict, item: dict):
        """能拿来排图的信息：AI 认过就用 AI 的，没认过用文件名里的情绪和字面。"""
        entry = knowledge.get(item['id'])
        if isinstance(entry, dict) and entry.get('version') == KNOWLEDGE_VERSION:
            return entry
        return name_knowledge(item)

    def _save_knowledge(self, result: dict) -> None:
        with _KNOWLEDGE_LOCK:
            current = self.load_knowledge()
            current.update(result)
            _atomic_json(self.knowledge_path, {'version': KNOWLEDGE_VERSION, 'items': current})

    def status(self) -> dict:
        try:
            model, configured = self.model(), True
        except ValueError:
            model, configured = {}, False
        items, _ = self.story._raw_items()
        knowledge = self.load_knowledge()
        usable = [(item, self._usable(knowledge, item)) for item in items]
        usable = [(item, entry) for item, entry in usable if entry]
        return {
            'configured': configured,
            'modelName': _one_line(model.get('name') or model.get('model'), 100),
            'total': len(items),
            'known': len(usable),
            'remaining': len(items) - len(usable),
            'textCount': sum(1 for _, entry in usable if entry.get('hasText')),
            'named': sum(1 for item, entry in usable if entry.get('from') == 'name'),
        }

    # ---------- 认图 ----------
    def learn(self, limit=72) -> dict:
        """认一批没认过的表情，结果随认随存。每批 6 张并行，单次最多 limit 张。"""
        model = self.model()
        limit = max(1, min(int(limit or 72), 120))
        items, root = self.story._raw_items()
        knowledge = self.load_knowledge()
        # 新库命名已带情绪和字面，这些不用再花一次识图；只认命名看不出来的旧图。
        todo = [item for item in items
                if not self._known(knowledge, item['id']) and not name_knowledge(item)][:limit]
        # 一张都没认过时先试一眼：文字模型收了图只会报 400，不如直说它看不了图。
        if todo and not any(self._known(knowledge, item['id']) for item in items):
            if not self.probe()['vision']:
                raise ValueError(NO_VISION)
        batches = [todo[start:start + LEARN_BATCH] for start in range(0, len(todo), LEARN_BATCH)]
        learned, first_error, lock = 0, None, threading.Lock()

        def run(batch):
            content = [{'type': 'text', 'text': f'共{len(batch)}张，按顺序编号 0 到 {len(batch) - 1}。'}]
            for index, item in enumerate(batch):
                content.append({'type': 'text', 'text': f'第{index}张：'})
                content.append({'type': 'image_url',
                                'image_url': {'url': image_data_url(root / item['id'])}})
            content.append({'type': 'text', 'text': f'输出这{len(batch)}张的 JSON 数组。'})
            reply = self.chat(model, [{'role': 'system', 'content': LEARN_SYSTEM},
                                      {'role': 'user', 'content': content}], timeout=120)
            rows = parse_json(reply)
            if not isinstance(rows, list):
                raise ValueError('认图结果不是数组')
            result = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    index = int(row.get('i'))
                except (TypeError, ValueError):
                    continue
                if not 0 <= index < len(batch):
                    continue
                item_id = batch[index]['id']
                result[item_id] = {
                    'version': KNOWLEDGE_VERSION,
                    'hasText': bool(row.get('hasText')),
                    'text': _one_line(row.get('text'), 80),
                    'tags': _clean_tags(row.get('tags')),
                    'desc': _one_line(row.get('desc'), 120),
                }
            return result

        with ThreadPoolExecutor(max_workers=LEARN_CONCURRENCY) as pool:
            for future in [pool.submit(run, batch) for batch in batches]:
                try:
                    result = future.result()
                except ValueError as error:
                    with lock:
                        first_error = first_error or error
                    continue
                if result:
                    self._save_knowledge(result)
                    with lock:
                        learned += len(result)
        remaining = sum(1 for item in items if not self._usable(self.load_knowledge(), item))
        if not learned and first_error is not None:
            raise first_error
        # 这一轮没认全、模型也没报错的，多半是单张解码失败；下一次认图会再试。
        return {'learned': learned, 'failed': max(0, len(todo) - learned),
                'remaining': remaining, 'total': len(items)}

    # ---------- 换图反馈 ----------
    def load_feedback(self) -> dict:
        items = _read_json(self.feedback_path).get('items')
        return dict(items) if isinstance(items, dict) else {}

    def reject(self, item_id: str) -> dict:
        """这张被换掉了一次，记下来，之后少选它。"""
        item_id = str(item_id or '')
        self.story.resolve(item_id)
        feedback = self.load_feedback()
        feedback[item_id] = min(9, int(feedback.get(item_id, 0)) + 1)
        _atomic_json(self.feedback_path, {'items': feedback})
        return {'id': item_id, 'count': feedback[item_id]}

    # ---------- 挑图 ----------
    def _catalog(self) -> list[dict]:
        items, _ = self.story._raw_items()
        knowledge, feedback = self.load_knowledge(), self.load_feedback()
        catalog = []
        for number, item in enumerate(items, start=1):
            entry = self._usable(knowledge, item)
            if not entry:
                continue
            catalog.append({
                'no': number, 'id': item['id'], 'name': item['name'],
                'category': item['categoryLabel'], 'favorite': bool(item['favorite']),
                'hasText': bool(entry.get('hasText')), 'text': entry.get('text') or '',
                'tags': entry.get('tags') or [], 'desc': entry.get('desc') or '',
                'emotion': (entry.get('tags') or [''])[0] if entry.get('from') == 'name' else '',
                'rejected': int(feedback.get(item['id'], 0) or 0),
            })
        return catalog

    @staticmethod
    def _shortlist(catalog: list[dict], units: list[dict]) -> list[dict]:
        """本地粗排缩小范围，交给模型的最多 SHORTLIST_SIZE 张。

        带字的保底占一半名额：按重合算分时，无字表情常常靠标签撞字集体领先，
        不留名额的话带字的可能一张都进不了候选。被换掉两次的不进。
        """
        terms, emotions = set(), set()
        for unit in units:
            terms |= _bigrams(unit['text'])
            emotions |= caption_emotions(unit['text'])
        pool = [entry for entry in catalog if entry['rejected'] < REJECT_HIDE_AT]
        scored = sorted(pool, key=lambda entry: (
            -_entry_score(terms, entry, emotions), -int(entry['favorite']), not entry['hasText'], entry['no']))
        half = SHORTLIST_SIZE // 2
        keep, keep_ids = [], set()
        for entry in scored[:half] + [entry for entry in scored if entry['hasText']][:half] + scored:
            if len(keep) >= SHORTLIST_SIZE:
                break
            if entry['id'] not in keep_ids:
                keep.append(entry)
                keep_ids.add(entry['id'])
        keep.sort(key=lambda entry: (-_entry_score(terms, entry, emotions), not entry['hasText'], entry['no']))
        return keep

    @staticmethod
    def _local_pick(catalog, terms: set[str], taken: set[str], exclude: set[str], emotions=None):
        """模型没给、给错、给重了的时候本地兜底：先看字面/标签贴不贴，贴平了再看带字。

        新库命名自带情绪，标签命中就够把“难过”的图配给“难过”的台词；
        纯按带字优先会把更贴的无字图压下去，所以分数排在前。
        """
        candidates = [entry for entry in catalog
                      if entry['id'] not in taken and entry['id'] not in exclude
                      and entry['rejected'] < REJECT_HIDE_AT]
        candidates.sort(key=lambda entry: (-_entry_score(terms, entry, emotions), not entry['hasText'], entry['no']))
        return candidates[0] if candidates else None

    def _pick_chunk(self, model, catalog, units) -> dict:
        shortlist = self._shortlist(catalog, units)
        if not shortlist:
            raise ValueError('表情都被换掉太多次了，没有可用的')
        # 排除项只管对应的那一段；提示里列出并集只是让模型少撞上。
        banned = set()
        for unit in units:
            banned |= unit['exclude']
        cards = [{'编号': e['no'], '图': e['name'], '类别': e['category'], '带字': e['hasText'],
                  '字': e['text'], '标签': e['tags'], '画面': e['desc']} for e in shortlist]
        prompt = {'表情': cards,
                  '要排的段': [{'段': index + 1, '文字': unit['text']} for index, unit in enumerate(units)]}
        if banned:
            prompt['不要选这些编号'] = [e['no'] for e in shortlist if e['id'] in banned]
        reply = self.chat(model, [
            {'role': 'system', 'content': ARRANGE_SYSTEM},
            {'role': 'user', 'content': json.dumps(prompt, ensure_ascii=False)}], timeout=120)
        rows = parse_json(reply)
        rows = rows.get('picks') if isinstance(rows, dict) else rows
        by_no = {entry['no']: entry for entry in shortlist}
        picks, used = {}, set()
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            try:
                unit_index, number = int(row.get('段')) - 1, int(row.get('编号'))
            except (TypeError, ValueError):
                continue
            entry = by_no.get(number)
            if not 0 <= unit_index < len(units) or entry is None:
                continue
            if entry['id'] in used or entry['id'] in units[unit_index]['exclude']:
                continue
            picks[unit_index] = {'imageId': entry['id'], 'reason': _one_line(row.get('理由'), 60)}
            used.add(entry['id'])
        return picks

    def arrange(self, payload) -> dict:
        """units: [{id, text, exclude:[imageId]}]，返回 picks: [{id, imageId, reason}]。"""
        units = payload.get('units') if isinstance(payload, dict) else None
        if not isinstance(units, list) or not units:
            raise ValueError('没有要排的段')
        if len(units) > MAX_UNITS:
            raise ValueError(f'一次最多排 {MAX_UNITS} 张')
        clean = []
        for unit in units:
            if not isinstance(unit, dict):
                raise ValueError('段落格式不正确')
            text = str(unit.get('text') or '').strip()
            if not text:
                continue
            exclude = {str(value) for value in (unit.get('exclude') or []) if str(value).strip()}
            clean.append({'id': str(unit.get('id') or ''), 'text': text[:400], 'exclude': exclude})
        if not clean:
            raise ValueError('要排的段还没有文字')
        # 没接模型也能排：新库命名自带情绪和字面，本地按词组重合 + 带字优先挑。
        try:
            model = self.model()
        except ValueError:
            model = None
        catalog = self._catalog()
        if not catalog:
            raise ValueError('表情还没认过，先认一遍再排')
        if model is None:
            picks, taken = [], set()
            for unit in clean:
                entry = self._local_pick(catalog, _bigrams(unit['text']), taken, unit['exclude'],
                                         caption_emotions(unit['text']))
                if entry is None:
                    continue
                taken.add(entry['id'])
                picks.append({'id': unit['id'], 'imageId': entry['id'],
                              'reason': f'名字是{entry["emotion"]}' if entry.get('emotion') else '按情绪粗配的'})
            by_id = {entry['id']: entry for entry in catalog}
            return {'picks': picks, 'fallback': len(picks), 'engine': 'local',
                    'withText': sum(1 for pick in picks if by_id[pick['imageId']]['hasText']),
                    'catalog': len(catalog), 'failed': 0}
        chunks = [clean[start:start + ARRANGE_CHUNK] for start in range(0, len(clean), ARRANGE_CHUNK)]
        results, first_error = [None] * len(chunks), None
        with ThreadPoolExecutor(max_workers=ARRANGE_CONCURRENCY) as pool:
            futures = [pool.submit(self._pick_chunk, model, catalog, chunk) for chunk in chunks]
            for index, future in enumerate(futures):
                try:
                    results[index] = future.result()
                except ValueError as error:
                    first_error = first_error or error
        if first_error is not None and all(result is None for result in results):
            # 模型整个不通（密钥、网络、限流）：退回按文件名排，别让这一页空着。
            picks, taken = [], set()
            for unit in clean:
                entry = self._local_pick(catalog, _bigrams(unit['text']), taken, unit['exclude'],
                                         caption_emotions(unit['text']))
                if entry is None:
                    continue
                taken.add(entry['id'])
                picks.append({'id': unit['id'], 'imageId': entry['id'],
                              'reason': f'名字是{entry["emotion"]}' if entry.get('emotion') else '按情绪粗配的'})
            by_id = {entry['id']: entry for entry in catalog}
            return {'picks': picks, 'fallback': len(picks), 'engine': 'local',
                    'modelError': str(first_error),
                    'withText': sum(1 for pick in picks if by_id[pick['imageId']]['hasText']),
                    'catalog': len(catalog), 'failed': len(results)}
        picks, taken, fallback = [], set(), 0
        for chunk, result in zip(chunks, results):
            for index, unit in enumerate(chunk):
                pick = result.get(index) if result else None
                if pick and pick['imageId'] not in taken and pick['imageId'] not in unit['exclude']:
                    taken.add(pick['imageId'])
                    picks.append({'id': unit['id'], 'imageId': pick['imageId'], 'reason': pick['reason']})
                    continue
                # 模型漏了、给重了、给了排除项：本地补一张，不让这段空着。
                entry = self._local_pick(catalog, _bigrams(unit['text']), taken, unit['exclude'],
                                         caption_emotions(unit['text']))
                if entry is None:
                    continue
                taken.add(entry['id'])
                fallback += 1
                picks.append({'id': unit['id'], 'imageId': entry['id'], 'reason': '按情绪粗配的'})
        by_id = {entry['id']: entry for entry in catalog}
        return {'picks': picks, 'fallback': fallback,
                'withText': sum(1 for pick in picks if by_id[pick['imageId']]['hasText']),
                'catalog': len(catalog), 'failed': sum(1 for result in results if result is None)}

    def plan(self, payload) -> dict:
        """按台词内容分镜：告诉前端每段在哪几句之后换图。

        rows: [{id, cues:[{text}]}]，返回 cuts: [{id, after:[句号...]}]。
        句号从 1 数，写在这张表情管到的最后一句；没切的段不出现。
        """
        rows = payload.get('rows') if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not rows:
            raise ValueError('没有要分镜的段')
        if len(rows) > MAX_UNITS:
            raise ValueError(f'一次最多分 {MAX_UNITS} 段')
        clean = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('段落格式不正确')
            cues = row.get('cues')
            if not isinstance(cues, list):
                continue
            texts = []
            for cue in cues:
                value = cue.get('text') if isinstance(cue, dict) else cue
                texts.append(str(value or '').strip()[:120])
            if len(texts) < 2:
                continue
            clean.append({'id': str(row.get('id') or ''), 'texts': texts})
        if not clean:
            return {'cuts': [], 'rows': 0}
        prompt = {'要分镜的段': [{'段': index + 1, '台词': row['texts']}
                               for index, row in enumerate(clean)]}
        model = self.model()
        reply = self.chat(model, [
            {'role': 'system', 'content': BEAT_SYSTEM},
            {'role': 'user', 'content': json.dumps(prompt, ensure_ascii=False)}], timeout=90)
        parsed = parse_json(reply)
        items = parsed.get('cuts') if isinstance(parsed, dict) else parsed
        result = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            try:
                index = int(item.get('段')) - 1
                cut = int(item.get('切在第几句'))
            except (TypeError, ValueError):
                continue
            if not 0 <= index < len(clean):
                continue
            row = clean[index]
            if not 1 <= cut < len(row['texts']):
                continue
            current = next((entry for entry in result if entry['id'] == row['id']), None)
            if current is None:
                current = {'id': row['id'], 'after': []}
                result.append(current)
            if cut not in current['after']:
                current['after'].append(cut)
        for entry in result:
            entry['after'] = sorted(entry['after'])[:5]
        return {'cuts': result, 'rows': len(clean)}

    # ---------- 连接测试 ----------
    def probe(self) -> dict:
        """发一张画着 OK 123 的图，验证模型连得上、也真的看得见图。"""
        model = self.model()
        board = Image.new('RGB', (320, 160), (255, 255, 255))
        draw = ImageDraw.Draw(board)
        draw.rectangle((8, 8, 311, 151), outline=(200, 30, 30), width=6)
        try:
            font = ImageFont.load_default(size=44)
        except TypeError:  # 老版本 Pillow 没有 size 参数
            font = ImageFont.load_default()
        draw.text((28, 55), 'OK 123', fill=(10, 10, 10), font=font)
        buffer = io.BytesIO()
        board.save(buffer, 'JPEG', quality=90)
        url = 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
        reply = self.chat(model, [{'role': 'user', 'content': [
            {'type': 'text', 'text': '图里写了什么字？原样输出，没有字就回答“没有”。'},
            {'type': 'image_url', 'image_url': {'url': url}}]}], timeout=60)
        # 必须读出 123：只认 ok 的话，文字模型客套一句“OK”也会被当成看得见。
        sees = bool(re.search(r'123', reply))
        return {'ok': True, 'vision': sees,
                'modelName': _one_line(model.get('name') or model.get('model'), 100),
                'message': '连上了，能看图' if sees else '连上了，但这个模型看不到图里的字，换一个能看图的模型'}


def load_knowledge(story) -> dict:
    """给素材库列表用：读一次认图结果。"""
    return EmojiArrange(story, None).load_knowledge()
