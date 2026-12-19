import asyncio, json, pathlib
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:62600/?shell=desktop"

async def main():
    async with async_playwright() as ap:
        b = await ap.chromium.launch(channel="chrome", headless=True,
            args=["--force-device-scale-factor=1", "--window-size=1564,912"])
        ctx = await b.new_context()  # 全新上下文，无 localStorage 记忆
        p = await ctx.new_page()
        errs = []
        p.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        p.on("pageerror", lambda e: errs.append(str(e)))
        await p.goto(URL, wait_until="load", timeout=60000)
        await p.wait_for_timeout(4000)  # 等异步检测
        out = {}
        # 页面内直接调用检测接口
        out["detect_result"] = await p.evaluate("""async () => {
          const r = await fetch('/api/existing-draft/detect-install', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
          return {status: r.status, body: await r.text()};
        }""")
        # 安装目录输入框是否被自动回填
        out["install_field"] = await p.evaluate("() => document.querySelector('#existing-install').value")
        out["errors"] = errs
        (pathlib.Path("tools") / "detect_test.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(out, ensure_ascii=False, indent=1))
        await b.close()

asyncio.run(main())