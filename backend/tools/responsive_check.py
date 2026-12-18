import asyncio, json, pathlib, sys
from playwright.async_api import async_playwright

URL = sys.argv[1]
FIXTURE = pathlib.Path("工作数据/DraftPublishing/demo-draft/draft_content.json").resolve()

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True, args=["--force-device-scale-factor=1"])
        p = await b.new_page(viewport={"width": 1564, "height": 912})
        warns, errors = [], []
        p.on("console", lambda m: warns.append(m.text) if m.type == "warning" else None)
        p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        p.on("pageerror", lambda e: errors.append(str(e)))
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(3000)
        # 小窗口响应式（剪映草稿主页）
        await p.set_viewport_size({"width": 960, "height": 640})
        await p.wait_for_timeout(800)
        small = await p.evaluate("""() => {
          const de = document.documentElement;
          return { scrollW: de.scrollWidth, clientW: de.clientWidth, scrollH: de.scrollHeight, clientH: de.clientHeight };
        }""")
        # 载入草稿后的小窗口
        await p.fill("#existing-path", str(FIXTURE).replace("\\", "/"))
        await p.click("#existing-load")
        await p.wait_for_timeout(2500)
        small_loaded = await p.evaluate("""() => {
          const de = document.documentElement; const page = document.querySelector('#existing-draft-page');
          const cs = getComputedStyle(page);
          return { bodyW: de.scrollWidth, clientW: de.clientWidth, pageScrollH: page.scrollHeight, pageClientH: page.clientHeight,
                   layoutDisp: getComputedStyle(document.querySelector('.existing-layout')).display,
                   sourceOpen: document.querySelector('#existing-source').open, editorVisible: !document.querySelector('#existing-editor').hidden };
        }""")
        # 切到 1280x800（常见）
        await p.set_viewport_size({"width": 1280, "height": 800})
        await p.wait_for_timeout(800)
        mid = await p.evaluate("() => { const de=document.documentElement; return {scrollW: de.scrollWidth, clientW: de.clientWidth}; }")
        print(json.dumps({"small_home": small, "small_loaded": small_loaded, "mid": mid, "warnings": warns[:8], "errors": errors[:8]}, ensure_ascii=False, indent=1))
        await b.close()

asyncio.run(main())