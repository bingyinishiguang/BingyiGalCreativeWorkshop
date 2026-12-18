"""把草稿里的"复合片段"展开成普通片段（工具箱读草稿用）。

复合片段在草稿里的形态：
    materials.drafts[] = [{
        id, combination_id, name, type,
        draft: { canvas_config, materials, tracks, duration, ... }   # 一整份嵌套草稿
    }]
时间轴上的片段用 material_id 指向它，`source_timerange` 表示取嵌套草稿的哪一段，
`target_timerange` 表示放在外面时间轴的哪一段。

所以"展开"就是：内层时间 t 映射成外层 target.start + (t - source.start)。
嵌套还可以套嵌套，这里递归处理（最多 8 层，防坏数据打转）。

导出功能不会产生复合片段；这个模块是给"读别人草稿"的工具用的，比如日语字幕对齐。
"""
from __future__ import annotations

import json
from pathlib import Path

US = 1_000_000
MAX_DEPTH = 8


def _us(timerange, key='start') -> int:
    if not isinstance(timerange, dict):
        return 0
    try:
        return int(timerange.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _text_of(material) -> str:
    raw = material.get('content') or ''
    try:
        return (json.loads(raw).get('text') or '').strip()
    except (ValueError, TypeError):
        return str(raw).strip()


def _name_of(material) -> str:
    return str(material.get('name') or material.get('material_name') or Path(
        str(material.get('path') or '')).name or '')


def expand(content, offset: int = 0, depth: int = 0, source=None):
    """返回拍平后的片段列表。

    offset: 外层时间原点（递归时用）
    source: 复合片段的名字链，方便定位"这条来自哪个复合片段"
    """
    if depth > MAX_DEPTH:
        return []
    materials = content.get('materials') or {}
    texts = {item['id']: item for item in materials.get('texts') or []}
    audios = {item['id']: item for item in materials.get('audios') or []}
    videos = {item['id']: item for item in materials.get('videos') or []}
    drafts = {item['id']: item for item in materials.get('drafts') or []}

    result = []
    for track in content.get('tracks') or []:
        kind = track.get('type')
        track_name = track.get('name') or ''
        for segment in track.get('segments') or []:
            material_id = segment.get('material_id')
            target = segment.get('target_timerange') or {}
            start = offset + _us(target, 'start')
            length = _us(target, 'duration')
            # 复合片段的引用藏在 extra_material_refs 里（片段本身指向一个空的占位素材）
            refs = segment.get('extra_material_refs') or []
            compound_id = material_id if material_id in drafts else next(
                (ref for ref in refs if ref in drafts), None)
            if compound_id:
                # 复合片段：进到嵌套草稿里，把内层时间换算成外层时间
                nested = drafts[compound_id]
                inner = nested.get('draft') or {}
                source_window = _us(segment.get('source_timerange') or {}, 'start')
                shift = start - source_window
                name = nested.get('name') or _name_of(videos.get(material_id) or {}) or '复合片段'
                result.extend(expand(inner, shift, depth + 1,
                                     (source + ' > ' if source else '') + name))
                continue
            item = {'compact': False, 'depth': depth, 'source': source or '',
                    'track_type': kind, 'track_name': track_name,
                    'start': round(start / US, 3), 'end': round((start + length) / US, 3),
                    'material_id': material_id}
            if kind == 'text':
                material = texts.get(material_id) or {}
                item.update(kind=material.get('type') or 'text', text=_text_of(material))
            elif kind == 'audio':
                material = audios.get(material_id) or {}
                item.update(kind='audio', name=_name_of(material), path=material.get('path') or '')
            elif kind == 'video':
                material = videos.get(material_id) or {}
                item.update(kind=material.get('type') or 'video', name=_name_of(material),
                            path=material.get('path') or '')
            else:
                item.update(kind=kind or 'unknown')
            result.append(item)
    return result


def subtitle_cues(content):
    """只取字幕/文字，按时间排好——给"日语字幕对齐"这类工具直接用。"""
    cues = [item for item in expand(content) if item['kind'] in ('text', 'subtitle') and item.get('text')]
    cues.sort(key=lambda item: (item['start'], item['end']))
    return cues


def audio_clips(content):
    """只取音频片段（含复合片段里的），带文件名，方便按 wav 名认说话人。"""
    clips = [item for item in expand(content) if item['kind'] == 'audio']
    clips.sort(key=lambda item: item['start'])
    return clips


def compound_names(content):
    """草稿里有哪些复合片段（不展开，只看清单）。"""
    return [item.get('name') or '复合片段'
            for item in (content.get('materials') or {}).get('drafts') or []]


if __name__ == '__main__':
    import subprocess
    import sys
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        r'F:\JianyingProProjects\draft\JianyingPro Drafts\EP05_工坊导出验证\draft_content.json')
    work = Path(__file__).with_name('_expand_tmp.json')
    subprocess.run([sys.executable, str(Path(__file__).with_name('draft_codec_worker.py')), 'dec',
                    r'F:\JianyingPro\7.2.2.53989', str(source), str(work)],
                   check=True, capture_output=True, timeout=180)
    data = json.loads(work.read_text(encoding='utf-8-sig'))
    print('复合片段:', compound_names(data))
    for item in expand(data)[:12]:
        print(f"  [{item['track_type']}] {item['start']:>7.2f}~{item['end']:>7.2f} "
              f"{item.get('text') or item.get('name') or ''}  ← {item['source'] or '主时间轴'}")
    work.unlink(missing_ok=True)
