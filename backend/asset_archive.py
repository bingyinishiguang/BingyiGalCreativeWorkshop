"""素材档案：给 `F:\\Assets` 下那批只读素材旁挂一份收藏 / 标签 / 显示名。

素材文件本身不进库、不搬家、不改名（项目里存的是绝对路径）；
这份档案只记「这个人怎么看这些文件」。

为什么另立一份而不是接现成的 SQLite 库：
背景库、音频库、立绘库里的东西，第⑤阶段（素材绑定）一个都读不到。
档案旁挂在 `forge_assets` 正在用的那套目录上，所以「素材库里能收藏的，
第⑤阶段一定也能选到」。文件删了、档案留着也不影响任何素材能不能用。

写盘用临时文件 + os.replace，坏掉的档案自动备份后当空的用，
绝不因为一个 json 坏了就把素材浏览整页拖垮。
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

NAME = '素材档案.json'
# sprite 和其它几种不同源（它走 forge_cast 的立绘库目录），
# 但「这个人怎么看这批素材」是同一件事，放一份档案里最好找。
KINDS = ('background', 'prop', 'bgm', 'sfx', 'sprite')
MAX_TAGS = 12
MAX_TAG_CHARS = 24
MAX_NAME_CHARS = 60

_lock = threading.RLock()


def default_path() -> Path:
    """档案放在数据目录下。app_paths 在调用时才导入，方便测试替换数据根。"""
    import app_paths
    return app_paths.resolve_data_dir() / NAME


def load(path=None) -> dict:
    target = Path(path) if path else default_path()
    if not target.is_file():
        return {}
    try:
        value = json.loads(target.read_text('utf-8'))
    except (OSError, ValueError):
        # 档案坏了不该拖垮素材浏览：留个备份，然后当空的用
        try:
            target.replace(target.with_suffix('.broken.json'))
        except OSError:
            pass
        return {}
    return value if isinstance(value, dict) else {}


def save(value: dict, path=None) -> Path:
    target = Path(path) if path else default_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=1), 'utf-8')
    os.replace(temp, target)
    return target


def cards(kind: str, path=None) -> dict:
    table = load(path).get(kind)
    return table if isinstance(table, dict) else {}


def _tags(values) -> list[str]:
    if isinstance(values, str):
        values = values.replace('，', ',').replace('、', ',').split(',')
    result = []
    for value in values or []:
        text = str(value).strip()[:MAX_TAG_CHARS]
        if text and text not in result:
            result.append(text)
    return result[:MAX_TAGS]


def _apply(card: dict, patch: dict) -> dict:
    """把 patch 落到一张卡片上。update 和 update_many 共用同一套字段语义。"""
    if 'favorite' in patch:
        card['favorite'] = bool(patch.get('favorite'))
    if 'tags' in patch:
        card['tags'] = _tags(patch.get('tags'))
    # 批量打标签时「给这批都加上某个标签」比「覆盖」常用得多，
    # 所以额外认 addTags / removeTags 两个动作。
    if 'addTags' in patch:
        card['tags'] = _tags(list(card.get('tags') or []) + _tags(patch.get('addTags')))
    if 'removeTags' in patch:
        drop = set(_tags(patch.get('removeTags')))
        card['tags'] = [tag for tag in (card.get('tags') or []) if tag not in drop]
    if 'displayName' in patch:
        card['displayName'] = str(patch.get('displayName') or '').strip()[:MAX_NAME_CHARS]
    card['updatedAt'] = datetime.now().isoformat(timespec='seconds')
    return card


def update(kind: str, key: str, patch: dict, path=None) -> dict:
    """只改传进来的那几个字段，其余原样保留。"""
    if kind not in KINDS:
        raise ValueError('素材类型不正确')
    key = str(key or '').strip()
    if not key:
        raise ValueError('缺少素材标识')
    patch = patch if isinstance(patch, dict) else {}

    with _lock:
        value = load(path)
        table = value.get(kind)
        table = table if isinstance(table, dict) else {}
        card = table.get(key)
        card = dict(card) if isinstance(card, dict) else {}
        _apply(card, patch)
        table[key] = card
        value[kind] = table
        save(value, path)
    return {'kind': kind, 'key': key, 'card': card}


def update_many(kind: str, keys, patch: dict, path=None) -> dict:
    """一次给多个素材写同样的字段。

    批量打标签（79 张背景分「校园 / 夜景 / 教室」）如果走单条循环，
    就是 79 次读盘 + 79 次写盘。这里一次 load / save 收工，
    而且中途不会留下「写了一半」的档案。
    """
    if kind not in KINDS:
        raise ValueError('素材类型不正确')
    patch = patch if isinstance(patch, dict) else {}
    if not patch:
        raise ValueError('没有要改的字段')
    items = []
    for key in keys or []:
        text = str(key or '').strip()
        if text and text not in items:
            items.append(text)
    if not items:
        raise ValueError('请先选中要改的素材')
    if len(items) > 500:
        raise ValueError('一次最多批量修改 500 个素材')

    with _lock:
        value = load(path)
        table = value.get(kind)
        table = table if isinstance(table, dict) else {}
        cards_out = []
        for key in items:
            card = table.get(key)
            card = dict(card) if isinstance(card, dict) else {}
            _apply(card, patch)
            table[key] = card
            cards_out.append({'key': key, 'card': card})
        value[kind] = table
        save(value, path)
    return {'kind': kind, 'count': len(cards_out), 'cards': cards_out}


def annotate(items: list, kind: str, path=None) -> list:
    """把档案里的字段并进 list_assets 的每一项（纯增量，字段名都带默认值）。"""
    table = cards(kind, path)
    for item in items:
        card = table.get(item.get('key') or '')
        card = card if isinstance(card, dict) else {}
        item['favorite'] = bool(card.get('favorite'))
        item['tags'] = list(card.get('tags') or [])
        item['displayName'] = str(card.get('displayName') or '')
    return items
