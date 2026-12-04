"""Portable layout, privacy, archive safety and frozen resource isolation."""

from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import zipfile

from tests._isolate import isolate

isolate()

import app
from tests.executable_artifact_test import pe, put, rejected
from tools import portable_distribution as portable
from tools.artifact_contract import runtime_resources


def check_layout():
    with tempfile.TemporaryDirectory(prefix="mihome-portable-test-") as temporary:
        root = Path(temporary)
        source, output, fonts = root / "source", root / "output", root / "fonts"
        internal = output / "_internal"
        put(source / "app/qml/app/main.qml", b"import QtQuick\nItem {}")
        put(source / "app/qml/assets/manifest.json", b"{}")
        for path in runtime_resources(source):
            put(internal / path.relative_to(source), path.read_bytes())
        put(output / portable.EXE, pe())
        put(internal / "python313.dll", pe())
        for name in portable.QT_DLLS:
            put(internal / "PySide6" / name, pe())
        put(internal / "PySide6/Qt6Quick3DAssetImport.dll", pe())
        qt = internal / "PySide6"
        for name in ("qml/QtQuick/qmldir", "qml/QtQuick/Controls/qmldir", "qml/QtQuick3D/qmldir",
                     "qml/QtQuick3D/AssetUtils/qmldir", "translations/qtbase_zh_CN.qm"):
            put(qt / name)
        put(qt / "plugins/platforms/qwindows.dll", pe())
        put(qt / "plugins/assetimporters/assimp.dll", pe())
        for name in ("font.ttf", "charmap.json"):
            put(fonts / name)
            put(internal / "qtawesome/fonts" / name)
        verify = lambda: portable.verify_tree(output, source_root=source, font_root=fonts)
        assert verify()["runtime_resources"] == 2
        put(output / "AUTH.JSON", b"synthetic private fixture")
        rejected(verify, "Personal runtime data")
        (output / "AUTH.JSON").unlink()
        put(output / "Orchestrations.json", b"synthetic process-triggered rules")
        rejected(verify, "Personal runtime data")
        (output / "Orchestrations.json").unlink()
        put(output / "debug.log", b"synthetic log")
        rejected(verify, "Runtime log/lock")
        (output / "debug.log").unlink()
        importer = qt / "plugins/assetimporters/assimp.dll"
        importer.unlink()
        rejected(verify, "Missing bundled Qt resource: plugins/assetimporters/assimp.dll")
        put(importer, pe())
        put(internal / "app/qml/app/main.qml", b"wrong revision")
        rejected(verify, "runtime resource")
        put(internal / "app/qml/app/main.qml", (source / "app/qml/app/main.qml").read_bytes())
        (internal / "PySide6/Qt6Quick3D.dll").unlink()
        rejected(verify, "Expected one Qt6Quick3D.dll")
    print("Portable layout, missing dependencies, resource integrity and privacy PASS")


def check_resources():
    with tempfile.TemporaryDirectory(prefix="mihome-frozen-path-") as temporary:
        bundle = Path(temporary) / "_internal"
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", str(bundle), create=True):
            assert app.is_packaged()
            assert app.resource_path("app/qml") == bundle / "app/qml"
            # Missing resources must not fall through into the real source tree.
            assert not app.resource_path("app/qml/app/main.qml").exists()
    print("Frozen resources never fall back to source or exe-adjacent overrides PASS")


def check_archives():
    with tempfile.TemporaryDirectory(prefix="mihome-portable-archive-") as temporary:
        root = Path(temporary)
        archive = root / "fixture.zip"
        for name in ("../escaped.txt", "C:/escaped.txt", "/escaped.txt", "..\\escaped.txt"):
            with zipfile.ZipFile(archive, "w") as stream:
                stream.writestr(name, b"synthetic")
            rejected(lambda: portable.extract_checked(archive, root / "extracted"), "Unsafe archive path")
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("mjia-home/使用说明.txt", b"portable")
        portable.extract_checked(archive, root / "离线 验证")
        assert (root / "离线 验证/mjia-home/使用说明.txt").read_bytes() == b"portable"
    print("ZIP traversal/absolute paths rejected; Unicode directory extraction PASS")


if __name__ == "__main__":
    check_layout()
    check_resources()
    check_archives()
    print("PORTABLE DISTRIBUTION CONTRACTS PASS")
