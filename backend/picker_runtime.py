"""取用精灵的启动支撑。

主程序跑在精简 .venv 里，.venv 不带 PySide6。这里管两件事：找到本机装了
PySide6 的 Python，以及拉起取用精灵后确认它没有立刻退出。冻结版直接启动
IceWingCompanion.exe，只用后一件。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path

# 进程拉起后等这么久，再看它还在不在
STARTUP_GRACE_SECONDS = 1.5


def known_interpreters(environ: Mapping[str, str] = os.environ) -> list[list[str]]:
    """PATH 里找不到 py / python 时，去常见安装位置找。"""
    commands: list[list[str]] = []
    local = environ.get("LOCALAPPDATA")
    if local:
        launcher = Path(local) / "Programs" / "Python" / "Launcher" / "py.exe"
        if launcher.is_file():
            commands.append([str(launcher), "-3"])
        commands.extend(_installed_pythons(Path(local) / "Programs" / "Python"))
    if environ.get("ProgramFiles"):
        commands.extend(_installed_pythons(Path(environ["ProgramFiles"])))
    return commands


def _installed_pythons(root: Path) -> list[list[str]]:
    try:
        found = sorted(root.glob("Python*/python.exe"), reverse=True)
    except OSError:
        return []
    return [[str(path)] for path in found]


def development_companion_command(
    script_path: Path,
    *,
    runner=subprocess.run,
    which=shutil.which,
    extra: Callable[[], list[list[str]]] = known_interpreters,
) -> list[str] | None:
    """返回能运行取用精灵的完整命令；本机没有带 PySide6 的 Python 时返回 None。

    runner / which / extra 可注入，测试不会真的启动 Python 或桌面窗口。
    """
    commands: list[list[str]] = [[sys.executable]]
    for executable, prefix in (("py", ["-3"]), ("python", [])):
        resolved = which(executable)
        if resolved:
            commands.append([resolved, *prefix])
    commands.extend(extra())

    seen: set[tuple[str, ...]] = set()
    for command in commands:
        key = tuple(part.casefold() for part in command)
        if key in seen:
            continue
        seen.add(key)
        try:
            result = runner(
                [*command, "-c", "import PySide6"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0:
            return [*command, str(Path(script_path).resolve())]
    return None


def companion_status(
    *,
    frozen: bool = getattr(sys, "frozen", False),
    executable: str = sys.executable,
    probe: Callable[[Path], list[str] | None] = development_companion_command,
) -> tuple[bool, str]:
    """取用精灵现在打不打得开：(能不能用, 给用户看的原因)。

    状态页、更多功能页的卡片和 /api/picker/open 都看这一个判断，口径不会打架。
    """
    if os.name != "nt":
        return False, "冰翼取用精灵目前仅支持 Windows"
    try:
        if frozen:
            companion = Path(executable).resolve().parent / "IceWingCompanion.exe"
            if companion.is_file():
                return True, "可用"
            return False, "安装目录里没有IceWingCompanion.exe，重新安装"
        command = probe(Path(__file__).resolve().parent / "desktop_pet.py")
        if command is not None:
            return True, "可用"
        return False, "没找到带PySide6的Python。在命令行运行py -3 -m pip install PySide6"
    except Exception:  #pragma: no cover
        return False, "取用精灵状态没查出来，重启程序后再看"


def launch_and_confirm(
    command: list[str],
    cwd: Path,
    *,
    popen=subprocess.Popen,
    wait: float = STARTUP_GRACE_SECONDS,
    sleep=time.sleep,
) -> None:
    """拉起取用精灵，确认它没有立刻退出；退出了就把它最后几行输出带进报错。

    起不来时抛 OSError（可执行文件不存在之类），由调用方转成给用户看的话。
    """
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as output:
        process = popen(
            command,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=output,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        sleep(wait)
        if process.poll() is None:
            return
        output.seek(0)
        tail = output.read().strip()[-600:]

    detail = f"：{tail}" if tail else ""
    raise ValueError(f"取用精灵启动后马上退出了{detail}")
