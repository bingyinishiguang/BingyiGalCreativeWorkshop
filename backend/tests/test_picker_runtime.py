"""取用精灵的解释器选择与启动确认。"""
from types import SimpleNamespace

import pytest

import picker_runtime


def test_current_python_with_pyside_is_used_directly(tmp_path, monkeypatch):
    monkeypatch.setattr(picker_runtime.sys, "executable", r"C:\venv\python.exe")
    calls = []

    def runner(command, **_kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0)

    result = picker_runtime.development_companion_command(
        tmp_path / "desktop_pet.py", runner=runner, which=lambda _name: None,
        extra=lambda: [],
    )

    assert result == [r"C:\venv\python.exe", str((tmp_path / "desktop_pet.py").resolve())]
    assert len(calls) == 1


def test_main_venv_without_pyside_uses_global_py_launcher(tmp_path, monkeypatch):
    monkeypatch.setattr(picker_runtime.sys, "executable", r"C:\venv\python.exe")

    def runner(command, **_kwargs):
        # 模拟本项目的真实状态：.venv 没有，系统 py -3 有 PySide6。
        return SimpleNamespace(returncode=1 if command[0] == r"C:\venv\python.exe" else 0)

    result = picker_runtime.development_companion_command(
        tmp_path / "desktop_pet.py", runner=runner,
        which=lambda name: {"py": r"C:\Windows\py.exe", "python": r"C:\Python\python.exe"}[name],
        extra=lambda: [],
    )

    assert result == [r"C:\Windows\py.exe", "-3", str((tmp_path / "desktop_pet.py").resolve())]


def test_missing_component_everywhere_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(picker_runtime.sys, "executable", r"C:\venv\python.exe")
    commands = []

    def runner(command, **_kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=1)

    result = picker_runtime.development_companion_command(
        tmp_path / "desktop_pet.py", runner=runner,
        which=lambda name: {"py": r"C:\Windows\py.exe", "python": r"C:\Python\python.exe"}[name],
        extra=lambda: [],
    )

    assert result is None
    assert len(commands) == 3


@pytest.mark.parametrize("error", [OSError, picker_runtime.subprocess.TimeoutExpired])
def test_broken_interpreter_is_skipped(tmp_path, monkeypatch, error):
    monkeypatch.setattr(picker_runtime.sys, "executable", r"C:\broken\python.exe")

    def runner(command, **_kwargs):
        if command[0] == r"C:\broken\python.exe":
            raise error if error is OSError else error("python", 8)
        return SimpleNamespace(returncode=0)

    result = picker_runtime.development_companion_command(
        tmp_path / "desktop_pet.py", runner=runner,
        which=lambda name: r"C:\Python\python.exe" if name == "python" else None,
        extra=lambda: [],
    )

    assert result == [r"C:\Python\python.exe", str((tmp_path / "desktop_pet.py").resolve())]


def test_known_interpreters_lists_launcher_then_newest_python(tmp_path):
    local = tmp_path / "Local"
    (local / "Programs" / "Python" / "Launcher").mkdir(parents=True)
    (local / "Programs" / "Python" / "Launcher" / "py.exe").write_bytes(b"")
    for version in ("Python311", "Python313"):
        (local / "Programs" / "Python" / version).mkdir(parents=True)
        (local / "Programs" / "Python" / version / "python.exe").write_bytes(b"")
    machine = tmp_path / "Program Files"
    (machine / "Python312").mkdir(parents=True)
    (machine / "Python312" / "python.exe").write_bytes(b"")

    commands = picker_runtime.known_interpreters(
        {"LOCALAPPDATA": str(local), "ProgramFiles": str(machine)})

    assert commands == [
        [str(local / "Programs" / "Python" / "Launcher" / "py.exe"), "-3"],
        [str(local / "Programs" / "Python" / "Python313" / "python.exe")],
        [str(local / "Programs" / "Python" / "Python311" / "python.exe")],
        [str(machine / "Python312" / "python.exe")],
    ]


def test_known_interpreters_tolerates_missing_directories(tmp_path):
    assert picker_runtime.known_interpreters({"LOCALAPPDATA": str(tmp_path / "nope")}) == []
    assert picker_runtime.known_interpreters({}) == []


def test_path_without_python_falls_back_to_known_install(tmp_path, monkeypatch):
    # 工具终端的 PATH 可能一个 Python 都没有，这时要靠已知安装位置把精灵救回来。
    monkeypatch.setattr(picker_runtime.sys, "executable", r"C:\venv\python.exe")
    install = tmp_path / "Local" / "Programs" / "Python" / "Python313"
    install.mkdir(parents=True)
    (install / "python.exe").write_bytes(b"")
    probed = []

    def runner(command, **_kwargs):
        probed.append(command[0])
        return SimpleNamespace(returncode=0 if command[0] == str(install / "python.exe") else 1)

    result = picker_runtime.development_companion_command(
        tmp_path / "desktop_pet.py", runner=runner, which=lambda _name: None,
        extra=lambda: picker_runtime.known_interpreters({"LOCALAPPDATA": str(tmp_path / "Local")}),
    )

    assert result == [str(install / "python.exe"), str((tmp_path / "desktop_pet.py").resolve())]
    assert probed == [r"C:\venv\python.exe", str(install / "python.exe")]


def test_known_location_already_on_path_is_probed_once(tmp_path, monkeypatch):
    monkeypatch.setattr(picker_runtime.sys, "executable", r"C:\venv\python.exe")
    launcher = tmp_path / "py.exe"
    launcher.write_bytes(b"")
    probed = []

    def runner(command, **_kwargs):
        probed.append(command)
        return SimpleNamespace(returncode=1)

    picker_runtime.development_companion_command(
        tmp_path / "desktop_pet.py", runner=runner,
        which=lambda name: str(launcher) if name == "py" else None,
        extra=lambda: [[str(launcher), "-3"]],
    )

    assert probed == [[r"C:\venv\python.exe", "-c", "import PySide6"],
                      [str(launcher), "-3", "-c", "import PySide6"]]


def test_companion_status_reports_ready_and_missing_python():
    ready = picker_runtime.companion_status(frozen=False, probe=lambda _script: ["py", "-3", "pet.py"])
    assert ready == (True, "可用")

    missing = picker_runtime.companion_status(frozen=False, probe=lambda _script: None)
    assert missing[0] is False
    assert "PySide6" in missing[1]


def test_companion_status_checks_the_bundled_exe_when_frozen(tmp_path):
    exe = tmp_path / "IceWingCompanion.exe"
    assert picker_runtime.companion_status(
        frozen=True, executable=str(tmp_path / "app.exe"), probe=lambda _script: None)[0] is False

    exe.write_bytes(b"")
    assert picker_runtime.companion_status(
        frozen=True, executable=str(tmp_path / "app.exe"), probe=lambda _script: None) == (True, "可用")


def test_companion_status_turns_probe_failures_into_a_reason():
    def broken(_script):
        raise OSError("probe broke")

    ready, detail = picker_runtime.companion_status(frozen=False, probe=broken)
    assert ready is False
    assert "重启程序" in detail


def test_launch_and_confirm_accepts_a_running_process(tmp_path):
    calls = {}

    def popen(command, **kwargs):
        calls.update(kwargs, command=command)
        return SimpleNamespace(poll=lambda: None)

    picker_runtime.launch_and_confirm(["python", "pet.py"], tmp_path, popen=popen, wait=0, sleep=lambda _s: None)

    assert calls["command"] == ["python", "pet.py"]
    assert calls["cwd"] == str(tmp_path)
    assert calls["stdin"] == picker_runtime.subprocess.DEVNULL
    assert calls["stdout"] is calls["stderr"]


def test_launch_and_confirm_reports_why_the_process_died(tmp_path):
    def popen(_command, **kwargs):
        def poll():
            kwargs["stderr"].write("Traceback (most recent call last):\nImportError: DLL load failed\n")
            return 3

        return SimpleNamespace(poll=poll)

    with pytest.raises(ValueError) as caught:
        picker_runtime.launch_and_confirm(
            ["python", "pet.py"], tmp_path, popen=popen, wait=0, sleep=lambda _s: None)

    assert "启动后马上退出" in str(caught.value)
    assert "DLL load failed" in str(caught.value)


def test_launch_and_confirm_reports_exit_without_output(tmp_path):
    def popen(_command, **kwargs):
        return SimpleNamespace(poll=lambda: 1)

    with pytest.raises(ValueError) as caught:
        picker_runtime.launch_and_confirm(
            ["python", "pet.py"], tmp_path, popen=popen, wait=0, sleep=lambda _s: None)

    assert str(caught.value) == "取用精灵启动后马上退出了"


def test_launch_and_confirm_leaves_spawn_errors_to_the_caller(tmp_path):
    def popen(_command, **_kwargs):
        raise OSError("系统找不到指定的文件")

    with pytest.raises(OSError):
        picker_runtime.launch_and_confirm(
            ["missing.exe"], tmp_path, popen=popen, wait=0, sleep=lambda _s: None)
