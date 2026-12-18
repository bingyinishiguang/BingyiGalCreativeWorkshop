import asyncio, json, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:62600/?shell=desktop"
OUT = pathlib.Path("tools/final_smoke")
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
        await p.wait_for_timeout(3500)
        boot_hidden = await p.evaluate("() => !!document.querySelector('#boot-overlay')?.hidden")
        install_val = await p.evaluate("() => document.querySelector('#existing-install').value")
        # 载入真实草稿并截图
        fixture = pathlib.Path("工作数据/DraftPublishing/demo-draft/draft_content.json").resolve()
        await p.fill("#existing-path", str(fixture).replace("\\", "/"))
        await p.click("#existing-load")
        await p.wait_for_timeout(2500)
        await p.screenshot(path=str(OUT / "draft_loaded.png"))
        editor = await p.evaluate("() => !document.querySelector('#existing-editor').hidden")
        # 各页烟测
        pages = []
        for nav in ["nav-story", "nav-workbench", "nav-assets", "nav-tools"]:
            await p.click(f"#{nav}")
            await p.wait_for_timeout(900)
            pages.append(nav)
        await p.click("#settings-button")
        await p.wait_for_timeout(900)
        pages.append("settings")
        print(json.dumps({
            "boot_hidden": boot_hidden,
            "install_autofilled": install_val,
            "editor_visible": editor,
            "pages_visited": pages,
            "errors": errs,
        }, ensure_ascii=False, indent=1))
        await b.close()

asyncio.run(main())