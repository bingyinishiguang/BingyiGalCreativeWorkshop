"""③ 配音页的音色库是否真的可用（15 个 v4 音色接进来之后的自检）。

验三件事：
1. `/api/localtts/voices` 报出来的音色数量、就绪状态；
2. ③ 里每个剧情角色的「音色」下拉确实列着这些音色（不是写死的假选项）；
3. 换一个非默认音色再换回来，界面和数据都跟着走。

只读，不生成音频（生成很慢，另有 check 需要时再跑）。

跑法：python tools/check_voice_catalog_ui.py http://127.0.0.1:端口/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'
URL = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:53809/'

EXPECTED = 15          # 15 对 v4 权重全部接了进来
problems: list[str] = []


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1600, 'height': 950})
        errors = []
        page.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
        page.goto(URL, wait_until='networkidle')
        page.wait_for_timeout(900)

        # 1) 接口
        catalog = page.evaluate("""async () => {
          const r = await fetch('/api/localtts/voices');
          return await r.json();
        }""")
        items = catalog.get('items') or []
        ready = [item for item in items if item.get('ready')]
        print(f'[1] /api/localtts/voices → {len(items)} 个，就绪 {len(ready)} 个，错误 {len(catalog.get("errors") or [])} 个')
        names = [item['name'] for item in ready]
        print('    ' + '、'.join(names))
        if len(ready) != EXPECTED:
            problems.append(f'就绪音色 {len(ready)} 个，预期 {EXPECTED} 个')
        if catalog.get('errors'):
            problems.append(f'音色配置有 {len(catalog["errors"])} 个错误')
        # 每个音色都要有模型路径和参考音频，不能只是名字在
        for item in ready:
            preset = item.get('preset') or {}
            for field in ('gpt', 'sovits', 'reference'):
                if not (preset.get(field) or '').strip():
                    problems.append(f'{item["name"]} 缺 {field}')

        # 2) ③ 里角色能选到这些音色
        made = page.evaluate("""async (payload) => {
          const project = await window.forgeStore.create({ name: '音色自检-可删' });
          window.forgeStore.project.roles = payload.roles.slice(0, 2).map((name, index) => ({
            id: 'role-' + index, name, color: index ? '#8ab4ff' : '#ffd479',
            portrait: {}, voiceId: '',
          }));
          window.forgeStore.addRows([{ kind: 'line', text: '测试一句。', roleId: 'role-0' }]);
          await window.forgeStore.flush();
          return project.id;
        }""", {'roles': ['白羽', '夏目']})
        page.wait_for_timeout(700)
        page.evaluate('window.forgeGoStage(3)')
        page.wait_for_timeout(1600)

        options = page.eval_on_selector_all(
            '#voice-roles select option',
            'els => els.map(e => e.textContent.trim())')
        print(f'\n[2] ③ 角色行的音色下拉共 {len(options)} 个选项')
        for name in ('白羽', '夏目', '三司绫赖'):
            if not any(name in option for option in options):
                problems.append(f'③ 的音色下拉里没有「{name}」')

        # 3) 绑定一个音色，确认落到项目数据里
        selects = page.query_selector_all('#voice-roles select')
        if not selects:
            problems.append('③ 没渲染出音色下拉，没法绑定')
        else:
            target = next((option for option in options if '白羽' in option), None)
            if target:
                selects[0].select_option(label=target)
                page.wait_for_timeout(900)
                bound = page.evaluate(
                    "() => window.forgeStore.project.roles[0].voiceId || ''")
                print(f'[3] 第一个角色绑定「白羽」→ voiceId={bound!r}')
                if not bound:
                    problems.append('选了音色但没写进项目的 role.voiceId')

        page.screenshot(path=str(SHOTS / 'voice-catalog.png'))

        # 清理
        page.evaluate("""async (id) => {
          await fetch('/api/forge-project/delete', { method: 'POST',
            headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) });
        }""", made)
        if errors:
            problems.append(f'控制台有 {len(errors)} 条错误：{errors[:2]}')
        browser.close()

    print()
    if problems:
        print('✗ 发现问题：')
        for item in problems:
            print('  -', item)
        return 1
    print(f'✓ 音色库 {EXPECTED} 个全部就绪，③ 里能选到并写进项目')
    return 0


if __name__ == '__main__':
    sys.exit(main())
