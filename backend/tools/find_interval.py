#!/usr/bin/env python3
"""找出页面里所有 setInterval / 长定时器的来源（打印调用栈）。"""
import asyncio, json, sys
from playwright.async_api import async_playwright

URL = sys.argv[1]

PROBE = r"""
window.__ivLog = [];
(() => {
  const siv = window.setInterval;
  window.setInterval = function (f, ms, ...a) {
    const stack = new Error().stack.split('\n').slice(2, 7).map(s => s.trim().replace(/^at /, '')).join(' <- ');
    window.__ivLog.push({ ms, stack, first: String(f).slice(0, 140) });
    return siv(f, ms, ...a);
  };
})();
"""

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True)
        p = await b.new_page()
        await p.add_init_script(PROBE)
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(6000)
        logs = await p.evaluate("() => window.__ivLog")
        print(json.dumps(logs, ensure_ascii=False, indent=2))
        await b.close()

asyncio.run(main())