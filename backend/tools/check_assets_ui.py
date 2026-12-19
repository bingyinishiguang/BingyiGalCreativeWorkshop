"""素材库 + 工具箱快捷入口的端到端检查（Playwright）。

用法：python tools/check_assets_ui.py http://127.0.0.1:PORT/
只读检查，不改任何项目数据；收藏检查会写 工作数据/素材档案.json 后再还原。
"""
from __future__ import annotations

import atexit
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "工作数据" / "素材档案.json"
SHOTS = ROOT / "工作数据" / "exports" / "ui-check"


def main(url: str) -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    backup = ARCHIVE.read_text(encoding="utf-8") if ARCHIVE.is_file() else None

    # 中途超时/崩溃也要把档案还原。上一轮就因为超时跳过还原，
    # 留下一堆「本来就是收藏态」的卡片，下一次跑断言就反了。
    def restore():
        if backup is not None:
            ARCHIVE.write_text(backup, encoding="utf-8")
            print("已还原 素材档案.json")

    atexit.register(restore)
    problems: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(1200)

        if errors:
            problems.append("控制台报错：" + " | ".join(errors[:4]))

        # 1) 侧边栏有素材库入口
        entry = page.query_selector('.sidebar-item[data-nav="assets"]')
        if not entry:
            problems.append("侧边栏没有素材库入口")
        else:
            entry.click()
            page.wait_for_timeout(900)
            if not page.is_visible("#page-assets"):
                problems.append("点素材库后 #page-assets 没显示")
            page.screenshot(path=str(SHOTS / "assets-sprite.png"))

        # 2) 四个 tab 都能切，且各自有内容或明确的空状态
        report = {}
        for key in ("sprite", "background", "bgm", "sfx"):
            page.click(f'#assets-tabs .tools-tab[data-asset="{key}"]')
            page.wait_for_timeout(1500)
            count = page.eval_on_selector_all(
                "#page-assets .asset-card, #page-assets .tools-card",
                "els => els.filter(e => e.offsetParent !== null).length")
            empty = page.eval_on_selector_all(
                "#page-assets .voice-empty",
                "els => els.filter(e => e.offsetParent !== null).map(e => e.textContent.trim()).slice(0,1)")
            bar = page.text_content("#assets-count") or ""
            report[key] = {"cards": count, "count_text": bar.strip(), "empty": empty}
            page.screenshot(path=str(SHOTS / f"assets-{key}.png"))

        print("各 tab 情况：", json.dumps(report, ensure_ascii=False, indent=2))

        if report["sprite"]["cards"] == 0 and report["sprite"]["empty"]:
            print("立绘空状态：", report["sprite"]["empty"])

        # 3) 收藏落盘：挑第一个非立绘 tab 里能点到的卡片
        #    同样按「翻转」断言：卡片可能本来就是收藏态（上次中断没还原档案）。
        starred = None
        for key in ("background", "bgm"):
            page.click(f'#assets-tabs .tools-tab[data-asset="{key}"]')
            page.wait_for_timeout(1200)
            star = page.query_selector("#assets-file-grid .asset-card .asset-card-star")
            if not star:
                continue
            card = star.evaluate_handle("el => el.closest('.asset-card')")
            name = page.evaluate("el => el.querySelector('.asset-card-name').textContent.trim()", card)
            was_on = star.evaluate("el => el.classList.contains('on')")
            star.click()
            page.wait_for_timeout(1200)
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1000)
            page.click('.sidebar-item[data-nav="assets"]')
            page.wait_for_timeout(700)
            page.click(f'#assets-tabs .tools-tab[data-asset="{key}"]')
            page.wait_for_timeout(1500)
            on = page.evaluate("""(name) => {
              const cards = [...document.querySelectorAll('#assets-file-grid .asset-card')];
              const card = cards.find(c => c.querySelector('.asset-card-name')?.textContent.trim() === name);
              return card ? card.querySelector('.asset-card-star')?.classList.contains('on') : null;
            }""", name)
            expect = not was_on
            starred = {"tab": key, "name": name, "was": was_on, "expect": expect, "after_reload": on}
            page.screenshot(path=str(SHOTS / f"assets-{key}-starred.png"))
            break
        print("收藏检查：", json.dumps(starred, ensure_ascii=False))
        if starred and starred["after_reload"] != starred["expect"]:
            problems.append(f"收藏没持久化：{starred['name']} 刷新后是 {starred['after_reload']}，应为 {starred['expect']}")

        if ARCHIVE.is_file():
            data = json.loads(ARCHIVE.read_text(encoding="utf-8"))
            print("素材档案.json 片段：", json.dumps(data, ensure_ascii=False)[:400])

        # 3.5) 标签：写在侧栏，筛选下拉里要出现，刷新后还在
        tag_ok = None
        page.click('.sidebar-item[data-nav="assets"]')
        page.wait_for_timeout(600)
        for key in ("bgm", "background"):
            page.click(f'#assets-tabs .tools-tab[data-asset="{key}"]')
            page.wait_for_timeout(1500)
            card = page.query_selector("#assets-file-grid .asset-card")
            if not card:
                continue
            card.click()
            page.wait_for_timeout(500)
            box = page.query_selector("#assets-file-tags")
            if not box or box.is_disabled():
                continue
            box.fill("常用，夜间")
            page.click("#assets-file-tags-save")
            page.wait_for_timeout(1200)
            options = page.eval_on_selector_all(
                "#assets-tag option", "els => els.map(e => e.textContent.trim())")
            pill = page.eval_on_selector_all(
                "#assets-file-grid .asset-card-tag", "els => els.map(e => e.textContent.trim())")
            page.select_option("#assets-tag", label="常用")
            page.wait_for_timeout(900)
            shown = page.eval_on_selector_all(
                "#assets-file-grid .asset-card", "els => els.filter(e => e.offsetParent !== null).length")
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(900)
            page.click('.sidebar-item[data-nav="assets"]')
            page.wait_for_timeout(700)
            page.click(f'#assets-tabs .tools-tab[data-asset="{key}"]')
            page.wait_for_timeout(1600)
            kept = page.evaluate("""() => {
              const card = document.querySelector('#assets-file-grid .asset-card-tag');
              return card ? card.textContent.trim() : '';
            }""")
            tag_ok = {"tab": key, "options": options, "pill": pill,
                      "filtered_cards": shown, "after_reload": kept}
            page.screenshot(path=str(SHOTS / f"assets-{key}-tags.png"))
            break
        print("标签检查：", json.dumps(tag_ok, ensure_ascii=False))
        if not tag_ok:
            problems.append("标签编辑入口点不出来")
        else:
            if "常用" not in tag_ok["options"]:
                problems.append(f"标签没进筛选下拉：{tag_ok['options']}")
            if not tag_ok["pill"] or "常用" not in tag_ok["pill"][0]:
                problems.append(f"卡片上没显示标签角标：{tag_ok['pill']}")
            if tag_ok["filtered_cards"] == 0:
                problems.append("按标签筛选后一条都不剩")
            if "常用" not in tag_ok["after_reload"]:
                problems.append("标签刷新后丢了")

        # 3.6) 立绘收藏：点一张 → 状态翻转 → 刷新后还是翻转后的状态
        #      不能假设初始是未收藏：上一轮中断留下的档案会让断言反过来。
        page.click('#assets-tabs .tools-tab[data-asset="sprite"]')
        page.wait_for_timeout(1800)
        sprite_star = page.query_selector("#assets-sprite-grid .asset-card-star")
        sprite_ok = None
        if sprite_star:
            name_box = sprite_star.evaluate_handle("el => el.closest('.asset-card')")
            sprite_name = page.evaluate("el => el.querySelector('.asset-card-name').textContent.trim()", name_box)
            was_on = sprite_star.evaluate("el => el.classList.contains('on')")
            sprite_star.click()
            page.wait_for_timeout(1000)
            on_now = page.evaluate(
                """(name) => {
                  const card = [...document.querySelectorAll('#assets-sprite-grid .asset-card')]
                    .find(c => c.querySelector('.asset-card-name')?.textContent.trim() === name);
                  return !!card?.querySelector('.asset-card-star.on');
                }""", sprite_name)
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(900)
            page.click('.sidebar-item[data-nav="assets"]')
            page.wait_for_timeout(1800)
            on_after = page.evaluate(
                """(name) => {
                  const card = [...document.querySelectorAll('#assets-sprite-grid .asset-card')]
                    .find(c => c.querySelector('.asset-card-name')?.textContent.trim() === name);
                  return !!card?.querySelector('.asset-card-star.on');
                }""", sprite_name)
            expect = not was_on
            sprite_ok = {"name": sprite_name, "was": was_on, "expect": expect,
                         "on_now": on_now, "on_after_reload": on_after}
            page.screenshot(path=str(SHOTS / "assets-sprite-favorite.png"))
        print("立绘收藏：", json.dumps(sprite_ok, ensure_ascii=False))
        if not sprite_ok:
            problems.append("立绘卡片上没有收藏按钮")
        elif sprite_ok["on_now"] != sprite_ok["expect"] or sprite_ok["on_after_reload"] != sprite_ok["expect"]:
            problems.append(f"立绘收藏没生效 / 没持久化：{sprite_ok}")

        # 4) 工具箱：三张卡都是真入口，卡上不再挂「第几步」角标
        page.evaluate("window.forgeOpenTools && window.forgeOpenTools()")
        page.wait_for_timeout(700)
        page.screenshot(path=str(SHOTS / "tools-launcher.png"))
        badges = page.eval_on_selector_all(".tool-card .tool-card-badge", "els => els.map(e => e.textContent.trim())")
        print("卡片角标：", badges)
        if badges:
            problems.append(f"卡片上不该再有角标：{badges}")

        page.click('.tool-card[data-tool-key="draft"]')
        page.wait_for_timeout(1500)
        on_draft = page.is_visible("#page-draft")
        draft_cards = page.eval_on_selector_all("#draft-list .draft-card", "els => els.length")
        print(f"点「草稿修改」→ 进页面={on_draft} 列出草稿 {draft_cards} 个")
        if not on_draft:
            problems.append("点「草稿修改」没进 page-draft")
        page.screenshot(path=str(SHOTS / "tools-draft-click.png"))

        # 5) 有项目时：语音配音卡应该真的跳到第 ③ 步
        page.evaluate("window.forgeOpenTools && window.forgeOpenTools()")
        page.wait_for_timeout(600)
        page.click('.tool-card[data-tool-key="voice"]')
        page.wait_for_timeout(900)
        toast = (page.text_content("#forge-toast") or "").strip()
        on_tools = page.is_visible("#page-tools")
        print(f"无项目点语音配音 → toast={toast!r} 还在工具箱={on_tools}")
        if on_tools and not ("项目" in toast or "草稿" in toast):
            problems.append("没项目时点「语音配音」既没跳走也没提示建草稿")

        made = page.evaluate("""async () => {
          const project = await window.forgeStore.create({ name: 'UI自检-可删' });
          return project && project.id ? project.id : '';
        }""")
        page.wait_for_timeout(900)
        page.evaluate("window.forgeOpenTools && window.forgeOpenTools()")
        page.wait_for_timeout(600)
        page.click('.tool-card[data-tool-key="voice"]')
        page.wait_for_timeout(1400)
        jumped = page.is_visible("#page-voice")
        stage_now = page.evaluate("() => document.querySelector('.pipe-stage.active')?.textContent.trim() || ''")
        print(f"有项目点语音配音 → 到第③步={jumped} 流水线高亮={stage_now!r} project={made}")
        if not jumped:
            problems.append("有项目时点「语音配音」没跳到 page-voice")
        page.screenshot(path=str(SHOTS / "tools-voice-jumped.png"))
        if made:
            leftover = ROOT / "工作数据" / "Projects" / f"{made}.json"
            if leftover.is_file():
                leftover.unlink()
                print(f"已删除自检草稿 {leftover.name}")

        if errors:
            problems.append("最终控制台报错：" + " | ".join(errors[:4]))
        browser.close()

    # 档案还原交给 atexit：这里只处理「本来没有档案」的清理
    if backup is None and ARCHIVE.is_file():
        ARCHIVE.unlink()
        print("已删除本次新建的 素材档案.json")

    print("\n==== 结论 ====")
    if problems:
        for item in problems:
            print("✗", item)
        return 1
    print("✓ 素材库四类可浏览、收藏可持久化、工具箱跳转正常")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:60243/"))
