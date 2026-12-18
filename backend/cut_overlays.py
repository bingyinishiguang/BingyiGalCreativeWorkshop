"""全片叠加图片与栏目生成记录的归一化（从 column_workflow 抽出，供粗剪复用）。"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path


def overlay_key(value):
    value = str(value or 'ifgal')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', value):
        raise ValueError('栏目配置编号不正确')
    return value


def normalize_overlays(raw, backgrounds, number, check_media=True):
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError('全片叠加图片最多 16 个')
    result = []
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError('全片叠加图片格式不正确')
        image = str(row.get('image', ''))
        item = backgrounds.get(image) if check_media else {'name': '全片图片'}
        if check_media:
            backgrounds.file(image)
            if item['kind'] != 'image':
                raise ValueError('全片叠加层请选择静态图片')
        if not isinstance(image, str) or not image:
            raise ValueError('全片图片引用为空')
        result.append(dict(image=image, name=str(row.get('name') or item['name'])[:100],
                           left=number(row.get('left', 2), '图片距左边百分比', -100, 100),
                           top=number(row.get('top', 2), '图片距上边百分比', -100, 100),
                           width=number(row.get('width', 12), '图片宽度百分比', .1, 200),
                           rotation=number(row.get('rotation', 0), '图片旋转', -360, 360)))
        if 'slotId' in row:
            result[-1]['slotId'] = overlay_key(row['slotId'])
            if result[-1]['slotId'] in ('background', 'openingBackground', 'bgm', 'voice') or result[-1]['slotId'].startswith('voice-'):
                raise ValueError('全片图片组件编号与内置组件冲突')
    ids = [r['slotId'] for r in result if 'slotId' in r]
    if len(set(ids)) != len(ids):
        raise ValueError('全片图片组件编号重复')
    return result


def overlay_transform(row, width, height, source_width, source_height):
    shown_width = width * row['width'] / 100
    shown_height = shown_width * source_height / source_width
    fit = min(width / source_width, height / source_height)
    scale = shown_width / source_width / fit * 100
    return dict(x=width * row['left'] / 100 + shown_width / 2 - width / 2,
                y=height / 2 - height * row['top'] / 100 - shown_height / 2,
                scaleX=scale, scaleY=scale, rotation=row['rotation'], uniform=True)


def normalize_destinations(raw):
    if not isinstance(raw, dict):
        raise ValueError('栏目输出目录格式不正确')
    result = {}
    for key, label in [('episodeDirectory', '作品目录'), ('draftDirectory', '剪映草稿目录'), ('materialDirectory', '素材目录')]:
        value = str(raw.get(key) or '').strip()
        if value and not Path(value).is_dir():
            raise ValueError(label + '不存在，请选择已有文件夹')
        result[key] = value
    result['presetName'] = str(raw.get('presetName') or '')[:100]
    if raw.get('presetId'):
        result['presetId'] = overlay_key(raw['presetId'])
    return result


def normalize_generation(raw):
    if not isinstance(raw, dict) or type(raw.get('schemaVersion')) is not int or raw.get('schemaVersion') != 1:
        raise ValueError('生成记录格式版本不支持')
    required = ('generator', 'createdAt', 'source', 'effectiveConfig', 'voices', 'episode', 'resolved')
    if any(key not in raw for key in required):
        raise ValueError('生成记录不完整')
    try:
        encoded = json.dumps(raw, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError('生成记录包含无效数据') from error
    if len(encoded.encode('utf-8')) > 4_000_000:
        raise ValueError('生成记录过大')
    return {key: copy.deepcopy(raw[key]) for key in ('schemaVersion',) + required + ('requestId', 'requestDigest', 'assets') if key in raw}
