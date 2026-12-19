import asyncio, json, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:58434/?shell=desktop"
HERE = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = HERE / "工作数据/DraftPublishing/demo-draft/draft_content.json"

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        p = await b.new_page(viewport={"width": 1564, "height": 912})
        errs = []
        p.on("console", lambda m: errs.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        p.on("pageerror", lambda e: errs.append(f"[pageerror] {e}"))
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(3200)
        out = {}
        # 1. 记住上次：先填值，刷新后应回填
        await p.fill("#existing-install", "C:/Program Files/JianyingPro")
        await p.wait_for_timeout(300)
        await p.reload()
        await p.wait_for_timeout(3200)
        out["install_prefilled"] = await p.evaluate("() => document.querySelector('#existing-install').value")
        # 2. 载入草稿 → 编辑 → 保存
        await p.fill("#existing-path", str(FIXTURE).replace("\\", "/"))
        await p.click("#existing-load")
        await p.wait_for_timeout(2500)
        out["editor_visible"] = await p.evaluate("() => !document.querySelector('#existing-editor').hidden")
        out["status"] = await p.evaluate("() => document.querySelector('#existing-status').textContent")
        # 3. 切换所有标签
        tabs = {}
        for tab, panel in [("video", "#video-tools"), ("bilingual", "#bilingual-panel"), ("pause", "#pause-panel"), ("publish", "#draft-publishing"), ("editor", "#existing-editor")]:
            await p.click(f'.existing-subnav-tab[data-tab="{tab}"]')
            await p.wait_for_timeout(250)
            tabs[tab] = await p.evaluate(f"() => !!document.querySelector('{panel}') && !document.querySelector('{panel}').hidden")
        out["tabs"] = tabs
        # 发布面板里的保存按钮存在
        await p.click('.existing-subnav-tab[data-tab="publish"]')
        await p.wait_for_timeout(300)
        out["publish_save_btn"] = await p.evaluate("() => { const b=document.querySelector('#draft-save-run'); return !!b && b.textContent; }")
        out["errors"] = errs
        (HERE / "tools" / "final_regression.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(out, ensure_ascii=False, indent=1))
        await b.close()

asyncio.run(main())