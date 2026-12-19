import asyncio, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:60591/?shell=desktop"
HERE = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = HERE / "工作数据/DraftPublishing/demo-draft/draft_content.json"
OUT = HERE / "tools" / "quality"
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
        await p.screenshot(path=str(OUT / "draft_landing.png"))
        # loader
        await p.fill("#existing-path", str(FIXTURE).replace("\\", "/"))
        await p.click("#existing-load")
        await p.wait_for_timeout(2500)
        await p.screenshot(path=str(OUT / "draft_editor.png"))
        # tools
        await p.click("#nav-tools")
        await p.wait_for_timeout(900)
        await p.screenshot(path=str(OUT / "tools.png"))
        # workbench
        await p.click("#nav-workbench")
        await p.wait_for_timeout(900)
        await p.screenshot(path=str(OUT / "workbench.png"))
        # settings
        await p.click("#nav-tools"); await p.wait_for_timeout(300)
        await p.evaluate("document.getElementById('settings-button').click()")
        await p.wait_for_timeout(700)
        await p.screenshot(path=str(OUT / "settings.png"))
        (OUT / "errors.json").write_text(str(errs), encoding="utf-8")
        print("errors:", errs)
        await b.close()

asyncio.run(main())