#!/usr/bin/env python3
"""设置页扫描：逐行点击设置项，检查面板切换与 JS 报错。"""
import asyncio, json, sys, pathlib
from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:64597/"
OUT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "tools/ui_settings") ; OUT.mkdir(parents=True, exist_ok=True)

async def main():
    async with async_playwright() as ap:
        browser = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        page = await browser.new_page(viewport={"width": 1564, "height": 912})
        errors = []
        page.on("console", lambda m: errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))
        await page.goto(URL, wait_until="load", timeout=60000)
        await page.wait_for_timeout(3500)
        await page.click("#settings-button")
        await page.wait_for_timeout(1200)
        rows = await page.evaluate("() => [...document.querySelectorAll('#settings-list .settings-row')].map(b => ({id: b.id, text: (b.textContent||'').trim().slice(0,26), panel: b.dataset.settingsOpen}))")
        report = []
        for r in rows:
            before = len(errors)
            try:
                await page.evaluate("(t) => { const el = document.querySelector(`[data-settings-open=\"${t.panel}\"]`); if (el) el.click(); }", r)
                await page.wait_for_timeout(350)
                panel_visible = await page.evaluate("(p) => { const el = document.querySelector(`#${p}`); return !!el && !el.hidden; }", r["panel"])
                if len(errors) > before:
                    report.append({"row": r, "visible": panel_visible, "errors": errors[before:][-3:]})
            except Exception as e:
                report.append({"row": r, "exc": str(e)[:120]})
        (OUT / "settings_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (OUT / "errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
        await browser.close()
    return 0

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))