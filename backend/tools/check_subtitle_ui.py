"""④ 校对手感的端到端检查：核对标记 / 循环试听 / 快捷键。

用法：python tools/check_subtitle_ui.py http://127.0.0.1:PORT/
会临时造一个项目再删掉，不动任何已有草稿。
"""
from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "工作数据" / "exports" / "ui-check"


def make_wav(path: Path) -> float:
    """两段语音、中间一段静音：切字幕应该正好切成两条。"""
    rate = 16000
    bursts = [(0.30, 1.50), (2.20, 3.60)]
    total = 4.2
    frames = bytearray()
    for index in range(int(rate * total)):
        t = index / rate
        value = 0.0
        for start, end in bursts:
            if start <= t < end:
                value = 0.32 * math.sin(2 * math.pi * 220 * t)
                break
        frames += struct.pack('<h', int(value * 32767))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(frames))
    return total


def main(url: str) -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    temp = Path(tempfile.mkdtemp(prefix="subtitle-check-"))
    wav = temp / "line.wav"
    duration = make_wav(wav)
    made = ""

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(800)

        # 造一个只有一行、带真配音的项目
        info = page.evaluate(
            """async (payload) => {
              const project = await window.forgeStore.create({ name: 'UI自检-字幕手感' });
              const created = window.forgeStore.addRows([{
                kind: 'line', text: '第一句话在这里，第二句话在这里。',
                audio: { name: 'line.wav', path: payload.path, duration: payload.duration },
                start: 0, end: payload.duration,
              }]);
              const rowId = created[0].id;
              const response = await fetch('/api/forge-subtitle/analyze', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ text: '第一句话在这里，第二句话在这里。', path: payload.path }),
              });
              const data = await response.json();
              if (data.cues) window.forgeStore.updateRow(rowId, { cues: data.cues });
              await window.forgeStore.flush();
              return { projectId: project.id, rowId, cues: data.cues || [], error: data.error || '' };
            }""",
            {"path": str(wav), "duration": duration},
        )
        made = info["projectId"]
        print("造好项目：", json.dumps(info, ensure_ascii=False))
        if info["error"]:
            problems.append("切字幕接口报错：" + info["error"])
        if len(info["cues"]) != 2:
            problems.append(f"切出来的条数不是 2：{len(info['cues'])}")

        # 刷新后进第 ④ 步，展开那一行
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(600)
        page.evaluate("async id => { await window.forgeStore.open(id); }", made)
        page.wait_for_timeout(800)
        page.evaluate("window.forgeGoStage(4)")
        page.wait_for_timeout(600)
        if not page.is_visible("#page-subtitle"):
            problems.append("没进到第 ④ 步")
        page.click('#subtitle-list .voice-row [data-action="toggle"]')
        page.wait_for_timeout(1500)
        page.screenshot(path=str(SHOTS / "subtitle-expanded.png"))

        timeline = page.evaluate("""() => {
          const row = window.forgeStore.project.script.rows[0];
          return { cues: row.cues.length, checked: row.checked === true };
        }""")
        print("行状态：", timeline)

        # 1) 试听
        page.click('#subtitle-list .voice-row [data-action="play"]')
        page.wait_for_timeout(900)
        playing = page.evaluate("() => { const a = document.getElementById('subtitle-audio'); return { paused: a.paused, t: a.currentTime }; }")
        print("试听：", playing)
        if playing["paused"]:
            problems.append("点 ▶ 之后音频没播")

        # 2) 空格 = 暂停
        page.keyboard.press("Space")
        page.wait_for_timeout(400)
        paused = page.evaluate("() => document.getElementById('subtitle-audio').paused")
        print("空格后 paused =", paused)
        if not paused:
            problems.append("空格没停住播放")

        # 3) 空格再按 = 继续
        page.keyboard.press("Space")
        page.wait_for_timeout(500)
        resumed = page.evaluate("() => document.getElementById('subtitle-audio').paused")
        print("再按空格 paused =", resumed)
        if resumed:
            problems.append("空格没重新开始播放")

        # 4) → 跳到下一个切点（跳完马上暂停，免得读到的数已经往前走了）
        page.evaluate("() => { const a = document.getElementById('subtitle-audio'); a.currentTime = 0; }")
        page.wait_for_timeout(200)
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(60)
        jumped = page.evaluate("""() => {
          const a = document.getElementById('subtitle-audio');
          a.pause();
          return a.currentTime;
        }""")
        expect = sorted([c['start'] for c in info["cues"]] + [c['end'] for c in info["cues"]])
        nearest = min(abs(jumped - point) for point in expect)
        print(f"→ 之后 currentTime={jumped:.2f}，最近切点距离={nearest:.2f}，切点={[round(x,2) for x in expect]}")
        if nearest > 0.2:
            problems.append(f"→ 没跳到切点（currentTime={jumped:.2f}）")

        # 5) 循环试听：开，确保在播，把播放头推到末尾附近，采样看它是不是绕回去了
        page.click("#subtitle-loop")
        page.wait_for_timeout(300)
        page.click('#subtitle-list .voice-row [data-action="play"]')
        page.wait_for_timeout(600)
        loop_on = page.evaluate("() => document.getElementById('subtitle-loop').getAttribute('aria-pressed')")
        page.evaluate("() => { const a = document.getElementById('subtitle-audio'); a.currentTime = a.duration - 0.5; }")
        samples = []
        for _ in range(14):
            page.wait_for_timeout(200)
            samples.append(page.evaluate("() => document.getElementById('subtitle-audio').currentTime"))
        span_to = max(c['end'] for c in info["cues"])
        wrapped = any(b < a - 0.3 for a, b in zip(samples, samples[1:]))
        print(f"循环开关={loop_on} 采样={[round(x,2) for x in samples]} 末句末尾={span_to:.2f} 绕过={wrapped}")
        if loop_on != "true":
            problems.append("循环按钮 aria-pressed 没变")
        if not wrapped:
            problems.append("循环没生效，播放头没绕回第一句")
        if max(samples) > 4.25:
            problems.append(f"循环时播放头冲出文件末尾：{max(samples):.2f}")
        page.screenshot(path=str(SHOTS / "subtitle-loop.png"))

        # 6) 核对下沉到单条：先勾一条 → 行应该是「部分核对」，再全部核对 → 行变已核对
        page.click('#subtitle-list .voice-row .cue-chip [data-action="check-cue"]')
        page.wait_for_timeout(900)
        one = page.evaluate("""() => {
          const row = document.querySelector('#subtitle-list .voice-row');
          const cues = window.forgeStore.project.script.rows[0].cues;
          return {
            flags: cues.map(c => c.checked === true),
            partial: row.classList.contains('partial'),
            checked: row.classList.contains('checked'),
            status: document.getElementById('subtitle-status').textContent.trim(),
          };
        }""")
        print("勾一条后：", one)
        if one["flags"] != [True, False]:
            problems.append(f"单条核对没写进数据：{one['flags']}")
        if not one["partial"] or one["checked"]:
            problems.append(f"只勾一条时行状态不对：partial={one['partial']} checked={one['checked']}")
        if "已核对：1/2 条" not in one["status"]:
            problems.append(f"状态条没按条数显示：{one['status']}")

        page.click('#subtitle-list .voice-row [data-action="check"]')
        page.wait_for_timeout(900)
        two = page.evaluate("""() => {
          const row = document.querySelector('#subtitle-list .voice-row');
          return {
            flags: window.forgeStore.project.script.rows[0].cues.map(c => c.checked === true),
            checked: row.classList.contains('checked'),
            partial: row.classList.contains('partial'),
            status: document.getElementById('subtitle-status').textContent.trim(),
          };
        }""")
        print("全部核对后：", two)
        if two["flags"] != [True, True] or not two["checked"] or two["partial"]:
            problems.append(f"全部核对没生效：{two}")
        if "已核对：2/2 条" not in two["status"]:
            problems.append(f"状态条没跟上：{two['status']}")
        page.screenshot(path=str(SHOTS / "subtitle-checked.png"))

        # 撤销要能退回核对状态（核对也进撤销栈）
        page.click("#subtitle-undo")
        page.wait_for_timeout(800)
        undone = page.evaluate(
            "() => window.forgeStore.project.script.rows[0].cues.map(c => c.checked === true)")
        print("撤销后：", undone)
        if undone != [True, False]:
            problems.append(f"撤销没退回核对状态：{undone}")

        page.evaluate("() => window.forgeStore.flush()")
        page.wait_for_timeout(600)
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(600)
        page.evaluate("async id => { await window.forgeStore.open(id); }", made)
        page.wait_for_timeout(500)
        page.evaluate("window.forgeGoStage(4)")
        page.wait_for_timeout(500)
        kept = page.evaluate(
            "() => window.forgeStore.project.script.rows[0].cues.map(c => c.checked === true)")
        print("刷新后核对状态 =", kept)
        if kept != [True, False]:
            problems.append(f"核对状态没存下来：{kept}")

        if errors:
            problems.append("控制台报错：" + " | ".join(errors[:4]))
        browser.close()

    if made:
        leftover = ROOT / "工作数据" / "Projects" / f"{made}.json"
        if leftover.is_file():
            leftover.unlink()
            print("已删除自检项目", leftover.name)

    print("\n==== 结论 ====")
    if problems:
        for item in problems:
            print("✗", item)
        return 1
    print("✓ 试听 / 空格 / ←→ 跳切点 / 循环 / 核对标记 全部正常")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:60243/"))
