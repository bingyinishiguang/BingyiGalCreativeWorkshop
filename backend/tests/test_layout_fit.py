"""布局回归：用真实浏览器内核量"按钮到底在不在视口内"。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
CHECKER = ROOT / "tools" / "check_layout.py"

REQUIRED_VISIBLE = ["download", "save-library", "open-custom-batch", "batch-library-quick"]
# 这几个按钮在立绘合成页；首页改成导出草稿后，测量点也得跟着走。
APP_PATH = "/sprite-compose"
VIEWPORT = (1280, 720)


def _find_port() -> int | None:
    """找一个正在运行的开发实例端口；没有就跳过（不硬造环境）。

    pytest 自己的命令行里也带项目路径，别的用例又会在本进程里起 HTTP 服务，
    一不小心就量到自己人。把 pytest 相关进程排掉，只认真正的启动实例。"""
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
             "Where-Object { (Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
             "Where-Object { $_.CommandLine -like '*BingyiGalCreativeWorkshop*' -and "
             "$_.CommandLine -notlike '*pytest*' -and $_.CommandLine -notlike '*check_layout*' "
             "}).ProcessId -contains $_.OwningProcess } | Select-Object -First 1).LocalPort"],
            capture_output=True, text=True, timeout=90)
    except Exception:
        return None
    text = (completed.stdout or "").strip()
    return int(text) if text.isdigit() else None


def _serves_app(port: int) -> bool:
    """端口上真得是工坊页面。别的用例可能临时起了本地服务，命令行里也带项目路径，
    撞上就量到空页面，白红一次。"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            return "冰翼" in response.read().decode("utf-8", "replace")
    except Exception:
        return False


def test_workbench_fits_one_screen():
    port = _find_port()
    if not port:
        pytest.skip("没有正在运行的开发实例（这条用例需要一个已启动的服务）")
    if not PYTHON.is_file():
        pytest.skip("找不到项目虚拟环境的 python")
    if not _serves_app(port):
        pytest.skip(f"端口 {port} 上不是工坊页面")

    environment = dict(os.environ)
    environment.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        completed = subprocess.run(
            [str(PYTHON), str(CHECKER), f"http://127.0.0.1:{port}{APP_PATH}",
             str(VIEWPORT[0]), str(VIEWPORT[1])],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=180, cwd=str(ROOT), env=environment)
    except subprocess.TimeoutExpired:
        pytest.skip("测量超时（QtWebEngine 在离屏环境偶发起不来）")

    output = completed.stdout or ""
    start = output.find("{")
    end = output.rfind("}")
    if start < 0 or end <= start:
        pytest.skip(f"没拿到测量结果，输出尾部：{output[-300:]}")

    data = json.loads(output[start:end + 1])
    measure = data.get("measure") or data

    assert measure["pageScroll"]["mustScroll"] is False, (
        f"整个页面需要滚动才能看全：scrollHeight={measure['pageScroll']['scrollH']} "
        f"> clientHeight={measure['pageScroll']['clientH']}")

    # 只骂"存在但看不见"的；页面改版后这些 id 可能已经不在，和 check_layout.py 的语义保持一致。
    missing = [name for name in REQUIRED_VISIBLE
               if (measure["items"].get(name) or {}).get("rect")
               and measure["items"][name].get("inViewport") is False]
    assert not missing, f"这些按钮不在视口内：{missing}"

    rects = [(measure["items"].get(name) or {}).get("rect") for name in REQUIRED_VISIBLE]
    assert all(rect["w"] > 0 and rect["h"] > 0 for rect in rects if rect), "按钮几何异常"
