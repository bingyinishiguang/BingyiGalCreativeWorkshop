#!/usr/bin/env python3
"""按钮点击扫描：遍历各页面所有可见按钮，mock 原生对话框接口，记录点击后 JS 错误。"""
from __future__ import annotations

import asyncio, json, sys, pathlib

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:64597/"
OUT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "tools/ui_click")
OUT.mkdir(parents=True, exist_ok=True)

DIALOG_PATHS = ("/api/existing-draft/pick", "/api/settings/choose-folder", "/api/settings/choose-pack-dir",
                "/api/assistant/manuscript-pick", "/api/audio/pick", "/api/audio/srt",
                "/api/bilingual-dialogue/pick-portraits", "/api/library/import-pick",
                "/api/draft-publishing/pick-directory", "/api/settings/cleanup-drag",
                "/api/audio/import", "/api/library/import-commit")

CLICK_TTL = 40000


async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as ap:
        browser = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        page = await browser.new_page(viewport={"width": 1564, "height": 912})
        errors = []
        page.on("console", lambda m: errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))

        async def mock(route):
            url = route.request.url
            p = url.split("?")[0]
            if any(p.endswith(x) for x in DIALOG_PATHS):
                await route.fulfill(json={"path": "", "paths": []})
            else:
                await route.continue_()
        await page.route("**/api/**", mock)

        await page.goto(URL, wait_until="load", timeout=60000)
        await page.wait_for_timeout(3500)

        report = []
        seen = set()
        for nav in ["nav-draft", "nav-story", "nav-workbench", "nav-assets", "nav-tools"]:
            # 先回到已知安全页再切换，避免残留弹层
            try:
                await page.evaluate("() => { document.querySelectorAll('dialog[open]').forEach(d => { try { d.close(); } catch (e) {} }); }")
            except Exception:
                pass
            page_errors = []
            try:
                await page.click(f"#{nav}", timeout=5000)
                await page.wait_for_timeout(1200)
                buttons = await page.evaluate("""() => [...document.querySelectorAll('main:not([hidden]) button, #settings-page button')]
                    .filter(b => b.offsetParent !== null && b.getBoundingClientRect().width > 0)
                    .map(b => ({ id: b.id || '', text: (b.textContent || '').trim().slice(0, 30) }))""")
            except Exception as e:
                report.append({"page": nav, "setup_error": str(e)})
                continue
            for btn in buttons:
                key = (nav, btn["id"], btn["text"])
                if key in seen:
                    continue
                seen.add(key)
                try:
                    before = len(errors)
                    await page.evaluate("(t) => { const el = document.getElementById(t.id) || [...document.querySelectorAll('main:not([hidden]) button')].find(b => (b.textContent || '').trim() === t.text); if (el) el.click(); }", btn)
                    await page.wait_for_timeout(200)
                    if len(errors) > before:
                        page_errors.append({"button": btn, "errors": errors[before:][-3:]})
                except Exception as e:
                    page_errors.append({"button": btn, "exc": str(e)[:120]})
            # 清理可能被点开的对话框/弹层，避免阻塞后续点击
            try:
                await page.evaluate("""() => { document.querySelectorAll('dialog[open]').forEach(d => { try { d.close(); } catch (e) {} }); document.querySelectorAll('.modal[open]').forEach(m => { try { m.close(); } catch (e) {} }); }""")
            except Exception:
                pass
            report.append({"nav": nav, "checked": len(buttons), "issues": page_errors})
            (OUT / "click_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

        (OUT / "errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
        await browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))