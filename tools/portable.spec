# PyInstaller onedir only. No compiler, source conversion, or user data inputs.
from pathlib import Path
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata
from PyInstaller.utils.hooks.qt import pyside6_library_info

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from tools.artifact_contract import runtime_resources

# A venv based on Conda stores Python's dependent DLLs outside DLLs/. Make
# them discoverable during analysis only; the executable smoke PATH stays clean.
native = Path(sys.base_prefix) / "Library/bin"
if native.is_dir():
    os.environ["PATH"] = str(native) + os.pathsep + os.environ.get("PATH", "")

datas = [(str(path), str(path.parent.relative_to(root))) for path in runtime_resources(root)]
datas += collect_data_files("qtawesome", includes=["fonts/*"])
# RuntimeLoader discovers these dynamically, with no direct Python import.
binaries = pyside6_library_info.collect_plugins("assetimporters")
for name in ("qtawesome", "qtpy", "mijiaAPI"):
    datas += copy_metadata(name)

a = Analysis(
    [str(root / "tools/portable_entry.py")],
    pathex=[str(root)],
    binaries=binaries, datas=datas,
    hiddenimports=collect_submodules("app.siui") + collect_submodules("qtawesome") + [
        "PySide6.QtQuickControls2", "PySide6.QtSvg", "PySide6.QtOpenGL",
    ],
    hookspath=[], runtime_hooks=[],
    excludes=["tkinter", "pytest", "tests", "PyQt5", "PyQt6", "PySide2",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="mjia-home",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False,
    icon=str(root / "app/ui/mihome-logo.ico"), contents_directory="_internal",
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="mjia-home")
