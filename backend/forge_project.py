"""「项目」存档：五阶段流水线共用的一份数据。

设计要点
- 一个项目 = 一个 JSON 文件（工作数据/Projects/<id>.json）。前端整份读、整份写，
  后端只负责校验、规范化和原子落盘，不猜业务。
- 第②–⑤阶段（配音/字幕/素材绑定/导出）先留空占位；未知字段原样透传，
  这样后面加阶段只需要改前端和这里的校验，不需要动存档格式。
- 说话人用角色编号（roleId）引用角色表，不再用名字字符串。
  按名字存的话，手打多一个空格就会分裂成两个角色，②选音色、④选立绘全部跟着错。
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

from rough_cut import atomic_json

KINDS = ('drama', 'monologue')          # 剧情 / 口播
AUDIO_MODES = ('perLine', 'whole')      # 逐句 / 整段
MAX_STAGE = 5
# 存档格式版本。v1 老文件是 version 1（六阶段：灵感=1），重建后是 version 2（五阶段）。
PROJECT_VERSION = 2
MAX_ROLES = 30
MAX_ROWS = 3000
MAX_MESSAGES = 400
ID_PATTERN = re.compile(r'[a-f0-9]{32}')
LOCAL_ID_PATTERN = re.compile(r'[A-Za-z0-9_-]{1,32}')


def _now() -> str:
    """本地时间，格式按字符序即时间序，方便列表排序。"""
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _text(value, limit: int, label: str, default: str = '') -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError(label + '格式不正确')
    if len(value) > limit:
        raise ValueError(f'{label}不能超过 {limit} 个字符')
    return value


def _int(value, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return min(max(number, low), high)


def _stage_for_version(value) -> int:
    """按存档版本算阶段号。

    v2 文件：阶段号就是 1–5，直接夹住。
    v1 老文件（六阶段，灵感=1）：减一映射到新编号——旧 1（灵感）当新 1（剧本），
    旧 2→1、3→2、4→3、5→4、6→5。读一次就按新格式写回去，之后不再重复迁移。
    """
    stage = _int(value.get('stage'), 1, 6, 1)
    if value.get('version') == PROJECT_VERSION:
        return min(max(stage, 1), MAX_STAGE)
    return max(1, stage - 1)


STEP_LABELS = ('剧本', '配音', '字幕', '立绘', '导出')


def _rows_of(value):
    script = value.get('script') if isinstance(value, dict) else None
    rows = script.get('rows') if isinstance(script, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _roles_of(value):
    roles = value.get('roles') if isinstance(value, dict) else None
    return [role for role in roles if isinstance(role, dict)] if isinstance(roles, list) else []


def _block(value, key):
    block = value.get(key) if isinstance(value, dict) else None
    return block if isinstance(block, dict) else {}


def _voice_mode(value):
    mode = _block(value, 'voice').get('mode') or value.get('audioMode')
    return mode if mode in AUDIO_MODES else 'perLine'


def step_statuses(value):
    """工作坊卡片上的每步进度/缺失提示：以后端算为准。

    和前端 `utils/progress.js` 的 deriveStepStatus 同一条规则（状态、文案、进度
    形状都对得上），改了一边要改另一边。输入是 list() 读到的原始 dict（没经过
    normalize），所以全是防御式取值——缺块就当没做，不报错。
    """
    rows = _rows_of(value)
    roles = _roles_of(value)
    voice = _block(value, 'voice')
    subtitle = _block(value, 'subtitle')
    assets = _block(value, 'assets')
    export = _block(value, 'export')
    steps = []
    if not rows:
        steps.append(dict(id=1, state='todo', detail='还没有台词', missing='还没有台词',
                          progress=None))
    else:
        steps.append(dict(id=1, state='done', detail=f'{len(rows)} 行 · {len(roles)} 个角色',
                          missing=None, progress=None))
    if not rows:
        steps.append(dict(id=2, state='todo', detail='先写好剧本', missing='先写好剧本',
                          progress=None))
    elif _voice_mode(value) == 'whole':
        if _block(voice, 'whole').get('wav'):
            steps.append(dict(id=2, state='done', detail='整段语音已生成', missing=None,
                              progress={'done': 1, 'total': 1}))
        else:
            steps.append(dict(id=2, state='todo', detail='整段语音还没生成',
                              missing='整段语音还没生成', progress={'done': 0, 'total': 1}))
    else:
        lines = _block(voice, 'lines')
        done = sum(1 for row in rows if _block(lines, row.get('id')).get('wav'))
        if done == len(rows):
            steps.append(dict(id=2, state='done', detail=f'配音 {done}/{len(rows)}',
                              missing=None, progress={'done': done, 'total': len(rows)}))
        else:
            steps.append(dict(id=2, state='partial' if done > 0 else 'todo',
                              detail=f'配音 {done}/{len(rows)}',
                              missing=f'还有 {len(rows) - done} 行没生成语音',
                              progress={'done': done, 'total': len(rows)}))
    if not rows:
        steps.append(dict(id=3, state='todo', detail='先写好剧本', missing='先写好剧本',
                          progress=None))
    elif _voice_mode(value) == 'whole':
        if len(_block(subtitle, 'whole').get('cues') or []) > 0:
            steps.append(dict(id=3, state='done', detail='整段字幕已生成', missing=None,
                              progress={'done': 1, 'total': 1}))
        else:
            steps.append(dict(id=3, state='todo', detail='整段字幕还没生成',
                              missing='整段字幕还没生成', progress={'done': 0, 'total': 1}))
    else:
        lines = _block(voice, 'lines')
        voiced = [row for row in rows if _block(lines, row.get('id')).get('wav')]
        if not voiced:
            steps.append(dict(id=3, state='todo', detail='先去配音', missing='先去配音',
                              progress=None))
        else:
            sub_lines = _block(subtitle, 'lines')
            done = sum(1 for row in voiced
                       if len(_block(sub_lines, row.get('id')).get('cues') or []) > 0)
            if done == len(voiced):
                steps.append(dict(id=3, state='done', detail=f'字幕 {done}/{len(voiced)}',
                                  missing=None,
                                  progress={'done': done, 'total': len(voiced)}))
            else:
                steps.append(dict(id=3, state='partial' if done > 0 else 'todo',
                                  detail=f'字幕 {done}/{len(voiced)}',
                                  missing=f'还有 {len(voiced) - done} 行没对字幕',
                                  progress={'done': done, 'total': len(voiced)}))
    if not roles:
        steps.append(dict(id=4, state='todo', detail='先在剧本里加角色',
                          missing='先在剧本里加角色', progress=None))
    else:
        cast = _block(assets, 'cast')
        done = sum(1 for role in roles if _block(cast, role.get('id')).get('portraitDir'))
        if done == len(roles):
            steps.append(dict(id=4, state='done', detail=f'立绘 {done}/{len(roles)}',
                              missing=None, progress={'done': done, 'total': len(roles)}))
        else:
            steps.append(dict(id=4, state='partial' if done > 0 else 'todo',
                              detail=f'立绘 {done}/{len(roles)}',
                              missing=f'还有 {len(roles) - done} 个角色没配立绘',
                              progress={'done': done, 'total': len(roles)}))
    if export.get('lastExportAt') or export.get('draftDir'):
        steps.append(dict(id=5, state='done', detail='已导出', missing=None, progress=None))
    else:
        steps.append(dict(id=5, state='todo', detail='还没导出过', missing='还没导出过',
                          progress=None))
    for step, label in zip(steps, STEP_LABELS):
        step['label'] = label
    return steps


def _number(value, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float('inf'), float('-inf')):   # NaN / inf
        return default
    return min(max(number, low), high)


def _asset(value, label: str, text_fields, number_fields) -> dict:
    """背景/BGM 这种"一个文件 + 几个参数"的块。字段不认识就回默认，不报错。"""
    block = dict(value) if isinstance(value, dict) else {}
    result = {}
    for name, limit, default in text_fields:
        result[name] = _text(block.get(name), limit, label + name, default)
    for name, low, high, default in number_fields:
        result[name] = _number(block.get(name), low, high, default)
    return result


def _background(value):
    block = _asset(value, '背景', [('path', 500, ''), ('fit', 20, 'cover')], [])
    if block['fit'] not in ('cover', 'contain', 'stretch'):
        block['fit'] = 'cover'
    return block


def _bgm(value):
    return _asset(value, 'BGM', [('path', 500, '')],
                  [('volume', 0.0, 1.0, 0.18), ('fadeIn', 0.0, 10.0, 1.0), ('fadeOut', 0.0, 10.0, 1.5)])


class ForgeProject:
    def __init__(self, root):
        self.root = Path(root)
        self.trash = self.root / 'trash'
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    # ===== 读 =====
    def load(self, ident):
        path = self._file(ident)
        if not path.is_file():
            raise ValueError('项目不存在或已被删除')
        try:
            value = json.loads(path.read_text('utf-8'))
        except (OSError, ValueError) as error:
            raise ValueError(f'项目文件读取失败：{error}') from error
        return self.normalize(value)

    def list(self):
        items = []
        for path in self.root.glob('*.json'):
            try:
                value = json.loads(path.read_text('utf-8'))
            except (OSError, ValueError):
                continue
            if not isinstance(value, dict):
                continue
            script = value.get('script') if isinstance(value.get('script'), dict) else {}
            rows = script.get('rows') if isinstance(script.get('rows'), list) else []
            roles = value.get('roles') if isinstance(value.get('roles'), list) else []
            items.append(dict(id=path.stem, name=str(value.get('name') or '未命名项目')[:60],
                              kind=value.get('kind') if value.get('kind') in KINDS else 'drama',
                              stage=_stage_for_version(value),
                              updatedAt=str(value.get('updatedAt') or ''),
                              rows=len(rows), roles=len(roles), size=path.stat().st_size,
                              steps=step_statuses(value)))
        items.sort(key=lambda item: (item['updatedAt'], item['id']), reverse=True)
        return dict(items=items)

    def last(self):
        items = self.list()['items']
        return dict(project=self.load(items[0]['id']) if items else None)

    # ===== 写 =====
    def new(self, payload=None):
        payload = payload if isinstance(payload, dict) else {}
        kind = payload.get('kind') if payload.get('kind') in KINDS else 'drama'
        name = _text(payload.get('name'), 60, '项目名称').strip()
        stamp = _now()
        project = dict(version=PROJECT_VERSION, id=uuid.uuid4().hex,
                       name=name or ('剧情项目' if kind == 'drama' else '口播项目'),
                       kind=kind, stage=1, createdAt=stamp, updatedAt=stamp,
                       # 口播是整段配音，对话是逐句配音
                       audioMode='whole' if kind == 'monologue' else 'perLine',
                       background=_background(None), bgm=_bgm(None),
                       roles=[], script=dict(mode=kind, rows=[]),
                       inspiration=dict(messages=[], conclusion=''),
                       voice={}, subtitle={}, assets={}, export={})
        with self.lock:
            self._write(project)
        return project

    def save(self, payload):
        if not isinstance(payload, dict):
            raise ValueError('项目数据格式不正确')
        source = payload.get('project') if isinstance(payload.get('project'), dict) else payload
        with self.lock:
            project = self.normalize(source)
            # 创建时间以磁盘上的为准，前端改不动它。
            existing = self._file(project['id'])
            if existing.is_file():
                try:
                    created = json.loads(existing.read_text('utf-8')).get('createdAt')
                except (OSError, ValueError):
                    created = None
                if isinstance(created, str) and created:
                    project['createdAt'] = created
            project['updatedAt'] = _now()
            self._write(project)
        return dict(ok=True, project=project)

    def delete(self, ident):
        path = self._file(ident)
        if not path.is_file():
            raise ValueError('项目不存在或已被删除')
        with self.lock:
            self.trash.mkdir(parents=True, exist_ok=True)
            target = self.trash / f'{path.stem}-{datetime.now():%Y%m%d-%H%M%S}.json'
            path.replace(target)
        return dict(ok=True)

    # ===== 规范化 =====
    def normalize(self, value):
        if not isinstance(value, dict):
            raise ValueError('项目数据格式不正确')
        project = dict(value)  # 未知字段原样保留，供后续阶段自己扩展
        ident = value.get('id')
        if not isinstance(ident, str) or not ID_PATTERN.fullmatch(ident):
            raise ValueError('项目编号不正确')
        project['version'] = PROJECT_VERSION
        project['id'] = ident
        project['kind'] = value.get('kind') if value.get('kind') in KINDS else 'drama'
        project['name'] = _text(value.get('name'), 60, '项目名称').strip() or '未命名项目'
        project['stage'] = _stage_for_version(value)
        for field in ('createdAt', 'updatedAt'):
            project[field] = _text(value.get(field), 40, '时间') or _now()
        project['roles'] = self._roles(value.get('roles'))
        project['script'] = self._script(value.get('script'), project['roles'])
        project['inspiration'] = self._inspiration(value.get('inspiration'))
        # 配音模式：口播=整段一条，对话=逐句一条。老项目没有这个字段就按类型推。
        mode = value.get('audioMode')
        project['audioMode'] = mode if mode in AUDIO_MODES else (
            'whole' if project['kind'] == 'monologue' else 'perLine')
        project['background'] = _background(value.get('background'))
        project['bgm'] = _bgm(value.get('bgm'))
        for field in ('voice', 'subtitle', 'assets', 'export'):
            block = value.get(field)
            project[field] = block if isinstance(block, dict) else {}
        return project

    @staticmethod
    def _roles(value):
        if value is None:
            return []
        if not isinstance(value, list) or len(value) > MAX_ROLES:
            raise ValueError(f'角色数量应为 0–{MAX_ROLES}')
        roles, seen = [], set()
        for item in value:
            if not isinstance(item, dict):
                raise ValueError('角色格式不正确')
            ident = item.get('id')
            if not isinstance(ident, str) or not LOCAL_ID_PATTERN.fullmatch(ident):
                raise ValueError('角色编号不正确')
            if ident in seen:
                raise ValueError('角色编号重复')
            seen.add(ident)
            name = _text(item.get('name'), 30, '角色名').strip()
            if not name:
                raise ValueError('角色名不能为空')
            role = dict(item)
            role.update(id=ident, name=name,
                        color=_text(item.get('color'), 20, '角色颜色'),
                        voiceId=_text(item.get('voiceId'), 64, '角色音色'),
                        portraitDir=_text(item.get('portraitDir'), 300, '角色立绘目录'),
                        note=_text(item.get('note'), 200, '角色备注'))
            roles.append(role)
        return roles

    @staticmethod
    def _script(value, roles):
        value = value if isinstance(value, dict) else {}
        mode = value.get('mode') if value.get('mode') in KINDS else 'drama'
        rows_value = value.get('rows')
        if rows_value is None:
            rows_value = []
        if not isinstance(rows_value, list) or len(rows_value) > MAX_ROWS:
            raise ValueError(f'台词数量应为 0–{MAX_ROWS}')
        known = {role['id'] for role in roles}
        rows, seen = [], set()
        for item in rows_value:
            if not isinstance(item, dict):
                raise ValueError('台词格式不正确')
            ident = item.get('id')
            if not isinstance(ident, str) or not LOCAL_ID_PATTERN.fullmatch(ident):
                raise ValueError('台词编号不正确')
            if ident in seen:
                raise ValueError('台词编号重复')
            seen.add(ident)
            speaker = item.get('roleId') if isinstance(item.get('roleId'), str) else ''
            row = dict(item)
            row.update(id=ident,
                       # 角色被删掉后留下的引用按旁白处理，不让整份存档存不下去。
                       roleId=speaker if speaker in known else '',
                       text=_text(item.get('text'), 4000, '台词'),
                       emotion=_text(item.get('emotion'), 20, '情绪'),
                       time=_text(item.get('time'), 20, '时间码'))
            rows.append(row)
        return dict(value, mode=mode, rows=rows)

    @staticmethod
    def _inspiration(value):
        value = value if isinstance(value, dict) else {}
        messages_value = value.get('messages')
        if messages_value is None:
            messages_value = []
        if not isinstance(messages_value, list) or len(messages_value) > MAX_MESSAGES:
            raise ValueError(f'对话记录应为 0–{MAX_MESSAGES} 条')
        messages = []
        for item in messages_value:
            if not isinstance(item, dict):
                raise ValueError('对话记录格式不正确')
            role = item.get('role') if item.get('role') in ('user', 'assistant', 'system') else 'user'
            messages.append(dict(role=role, content=_text(item.get('content'), 20000, '对话内容')))
        return dict(value, messages=messages,
                    conclusion=_text(value.get('conclusion'), 5000, '方向结论'))

    # ===== 内部 =====
    def _file(self, ident) -> Path:
        if not isinstance(ident, str) or not ID_PATTERN.fullmatch(ident):
            raise ValueError('项目编号不正确')
        return self.root / (ident + '.json')

    def _write(self, project):
        atomic_json(self.root / (project['id'] + '.json'), project)
