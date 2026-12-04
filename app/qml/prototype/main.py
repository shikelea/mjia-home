"""Account-free 3D preview and reproducible screenshots.

Run ``python app/qml/prototype/main.py`` from the repository, or add
``--shot .shots/home-3d.png`` to render once and exit. The production QML
frontend is selected separately with ``python run.py --frontend qml``.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]
if str(REPOSITORY) not in sys.path:
    sys.path.insert(0, str(REPOSITORY))

# Python-defined QQuick3DGeometry must sync on the GUI thread: the threaded
# render loop can wait for the Python GIL while the GUI thread waits for sync.
os.environ.setdefault("QSG_RENDER_LOOP", "basic")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

from app.qmlbridge.hot_reload import HotReloader
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shot", type=Path, help="Save a PNG, then exit; no account or network")
    parser.add_argument("--width", type=int, default=1400)
    parser.add_argument("--height", type=int, default=920)
    parser.add_argument("--mag", type=float, default=0)
    parser.add_argument("--pitch", type=float, default=0)
    parser.add_argument("--yaw", type=float, default=0)
    parser.add_argument("--editor", action="store_true",
                        help="Open the local floor-plan editor instead of the 3D preview")
    parser.add_argument("--editor-mode", choices=("structure", "furniture"),
                        default="structure",
                        help="Select the editor's initial palette tab")
    args = parser.parse_args(argv)
    if args.width < 400 or args.height < 300:
        parser.error("Preview dimensions must be at least 400 by 300")
    if not all(math.isfinite(value) for value in (args.mag, args.pitch, args.yaw)):
        parser.error("Camera parameters must be finite numbers")
    if args.shot is not None:
        args.shot = args.shot.resolve()
        try:
            args.shot.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            parser.error(f"Cannot create screenshot directory: {error}")

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    app = QGuiApplication([sys.argv[0]])
    app.setApplicationName("MiHome-3D-Preview")
    font = QFont("Microsoft YaHei UI", 9)
    font.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(font)
    register_scene_types()
    engine = QQmlApplicationEngine()
    asset_catalog = AssetCatalog(engine)
    floor_plan_controller = FloorPlanController(parent=engine)
    engine.rootContext().setContextProperty("SceneAssets", asset_catalog)
    engine.rootContext().setContextProperty("FloorPlanStore", floor_plan_controller)
    engine.setInitialProperties({
        "width": args.width, "height": args.height,
        "minimumWidth": 400, "minimumHeight": 300,
        "magOverride": args.mag, "camPitchOverride": args.pitch,
        "camYawOverride": args.yaw, "editorOpen": args.editor,
        "editorMode": args.editor_mode,
    })
    warnings: list[str] = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    root_qml = HERE / "main.qml"
    engine.load(QUrl.fromLocalFile(str(root_qml)))
    if not engine.rootObjects():
        print("[fatal] QML preview failed to load", file=sys.stderr)
        return 1
    window = engine.rootObjects()[0]
    exit_code = 0
    if args.shot is not None:
        shot_path = args.shot.resolve()
        grab_attempts = 0

        def grab() -> None:
            nonlocal exit_code, grab_attempts
            furniture = [node for node in window.findChildren(QObject)
                         if node.metaObject().indexOfProperty("usingAsset") >= 0]
            pending = [node for node in furniture if node.property("preferAsset")
                       and node.property("hasSource") and not node.property("usingAsset")
                       and not node.property("assetError")]
            if pending and grab_attempts < 40:
                grab_attempts += 1
                QTimer.singleShot(200, grab)
                return
            exit_code = 1
            try:
                loaded = sum(bool(node.property("usingAsset")) for node in furniture)
                errors = [node.property("assetError") for node in furniture
                          if node.property("assetError")]
                print(f"[assets] loaded={loaded}/{len(furniture)} errors={errors}", flush=True)
                image = window.grabWindow()
                saved = not image.isNull() and image.save(str(shot_path))
                exit_code = 0 if saved and not warnings and not pending and not errors else 1
                print(f"[shot] {shot_path} saved={saved} {image.width()}x{image.height()}", flush=True)
            except Exception:
                logging.exception("Screenshot failed: %s", shot_path)
            finally:
                window.hide()
                app.quit()

        QTimer.singleShot(2200, grab)
    else:
        app._qml_hot_reloader = HotReloader(engine, root_qml)
        print("[hot] Watching prototype and shared scene components", flush=True)

    result = app.exec()
    return result or exit_code


if __name__ == "__main__":
    raise SystemExit(main())
