"""草稿修改页的「字幕样式」：改字号/颜色/描边，保存后草稿里真的变了吗。

只读 + 写到临时目录，不碰你的草稿。跑完自删。

验的事：
1. 载入草稿后样式面板显示的是草稿里的真实值（不是写死的默认值）；
2. 拖滑块会算出「几条字幕会变」；
3. 「恢复原样」能退回去；
4. **只改样式不改字也能保存**（以前会被「还没有改动」拦住）；
5. 保存出来的新草稿，字号/颜色/描边确实是新的值。

跑法：python tools/check_draft_style_ui.py http://127.0.0.1:端口/
"""
from __future__ import annotations

import json
import subprocess
import sys
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import forge_draft                                    # noqa: E402

SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'
WORK = ROOT / '工作数据' / '临时草稿实验'
PUBLISH = WORK / '样式发布根'
NEW_NAME = 'UI自检-样式'
DRAFT = Path(r'F:\JianyingProProjects\draft\JianyingPro Drafts\验收-工坊导出-请打开看')
URL = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:53809/'

problems: list[str] = []
NEW_SIZE = 8.0
NEW_COLOR = '#ffd479'


def decode(draft_content: Path, out: Path) -> dict:
    raw = draft_content.read_bytes()
    try:
        return json.loads(raw)
    except Exception:
        pass
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(ROOT / 'draft_codec_worker.py'), 'dec',
                    forge_draft.find_install(), str(draft_content), str(out)],
                   check=True, capture_output=True)
    return json.loads(out.read_bytes())


def _hex(values):
    """草稿里颜色是 [r,g,b] 的 0~1 浮点，转成 #rrggbb 方便和面板值比。"""
    if not isinstance(values, list) or len(values) != 3:
        return None
    try:
        return '#' + ''.join(f'{max(0, min(255, round(v * 255))):02x}' for v in values)
    except (TypeError, ValueError):
        return None


def subtitle_styles(data: dict) -> list:
    """取字幕轨全部条目的 (字号, 字色, 描边色, 描边宽)。"""
    texts = {m['id']: m for m in data.get('materials', {}).get('texts', [])}
    rows = []
    for track in data.get('tracks') or []:
        if track.get('type') != 'text':
            continue
        for seg in track.get('segments') or []:
            item = texts.get(seg.get('material_id'))
            if not item or item.get('type') != 'subtitle':
                continue
            content = json.loads(item.get('content') or '{}')
            style = (content.get('styles') or [{}])[0]
            # 注意是单数 fill，不是 fills；solid.color 是 0~1 的浮点三元组
            fill = (style.get('fill') or {}).get('content') or {}
            rows.append({
                'size': style.get('size'),
                'color': _hex((fill.get('solid') or {}).get('color')),
                'borderColor': item.get('border_color'),
                'borderWidth': item.get('border_width'),
            })
    return rows


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    PUBLISH.mkdir(parents=True)

    before = subtitle_styles(decode(DRAFT / 'draft_content.json', WORK / 'before.json'))
    print(f'原稿字幕 {len(before)} 条，第一条：{before[0] if before else "无"}')

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1600, 'height': 980})
        errors = []
        page.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
        page.goto(URL, wait_until='networkidle')
        page.wait_for_timeout(900)

        # 进草稿修改页
        page.evaluate('window.forgeOpenDraftEditor && window.forgeOpenDraftEditor()')
        page.wait_for_timeout(1500)
        # 安装目录由 overview 自动探测，不用手填（那段输入框默认是折叠的）

        cards = page.query_selector_all('#draft-list .draft-card')
        print(f'草稿列表 {len(cards)} 个')
        target_card = None
        for card in cards:
            if '验收-工坊' in (card.text_content() or ''):
                target_card = card
                break
        if target_card is None:
            print('✗ 草稿列表里没有「验收-工坊导出-请打开看」')
            browser.close()
            return 1
        target_card.click()
        page.wait_for_timeout(7000)

        # 1) 面板显示的是真实值
        shown = page.evaluate("""() => {
          const block = document.getElementById('draft-style-block');
          return {
            visible: block ? !block.hidden : false,
            size: document.getElementById('draft-style-size')?.value,
            y: document.getElementById('draft-style-y')?.value,
            color: document.getElementById('draft-style-color')?.value,
            borderColor: document.getElementById('draft-style-border-color')?.value,
            borderWidth: document.getElementById('draft-style-border-width')?.value,
            fontOptions: document.querySelectorAll('#draft-style-font option').length,
            state: (document.getElementById('draft-style-state')?.textContent || '').trim(),
          };
        }""")
        print(f'[1] 样式面板 {shown}')
        if not shown['visible']:
            problems.append('样式面板没显示出来')
        if abs(float(shown['size']) - 5.0) > 0.01:
            problems.append(f'字号显示 {shown["size"]}，草稿里是 5')
        if abs(float(shown['borderWidth']) - 0.08) > 0.001:
            problems.append(f'描边宽度显示 {shown["borderWidth"]}，草稿里是 0.08')
        if abs(float(shown['y']) - (-0.72963)) > 0.01:
            problems.append(f'纵向位置显示 {shown["y"]}，草稿里是 -0.72963')
        if shown['color'].lower() != '#ffffff':
            problems.append(f'字色显示 {shown["color"]}，草稿里是 #ffffff')

        # 2) 改字号 → 会算「几条会变」
        page.evaluate("""(value) => {
          const el = document.getElementById('draft-style-size');
          el.value = value;
          el.dispatchEvent(new Event('input', {bubbles: true}));
          el.dispatchEvent(new Event('change', {bubbles: true}));
        }""", str(NEW_SIZE))
        page.wait_for_timeout(1400)
        changed_text = (page.text_content('#draft-style-state') or '').strip()
        print(f'[2] 字号改成 {NEW_SIZE} → {changed_text!r}')
        if '条字幕会换样式' not in changed_text:
            problems.append(f'改字号后没算出一条数：{changed_text!r}')
        page.screenshot(path=str(SHOTS / 'draft-style.png'))

        # 3) 恢复原样
        page.click('#draft-style-reset')
        page.wait_for_timeout(900)
        after_reset = (page.text_content('#draft-style-state') or '').strip()
        size_back = page.evaluate("() => document.getElementById('draft-style-size').value")
        print(f'[3] 恢复原样 → {after_reset!r}，字号回到 {size_back}')
        if '未改动' not in after_reset:
            problems.append(f'恢复原样后状态不对：{after_reset!r}')
        if abs(float(size_back) - 5.0) > 0.01:
            problems.append(f'恢复原样后字号没回去：{size_back}')

        # 4) 只改样式、不改任何文字，保存
        page.evaluate("""(args) => {
          const size = document.getElementById('draft-style-size');
          size.value = args.size;
          size.dispatchEvent(new Event('input', {bubbles: true}));
          size.dispatchEvent(new Event('change', {bubbles: true}));
          const color = document.getElementById('draft-style-color');
          color.value = args.color;
          color.dispatchEvent(new Event('input', {bubbles: true}));
        }""", {'size': str(NEW_SIZE), 'color': NEW_COLOR})
        page.wait_for_timeout(1200)
        page.fill('#draft-dir', str(PUBLISH).replace('\\', '/'))
        page.fill('#draft-name', NEW_NAME)
        page.click('#draft-save')
        page.wait_for_timeout(12000)
        result_text = (page.text_content('#draft-result') or '').strip()
        print(f'[4] 保存结果：{result_text[:160].replace(chr(10), " | ")}')
        made = PUBLISH / NEW_NAME
        if not (made / 'draft_content.json').is_file():
            problems.append(f'只改样式保存后没生成草稿：{made}')
        elif '还没有改动' in result_text:
            problems.append('只改样式被「还没有改动」拦住了')
        elif '条换了样式' not in result_text:
            # 只动样式时必须说清楚换了几条，否则「改了 0 条」看着像没生效
            problems.append(f'结果区没报告换样式的条数：{result_text[:120]!r}')

        if errors:
            problems.append(f'控制台有 {len(errors)} 条错误：{errors[:2]}')
        browser.close()

    # 5) 新草稿里的样式是不是真的换了
    if (made / 'draft_content.json').is_file():
        after = subtitle_styles(decode(made / 'draft_content.json', WORK / 'after.json'))
        print(f'\n[5] 新草稿字幕 {len(after)} 条，第一条：{after[0] if after else "无"}')
        if not after:
            problems.append('新草稿里找不到字幕')
        else:
            sizes = {row['size'] for row in after}
            colors = {row['color'] for row in after}
            print(f'    字号集合={sizes} 字色集合={colors}')
            if sizes != {NEW_SIZE}:
                problems.append(f'新草稿字号 {sizes}，期望全部是 {NEW_SIZE}')
            if colors != {NEW_COLOR}:
                problems.append(f'新草稿字色 {colors}，期望全部是 {NEW_COLOR}')
            # 没动过的描边要原样保留
            widths = {row['borderWidth'] for row in after}
            if widths != {0.08}:
                problems.append(f'没动描边，但新草稿的描边宽度变成了 {widths}')

    shutil.rmtree(WORK, ignore_errors=True)
    print()
    if problems:
        print('✗ 发现问题：')
        for item in problems:
            print('  -', item)
        return 1
    print('✓ 样式面板读到真实值、能预演、能还原，保存后草稿里的字号和字色确实变了')
    return 0


if __name__ == '__main__':
    sys.exit(main())
