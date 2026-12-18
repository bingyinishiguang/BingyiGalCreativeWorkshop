"""草稿修改页的端到端检查：真载入一个剪映草稿、真改字、真存一份副本。

保存目标指向 `工作数据/临时草稿实验/发布根`，用完即删，绝不碰用户的剪映草稿目录。
跑法：python tools/check_draft_ui.py http://127.0.0.1:端口/
"""
import json
import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'
PUBLISH = ROOT / '工作数据' / '临时草稿实验' / '发布根'

problems = []


def main(url):
    SHOTS.mkdir(parents=True, exist_ok=True)
    if PUBLISH.exists():
        shutil.rmtree(PUBLISH, ignore_errors=True)
    PUBLISH.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_page(viewport={'width': 1600, 'height': 950})
        errors = []
        page.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))

        page.goto(url, wait_until='networkidle')
        page.wait_for_timeout(900)

        # 1) 侧边栏文案
        label = (page.text_content('.sidebar-item[data-nav="tools"] .sidebar-item-label') or '').strip()
        print(f'侧边栏文案 = {label!r}')
        if label != '工具箱':
            problems.append(f'侧边栏还写着「{label}」，应为「工具箱」')

        # 2) 工具箱页标题 + 角标
        page.click('.sidebar-item[data-nav="tools"]')
        page.wait_for_timeout(600)
        title = (page.text_content('.tools-launcher-title') or '').strip()
        badges = page.eval_on_selector_all('.tool-card-badge', 'els => els.map(e => e.textContent.trim())')
        cards = page.eval_on_selector_all('.tool-card-title', 'els => els.map(e => e.textContent.trim())')
        print(f'工具箱标题 = {title!r}；卡片 = {cards}；角标 = {badges}')
        if title != '工具箱':
            problems.append(f'工具箱页标题是「{title}」')
        if badges:
            problems.append(f'卡片上还有角标：{badges}')
        if not any('草稿修改' in c for c in cards):
            problems.append('没有「草稿修改」卡片')
        page.screenshot(path=str(SHOTS / 'draft-toolbox.png'))

        # 3) 点草稿修改 → 草稿列表
        page.click('.tool-card[data-tool-key="draft"]')
        page.wait_for_timeout(1500)
        on_draft = page.is_visible('#page-draft')
        count = page.eval_on_selector_all('#draft-list .draft-card', 'els => els.length')
        print(f'进入草稿修改页 = {on_draft}，列出草稿 {count} 个')
        if not on_draft:
            problems.append('点「草稿修改」没进页面')
        if count == 0:
            problems.append('草稿列表是空的（应该能读到剪映的草稿索引）')
            page.screenshot(path=str(SHOTS / 'draft-picker.png'))
            browser.close()
            return report(errors)
        page.screenshot(path=str(SHOTS / 'draft-picker.png'))

        # 4) 载入第一个草稿
        first = page.eval_on_selector('#draft-list .draft-card', 'el => el.dataset.path')
        page.click('#draft-list .draft-card:first-child')
        page.wait_for_timeout(6000)
        rows = page.eval_on_selector_all('#draft-cues .draft-cue', 'els => els.length')
        tracks = page.eval_on_selector_all('#draft-track option', 'els => els.map(e => e.textContent.trim())')
        title_now = (page.text_content('#draft-title') or '').strip()
        badge = (page.text_content('#draft-enc') or '').strip()
        print(f'载入 {first.replace(chr(92), "/").split("/")[-2]} → 标题={title_now!r} 标记={badge!r} 轨道={tracks} 字幕={rows} 条')
        if rows == 0:
            problems.append('载入后字幕列表是空的')
            page.screenshot(path=str(SHOTS / 'draft-editor.png'))
            browser.close()
            return report(errors)
        page.screenshot(path=str(SHOTS / 'draft-editor.png'))

        # 5) 改一条 → 高亮 → 撤销回到原文
        box = page.query_selector_all('#draft-cues .draft-cue-input')[0]
        original = box.input_value()
        box.click()
        box.fill(original + '（已改）')
        page.wait_for_timeout(1100)          # 等撤销快照落栈
        changed = page.eval_on_selector_all('#draft-cues .draft-cue.changed', 'els => els.length')
        marked = page.eval_on_selector('#draft-cues .draft-cue', 'el => el.classList.contains("changed")')
        count_text = (page.text_content('#draft-count') or '').strip()
        print(f'改第一条：changed 行={changed} 首行标记={marked} 计数={count_text!r}')
        if not marked:
            problems.append('改了字但行没有 changed 标记')
        if '改了 1 条' not in count_text:
            problems.append(f'计数没跟着变：{count_text!r}')

        page.click('#draft-undo')
        page.wait_for_timeout(500)
        back = page.query_selector_all('#draft-cues .draft-cue-input')[0].input_value()
        print(f'撤销后 = {back!r}（原文 {original!r}）')
        if back != original:
            problems.append(f'撤销没恢复：{back!r}')

        # 6) 只改一条就保存：保存应该只算这一条，不能顺手把全篇标点都动了
        box = page.query_selector_all('#draft-cues .draft-cue-input')[0]
        box.click()
        box.fill('这是一句测试。')
        page.wait_for_timeout(900)
        page.fill('#draft-dir', str(PUBLISH).replace('\\', '/'))
        page.fill('#draft-name', 'UI自检-草稿修改')
        page.click('#draft-save')
        page.wait_for_timeout(9000)
        result_text = (page.text_content('#draft-result') or '').strip()
        print('保存结果：', result_text[:220].replace('\n', ' | '))
        made = PUBLISH / 'UI自检-草稿修改'
        if not (made / 'draft_content.json').is_file():
            problems.append(f'保存后没生成草稿目录：{made}')
        else:
            size = (made / 'draft_content.json').stat().st_size
            head = (made / 'draft_content.json').read_bytes()[:8]
            print(f'新草稿 draft_content.json = {size} 字节，开头 {head!r}（不是 {{ 说明已重新加密）')
            if '改了 1 条' not in result_text:
                problems.append(f'只动了一条，改动数应只算 1 条：{result_text[:120]!r}')
        page.screenshot(path=str(SHOTS / 'draft-saved.png'))

        # 7) 规范标点是「全篇」动作，单独验一次
        before_mark = page.eval_on_selector('#draft-cues .draft-cue', 'el => el.classList.contains("changed")')
        page.click('#draft-normalize')
        page.wait_for_timeout(2000)
        first_now = page.query_selector_all('#draft-cues .draft-cue-input')[0].input_value()
        normalized_count = page.eval_on_selector_all('#draft-cues .draft-cue.changed', 'els => els.length')
        print(f'规范标点后第一条 = {first_now!r}，全篇标记改动 {normalized_count} 条（之前 {before_mark}）')
        if first_now != '这是一句测试':
            problems.append(f'句末句号没被规范掉：{first_now!r}')
        if normalized_count <= 1:
            problems.append('规范标点应该作用于全篇，结果只动了 1 条')

        browser.close()
    return report(errors)


def report(errors):
    real = [e for e in errors if 'favicon' not in e]
    if real:
        print('控制台错误：')
        for item in real[:12]:
            print('  ', item)
        problems.append(f'控制台有 {len(real)} 条错误')
    else:
        print('控制台：干净')
    print()
    if problems:
        print('✗ 发现问题：')
        for item in problems:
            print('  -', item)
        return 1
    print('✓ 全部检查通过')
    return 0


if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:61540/'
    try:
        code = main(target)
    finally:
        # 自检产物不留在磁盘上
        shutil.rmtree(ROOT / '工作数据' / '临时草稿实验', ignore_errors=True)
    sys.exit(code)
