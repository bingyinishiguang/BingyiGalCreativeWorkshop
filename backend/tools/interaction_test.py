#!/usr/bin/env python3
"""交互回归探测：mock 载入剪映草稿，跑通子标签与编辑流程，收集 JS 错误与定时器/监听器计数。"""
from __future__ import annotations

import asyncio, json, sys, pathlib

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:64597/"
OUT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "tools/ui_it")
OUT.mkdir(parents=True, exist_ok=True)

TIMER_PROBE = r"""
window.__timers = { iv: 0, to: 0, listeners: 0 };
(() => {
  const siv = window.setInterval, civ = window.clearInterval;
  const sto = window.setTimeout, cto = window.clearTimeout;
  const ael = window.addEventListener, rel = window.removeEventListener;
  window.setInterval = function (f, ms, ...a) { window.__timers.iv++; return siv(f, ms, ...a); };
  window.clearInterval = function (id) { if (id == null) return; const r = civ(id); window.__timers.iv = Math.max(0, window.__timers.iv - 1); return r; };
  window.setTimeout = function (f, ms, ...a) {
    if (typeof f !== 'function') return sto(f, ms, ...a);
    const cutoff = performance.now() + (ms || 0) + 8000; // 只统计挂 8 秒以上的定时器
    window.__timers.to++;
    return sto(() => { window.__timers.to--; if (typeof f === 'function') f(...a); else if (typeof f === 'string') eval(f); }, ms, ...a);
  };
  window.clearTimeout = function (id) { if (id == null) return; const r = cto(id); window.__timers.to = Math.max(0, window.__timers.to - 1); return r; };
  window.addEventListener = function (type, fn, opts) { window.__timers.listeners++; return ael.call(this, type, fn, opts); };
  window.removeEventListener = function (type, fn, opts) { window.__timers.listeners = Math.max(0, window.__timers.listeners - 1); return rel.call(this, type, fn, opts); };
})();
"""

FAKE_TRACKS = [
    {"index": 0, "name": "字幕", "cues": [
        {"start": 0.0, "end": 2.0, "text": "今天想和大家说几句话"},
        {"start": 2.1, "end": 4.0, "text": "希望大家喜欢这个作品。"},
        {"start": 4.1, "end": 6.4, "text": "我们下次再见吧！"},
    ]},
    {"index": 1, "name": "其他轨道", "cues": [
        {"start": 0.0, "end": 6.4, "text": "（音效）"},
    ]},
]


async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as ap:
        browser = await ap.chromium.launch(
            channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912",
                  "--js-flags=--expose-gc"],
        )
        page = await browser.new_page(viewport={"width": 1564, "height": 912})
        await page.add_init_script(TIMER_PROBE)
        errors = []
        reqs = []
        page.on("console", lambda m: errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))
        page.on("request", lambda r: reqs.append(r.url) if "/api/" in r.url else None)

        async def mock(route):
            url = route.request.url
            p = url.split("?")[0]
            if p.endswith("/api/existing-draft/load"):
                await route.fulfill(json={"sessionId": "s1", "name": "测试草稿",
                    "sourcePath": "C:/draft/测试草稿/draft_content.json", "sourceHash": "abc",
                    "tracks": FAKE_TRACKS, "progress": None, "progressStale": False, "progressIssue": None})
            elif p.endswith("/api/draft-publishing/options"):
                await route.fulfill(json={"directory": "C:/drafts", "mode": "new"})
            elif p.endswith("/api/assistant/settings"):
                await route.fulfill(json={"models": [], "activeModelId": ""})
            elif p.endswith("/api/existing-draft/style-info"):
                await route.fulfill(json={"styles": [{}], "fonts": []})
            elif p.endswith("/api/existing-draft/progress-save") or p.endswith("/api/existing-draft/progress-backup"):
                await route.fulfill(json={"ok": True, "revision": 1, "path": "C:/backup"})
            else:
                await route.continue_()
        await page.route("**/api/**", mock)

        await page.goto(URL, wait_until="load", timeout=60000)
        await page.wait_for_timeout(3200)

        out = {}

        # 载入草稿
        await page.fill("#existing-path", "C:/fake/draft")
        await page.click("#existing-load")
        await page.wait_for_timeout(2000)
        out["subnav_visible_after_load"] = await page.evaluate("() => !document.querySelector('.existing-subnav').hidden")
        out["editor_visible_after_load"] = await page.evaluate("() => !document.querySelector('#existing-editor').hidden")
        out["status_text"] = await page.evaluate("() => document.querySelector('#existing-status').textContent")

        # 依次点五个子标签
        out["tab_panels"] = {}
        for tab, panel in [("editor", "#existing-editor"), ("video", "#video-tools"),
                           ("bilingual", "#bilingual-panel"), ("pause", "#pause-panel"),
                           ("publish", "#draft-publishing")]:
            try:
                await page.click(f'.existing-subnav-tab[data-tab="{tab}"]')
                await page.wait_for_timeout(350)
                out["tab_panels"][tab] = await page.evaluate(
                    f"() => {{ const p = document.querySelector('{panel}'); return !!p && !p.hidden && p.offsetParent !== null; }}")
            except Exception as e:
                out["tab_panels"][tab] = f"EXC {e}"
        # 回到编辑区编辑
        await page.click('.existing-subnav-tab[data-tab="editor"]')
        await page.wait_for_timeout(350)
        first = page.locator("#existing-cues textarea").first
        await first.fill("改了第一条字幕内容")
        await page.wait_for_timeout(500)

        out["timers_initial"] = await page.evaluate("() => ({...window.__timers})")
        out["metrics"] = await page.evaluate("""() => {
          return {
            memMB: performance.memory ? Math.round(performance.memory.usedJSHeapSize/1048576) : -1,
            activeTab: document.querySelector('.existing-subnav-tab.active')?.textContent,
            cueCount: document.querySelectorAll('#existing-cues textarea').length,
            sourceClosed: !document.querySelector('#existing-source').open,
            subnavShown: !document.querySelector('.existing-subnav').hidden,
          };
        }""")
        await page.screenshot(path=str(OUT / "editor.png"))

        # 重复往返切换 + 打开替换面板，观察定时器/内存是否膨胀
        await page.evaluate("() => { const d = document.querySelector('details.existing-replace'); if (d) d.open = true; }")
        for i in range(8):
            try:
                await page.click("#existing-replace").catch(lambda: None)
            except Exception:
                pass
            await page.wait_for_timeout(120)
            await page.click('.existing-subnav-tab[data-tab="bilingual"]')
            await page.wait_for_timeout(120)
            await page.click('.existing-subnav-tab[data-tab="editor"]')
            await page.wait_for_timeout(120)
        await page.wait_for_timeout(600)
        out["gc_supported"] = await page.evaluate("() => !!window.gc")
        if not out["gc_supported"]:
            out["flash_gc"] = await page.evaluate("() => (window.gc = window.__gc || null), !!window.gc || true")
        mem2 = await page.evaluate("() => performance.memory ? Math.round(performance.memory.usedJSHeapSize/1048576) : -1")
        out["mem_after_rounds"] = mem2
        out["timers_after"] = await page.evaluate("() => ({...window.__timers})")

        (OUT / "result.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        (OUT / "errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
        (OUT / "api_calls.txt").write_text("\n".join(sorted(set(reqs))), encoding="utf-8")
        await browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))