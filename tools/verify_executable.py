"""Validate and promote a local Nuitka tree; optionally smoke both frontends.

No application imports, real credentials, source fallback, or network access.
The explicit --source-smoke mode tests the harness against source, never an exe.
"""

import argparse
import ctypes
from ctypes import wintypes
import hashlib
from importlib.metadata import distribution
import json
import logging
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid

if __package__:
    from .artifact_contract import PERSONAL, ROOT, runtime_resources
else:
    from artifact_contract import PERSONAL, ROOT, runtime_resources

EXE = "mjia-home.exe"
QT_DLLS = ("Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Qml.dll",
           "Qt6Quick.dll", "Qt6Quick3D.dll")
QT_FILES = (
    "PySide6/qt-plugins/platforms/qwindows.dll",
    "PySide6/qml/QtQuick/qmldir", "PySide6/qml/QtQuick/Controls/qmldir",
    "PySide6/qml/QtQuick3D/qmldir", "PySide6/translations/qtbase_zh_CN.qm",
)
FATAL_LOG = re.compile(
    r"Traceback \(most recent call last\)|QQmlApplicationEngine failed|"
    r"QML 加载失败|(?:ReferenceError|TypeError|SyntaxError):|"
    r"(?:Could not load|could not find) the Qt platform plugin|Cannot load library",
    re.IGNORECASE)


def inventory(root):
    """Inspect names before reading files; never follow links or reparse points."""
    root = Path(root)
    found = []
    if not root.is_dir():
        raise ValueError(f"Missing artifact directory: {root}")
    for current, directories, files in os.walk(root, followlinks=False):
        for path in [Path(current), *(Path(current) / name for name in directories + files)]:
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
            if path.is_symlink() or attributes & 0x400:
                raise ValueError(f"Links/reparse points are not allowed in build output: {path}")
        for name in files:
            if name.casefold() in PERSONAL:
                raise ValueError(f"Personal runtime data in artifact: {Path(current) / name}")
            found.append(Path(current) / name)
    return found


def check_pe_x64(path):
    path = Path(path)
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise ValueError(f"Not a Windows PE binary: {path}")
        offset = struct.unpack_from("<I", header, 0x3c)[0]
        if offset < 64 or offset + 26 > path.stat().st_size:
            raise ValueError(f"Invalid PE header offset: {path}")
        stream.seek(offset)
        pe = stream.read(26)
    if pe[:4] != b"PE\0\0" or struct.unpack_from("<H", pe, 4)[0] != 0x8664 \
            or struct.unpack_from("<H", pe, 24)[0] != 0x20b:
        raise ValueError(f"Expected an x64 PE32+ binary: {path}")


def verify_tree(root, *, source_root=ROOT, font_root=None):
    root, source_root = Path(root).absolute(), Path(source_root).resolve()
    files = inventory(root)
    check_pe_x64(root / EXE)
    check_pe_x64(root / "python313.dll")
    by_name = {}
    for path in files:
        by_name.setdefault(path.name.casefold(), []).append(path)
    for name in QT_DLLS:
        matches = by_name.get(name.casefold(), [])
        if len(matches) != 1:
            raise ValueError(f"Expected one {name}, found {len(matches)}")
        check_pe_x64(matches[0])
    for relative in QT_FILES:
        path = root / relative
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing/empty Qt runtime asset: {relative}")
    check_pe_x64(root / QT_FILES[0])
    resources = runtime_resources(source_root)
    if not resources:
        raise ValueError("No source resource inputs found")
    for source in resources:
        relative = source.relative_to(source_root)
        target = root / relative
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            raise ValueError(f"Missing/different runtime resource: {relative}")
    font_root = Path(font_root) if font_root else Path(distribution("qtawesome").locate_file("qtawesome/fonts"))
    fonts = sorted(p for p in font_root.iterdir() if p.suffix in {".ttf", ".json"})
    if not any(p.suffix == ".ttf" for p in fonts) or not any(p.suffix == ".json" for p in fonts):
        raise ValueError("Missing reference qtawesome fonts/charmaps")
    for source in fonts:
        target = root / "qtawesome/fonts" / source.name
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            raise ValueError(f"Missing/different icon font resource: {source.name}")
    digest = hashlib.sha256()
    with (root / EXE).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"runtime_resources": len(resources), "icon_font_files": len(fonts),
            "files": len(files), "exe_sha256": digest.hexdigest()}


def promote_tree(staged, destination, *, workspace=ROOT):
    """Replace a verified tree, rolling back rename failures before commit.

    The caller verifies staged contents first. The two directory renames are
    not a crash-atomic transaction; a retained backup is explicitly reported.
    """
    workspace = Path(workspace).resolve()
    staged, destination = Path(staged).absolute(), Path(destination).absolute()
    expected = workspace / ".tmp/nuitka/run.dist"
    if staged != expected or destination != workspace / "dist":
        raise ValueError("Promotion is restricted to workspace/.tmp/nuitka/run.dist -> workspace/dist")
    for path in (workspace / ".tmp", expected.parent, staged, destination):
        if path.resolve() != path:
            raise ValueError(f"Build path resolves elsewhere: {path}")
    inventory(staged)
    backup_root = workspace / ".tmp/build-output-backups"
    if backup_root.resolve() != backup_root:
        raise ValueError(f"Backup path resolves elsewhere: {backup_root}")
    previous = backup_root / ("previous-dist-" + uuid.uuid4().hex)
    had_previous = destination.exists()
    if had_previous:
        inventory(destination)  # Refuse to remove legacy user data or links.
        backup_root.mkdir(parents=True, exist_ok=True)
        destination.rename(previous)
    try:
        staged.rename(destination)  # Commit point: only the new complete tree.
    except OSError as failure:
        if had_previous:
            try:
                previous.rename(destination)
            except OSError as rollback:
                raise OSError(f"Promotion failed; previous output retained at {previous}; "
                              f"rollback failed: {rollback}") from failure
        raise
    if had_previous:
        try:
            shutil.rmtree(previous)
        except OSError as exc:
            # Successful promotion must not be reported as a failed build.
            logging.getLogger(__name__).warning(
                "New output is ready; could not remove backup %s: %s", previous, exc)
    return destination


def smoke_environment(base, folder):
    folder = Path(folder)
    env = {key: value for key, value in base.items()
           if not key.upper().startswith(("PYTHON", "QT_", "QML_", "QML2_", "QSG_", "CONDA"))
           and key.upper() not in {"VIRTUAL_ENV", "MIHOME_RESTARTED"}}
    for name in ("data", "cwd", "temp", "local", "roaming"):
        (folder / name).mkdir(parents=True, exist_ok=True)
    system = Path(base.get("SystemRoot", r"C:\Windows"))
    env.update({
        "MIHOME_DATA_DIR": str(folder / "data"),
        "MIHOME_AUTH_PATH": str(folder / "data/auth.json"),
        "MIHOME_OFFLINE": "1", "MIHOME_QML_HOT": "0", "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1",
        # Isolate both the file lock and the named pipe from a real app session.
        "USERNAME": "mihome-smoke-" + uuid.uuid4().hex,
        "TEMP": str(folder / "temp"), "TMP": str(folder / "temp"),
        "LOCALAPPDATA": str(folder / "local"), "APPDATA": str(folder / "roaming"),
        "PATH": os.pathsep.join((str(system / "System32"), str(system))),
    })
    (folder / "data/settings.json").write_text(json.dumps({
        "version": 1, "minimize_to_tray": False, "start_minimized": False,
        "check_update_enabled": False, "voice_fab_enabled": False,
        "theme": "light",
    }), encoding="utf-8")
    return env


class Windows:
    """Only inspect/message windows belonging to the subprocess we started."""

    def __init__(self):
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        self.kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user32.EnumWindows.argtypes = [self.callback_type, wintypes.LPARAM]
        self.user32.EnumWindows.restype = wintypes.BOOL
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    def descendants(self, pid):
        # The Windows venv python.exe redirector starts the real interpreter as
        # a child. Scope GUI observation to that process family, too.
        class Entry(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                        ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                        ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                        ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                        ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]

        self.kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        self.kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        snapshot = self.kernel32.CreateToolhelp32Snapshot(2, 0)
        if snapshot == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        parents = {}
        entry = Entry()
        entry.size = ctypes.sizeof(Entry)
        try:
            more = self.kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                parents[entry.pid] = entry.parent
                more = self.kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            self.kernel32.CloseHandle(snapshot)
        owned = {pid}
        while True:
            children = {child for child, parent in parents.items() if parent in owned}
            if children <= owned:
                return owned
            owned.update(children)

    def visible(self, pid):
        handles = []
        owned = self.descendants(pid)

        @self.callback_type
        def collect(handle, _):
            owner = wintypes.DWORD()
            self.user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
            if owner.value in owned and self.user32.IsWindowVisible(handle):
                handles.append(handle)
            return True

        self.user32.EnumWindows(collect, 0)
        return handles

    def close(self, pid):
        for handle in self.visible(pid):
            self.user32.PostMessageW(handle, 0x10, 0, 0)  # WM_CLOSE, never WM_QUIT/TerminateProcess.

    def terminate(self, process):
        # Last-resort timeout cleanup includes venv redirector children. Do not
        # use image-name kills: another user's/session's application is unrelated.
        subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                        "/PID", str(process.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW, check=False, timeout=10)
        process.wait(timeout=5)


def check_logs(folder):
    for path in Path(folder).rglob("*.log"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if FATAL_LOG.search(text):
            raise ValueError(f"Fatal startup diagnostic: {path}")


def smoke_frontend(command, folder, frontend, *, timeout=45, windows=None):
    folder = Path(folder)
    env = smoke_environment(os.environ, folder)
    windows = windows or Windows()
    shot = folder / "qml-startup.png"
    arguments = [*command, "--frontend", frontend]
    if frontend == "qml":
        arguments += ["--shot", str(shot)]
    started = time.monotonic()
    visible_at = None
    observed = False
    requested_close = False
    with (folder / "stdout.log").open("w", encoding="utf-8") as stdout, \
            (folder / "stderr.log").open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(arguments, cwd=folder / "cwd", env=env,
                                   stdout=stdout, stderr=stderr,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while process.poll() is None and time.monotonic() - started < timeout:
                if windows.visible(process.pid):
                    observed = True
                    visible_at = visible_at or time.monotonic()
                if frontend == "qtwidgets" and visible_at and time.monotonic() - visible_at >= 2:
                    # Login cancellation can open a second message box: keep
                    # closing only this process's visible windows until it exits.
                    windows.close(process.pid)
                    requested_close = True
                time.sleep(0.1)
            if process.poll() is None:
                raise TimeoutError(f"{frontend} startup/exit timed out ({timeout}s)")
            if process.returncode != 0 or not observed:
                raise ValueError(f"{frontend} exited {process.returncode}; visible window observed={observed}")
            if frontend == "qtwidgets" and not requested_close:
                raise ValueError("Widgets exited before the startup observation/close check")
        finally:
            if process.poll() is None:
                try:
                    windows.close(process.pid)
                except OSError as exc:
                    logging.getLogger(__name__).warning("Could not request child shutdown: %s", exc)
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    windows.terminate(process)  # Owned process family only; this run still fails.
    check_logs(folder)
    if frontend == "qml":
        from PIL import Image

        with Image.open(shot) as image:
            image.load()
            if min(image.size) < 100 or not any(high > low for low, high in image.convert("RGB").getextrema()):
                raise ValueError("QML process did not produce a usable startup screenshot")
    return {"frontend": frontend, "visible_window": observed, "exit_code": process.returncode,
            "seconds": round(time.monotonic() - started, 2)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--publish-to", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--source-smoke", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.source_smoke and (args.directory or args.publish_to or args.smoke):
        parser.error("--source-smoke is a separate source-only harness check")
    if not args.source_smoke and not args.directory:
        parser.error("a Nuitka directory is required")
    if (args.smoke or args.source_smoke) and sys.platform != "win32":
        parser.error("native frontend smoke checks require Windows")
    report = {"mode": "source-smoke" if args.source_smoke else "executable", "passed": False}
    try:
        if args.source_smoke:
            command = [sys.executable, str(ROOT / "run.py")]
        else:
            directory = args.directory.absolute()
            report["artifact"] = verify_tree(directory)
            if args.publish_to:
                directory = promote_tree(directory, args.publish_to)
                report["promoted_to"] = str(directory)
            command = [str(directory / EXE)]
        if args.smoke or args.source_smoke:
            # Preserve evidence on failure too; no changes in the artifact tree.
            folder = Path(tempfile.mkdtemp(prefix="mihome-startup-"))
            report["evidence"] = str(folder)
            report["frontends"] = []
            for frontend in ("qtwidgets", "qml"):
                report["frontends"].append(smoke_frontend(command, folder / frontend, frontend))
        report["passed"] = True
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
