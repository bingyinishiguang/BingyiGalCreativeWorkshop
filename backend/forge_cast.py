"""立绘库索引（⑤ 素材绑定用）。

各家素材包的命名不统一，实测到的四种：
    天音_姿势A_YES服_差分1_害羞.png            （位置：姿势/服装/差分/表情）
    华乃_姿势A_kan_a0200_害羞.png              （中间是作品内部编码）
    恵凪_恵凪a_アウター_动作1_害羞.png          （用「动作1」，顺序也不同）
    白羽_侧身_011101_001.png                   （没有服装/差分，表情是数字）

所以不按固定位置切，改成按词解析：
1. 去掉开头的角色名
2. 去掉结尾的变体后缀（`_22h`、`_001`、`_a0006h` 这类）
3. **最后一段就是表情**，前面的所有段合起来当「立绘组」

这样每种包都能用，界面也简化成"选组 + 选表情"两个下拉。只读索引，不改文件。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import media_paths

# 开发机上的立绘库位置；设置里选过就用设置里的（见 media_paths）。
DEFAULT_ROOT = Path(r'F:\Assets\人物立绘\Galgame角色')
VARIANT = re.compile(r'^(?:\d{1,3}[a-z]?|[a-z]\d{3,}h?)$', re.I)

EMOTION_MAP = {
    '认真': '认真', '开心': '微笑', '大笑': '微笑', '沉思': '思考', '惊讶': '惊讶',
    '嫌弃': '生气', '害羞': '害羞', '平静': '平静', '思考': '思考', '难过': '难过',
    '生气': '生气', '得意': '微笑',
}
FALLBACK = '平静'


def default_root() -> Path:
    """立绘库根：设置里的为准，没设置就退回开发机上那个位置。"""
    return Path(media_paths.get('cast') or DEFAULT_ROOT)


def _root(root=None) -> Path:
    return Path(str(root)) if root else default_root()


# ===== 立绘档案：人工命名优先于模型/文件名 =====
# 用户看过图之后起的名字，比大模型识图准；记在这里，重新扫描也照样生效，
# 换个项目、换台机器（把档案文件带走）都能复用。
ARCHIVE = Path(__file__).resolve().parent / '工作数据' / '立绘档案.json'


def _archive_path(root=None) -> Path:
    base = Path(str(root)) if root else None
    return base if base else ARCHIVE


def load_archive(root=None):
    """档案结构：{"作品/角色/文件名.png": {"expression": "惊讶", "note": "", "updatedAt": "..."}}"""
    path = _archive_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_archive(data, root=None):
    path = _archive_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    return path


def _archive_key(work, role, filename) -> str:
    return f'{work}/{role}/{filename}'


def label(work, role, filename: str, expression: str, note: str = '', root=None, library=None):
    """记下"这张图实际是什么表情"。不动物文件，只写档案；下次扫描就按这个名字算。"""
    expression = str(expression or '').strip()
    if not expression or len(expression) > 20:
        raise ValueError('表情名不能为空，也不能超过 20 个字')
    folder = _root(library) / str(work) / str(role)
    target = folder / str(filename)
    if not target.is_file():
        raise ValueError('立绘文件不存在')
    data = load_archive(root)
    data[_archive_key(work, role, filename)] = {
        'expression': expression,
        'note': str(note or '')[:200],
        'updatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    save_archive(data, root)
    return {'key': _archive_key(work, role, filename), 'expression': expression,
            'count': len(data)}


def apply_archive(groups, work, role, archive):
    """把档案里的名字覆盖到扫描结果上（人工命名优先）。"""
    for filename_key, entry in archive.items():
        parts = filename_key.split('/')
        if len(parts) != 3 or parts[0] != work or parts[1] != role:
            continue
        expression = entry.get('expression')
        if not expression:
            continue
        filename = parts[2]
        for group, faces in list(groups.items()):
            for known, path in list(faces.items()):
                if path.name != filename or known == expression:
                    continue
                faces.pop(known)
                faces[expression] = path
    return groups


def parse_name(filename: str):
    """文件名 → (立绘组, 表情)；认不出返回 None。"""
    tokens = Path(filename).stem.split('_')
    if len(tokens) < 2:
        return None
    tokens = tokens[1:]                      # 去掉角色名前缀
    while len(tokens) > 2 and VARIANT.match(tokens[-1]):
        tokens.pop()
    if len(tokens) < 2:
        return None
    return '_'.join(tokens[:-1]), tokens[-1]


def _scan(folder: Path):
    groups = {}
    for path in sorted(folder.glob('*.png')):
        parsed = parse_name(path.name)
        if not parsed:
            continue
        group, expression = parsed
        groups.setdefault(group, {})[expression] = path
    return groups


def works(root=None):
    base = _root(root)
    if not base.is_dir():
        raise ValueError('立绘库目录不存在：' + str(base))
    items = []
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        roles = []
        for child in sorted(folder.iterdir()):
            if not child.is_dir() or child.name.startswith(('_', '.')):
                continue
            if any(parse_name(path.name) for path in child.glob('*.png')):
                roles.append(child.name)
        if roles:
            items.append({'work': folder.name, 'roles': roles})
    return {'root': str(base), 'items': items}


def expressions(work, role, root=None, archive_root=None):
    """返回该角色的立绘组清单、每组有哪些表情。人工命名会覆盖文件名里的。"""
    base = _root(root)
    folder = base / str(work) / str(role)
    if not folder.is_dir():
        raise ValueError(f'找不到立绘目录：{work} / {role}')
    groups = apply_archive(_scan(folder), str(work), str(role), load_archive(archive_root))
    if not groups:
        raise ValueError(f'{work} / {role} 里没有认得出命名的立绘')
    grid = {name: sorted(faces) for name, faces in groups.items()}
    all_faces = sorted({face for faces in grid.values() for face in faces})
    # files 是「组 → {表情: 文件名}」：名字是人工改的，会变；文件名才是稳定标识，
    # 素材档案（收藏 / 标签）必须按文件名记，否则改一次名收藏就全丢了。
    files = {name: {face: groups[name][face].name for face in grid[name]} for name in grid}
    return {'work': str(work), 'role': str(role), 'folder': str(folder),
            'groups': sorted(grid), 'grid': grid, 'expressions': all_faces,
            'files': files, 'count': sum(len(faces) for faces in grid.values())}


def archive_key(work, role, filename) -> str:
    """素材档案里立绘的 key：作品/角色/文件名。

    和 `立绘档案.json` 用同一套写法，但两份文件各管一件事：
    那份管「这张图叫什么名字」，这份管「我收藏了没、打了什么标签」。
    """
    parts = [str(part or '').strip().replace('\\', '/').strip('/') for part in (work, role, filename)]
    if not all(parts):
        raise ValueError('缺少立绘标识')
    return '/'.join(parts)


def verify_key(key, root=None) -> Path:
    """档案 key → 真实文件；顺手挡住跳出立绘库根目录的路径。"""
    base = _root(root).resolve()
    parts = [part for part in str(key or '').replace('\\', '/').strip().strip('/').split('/') if part]
    if len(parts) != 3:
        raise ValueError('立绘标识应该是「作品/角色/文件名」：' + str(key or ''))
    target = base.joinpath(*parts).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise ValueError('立绘不存在：' + parts[-1])
    return target


def resolve(work, role, group, expression, root=None, archive_root=None):
    """找最接近的一张：同组同表情 → 同组任意 → 任意组同表情 → 第一张。"""
    base = _root(root)
    folder = base / str(work) / str(role)
    if not folder.is_dir():
        raise ValueError(f'找不到立绘目录：{work} / {role}')
    groups = apply_archive(_scan(folder), str(work), str(role), load_archive(archive_root))
    if not groups:
        raise ValueError(f'{work} / {role} 里没有可用的立绘')
    faces = groups.get(group) or {}
    if expression in faces:
        return {'path': str(faces[expression]), 'name': faces[expression].name}
    if faces:
        first = sorted(faces)[0]
        return {'path': str(faces[first]), 'name': faces[first].name}
    for name in sorted(groups):
        faces = groups[name]
        if expression in faces:
            return {'path': str(faces[expression]), 'name': faces[expression].name}
    name = sorted(groups)[0]
    first = sorted(groups[name])[0]
    return {'path': str(groups[name][first]), 'name': groups[name][first].name}


def recommend_expression(emotion: str, available=None):
    wanted = EMOTION_MAP.get((emotion or '').strip(), FALLBACK)
    if available and wanted not in available:
        return FALLBACK if FALLBACK in available else sorted(available)[0]
    return wanted


def rebuild_index(root=None, output=None, now=None):
    """按当前文件名重建索引（json + md）。

    索引是"派生缓存"：文件名才是真源，改了名就重建一次，别让它说谎。
    默认写回立绘库根目录，覆盖 `Galgame角色索引.json/md`。
    """
    import json
    from datetime import datetime

    base = _root(root)
    stamp = now or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    catalog = works(base)
    roles = []
    total = 0
    for item in catalog['items']:
        for role in item['roles']:
            try:
                data = expressions(item['work'], role, base)
            except ValueError:
                continue
            faces = {}
            for group_faces in data['grid'].values():
                for face in group_faces:
                    faces[face] = faces.get(face, 0) + 1
            total += data['count']
            roles.append({'作品': item['work'], '角色': role, '张数': data['count'],
                          '立绘组数': len(data['groups']), '表情': sorted(faces),
                          '各表情数量': dict(sorted(faces.items()))})
    payload = {'说明': '立绘库索引（由 forge_cast.rebuild_index 按当前文件名生成）',
               '生成时间': stamp,
               '用途': '给人看的快照；以软件内的实时扫描为准',
               '总计': {'作品数': len(catalog['items']), '角色数': len(roles), '立绘张数': total},
               '角色列表': roles}
    target_dir = Path(str(output)) if output else (Path(__file__).resolve().parent / '工作数据' / '立绘库索引')
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / 'Galgame角色索引.json'
    md_path = target_dir / 'Galgame角色索引.md'
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    md_path.write_text(_to_markdown(payload), encoding='utf-8')
    return {'json': str(json_path), 'md': str(md_path), 'roles': len(roles), 'files': total,
            'generatedAt': stamp}


def _to_markdown(payload) -> str:
    lines = ['# Galgame 角色立绘索引', '',
             f"> 生成时间：{payload['生成时间']}",
             '> 本文件是快照，**以软件内的实时扫描为准**；改过文件名后重新生成一次即可。', '',
             '## 总览', '',
             '| 作品数 | 角色数 | 立绘张数 |',
             '|---|---|---|',
             f"| {payload['总计']['作品数']} | {payload['总计']['角色数']} | {payload['总计']['立绘张数']} |", '',
             '## 角色列表', '',
             '| 作品 | 角色 | 张数 | 立绘组 | 表情 |',
             '|---|---|---|---|---|']
    for role in payload['角色列表']:
        lines.append(f"| {role['作品']} | {role['角色']} | {role['张数']} | {role['立绘组数']} | "
                     f"{'、'.join(role['表情'])} |")
    return '\n'.join(lines) + '\n'


def rename_portrait(path, new_expression, root=None, archive_root=None):
    """把某张立绘的表情段改成你要的名字（真改文件名）。

    表情是 AI 识图给的，不一定准；剪片子时发现错了就在这里改，
    下次扫描立刻按新名字归类。同名的自动加 _2、_3，不覆盖既有文件。
    """
    base = _root(root).resolve()
    source = Path(str(path)).resolve()
    if not source.is_file():
        raise ValueError('立绘文件不存在')
    if base not in source.parents:
        raise ValueError('只能改立绘库里的文件')
    new_expression = str(new_expression or '').strip()
    if not new_expression or len(new_expression) > 20:
        raise ValueError('表情名不能为空，也不能超过 20 个字')
    if any(char in new_expression for char in '\\/:*?"<>|_'):
        raise ValueError('表情名里不能有 _ \\ / : * ? " < > | 这些字符')

    tokens = source.stem.split('_')
    parsed = parse_name(source.name)
    if not parsed:
        raise ValueError('这个文件名认不出表情段，没法自动改')
    group, expression = parsed
    # 表情段就是从尾部往前数、跳过变体后缀的那一段
    index = len(tokens) - 1
    while index > 1 and VARIANT.match(tokens[index]) and tokens[index] != expression:
        index -= 1
    if tokens[index] != expression:
        index = len(tokens) - 1
        while index > 1 and tokens[index] != expression:
            index -= 1
    tokens[index] = new_expression

    target = source.with_name('_'.join(tokens) + source.suffix)
    counter = 2
    while target.exists() and target != source:
        target = source.with_name('_'.join(tokens) + f'_{counter}' + source.suffix)
        counter += 1
    if target == source:
        return {'path': str(source), 'name': source.name, 'renamed': False}
    source.rename(target)
    # 档案里的旧名字跟着搬到新文件名上，免得档案指向一个已经不在的文件
    try:
        data = load_archive(archive_root)
        stale = [key for key in data if key.endswith('/' + source.name)]
        for key in stale:
            data[key.replace('/' + source.name, '/' + target.name)] = data.pop(key)
        if stale:
            save_archive(data, archive_root)
    except (OSError, ValueError):
        pass
    return {'path': str(target), 'name': target.name, 'renamed': True}


if __name__ == '__main__':
    import sys

    if '--rebuild' in sys.argv:
        # 重建索引快照（不覆盖 F:\Assets 里那份人工整理过的文档）
        print(json.dumps(rebuild_index(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(works()['items'], ensure_ascii=False, indent=2))
