"""Frozen launcher: QML by default; an isolated executable probe for builders."""

import json
import os
from pathlib import Path
import sys
import time

os.environ.setdefault("MIHOME_FRONTEND", "qml")

# Explorer/windowed launches have no standard streams. In particular, the SDK
# constructs its logger with sys.stdout.isatty() during import.
_missing_streams = []
for _name, _mode in (("stdin", "r"), ("stdout", "w"), ("stderr", "w")):
    if getattr(sys, _name) is None:
        _missing_streams.append(_name)
        setattr(sys, _name, open(os.devnull, _mode, encoding="utf-8"))

# Keep normal startup, DPI setup, frontend overrides and restart in one place.
from run import main


def probe(report_path):
    """Exercise bundled QML/plugins/GLB with no account, network or source tree."""
    if os.environ.get("MIHOME_OFFLINE") != "1" or not os.environ.get("MIHOME_DATA_DIR") \
            or not os.environ.get("MIHOME_AUTH_PATH"):
        raise RuntimeError("Bundle probe requires explicit isolated offline data/auth paths")
    import bz2
    import ctypes
    import decimal
    import lzma
    import ssl
    from xml.parsers import expat

    import certifi
    from Crypto.Cipher import AES
    from zoneinfo import ZoneInfo
    import qrcode
    from io import BytesIO

    # Offline startup alone can miss absent TLS/FFI DLLs in a Conda-based venv.
    ssl.create_default_context(cafile=certifi.where())
    assert bz2.decompress(bz2.compress(b"probe")) == b"probe"
    assert lzma.decompress(lzma.compress(b"probe")) == b"probe"
    assert decimal.Decimal("0.1") + decimal.Decimal("0.2") == decimal.Decimal("0.3")
    assert ctypes.sizeof(ctypes.c_void_p) == 8
    expat.ParserCreate().Parse(b"<probe/>", True)
    encrypted = AES.new(b"0" * 16, AES.MODE_CBC, iv=b"1" * 16).encrypt(b"2" * 16)
    assert AES.new(b"0" * 16, AES.MODE_CBC, iv=b"1" * 16).decrypt(encrypted) == b"2" * 16
    assert ZoneInfo("Asia/Shanghai").key == "Asia/Shanghai"
    qr = BytesIO()
    qrcode.make("mihome-offline-bundle-probe").save(qr, format="PNG")
    assert qr.getvalue().startswith(b"\x89PNG")
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    from PySide6.QtWidgets import QApplication

    from app import is_packaged, resource_path
    from app.core._json_store import data_dir
    from app.qmlbridge.scene_geometry import register_scene_types
    from run import _requested_frontend

    bundle = Path(sys._MEIPASS).resolve()
    assert is_packaged() and getattr(sys, "frozen", False)
    assert resource_path("app/qml").resolve().is_relative_to(bundle)
    assert data_dir().resolve() == Path(os.environ["MIHOME_DATA_DIR"]).resolve()
    assert _requested_frontend() == "qml"
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
    os.environ["QSG_RENDER_LOOP"] = "basic"
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    app = QApplication(sys.argv)
    register_scene_types()
    engine = QQmlEngine()
    components = []
    for relative in ("app/main.qml", "board/BoardWindow.qml", "board/BoardManagerWindow.qml",
                     "scene/FloorPlanEditor.qml", "prototype/FloorPlan3D.qml", "tray/TrayWindow.qml"):
        component = QQmlComponent(engine, QUrl.fromLocalFile(str(resource_path("app/qml/" + relative))))
        deadline = time.monotonic() + 20
        while component.isLoading() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        if not component.isReady():
            raise RuntimeError("\n".join(error.toString() for error in component.errors()))
        components.append(relative)

    # Load an actual shipped GLB through the native QtQuick3D AssetUtils plugin.
    model = resource_path("app/qml/assets/kenney_furniture/bedDouble.glb")
    qml = '''import QtQuick
import QtQuick3D
import QtQuick3D.AssetUtils
Window {
    width: 600; height: 420; visible: true; title: "MiHome bundle 3D probe"
    property bool modelReady: asset.status === RuntimeLoader.Success
    property string modelError: asset.errorString
    View3D {
        anchors.fill: parent
        environment: SceneEnvironment { backgroundMode: SceneEnvironment.Color; clearColor: "#263441" }
        PerspectiveCamera { position: Qt.vector3d(0, 200, 350); eulerRotation.x: -25 }
        DirectionalLight { eulerRotation: Qt.vector3d(-40, -30, 0); brightness: 1.5 }
        RuntimeLoader { id: asset; source: MODEL_URL; scale: Qt.vector3d(90, 90, 90) }
    }
}'''.replace("MODEL_URL", json.dumps(QUrl.fromLocalFile(str(model)).toString()))
    component = QQmlComponent(engine)
    component.setData(qml.encode(), QUrl("file:///mihome-bundle-probe.qml"))
    window = component.create()
    if window is None:
        raise RuntimeError("\n".join(error.toString() for error in component.errors()))
    try:
        deadline = time.monotonic() + 20
        while not window.property("modelReady") and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.02)
        if not window.property("modelReady"):
            raise RuntimeError("Bundled GLB failed: " + str(window.property("modelError")))
        until = time.monotonic() + 1
        while time.monotonic() < until:
            app.processEvents()
            time.sleep(.02)
        image = window.grabWindow()
        shot = report_path.with_suffix(".png")
        if image.isNull() or not image.save(str(shot)):
            raise RuntimeError("Bundled 3D screenshot failed")
        result = {"passed": True, "frozen": True, "default_frontend": _requested_frontend(),
                  "qml_components": components, "glb_loaded": True, "screenshot": str(shot),
                  "native_modules": ["ssl", "bz2", "lzma", "decimal", "ctypes", "expat", "AES"],
                  "timezone_data": True, "qr_code_png": True,
                  "standard_stream_fallback": _missing_streams}
        report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        window.close()
        del window
        del component
        del engine


if __name__ == "__main__":
    if "--verify-bundle" in sys.argv:
        report_path = Path(sys.argv[sys.argv.index("--verify-bundle") + 1]).resolve()
        try:
            probe(report_path)
        except Exception:
            import traceback
            report_path.write_text(json.dumps({"passed": False, "error": traceback.format_exc()},
                                              ensure_ascii=False, indent=2), encoding="utf-8")
            raise SystemExit(1)
    else:
        raise SystemExit(main())
