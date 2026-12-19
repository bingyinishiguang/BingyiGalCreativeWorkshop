import asyncio, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:64597/?shell=desktop"
HERE = pathlib.Path(__file__).resolve().parent.parent
OUT = HERE / "tools" / "pages"

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        p = await b.new_page(viewport={"width": 1564, "height": 912})
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(3000)

        async def shot(name, action=None):
            if action:
                try:
                    await action()
                    await p.wait_for_timeout(1200)
                except Exception:
                    pass
            await p.screenshot(path=str(OUT / (name + ".png")))

        # 素材库→背景/音频
        await shot("bg", lambda: p.click("#nav-assets"))
        await shot("bg-page", lambda: None if not p.locator(".assets-subnav-item:has-text('背景')").first else None)
        # 用 JS 点击子导航
        await p.evaluate("() => [...document.querySelectorAll('.assets-subnav-item')].find(b => b.textContent.includes('背景'))?.click()")
        await p.wait_for_timeout(1200)
        await p.screenshot(path=str(OUT / "backgrounds.png"))
        await p.evaluate("() => [...document.querySelectorAll('.assets-subnav-item')].find(b => b.textContent.includes('音频'))?.click()")
        await p.wait_for_timeout(1200)
        await p.screenshot(path=str(OUT / "audio.png"))
        # 更多工具 -> 粗剪 / 配音 / AI
        await p.click("#nav-tools")
        await p.wait_for_timeout(800)
        await p.evaluate("() => { const b=[...document.querySelectorAll('.tool-card')].find(x => x.textContent.includes('粗剪')); if(b) b.click(); }")
        await p.wait_for_timeout(1200)
        await p.screenshot(path=str(OUT / "roughcut.png"))
        await p.click("#nav-tools")
        await p.wait_for_timeout(600)
        await p.evaluate("() => { const b=[...document.querySelectorAll('.tool-card')].find(x => x.textContent.includes('语音')); if(b) b.click(); }")
        await p.wait_for_timeout(1500)
        await p.screenshot(path=str(OUT / "localtts.png"))
        await p.click("#nav-tools")
        await p.wait_for_timeout(600)
        await p.evaluate("() => { const b=[...document.querySelectorAll('.tool-card')].find(x => x.textContent.includes('AI 助手')); if(b) b.click(); }")
        await p.wait_for_timeout(1200)
        await p.screenshot(path=str(OUT / "ai-chat.png"))
        await b.close()

asyncio.run(main())