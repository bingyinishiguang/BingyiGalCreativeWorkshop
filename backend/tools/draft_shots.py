import asyncio, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:64597/?shell=desktop"
HERE = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = HERE / "工作数据/DraftPublishing/demo-draft/draft_content.json"
OUT = HERE / "tools" / "draft_final"

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        p = await b.new_page(viewport={"width": 1564, "height": 912})
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(3000)
        # 未加载状态
        await p.screenshot(path=str(OUT.with_suffix(".home.png")))
        await p.fill("#existing-path", str(FIXTURE).replace("\\", "/"))
        await p.click("#existing-load")
        await p.wait_for_timeout(2500)
        await p.screenshot(path=str(OUT.with_name("editor.png")))
        # 双语字幕标签
        await p.click('.existing-subnav-tab[data-tab="bilingual"]')
        await p.wait_for_timeout(600)
        await p.screenshot(path=str(OUT.with_name("bilingual.png")))
        # 保存到剪映标签（含新按钮）
        await p.click('.existing-subnav-tab[data-tab="publish"]')
        await p.wait_for_timeout(600)
        await p.screenshot(path=str(OUT.with_name("publish.png")))
        # 素材工具
        await p.click('.existing-subnav-tab[data-tab="video"]')
        await p.wait_for_timeout(600)
        await p.screenshot(path=str(OUT.with_name("video-tools.png")))
        await b.close()

asyncio.run(main())