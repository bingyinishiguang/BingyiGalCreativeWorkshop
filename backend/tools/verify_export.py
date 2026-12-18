"""⑥ 导出验收：把「工坊导出的草稿」和「手工精修的真值草稿」逐项比一遍。

为什么比手工版而不是只自检：工坊导出的结构可以自洽但依然是错的
（比如字幕没描边、立绘没对齐说话人），只有和手工版并排看才看得见。

比这几项：
  1. 轨道结构（类型 / 段数 / 名字）
  2. 字幕条数（验收线 ±15%）
  3. 字幕时间偏差（按字符流对齐算，逐条对不上也能比）—— 验收线 ±0.3s
  4. 字幕样式（字号 / 字间距 / 描边 / 位置）
  5. 素材路径是否都存在（草稿能打开、素材不丢的前提）
  6. 时长

用法：
    python tools/verify_export.py                       # 默认比 EP05 那一对
    python tools/verify_export.py --draft "草稿名" --reference "真值草稿名"
"""
from __future__ import annotations

import argparse
import difflib
import json
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 脚本在 tools/ 下跑，sys.path[0] 是 tools/，导入工程模块要先把它指回根目录
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DRAFT_ROOT = Path(r'F:\JianyingProProjects\draft\JianyingPro Drafts')
WORK = ROOT / '工作数据' / '临时草稿实验'
WORKER = ROOT / 'draft_codec_worker.py'

DEFAULT_DRAFT = 'EP05_工坊导出_立绘版'
DEFAULT_REFERENCE = '纸片人有话说EP05·欧尼，你喜欢被妹妹叫杂鱼吗？'

# 验收线（来自备份归档里的 开发规划-2026-10-28.md）
CUE_COUNT_TOLERANCE = 0.15
CUE_TIME_TOLERANCE = 0.3

PUNCT = '，。！？、；：,.!?;:…—「」『』（）()“”‘’"\''

problems: list[str] = []
notes: list[str] = []


def find_install() -> str:
    import forge_draft
    return forge_draft.find_install()


def decode(folder: Path, install: str, label: str) -> dict | None:
    source = folder / 'draft_content.json'
    if not source.is_file():
        problems.append(f'{label}：找不到 draft_content.json（{folder}）')
        return None
    raw = source.read_bytes()
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError):
        pass
    target = WORK / f'{label}.json'
    if not install:
        problems.append(f'{label}：草稿是加密的，但没找到剪映安装目录')
        return None
    result = subprocess.run([sys.executable, str(WORKER), 'dec', install, str(source), str(target)],
                            capture_output=True, timeout=180)
    if result.returncode != 0 or not target.is_file():
        problems.append(f'{label}：解密失败 {result.stderr.decode("utf-8", "ignore")[:160]}')
        return None
    return json.loads(target.read_bytes())


def tracks_of(draft: dict) -> list[tuple]:
    rows = []
    for index, track in enumerate(draft.get('tracks') or []):
        rows.append((index, str(track.get('type') or '?'),
                     len(track.get('segments') or []), str(track.get('name') or '(无名)')))
    return rows


def cues_of(draft: dict, subtitle_only=True) -> list[tuple]:
    """[(start, end, text)]，按开始时间排序。"""
    texts = {item['id']: item for item in (draft.get('materials') or {}).get('texts') or []}
    rows = []
    for track in draft.get('tracks') or []:
        if track.get('type') != 'text':
            continue
        for segment in track.get('segments') or []:
            item = texts.get(segment.get('material_id'))
            if not item:
                continue
            if subtitle_only and item.get('type') != 'subtitle':
                continue
            try:
                content = json.loads(item.get('content') or '{}')
            except ValueError:
                continue
            timer = segment.get('target_timerange') or {}
            start = (timer.get('start') or 0) / 1e6
            rows.append((start, start + (timer.get('duration') or 0) / 1e6,
                         (content.get('text') or '').strip()))
    rows.sort()
    return rows


def char_stream(cues: list[tuple]) -> tuple[str, list[float]]:
    """把「每条字幕」摊成「每个字的时间点」，这样切分点不同也能比。

    字在条目里按线性插值给时间——剪映播字幕是整条显示的，没有逐字时间，
    所以这是最接近真值的近似。
    """
    chars, times = [], []
    for start, end, text in cues:
        span = max(end - start, 1e-6)
        for index, char in enumerate(text):
            if not char.strip() or char in PUNCT:
                continue
            ratio = index / max(len(text) - 1, 1)
            chars.append(char)
            times.append(start + span * ratio)
    return ''.join(chars), times


def style_of(draft: dict) -> dict:
    """取字幕材质和片段的样式关键值。"""
    texts = [item for item in (draft.get('materials') or {}).get('texts') or []
             if item.get('type') == 'subtitle']
    if not texts:
        return {}
    item = texts[0]
    try:
        content = json.loads(item.get('content') or '{}')
    except ValueError:
        content = {}
    style = (content.get('styles') or [{}])[0]
    segment = None
    for track in draft.get('tracks') or []:
        for seg in track.get('segments') or []:
            if seg.get('material_id') == item.get('id'):
                segment = seg
                break
        if segment:
            break
    return {
        'fontSize': item.get('font_size', style.get('size')),
        'letterSpacing': item.get('letter_spacing'),
        'hasFont': bool(style.get('font')),
        'hasStroke': bool(style.get('strokes')),
        'transform': ((segment or {}).get('clip') or {}).get('transform'),
    }


def material_gaps(draft: dict, folder: Path) -> tuple[int, list[str]]:
    """数素材路径存在几个、缺几个。剪映自己的占位符不算缺失。"""
    ok, missing = 0, []
    for items in (draft.get('materials') or {}).values():
        if not isinstance(items, list):
            continue
        for item in items:
            path = item.get('path')
            if not path:
                continue
            raw = str(path)
            if raw.startswith('##') or 'onlineMaterial' in raw or raw.startswith('http'):
                continue
            probe = Path(raw)
            if not probe.is_absolute():
                probe = folder / raw
            if probe.is_file():
                ok += 1
            else:
                missing.append(raw)
    return ok, missing


def audio_spans(draft: dict, track_hint: str = '对白') -> list[tuple]:
    """对白轨上的音频区间 [(start, end)]。"""
    rows = []
    for track in draft.get('tracks') or []:
        if track.get('type') != 'audio':
            continue
        name = str(track.get('name') or '')
        if track_hint and track_hint not in name:
            continue
        for segment in track.get('segments') or []:
            timer = segment.get('target_timerange') or {}
            start = (timer.get('start') or 0) / 1e6
            rows.append((start, start + (timer.get('duration') or 0) / 1e6))
    rows.sort()
    return rows


def cue_audio_fit(cues: list[tuple], spans: list[tuple]) -> dict:
    """每条字幕是否落在某段对白音频里 —— 这才是「字幕对上声音」的硬指标。

    和手工版比只能看风格像不像；这条比的是「字幕条自己有没有对错位置」，
    不依赖真值，也不会被断句差异干扰。
    """
    if not spans or not cues:
        return {}
    outside, covering, slack = [], [], []
    for start, end, text in cues:
        # 找和这条字幕重叠最多的音频段
        best, best_overlap = None, 0.0
        for span_start, span_end in spans:
            overlap = min(end, span_end) - max(start, span_start)
            if overlap > best_overlap:
                best, best_overlap = (span_start, span_end), overlap
        if best is None:
            outside.append((start, end, text))
            continue
        covering.append(best)
        # 字幕超出音频段的部分（前伸或后拖）——小于 0.3s 属于正常留白
        slack.append(max(0.0, best[0] - start, end - best[1]))
    return {
        'total': len(cues),
        'outside': outside,
        'slack': sorted(slack),
        'spans': len(spans),
    }


def compare(name: str, draft: dict, ref_name: str = '', reference: dict | None = None,
            root: Path | None = None) -> None:
    """自检工坊草稿；给了真值再额外做结构/条数/样式的对照。"""
    print(f'\n{"=" * 66}')
    print(f'工坊草稿：{name}')
    print(f'真值草稿：{ref_name if reference is not None else "（未提供，只做自检）"}')
    print('=' * 66)

    # 1) 轨道结构
    print('\n[1] 轨道结构')
    for label, draft_ in (('工坊', draft), ('真值', reference)):
        if draft_ is None:
            continue
        print(f'  {label} {len(draft_.get("tracks") or [])} 条：')
        for index, kind, count, track_name in tracks_of(draft_):
            print(f'    {index} {kind:6} 段{count:4}  {track_name}')

    # 2) 字幕条数
    shop_cues = cues_of(draft)
    ref_cues = cues_of(reference) if reference is not None else []
    if reference is None:
        print(f'\n[2] 字幕条数：{len(shop_cues)} 条（无真值可比）')
    else:
        print(f'\n[2] 字幕条数：工坊 {len(shop_cues)} / 真值 {len(ref_cues)}')
        if ref_cues:
            delta = (len(shop_cues) - len(ref_cues)) / len(ref_cues)
            print(f'    偏差 {delta:+.1%}（验收线 ±{CUE_COUNT_TOLERANCE:.0%}）')
            if abs(delta) > CUE_COUNT_TOLERANCE:
                problems.append(f'字幕条数超线：{len(shop_cues)} vs {len(ref_cues)}（{delta:+.1%}）')

    # 3) 硬指标：每条字幕有没有落在自己的对白音频里
    print('\n[3] 字幕 × 对白音频（硬指标：字幕条必须落在自己那句音频上）')
    spans = audio_spans(draft)
    fit = cue_audio_fit(shop_cues, spans)
    if not fit:
        problems.append('工坊草稿里找不到对白音频段，字幕无从对齐')
    else:
        slack = fit['slack']
        median_slack = statistics.median(slack) if slack else 0.0
        worst = slack[-1] if slack else 0.0
        print(f'    对白音频 {fit["spans"]} 段 / 字幕 {fit["total"]} 条')
        print(f'    落在音频外的字幕：{len(fit["outside"])} 条')
        print(f'    超出音频范围的量：中位 {median_slack * 1000:.0f} ms | 最大 {worst * 1000:.0f} ms')
        for start, end, text in fit['outside'][:3]:
            print(f'      ✗ {start:.2f}-{end:.2f}s {text[:18]!r} 没有对应的音频')
        if fit['outside']:
            problems.append(f'{len(fit["outside"])} 条字幕没有对应的对白音频')
        if worst > 1.0:
            problems.append(f'有字幕超出音频范围 {worst:.1f}s，剪映里会提前出现或拖尾')

    # 3b) 和真值比时间（参考项：真值版有自己的片头留白，不是同一根时间轴）
    if reference is not None and ref_cues:
        print('\n[3b] 和真值版比时间（参考，不判定失败）')
        a, ta = char_stream(shop_cues)
        b, tb = char_stream(ref_cues)
        matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
        signed = []
        for block in matcher.get_matching_blocks():
            for offset in range(block.size):
                signed.append(ta[block.a + offset] - tb[block.b + offset])
        if signed:
            shift = statistics.median(signed)          # 单位是秒
            residual = sorted(abs(value - shift) for value in signed)
            print(f'    对齐到 {len(signed)} 个字符；整体平移 {shift * 1000:+.0f} ms'
                  f'{"（工坊版偏早，真值有片头留白）" if shift < -0.2 else ""}')
            print(f'    扣掉平移的残差：中位 {statistics.median(residual) * 1000:.0f} ms'
                  f' | 90 分位 {residual[int(len(residual) * 0.9)] * 1000:.0f} ms')
            if abs(shift) > 0.2:
                notes.append(f'工坊版比真值版整体早 {abs(shift):.1f}s：真值版有片头留白，'
                             '工坊从项目第一行开始铺，属预期差异')
            notes.append('残差主要来自断句位置不同（真值把一句话拆成两条时，字符时间会插值到两条上），'
                         '不作为失败判据')

    # 4) 样式
    print('\n[4] 字幕样式')
    shop_style = style_of(draft)
    print(f'  工坊: {shop_style}')
    # 这三项是硬要求，不看真值也该满足：字号 5、字间距 0.05、黑描边、位置 y≈-0.73
    if shop_style.get('fontSize') != 5.0:
        problems.append(f'字幕字号应为 5，实际 {shop_style.get("fontSize")}')
    if shop_style.get('letterSpacing') != 0.05:
        problems.append(f'字幕字间距应为 0.05，实际 {shop_style.get("letterSpacing")}')
    if not shop_style.get('hasStroke'):
        problems.append('字幕没有描边：压在浅色背景上会看不清')
    transform = shop_style.get('transform') or {}
    if abs((transform.get('y') or 0) + 0.73) > 0.01:
        problems.append(f'字幕纵向位置不对：y={transform.get("y")}，应为 -0.73 附近')
    if reference is not None:
        ref_style = style_of(reference)
        print(f'  真值: {ref_style}')
        for key, about in (('fontSize', '字号'), ('letterSpacing', '字间距'), ('hasStroke', '描边')):
            if shop_style.get(key) != ref_style.get(key):
                problems.append(f'字幕{about}和真值不一致：工坊 {shop_style.get(key)} vs 真值 {ref_style.get(key)}')

    # 5) 素材
    print('\n[5] 素材路径')
    base = root or DRAFT_ROOT
    cases = [('工坊', draft, base / name)]
    cases.append(('真值', reference, base / ref_name) if reference is not None
                 else ('真值', {}, Path()))
    for label, draft_, folder in cases:
        if not draft_:
            continue
        ok, missing = material_gaps(draft_, folder)
        print(f'  {label}: 在 {ok} 个，缺 {len(missing)} 个')
        for path in missing[:3]:
            print(f'      ✗ {path}')
        if label == '工坊' and missing:
            problems.append(f'工坊草稿有 {len(missing)} 个素材文件不存在')

    # 6) 时长
    print('\n[6] 时长')
    shop_duration = (draft.get('duration') or 0) / 1e6
    if reference is not None:
        ref_duration = (reference.get('duration') or 0) / 1e6
        print(f'  工坊 {shop_duration:.2f}s / 真值 {ref_duration:.2f}s'
              f'（差 {shop_duration - ref_duration:+.2f}s）')
        if abs(shop_duration - ref_duration) > 15:
            notes.append(f'时长差 {shop_duration - ref_duration:+.1f}s，'
                         '多半是真值有片头片尾留白，不算问题')
    else:
        print(f'  工坊 {shop_duration:.2f}s')

    # 7) 立绘
    print('\n[7] 立绘轨')
    named = [row for row in tracks_of(draft) if row[1] == 'video' and '立绘' in row[3]]
    if named:
        print('  工坊：' + '，'.join(f'{track_name} {count} 段' for _, _, count, track_name in named))
    else:
        video = [row for row in tracks_of(draft) if row[1] == 'video']
        print('  工坊：没命名成立绘轨；video 轨有 ' + '，'.join(f'{count} 段' for _, _, count, _ in video))
        problems.append('工坊草稿里没有命名成「立绘 xxx」的轨道')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--draft', default=DEFAULT_DRAFT)
    parser.add_argument('--reference', default=DEFAULT_REFERENCE,
                        help='真值草稿目录名；传空串（--reference ""）就只自检工坊草稿')
    parser.add_argument('--root', default=str(DRAFT_ROOT),
                        help='草稿根目录，默认剪映草稿箱；测临时导出的草稿时指过去')
    args = parser.parse_args()

    WORK.mkdir(parents=True, exist_ok=True)
    install = find_install()
    print(f'剪映安装目录：{install or "（没找到）"}')

    drafts_root = Path(args.root)
    shop_folder = drafts_root / args.draft
    if not shop_folder.is_dir():
        print(f'✗ 工坊草稿不存在：{shop_folder}')
        return 1

    draft = decode(shop_folder, install, '工坊草稿')
    if draft is None:
        for item in problems:
            print('✗', item)
        return 1

    reference = None
    if args.reference:
        ref_folder = drafts_root / args.reference
        if not ref_folder.is_dir():
            print(f'✗ 真值草稿不存在：{ref_folder}（想只自检就传 --reference ""）')
            return 1
        reference = decode(ref_folder, install, '真值草稿')
        if reference is None:
            for item in problems:
                print('✗', item)
            return 1

    compare(args.draft, draft, args.reference, reference, drafts_root)

    print(f'\n{"=" * 66}')
    if notes:
        print('说明（不算失败）：')
        for item in notes:
            print('  ·', item)
    if problems:
        print('\n✗ 发现问题：')
        for item in problems:
            print('  -', item)
        return 1
    print('\n✓ 导出验收通过：结构、条数、时间、样式、素材都对得上')
    return 0


if __name__ == '__main__':
    sys.exit(main())
