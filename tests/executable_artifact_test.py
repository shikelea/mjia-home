"""Local artifact integrity, recoverable promotion and smoke harness contracts."""

from contextlib import contextmanager
import json
from pathlib import Path
import struct
import sys
import tempfile
from unittest.mock import patch

from tools import verify_executable as executable
from tools.artifact_contract import runtime_resources


def put(path, content=b"fixture"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def pe(machine=0x8664):
    data = bytearray(256)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 128)
    data[128:132] = b"PE\0\0"
    struct.pack_into("<H", data, 132, machine)
    struct.pack_into("<H", data, 152, 0x20b)
    return bytes(data)


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory(prefix="mihome-executable-test-") as temporary:
        workspace = Path(temporary).resolve()
        source = workspace / "source"
        staged = workspace / ".tmp/nuitka/run.dist"
        fonts = workspace / "font-inputs"
        put(source / "app/qml/app/main.qml", b"import QtQuick\nItem {}")
        put(source / "app/qml/assets/manifest.json", b'{"fixture":true}')
        for name in ("icon.png", "icon.ico", "tray_icon.png", "tray_icon_light.png"):
            put(source / "app/ui" / name)
        for path in runtime_resources(source):
            put(staged / path.relative_to(source), path.read_bytes())
        for name in (executable.EXE, "python313.dll"):
            put(staged / name, pe())
        for name in executable.QT_DLLS:
            put(staged / "PySide6" / name, pe())
        for name in executable.QT_FILES:
            put(staged / name, pe() if name.endswith(".dll") else b"fixture Qt resource")
        for name in ("fixture.ttf", "font-map.json"):
            put(fonts / name)
            put(staged / "qtawesome/fonts" / name)
        yield workspace, source, staged, fonts


def rejected(operation, message):
    try:
        operation()
    except (ValueError, OSError, TimeoutError) as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(f"Expected failure containing {message!r}")


def check_integrity():
    with fixture() as (_, source, staged, fonts):
        verify = lambda: executable.verify_tree(staged, source_root=source, font_root=fonts)
        result = verify()
        assert result["runtime_resources"] == 6
        assert result["icon_font_files"] == 2
        assert len(result["exe_sha256"]) == 64
        for name, bad, message in (
                (executable.EXE, b"print('not an executable')", "Not a Windows PE"),
                ("python313.dll", pe(0x14c), "x64 PE32+"),
                ("app/qml/app/main.qml", b"different revision", "runtime resource"),
                ("qtawesome/fonts/fixture.ttf", b"wrong font", "icon font resource"),
                (executable.QT_FILES[-1], b"", "Qt runtime asset")):
            target = staged / name
            original = target.read_bytes()
            target.write_bytes(bad)
            rejected(verify, message)
            target.write_bytes(original)
        target = staged / "PySide6" / executable.QT_DLLS[-1]
        original = target.read_bytes()
        target.unlink()
        rejected(verify, "Expected one Qt6Quick3D.dll")
        target.write_bytes(original)
        put(staged / "duplicate/Qt6Core.dll", pe())
        rejected(verify, "Expected one Qt6Core.dll, found 2")
        (staged / "duplicate/Qt6Core.dll").unlink()
        put(staged / "nested/AUTH.JSON", b"synthetic auth, must never be inspected")
        rejected(verify, "Personal runtime data")
        (staged / "nested/AUTH.JSON").unlink()
        malformed = bytearray(pe())
        struct.pack_into("<I", malformed, 0x3c, 0xfffffff0)
        put(staged / executable.EXE, malformed)
        rejected(verify, "Invalid PE header offset")
    print("PE architecture, missing/duplicate DLLs, assets/fonts and privacy PASS", flush=True)


def check_promotion():
    with fixture() as (workspace, _, staged, _):
        destination = workspace / "dist"
        put(destination / "stale.dll", b"old dependency")
        executable.promote_tree(staged, destination, workspace=workspace)
        assert (destination / executable.EXE).is_file()
        assert not (destination / "stale.dll").exists() and not staged.exists()
        assert not list((workspace / ".tmp/build-output-backups").iterdir())

    with fixture() as (workspace, _, staged, _):
        destination = workspace / "dist"
        put(destination / "old.dll", b"old dependency")
        original_rename = Path.rename

        def fail_new_output(path, target):
            if path == staged:
                raise PermissionError("injected new-directory rename failure")
            return original_rename(path, target)

        with patch.object(Path, "rename", fail_new_output):
            rejected(lambda: executable.promote_tree(staged, destination, workspace=workspace), "injected")
        assert (destination / "old.dll").read_bytes() == b"old dependency"
        assert staged.is_dir()

        def fail_rollback(path, target):
            if path == staged or path.name.startswith("previous-dist-"):
                raise PermissionError("injected rollback failure")
            return original_rename(path, target)

        with patch.object(Path, "rename", fail_rollback):
            rejected(lambda: executable.promote_tree(staged, destination, workspace=workspace),
                     "previous output retained at")
        backups = list((workspace / ".tmp/build-output-backups").iterdir())
        assert len(backups) == 1 and (backups[0] / "old.dll").is_file()
        assert staged.is_dir()

    with fixture() as (workspace, _, staged, _):
        destination = workspace / "dist"
        put(destination / "old.dll")
        with patch.object(executable.logging.getLogger(executable.__name__), "warning") as warning:
            with patch.object(executable.shutil, "rmtree", side_effect=PermissionError("injected cleanup")):
                assert executable.promote_tree(staged, destination, workspace=workspace) == destination
            warning.assert_called_once()
            assert "New output is ready" in warning.call_args.args[0]
        assert (destination / executable.EXE).is_file()
        backups = list((workspace / ".tmp/build-output-backups").iterdir())
        assert len(backups) == 1 and (backups[0] / "old.dll").is_file()

    with fixture() as (workspace, _, staged, _):
        destination = workspace / "dist"
        put(destination / "settings.json", b"synthetic legacy user configuration")
        rejected(lambda: executable.promote_tree(staged, destination, workspace=workspace), "Personal runtime data")
        assert (destination / "settings.json").is_file() and staged.is_dir()
        rejected(lambda: executable.promote_tree(staged, workspace / "elsewhere", workspace=workspace),
                 "Promotion is restricted")
    print("Whole-directory replacement, rollback, cleanup failure and path limits PASS", flush=True)


def check_links():
    with fixture() as (workspace, source, staged, fonts):
        external = workspace / "external"
        external.mkdir()
        link = staged / "linked"
        try:
            link.symlink_to(external, target_is_directory=True)
        except OSError:
            print("Link fixture SKIP (OS does not permit symlink creation)", flush=True)
            return
        try:
            rejected(lambda: executable.verify_tree(staged, source_root=source, font_root=fonts),
                     "Links/reparse points")
        finally:
            link.unlink()
    print("Artifact links are rejected before reading their targets PASS", flush=True)


class Observer:
    def __init__(self, visible=True):
        self.observed = visible
        self.closed = []
        self.killed = []

    def visible(self, pid):
        return [pid] if self.observed else []

    def close(self, pid):
        self.closed.append(pid)

    def terminate(self, process):
        self.killed.append(process.pid)
        process.kill()
        process.wait(timeout=5)


def check_smoke_contracts():
    python = getattr(sys, "_base_executable", sys.executable)
    with tempfile.TemporaryDirectory(prefix="mihome-smoke-contract-") as temporary:
        root = Path(temporary)
        env = executable.smoke_environment({"PYTHONPATH": "unrelated Python", "QT_PLUGIN_PATH": "unrelated Qt",
                                            "QML2_IMPORT_PATH": "unrelated QML",
                                            "MIHOME_RESTARTED": "1", "MIHOME_OFFLINE": "0",
                                            "USERNAME": "fixture original user"}, root / "environment")
        assert "PYTHONPATH" not in env and "QT_PLUGIN_PATH" not in env and "MIHOME_RESTARTED" not in env
        assert "QML2_IMPORT_PATH" not in env and env["PYTHONNOUSERSITE"] == "1"
        assert env["MIHOME_OFFLINE"] == "1" and env["USERNAME"].startswith("mihome-smoke-")
        assert Path(env["MIHOME_AUTH_PATH"]).parent == Path(env["MIHOME_DATA_DIR"])
        assert not Path(env["MIHOME_AUTH_PATH"]).exists()
        settings = json.loads((Path(env["MIHOME_DATA_DIR"]) / "settings.json").read_text())
        assert not settings["check_update_enabled"] and not settings["minimize_to_tray"]

        observer = Observer()
        result = executable.smoke_frontend([python, "-c", "import time; time.sleep(2.4)"],
                                          root / "success", "qtwidgets", windows=observer)
        assert result["exit_code"] == 0 and observer.closed and not observer.killed
        rejected(lambda: executable.smoke_frontend([python, "-c", "pass"], root / "no-window",
                                                   "qtwidgets", windows=Observer(False)), "observed=False")
        rejected(lambda: executable.smoke_frontend([python, "-c", "raise SystemExit(7)"], root / "exit-failed",
                                                   "qml", windows=Observer()), "exited 7")
        rejected(lambda: executable.smoke_frontend([python, "-c", "import time; time.sleep(.3)"], root / "early-exit",
                                                   "qtwidgets", windows=Observer()), "before the startup")
        rejected(lambda: executable.smoke_frontend([python, "-c", "import time; time.sleep(.3)"],
                                                   root / "no-shot", "qml", windows=Observer()), "qml-startup.png")
        observer = Observer()
        rejected(lambda: executable.smoke_frontend([python, "-c", "import time; time.sleep(20)"],
                                                   root / "timeout", "qml", windows=observer, timeout=.2),
                 "timed out")
        assert observer.closed and observer.killed
        put(root / "fatal/stderr.log", b"ReferenceError: missing injected dependency")
        rejected(lambda: executable.check_logs(root / "fatal"), "Fatal startup diagnostic")
        put(root / "offline/debug.log", "离线测试禁止真实网络请求".encode())
        executable.check_logs(root / "offline")
    print("Smoke isolation, observed windows, exit codes, screenshot, timeout and logs PASS", flush=True)


def check_failure_report():
    with tempfile.TemporaryDirectory(prefix="mihome-executable-report-") as temporary:
        folder = Path(temporary)
        report = folder / "report.json"
        assert executable.main([str(folder / "missing"), "--report", str(report)]) == 1
        contents = json.loads(report.read_text(encoding="utf-8"))
        assert contents["mode"] == "executable" and contents["passed"] is False
        assert "Missing artifact directory" in contents["error"]
    print("Failed verification persists an explicit failure report PASS", flush=True)


def main():
    for check in (check_integrity, check_promotion, check_links, check_smoke_contracts, check_failure_report):
        check()
    print("EXECUTABLE ARTIFACT CONTRACTS PASS")


if __name__ == "__main__":
    main()
