import asyncio, json, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:58434/?shell=desktop"
OUT = pathlib.Path("tools/gal_check")
OUT.mkdir(exist_ok=True)

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        p = await b.new_page(viewport={"width": 1564, "height": 912})
        errs = []
        p.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        p.on("pageerror", lambda e: errs.append(str(e)))
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(3200)
        await p.click("#nav-story")
        await p.wait_for_timeout(1500)
        # 载入示例（dome）
        await p.evaluate("() => { const b = document.getElementById('gs-demo'); if (b) b.click(); }")
        await p.wait_for_timeout(2500)
        await p.screenshot(path=str(OUT / "gal_editor.png"))
        # 指标
        m = await p.evaluate("""() => {
          const g = (s) => { const el = document.querySelector(s); if (!el) return null; const r = el.getBoundingClientRect(); return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)}; };
          const de = document.documentElement;
          return {
            scrollW: de.scrollWidth, clientW: de.clientWidth, scrollH: de.scrollHeight, clientH: de.clientHeight,
            toolbar: g('.gs-toolbar'), workflow: g('.gs-workflow'), workspace: g('.gs-workspace'),
            list: g('#gs-list'), preview: g('.gs-preview'), sidebar: g('.gs-sidebar'),
            toolbarScroll: document.querySelector('.gs-toolbar') ? document.querySelector('.gs-toolbar').scrollWidth : -1,
            toolbarClient: document.querySelector('.gs-toolbar') ? document.querySelector('.gs-toolbar').clientWidth : -1,
            clipCount: document.querySelectorAll('.gs-clip').length,
            errors: [],
          };
        }""")
        print(json.dumps(m, ensure_ascii=False, indent=1))
        # 角色与声音设置页
        await p.click("#gs-settings-tab")
        await p.wait_for_timeout(800)
        await p.screenshot(path=str(OUT / "gal_settings.png"))
        # 控制台错误
        print("ERRORS:", errs[:10])
        await b.close()

asyncio.run(main())