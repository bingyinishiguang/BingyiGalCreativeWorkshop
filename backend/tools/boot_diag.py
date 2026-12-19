import asyncio, json, sys
from playwright.async_api import async_playwright

URL = sys.argv[1]

async def main():
    async with async_playwright() as ap:
        browser = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        page = await browser.new_page(viewport={"width": 1564, "height": 912})
        log = []
        page.on("console", lambda m: log.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: log.append(f"[pageerror] {e}"))
        t0 = asyncio.get_event_loop().time()
        await page.add_script_tag(content="""
          (() => {
            const ov = document.getElementById('boot-overlay');
            let m = new MutationObserver(() => { window.__ovState = {hidden: ov.hidden, cls: ov.className, t: performance.now()}; });
            m.observe(ov, {attributes: true});
            const iv = setInterval(() => {
              const st = document.getElementById('boot-detail')?.textContent;
              const line = document.getElementById('boot-line')?.textContent;
              if (!window.__ovLogs) window.__ovLogs = [];
              window.__ovLogs.push({t: Math.round(performance.now()), hidden: ov.hidden, line: line, detail: st, bar: document.getElementById('boot-bar-fill')?.style.width});
              if (ov.hidden) clearInterval(iv);
            }, 1000);
          })();
        """)
        await page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        for i in range(40):
            await asyncio.sleep(1)
            st = await page.evaluate("() => ({hidden: document.querySelector('#boot-overlay').hidden, ready: null})")
            # fetch boot status directly
            try:
                b = await page.evaluate("async () => await (await fetch('/api/boot',{cache:'no-store'})).json()")
                log.append(f"t={i}s overlayHidden={st['hidden']} bootReady={b['ready']} phase={b['phase']}")
            except Exception as e:
                log.append(f"t={i}s err {e}")
                break
            if st["hidden"]:
                break
        # capture overlay logs
        ov = await page.evaluate("() => window.__ovLogs ? window.__ovLogs : null")
        print(json.dumps({"log": log}, ensure_ascii=False, indent=2))
        if ov:
            print(json.dumps({"ov": ov[-12:]}, ensure_ascii=False, indent=2))
        await browser.close()

asyncio.run(main())