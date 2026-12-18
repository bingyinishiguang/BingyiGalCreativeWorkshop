"""口播模式（M2）的界面验收：同一个项目在「口播 / 剧情」之间切换，界面要跟着换。

验的是「按模板控显隐，不写两套 UI」有没有做到：
  口播 → 不显示说话人/情绪/角色、统计是「几段·多少字」、③ 只有整段配音
  剧情 → 说话人和情绪回来、③ 是逐句配音
另外验切模式时 audioMode 会跟着改（不然 ③ 会按旧模式出面版）。

跑法：python tools/check_koubo_ui.py http://127.0.0.1:端口/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'
PROJECT_NAME = '口播自检-可删'

problems: list[str] = []


def probe(page) -> dict:
    return page.evaluate("""() => {
      const p = window.forgeStore.project;
      const list = document.getElementById('script-list');
      const first = list?.querySelector('.script-row');
      const display = id => {
        const el = document.getElementById(id);
        return el ? getComputedStyle(el).display : 'missing';
      };
      return {
        kind: p?.kind, audioMode: p?.audioMode, mode: p?.script?.mode,
        hasSpeaker: !!first?.querySelector('.speaker-badge'),
        hasEmotion: !!first?.querySelector('.emotion-tag'),
        stat: (document.getElementById('script-stat')?.textContent || '').trim(),
        rolesHidden: document.getElementById('script-roles')?.hidden,
        activeTab: document.querySelector('.mode-tab.active')?.dataset.mode || '',
        voiceWhole: display('voice-whole'),
        voiceList: display('voice-list'),
        voiceRoles: display('voice-roles'),
        voiceGenAll: display('voice-generate-all'),
        statusChips: [...document.querySelectorAll('#voice-status .voice-chip')].map(e => e.textContent.trim()),
      };
    }""")


def main(url: str) -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_page(viewport={'width': 1600, 'height': 950})
        errors: list[str] = []
        page.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))

        page.goto(url, wait_until='networkidle')
        page.wait_for_timeout(900)

        # 1) 建一个口播项目
        made = page.evaluate("""async (name) => {
          const p = await window.forgeStore.create({ name, kind: 'monologue' });
          window.forgeStore.addRows([{ kind: 'line', text: '今天想和大家聊一个话题。' }]);
          await window.forgeStore.flush();
          return p.id;
        }""", PROJECT_NAME)
        page.wait_for_timeout(800)
        page.evaluate('window.forgeGoStage(2)')
        page.wait_for_timeout(1200)
        voice = probe(page)
        print('口播 · ②：', json.dumps({k: voice[k] for k in
              ('kind', 'audioMode', 'mode', 'hasSpeaker', 'hasEmotion', 'stat', 'rolesHidden', 'activeTab')},
              ensure_ascii=False))
        if voice['kind'] != 'monologue' or voice['audioMode'] != 'whole':
            problems.append(f'口播项目的 kind/audioMode 不对：{voice["kind"]}/{voice["audioMode"]}')
        if voice['activeTab'] != 'monologue':
            problems.append(f'② 的模式标签没跟着项目走：高亮的是 {voice["activeTab"]!r}')
        if voice['hasSpeaker']:
            problems.append('口播模式还显示说话人徽章')
        if voice['hasEmotion']:
            problems.append('口播模式还显示情绪标签')
        if not voice['rolesHidden']:
            problems.append('口播模式还显示「角色」按钮')
        if '个角色' in voice['stat']:
            problems.append(f'口播模式的统计还是按台词数：{voice["stat"]!r}')
        page.screenshot(path=str(SHOTS / 'koubo-script.png'))

        # 2) ③ 应该只有整段面板
        page.evaluate('window.forgeGoStage(3)')
        page.wait_for_timeout(1400)
        voice = probe(page)
        print('口播 · ③：', json.dumps({k: voice[k] for k in
              ('voiceWhole', 'voiceList', 'voiceRoles', 'voiceGenAll', 'statusChips')}, ensure_ascii=False))
        if voice['voiceWhole'] == 'none' or voice['voiceWhole'] == 'missing':
            problems.append('口播模式下整段配音面板没显示')
        for key, about in (('voiceList', '逐句列表'), ('voiceRoles', '角色分组'), ('voiceGenAll', '生成缺失的台词')):
            if voice[key] not in ('none', 'missing'):
                problems.append(f'口播模式下 {about} 还在显示（display={voice[key]}）')
        if any('还没有角色' in chip or '待生成' in chip for chip in voice['statusChips']):
            problems.append(f'口播模式的状态条还有逐句概念：{voice["statusChips"]}')
        page.screenshot(path=str(SHOTS / 'koubo-voice.png'))

        # 3) 切回剧情：audioMode 必须跟着变，③ 要恢复逐句
        page.evaluate('window.forgeGoStage(2)')
        page.wait_for_timeout(800)
        page.click('.mode-tab[data-mode="drama"]')
        page.wait_for_timeout(900)
        voice = probe(page)
        print('切到剧情 · ②：', json.dumps({k: voice[k] for k in
              ('kind', 'audioMode', 'mode', 'hasSpeaker', 'hasEmotion', 'stat', 'activeTab')}, ensure_ascii=False))
        if voice['audioMode'] != 'perLine':
            problems.append(f'切到剧情后 audioMode 还是 {voice["audioMode"]}，③ 会按旧模式出面版')
        if voice['activeTab'] != 'drama':
            problems.append('切到剧情后标签没高亮')
        if not voice['hasEmotion']:
            problems.append('剧情模式应该有情绪标签')
        page.evaluate('window.forgeGoStage(3)')
        page.wait_for_timeout(1200)
        voice = probe(page)
        print('切到剧情 · ③：', json.dumps({k: voice[k] for k in
              ('voiceWhole', 'voiceList', 'voiceGenAll')}, ensure_ascii=False))
        if voice['voiceWhole'] != 'none':
            problems.append('剧情模式下整段配音面板不该显示')
        if voice['voiceList'] in ('none', 'missing'):
            problems.append('剧情模式下逐句列表应该回来')

        # 4) 切回口播，确认能回去
        page.evaluate('window.forgeGoStage(2)')
        page.wait_for_timeout(800)
        page.click('.mode-tab[data-mode="monologue"]')
        page.wait_for_timeout(900)
        voice = probe(page)
        print('切回口播：', json.dumps({k: voice[k] for k in ('audioMode', 'activeTab', 'hasEmotion')}, ensure_ascii=False))
        if voice['audioMode'] != 'whole' or voice['hasEmotion']:
            problems.append('切回口播后界面没恢复成口播形态')

        # 清理自检项目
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
    print('✓ 口播模式检查通过：②③ 都按模板切了显示，切模式时 audioMode 跟着走')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:60491/'))
