"""Build, inspect and smoke an offline-tested Windows PyInstaller ZIP locally."""

import ast
from datetime import datetime
from importlib import metadata
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid
import zipfile

from .artifact_contract import ROOT, runtime_resources
from .verify_artifact import verify_sdist
from .verify_executable import (EXE, QT_DLLS, check_logs, check_pe_x64, inventory,
                                smoke_environment, smoke_frontend)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def locked_versions():
    expected = {}
    for lock in ("runtime.lock", "portable.lock"):
        for line in (ROOT / "requirements" / lock).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                name, version = line.split("==")
                installed = metadata.version(name)
                if installed != version:
                    raise ValueError(f"{name}: expected {version}, installed {installed}")
                expected[name] = version
    return expected


def runtime_inputs():
    paths = set((ROOT / "app").rglob("*.py")) | set(runtime_resources())
    paths.update(ROOT / relative for relative in ("run.py", "tools/portable_entry.py", "tools/portable.spec",
                                                 "requirements/runtime.lock", "requirements/portable.lock"))
    return {path.relative_to(ROOT).as_posix(): sha256(path) for path in sorted(paths)}


def verify_tree(root, *, source_root=ROOT, font_root=None):
    """PyInstaller's _internal layout, independent of the historical Nuitka one."""
    root, source_root = Path(root), Path(source_root)
    files = inventory(root)
    for path in files:
        if path.suffix.lower() in {".log", ".lock"}:
            raise ValueError(f"Runtime log/lock in portable package: {path.name}")
    internal = root / "_internal"
    check_pe_x64(root / EXE)
    check_pe_x64(internal / "python313.dll")
    for name in (*QT_DLLS, "Qt6Quick3DAssetImport.dll"):
        matches = [path for path in files if path.name.casefold() == name.casefold()]
        if len(matches) != 1:
            raise ValueError(f"Expected one {name}, found {len(matches)}")
        check_pe_x64(matches[0])
    # PySide6 wheels/hooks have used both PySide6/ and PySide6/Qt/ layouts.
    qt = [path for path in (internal / "PySide6", internal / "PySide6/Qt")
          if (path / "qml/QtQuick/qmldir").is_file()]
    if len(qt) != 1:
        raise ValueError("Expected one bundled PySide6 QML tree")
    for relative in ("plugins/platforms/qwindows.dll", "plugins/assetimporters/assimp.dll", "qml/QtQuick/Controls/qmldir",
                     "qml/QtQuick3D/qmldir", "qml/QtQuick3D/AssetUtils/qmldir",
                     "translations/qtbase_zh_CN.qm"):
        target = qt[0] / relative
        if not target.is_file() or not target.stat().st_size:
            raise ValueError(f"Missing bundled Qt resource: {relative}")
    check_pe_x64(qt[0] / "plugins/platforms/qwindows.dll")
    check_pe_x64(qt[0] / "plugins/assetimporters/assimp.dll")
    resources = runtime_resources(source_root)
    if not resources:
        raise ValueError("No runtime resource inputs")
    for source in resources:
        relative = source.relative_to(source_root)
        target = internal / relative
        if not target.is_file() or sha256(source) != sha256(target):
            raise ValueError(f"Missing/different runtime resource: {relative}")
    fonts = Path(font_root) if font_root else Path(metadata.distribution("qtawesome").locate_file("qtawesome/fonts"))
    inputs = [path for path in fonts.iterdir() if path.suffix in {".ttf", ".json"}]
    if not any(path.suffix == ".ttf" for path in inputs):
        raise ValueError("No reference icon fonts")
    for path in inputs:
        target = internal / "qtawesome/fonts" / path.name
        if not target.is_file() or sha256(path) != sha256(target):
            raise ValueError(f"Missing/different icon font: {path.name}")
    return {"layout": "pyinstaller-onedir", "runtime_resources": len(resources),
            "icon_font_files": len(inputs), "files": len(files), "exe_sha256": sha256(root / EXE)}


def add_notices(folder, versions):
    shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE")
    python_license = next((path for path in (Path(sys.base_prefix) / "LICENSE_PYTHON.txt",
                                           Path(sys.base_prefix) / "LICENSE.txt",
                                           Path(sys.base_prefix) / "LICENSE") if path.is_file()), None)
    if python_license is None:
        raise ValueError("Missing Python interpreter license")
    python_target = folder / "licenses/Python/LICENSE.txt"
    python_target.parent.mkdir(parents=True)
    shutil.copyfile(python_license, python_target)
    notices = ["mjia-home runtime and build dependencies", "", "Project license: GPL-3.0-or-later.",
               "Corresponding project source is included in SOURCE/.",
               "Third-party packages retain their own licenses; texts follow under licenses/.", ""]
    for name, version in sorted(versions.items()):
        dist = metadata.distribution(name)
        notices.append(f"{name}=={version} | {dist.metadata.get('License-Expression') or dist.metadata.get('License') or 'see package license'}")
        for member in dist.files or ():
            path = Path(str(member))
            if ".." in path.parts:
                continue
            if not re.search(r"(^|[/\\])(licen[sc]e[^/\\]*|copying[^/\\]*|notice[^/\\]*|copyright[^/\\]*)([/\\]|$)",
                             str(member), re.I):
                continue
            source = Path(dist.locate_file(member))
            if source.is_file():
                target = folder / "licenses" / name / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    (folder / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(notices) + "\n", encoding="utf-8")
    (folder / "使用说明.txt").write_text(
        "mjia-home Windows x64 免安装版\n\n"
        "1. 先完整解压 ZIP，再双击 mjia-home.exe；不要从压缩包内直接运行。\n"
        "2. 必须保留 _internal 文件夹；无需安装 Python 或开发工具。\n"
        "3. 默认打开 QML 界面。兼容界面可用 mjia-home.exe --frontend qtwidgets 启动。\n"
        "4. 首次使用请登录自己的米家账号。本包不包含制作者的账号、设备或户型数据。\n"
        "5. 个人数据保存在 %LOCALAPPDATA%\\MiHome-Windows，与程序文件分开。\n"
        "6. 退出常驻程序请使用托盘菜单的退出项。\n\n"
        "LICENSE 为本项目许可证，SOURCE 内为本次构建对应源码，licenses 内为依赖许可文本。\n"
        "本包仅完成本机构建及隔离离线验收；真实登录、设备控制和不同电脑兼容性需实际确认。\n",
        encoding="utf-8-sig")


def extract_checked(archive_path, destination):
    """Only our generated archive; still reject unexpected paths and corruption."""
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            path = Path(info.filename)
            if path.root or path.drive or ".." in path.parts or "\\" in info.filename:
                raise ValueError(f"Unsafe archive path: {info.filename}")
        broken = archive.testzip()
        if broken:
            raise ValueError(f"Corrupt ZIP member: {broken}")
        archive.extractall(destination)


def main():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13):
        raise ValueError("Build using Windows x64 Python 3.13")
    versions = locked_versions()
    inputs = runtime_inputs()
    version = next(node.value.value for node in ast.parse((ROOT / "app/__init__.py").read_text(encoding="utf-8")).body
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets))
    identifier = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    work = ROOT / ".tmp/portable" / identifier
    work.mkdir(parents=True)
    report = {"passed": False, "mode": "pyinstaller-portable", "version": version}
    env = smoke_environment(os.environ, work / "build-environment")
    env.pop("MIHOME_FRONTEND", None)
    # Keep PyInstaller caches local to this build instead of the real user profile.
    env["PYINSTALLER_CONFIG_DIR"] = str(work / "cache")

    def run(arguments, name, *, cwd=ROOT, timeout=900):
        print(f"[{name}]", flush=True)
        with (work / (name + ".log")).open("w", encoding="utf-8") as log:
            result = subprocess.run(arguments, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            print((work / (name + ".log")).read_text(encoding="utf-8", errors="replace")[-12000:], flush=True)
            raise ValueError(f"{name} failed ({result.returncode}); evidence: {work}")

    try:
        run([sys.executable, "tools/check_project.py"], "architecture")
        run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", str(work / "dist"),
             "--workpath", str(work / "analysis"), str(ROOT / "tools/portable.spec")], "pyinstaller")
        diagnostics = (work / "pyinstaller.log").read_text(encoding="utf-8", errors="replace")
        if "Library not found: could not resolve" in diagnostics:
            raise ValueError("Unresolved native dependencies in pyinstaller.log; refusing to package")
        folder = work / "dist/mjia-home"
        report["artifact"] = verify_tree(folder)
        run([sys.executable, "-m", "build", "--sdist", "--no-isolation", "--outdir", str(work / "source")], "source")
        sources = list((work / "source").glob("*.tar.gz"))
        if len(sources) != 1:
            raise ValueError("Expected exactly one corresponding source archive")
        verify_sdist(sources[0])
        if runtime_inputs() != inputs:
            raise ValueError("Runtime source inputs changed during build; retry with stable source")
        (folder / "SOURCE").mkdir()
        shutil.copyfile(sources[0], folder / "SOURCE" / sources[0].name)
        add_notices(folder, versions)
        (folder / "BUILD-INFO.json").write_text(json.dumps({
            "version": version, "platform": "Windows x64", "python": sys.version.split()[0],
            "bundler": "PyInstaller", "dependencies": versions,
            "default_frontend": "qml", "source_sha256": sha256(sources[0]),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        inventory(folder)
        name = f"mjia-home-{version}-win-x64"
        archive = Path(shutil.make_archive(str(work / name), "zip", folder.parent, folder.name))
        extracted = work / "离线 解压验证"
        extract_checked(archive, extracted)
        unpacked = extracted / folder.name
        report["extracted_artifact"] = verify_tree(unpacked)
        evidence = work / "executable-smoke"
        evidence.mkdir()
        probe_report = evidence / "bundle-probe.json"
        run([str(unpacked / EXE), "--verify-bundle", str(probe_report)], "bundle-probe",
            cwd=Path(env["MIHOME_DATA_DIR"]).parent / "cwd", timeout=60)
        report["bundle_probe"] = json.loads(probe_report.read_text(encoding="utf-8"))
        if not report["bundle_probe"].get("passed"):
            raise ValueError("Frozen bundle probe did not pass")
        detached = work / "detached-smoke"
        detached_env = smoke_environment(os.environ, detached)
        detached_env.pop("MIHOME_FRONTEND", None)
        detached_report = detached / "bundle-probe.json"
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESTDHANDLES
        # NULL standard handles reproduce double-click/windowed startup; file
        # redirection can otherwise mask SDK assumptions about a console.
        result = subprocess.run([str(unpacked / EXE), "--verify-bundle", str(detached_report)],
                                cwd=detached / "cwd", env=detached_env, startupinfo=startup,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)
        if result.returncode:
            raise ValueError(f"Windowed startup probe failed; see {detached_report}")
        report["detached_probe"] = json.loads(detached_report.read_text(encoding="utf-8"))
        if (not report["detached_probe"].get("passed")
                or "stdout" not in report["detached_probe"].get("standard_stream_fallback", [])):
            raise ValueError("Windowed probe did not verify no-console stream fallback")
        check_logs(work / "build-environment")
        report["frontends"] = [smoke_frontend([str(unpacked / EXE)], evidence / frontend, frontend, timeout=60)
                               for frontend in ("qml", "qtwidgets")]
        original_files = {path.relative_to(folder) for path in inventory(folder)}
        unpacked_files = {path.relative_to(unpacked) for path in inventory(unpacked)}
        if original_files != unpacked_files:
            raise ValueError("Portable file inventory changed during extraction or smoke")
        for relative in unpacked_files:
            path = unpacked / relative
            if sha256(path) != sha256(folder / path.relative_to(unpacked)):
                raise ValueError(f"Extracted runtime changed during smoke: {path.name}")
        if runtime_inputs() != inputs:
            raise ValueError("Runtime source inputs changed during smoke; refusing stale output")
        report["runtime_input_files"] = len(inputs)
        report["passed"] = True
        report["zip_sha256"] = sha256(archive)
        report["zip_bytes"] = archive.stat().st_size
        # A fresh local output directory; never merge with or delete old dist.
        output = ROOT / "dist/portable" / identifier
        output.mkdir(parents=True, exist_ok=False)
        partial = output / (archive.name + ".partial")
        shutil.copyfile(archive, partial)
        if sha256(partial) != report["zip_sha256"]:
            raise ValueError("Final ZIP copy checksum mismatch")
        partial.rename(output / archive.name)
        report["zip"] = str(output / archive.name)
        (output / "SHA256SUMS.txt").write_text(f"{report['zip_sha256']}  {archive.name}\n", encoding="ascii")
        (output / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    except Exception as exc:
        report["passed"] = False
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        (work / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
