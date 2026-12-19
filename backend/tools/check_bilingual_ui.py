"""双语字幕的端到端检查：日语原文定时间轴，中文贴上去。

验的是整条链路能不能在界面上跑通：
    建项目 → 填中文台词 + 挂日语音频 → ④ 展开行 → 填日语原文 → 切字幕
判据：
    · 三条中文对三条日语句，不是按字数硬切出来的碎块
    · 时间边界落在日语的真实停顿上
    · 中文一个字不丢、字幕不重叠

用法：python tools/check_bilingual_ui.py http://127.0.0.1:端口/
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'

JP = ('お兄ちゃん、最近全然ゲームしてないよね。'
      'もしかして、もう飽きちゃったの？'
      '私はまだ、あの話の続きが聞きたいんだけどな。')
ZH = '哥哥，最近你完全没在玩游戏了吧。难道是已经玩腻了吗？我还想听那个故事的后续呢。'
# 之前真跑日语 TTS 生成的那一条（10.2 秒，天音）
AUDIO = ROOT / '工作数据' / 'LocalTTS' / 'takes' / 'a59d88dc25f34398be96449eee9ae56f.wav'
DURATION = 10.2

problems: list[str] = []


def flat(text: str) -> str:
    return re.sub(r'\s+', '', text or '')


def main(url: str) -> int:
    if not AUDIO.is_file():
        print(f'✗ 缺少日语测试音频：{AUDIO}')
        return 1
    SHOTS.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_page(viewport={'width': 1600, 'height': 950})
        errors: list[str] = []
        page.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))

        page.goto(url, wait_until='networkidle')
        page.wait_for_timeout(900)

        made = page.evaluate("""async (payload) => {
          const project = await window.forgeStore.create({ name: '双语自检-可删', kind: 'drama' });
          window.forgeStore.addRows([{
            kind: 'line',
            text: payload.zh,
            audio: { path: payload.path, name: 'jp.wav', duration: payload.duration },
            start: 0,
            end: payload.duration,
          }]);
          await window.forgeStore.flush();
          return project.id;
        }""", {'zh': ZH, 'path': str(AUDIO), 'duration': DURATION})
        page.wait_for_timeout(800)
        page.evaluate('window.forgeGoStage(4)')
        page.wait_for_timeout(1400)

        # 1) 没有字幕时也要能展开——不然没法先填日语原文
        toggle = page.query_selector('#subtitle-list .voice-row [data-action="toggle"]')
        if not toggle:
            problems.append('④ 没渲染出展开按钮')
        else:
            if toggle.is_disabled():
                problems.append('没有字幕时展开按钮是禁用的，用户没法先填日语原文')
            toggle.click()
            page.wait_for_timeout(700)
        jp_input = page.query_selector('#subtitle-list .cue-jp-input')
        print('日语原文输入框：', '有' if jp_input else '缺失')
        if not jp_input:
            problems.append('行内没有「日语原文」输入框')
        else:
            print('  空状态提示：', (page.text_content('#subtitle-list .cue-empty') or '').strip()[:40])
            if not page.query_selector('#subtitle-list .cue-empty'):
                problems.append('展开后没有「还没切字幕」的提示')

        # 2) 填日语原文 → 切字幕
        if jp_input:
            jp_input.fill(JP)
            page.dispatch_event('#subtitle-list .cue-jp-input', 'change')
            page.wait_for_timeout(700)
            stored = page.evaluate("() => window.forgeStore.project.script.rows[0].jpText || ''")
            print('日语原文已存盘：', stored[:30] + '…' if stored else '（空）')
            if flat(stored) != flat(JP):
                problems.append(f'日语原文没存下来：{stored[:40]!r}')

        button = page.query_selector('#subtitle-list .voice-row [data-action="analyze"]')
        if not button:
            problems.append('④ 没有切字幕按钮')
        else:
            button.click()
            print('已点「切字幕」，等待…')
            for _ in range(40):
                page.wait_for_timeout(600)
                count = page.evaluate("""() => (window.forgeStore.project.script.rows[0].cues || []).length""")
                if count:
                    break
            cues = page.evaluate("""() => (window.forgeStore.project.script.rows[0].cues || [])
              .map(c => ({ s: +c.start.toFixed(2), e: +c.end.toFixed(2), t: c.text }))""")
            print(f'切出 {len(cues)} 条：')
            for index, cue in enumerate(cues):
                print(f'  {index + 1}. {cue["s"]:5.2f}-{cue["e"]:5.2f}  「{cue["t"]}」')

            if len(cues) != 3:
                problems.append(f'应该切成 3 条（三句中文），实际 {len(cues)} 条')
            else:
                if cues[0]['t'] != '哥哥，最近你完全没在玩游戏了吧。':
                    problems.append(f'第一条中文被切碎了：{cues[0]["t"]!r}')
                # 边界要是日语三句的真实停顿
                if [round(cue['s'], 1) for cue in cues] != [0.0, 3.4, 6.0]:
                    problems.append(f'边界不在日语停顿上：{[c["s"] for c in cues]}')

            joined = flat(''.join(cue['t'] for cue in cues))
            print(f'中文字符完整性：{len(flat(ZH))} → {len(joined)}',
                  '✓' if joined == flat(ZH) else '✗')
            if joined != flat(ZH):
                problems.append('中文有丢字或多字')

            overlap = sum(1 for left, right in zip(cues, cues[1:]) if right['s'] < left['e'] - 1e-6)
            if overlap:
                problems.append(f'{overlap} 处字幕重叠')

        page.screenshot(path=str(SHOTS / 'bilingual-cues.png'))

        # 3) 清空日语原文 → 退回单语（不能崩）
        if page.query_selector('#subtitle-list .cue-jp-input'):
            page.fill('#subtitle-list .cue-jp-input', '')
            page.dispatch_event('#subtitle-list .cue-jp-input', 'change')
            page.wait_for_timeout(500)
            cleared = page.evaluate("() => window.forgeStore.project.script.rows[0].jpText || ''")
            print('清空后：', repr(cleared))
            if cleared:
                problems.append('清空日语原文没生效')

        if made:
            page.evaluate("""async (id) => {
              await fetch('/api/forge-project/delete', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id }),
              });
            }""", made)
            leftover = ROOT / '工作数据' / 'Projects' / f'{made}.json'
            print(f'已删除自检项目 {leftover.name}' if leftover.is_file() else '自检项目已移除')

        real = [e for e in errors if 'favicon' not in e]
        if real:
            problems.append(f'控制台有 {len(real)} 条错误：{real[:3]}')
        else:
            print('控制台：干净')
        browser.close()

    print()
    if problems:
        print('✗ 发现问题：')
        for item in problems:
            print('  -', item)
        return 1
    print('✓ 双语字幕链路通过：日语定时间轴、中文整句不切碎、边界落在日语停顿上')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:62356/'))
