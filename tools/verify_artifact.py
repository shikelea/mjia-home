"""Check wheel resources byte-for-byte and compile QML from its extracted copy."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

if __package__:
    from .artifact_contract import PERSONAL, ROOT, runtime_resources
else:
    from artifact_contract import PERSONAL, ROOT, runtime_resources


def verify_sdist(path):
    required = ["run.py", "start.bat", "build.ps1", "build_msvc.bat", "MANIFEST.in",
                "build_portable.ps1", "build_portable.bat", "tools/portable.spec", "requirements/portable.lock",
                "pyproject.toml", "requirements/runtime.lock", "requirements/build.lock",
                "tools/check_project.py", "tools/verify_artifact.py", "tests/__main__.py",
                ".github/workflows/quality.yml"]
    required += [str(p.relative_to(ROOT).as_posix())
                 for folder in ("app", "tests", "tools", "docs")
                 for p in (ROOT / folder).rglob("*")
                 if p.is_file() and not p.name.startswith("_tmp_")
                 and p.suffix in {".py", ".ps1", ".qml", ".js", ".glb", ".json", ".txt", ".md", ".png", ".ico", ".gif"}]
    with tarfile.open(path) as archive:
        files = {member.name.split("/", 1)[1]: member for member in archive.getmembers()
                 if member.isfile() and "/" in member.name}
        assert not any(Path(name).name.casefold() in PERSONAL for name in files), "personal runtime data in sdist"
        for relative in required:
            assert relative in files, f"source distribution missing: {relative}"
            assert archive.extractfile(files[relative]).read() == (ROOT / relative).read_bytes(), \
                f"source distribution differs: {relative}"
    print("Source distribution verified: entrypoint, locks, tools, tests, docs and runtime assets")


def verify(wheel):
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert not any(Path(name).name.casefold() in PERSONAL for name in names), "personal runtime data in wheel"
        resources = runtime_resources()
        for path in resources:
            relative = path.relative_to(ROOT).as_posix()
            assert relative in names, f"missing resource: {relative}"
            assert archive.read(relative) == path.read_bytes(), f"resource differs: {relative}"
        modules = list((ROOT / "app").rglob("*.py"))
        for path in modules:
            relative = path.relative_to(ROOT).as_posix()
            assert relative in names, f"missing module: {relative}"
            assert archive.read(relative) == path.read_bytes(), f"module differs: {relative}"
        with tempfile.TemporaryDirectory(prefix="mihome-wheel-") as folder:
            archive.extractall(folder)
            code = '''
import sys,time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtCore import QUrl
from app import resource_path
from app.qmlbridge.scene_geometry import register_scene_types
assert Path(__import__('app').__file__).is_relative_to(Path(sys.argv[1]))
app=QGuiApplication([])
register_scene_types()
engine=QQmlEngine()
for relative in ['app/main.qml','board/BoardWindow.qml','scene/FloorPlanEditor.qml','prototype/FloorPlan3D.qml']:
    path=resource_path('app/qml/'+relative)
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(path)))
    deadline=time.monotonic()+20
    while component.status()==QQmlComponent.Status.Loading and time.monotonic()<deadline:
        app.processEvents()
    assert component.status()==QQmlComponent.Status.Ready, '\\n'.join(e.toString() for e in component.errors())
print('Installed wheel QML compilation PASS')
'''
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MIHOME_OFFLINE="1",
                       MIHOME_DATA_DIR=str(Path(folder) / "isolated"),
                       MIHOME_AUTH_PATH=str(Path(folder) / "isolated/auth.json"))
            subprocess.run([sys.executable, "-X", "utf8", "-c", code, folder],
                           cwd=folder, env=env, check=True, timeout=90)
    print(f"Wheel verified: {len(resources)} resources, {len(modules)} Python modules; no personal data")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--sdist", type=Path)
    args = parser.parse_args()
    verify(args.wheel.resolve())
    if args.sdist:
        verify_sdist(args.sdist.resolve())
