"""整段口播的长音频能不能在 ④ 切成字幕（M3 的最后一环）。

不真跑 TTS：直接拿 `工作数据/LocalTTS/takes` 里最长的一段真实音频，
模拟 ③「整段生成」写进项目的那一行，然后让 ④ 去切。
验的是「④ 处不处理得了长音频」，不用等模型加载。

跑法：python tools/check_whole_subtitle.py http://127.0.0.1:端口/
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TAKES = ROOT / '工作数据' / 'LocalTTS' / 'takes'
SHOTS = ROOT / '工作数据' / 'exports' / 'ui-check'

problems: list[str] = []


def longest_take() -> tuple[float, Path | None]:
    """挑最长的一段真实配音当整段口播素材。"""
    best: tuple[float, Path | None] = (0.0, None)
    for path in TAKES.glob('*.wav'):
        try:
            with wave.open(str(path), 'rb') as stream:
                seconds = stream.getnframes() / stream.getframerate()
        except Exception:
            continue
        if seconds > best[0]:
            best = (round(seconds, 1), path)
    return best


def main(url: str) -> int:
    duration, wav = longest_take()
    if wav is None:
        print('✗ 工作数据/LocalTTS/takes 里没有可用的 wav，先跑一次 ③ 生成配音')
        return 1
    wav = wav.resolve()
    # 中文口播约 5 字/秒，文案字数要跟音频长度相称，否则只会切出几条超长字幕
    body = ('今天想和大家聊一个话题。你有没有过这样的时刻，明明有很多话想说，'
            '最后却只说了没事。我们总是习惯把情绪收好，怕麻烦别人。')
    repeat = max(1, int(duration * 5 / len(body)))
    text = body * repeat
    print(f'素材：{wav.name}（{duration}s）+ {len(text)} 字文案（重复 {repeat} 次）')

    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_page(viewport={'width': 1600, 'height': 950})
        errors: list[str] = []
        page.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))

        page.goto(url, wait_until='networkidle')
        page.wait_for_timeout(900)

        made = page.evaluate("""async (payload) => {
          const project = await window.forgeStore.create({ name: '整段字幕自检-可删', kind: 'monologue' });
          // 模拟 ③「整段生成」的落点：一整段音频写成一行台词
          window.forgeStore.upsertWholeRow({
            text: payload.text, duration: payload.dur, path: payload.path, name: 'whole.wav',
          });
          window.forgeStore.project.voice = { whole: { path: payload.path, duration: payload.dur, chunks: 2 } };
          await window.forgeStore.flush();
          return project.id;
        }""", {'text': text, 'dur': duration, 'path': str(wav)})
        page.wait_for_timeout(800)

        rows = page.evaluate("""() => window.forgeStore.project.script.rows
          .map(r => ({ id: r.id, chars: (r.text || '').length, hasAudio: !!r.audio }))""")
        print('项目行：', rows)
        if len(rows) != 1 or not rows[0]['hasAudio']:
            problems.append(f'整段行没写对：{rows}')

        page.evaluate('window.forgeGoStage(4)')
        page.wait_for_timeout(1500)
        button = page.query_selector('#subtitle-list .voice-row [data-action="analyze"]')
        if not button:
            problems.append('④ 没渲染出切字幕按钮')
        else:
            button.click()
            print('已点「切字幕」，等待…')
            for _ in range(50):
                page.wait_for_timeout(700)
                count = page.evaluate("""() => {
                  const row = window.forgeStore.project.script.rows.find(r => r.id === 'whole-voice');
                  return (row?.cues || []).length;
                }""")
                if count:
                    break
            cues = page.evaluate("""() => {
              const row = window.forgeStore.project.script.rows.find(r => r.id === 'whole-voice');
              return (row?.cues || []).map(c => ({ s: c.start, e: c.end, t: (c.text || '').slice(0, 10) }));
            }""")
            print(f'切出 {len(cues)} 条字幕；前 3 条 {cues[:3]}')
            if not cues:
                problems.append('整段音频切不出字幕')
            else:
                bad = [c for c in cues if c['s'] < -0.01 or c['e'] > duration + 0.1 or c['e'] <= c['s']]
                covered = max(c['e'] for c in cues)
                print(f'  时间异常 {len(bad)} 条；铺到 {covered:.2f}s / 音频 {duration}s')
                if bad:
                    problems.append(f'{len(bad)} 条字幕时间越界或倒挂')
                if covered < duration * 0.8:
                    problems.append(f'字幕只铺到 {covered:.0f}s，音频有 {duration}s，后半段没字幕')
                short = [c for c in cues if c['e'] - c['s'] < 0.4]
                if len(short) > len(cues) * 0.3:
                    problems.append(f'{len(short)} 条字幕短于 0.4 秒，切太碎')
        page.screenshot(path=str(SHOTS / 'whole-subtitle.png'))

        if made:
            page.evaluate("""async (id) => {
              await fetch('/api/forge-project/delete', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id }),
              });
            }""", made)
            leftover = ROOT / '工作数据' / 'Projects' / f'{made}.json'
            print(f'已删除自检项目 {leftover.name}' if leftover.is_file() else '自检项目已移除')

        real = [e for e in errors if 'favicon' not in e]
        if real:
            problems.append(f'控制台有 {len(real)} 条错误：{real[:3]}')
        else:
            print('控制台：干净')
        browser.close()

    print()
    if problems:
        print('✗ 发现问题：')
        for item in problems:
            print('  -', item)
        return 1
    print(f'✓ 整段 {duration}s 长音频能切出字幕，时间都在音频范围内')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:60491/'))
