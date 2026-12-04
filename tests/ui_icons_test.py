"""Render every vendored vector icon and reject emoji button regressions."""

import json
import os
from pathlib import Path

from tests._isolate import isolate
isolate()

native = os.environ.get("MIHOME_UI_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QSG_RENDER_LOOP"] = "basic"

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

root = Path(__file__).resolve().parents[1]
icons = root / "app/qml/icons"
source = (icons / "AntDesignPaths.js").read_text(encoding="utf-8")
paths = json.loads(source.split("var paths = ", 1)[1].split(";\nfunction", 1)[0])
assert len(paths) == 43 and all(paths.values())
assert "Permission is hereby granted" in (icons / "LICENSE.txt").read_text(encoding="utf-8")
for folder in ("app/qml/app", "app/qml/board"):
    for path in (root / folder).rglob("*.qml"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "text:" in line:
                assert not any(char in line for char in "⚙🔒🔓🗑☀☾▶⏸⏱⏻"), (path, line)

app = QGuiApplication([])
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
names = json.dumps(list(paths))
qml = '''import QtQuick
import "."
Window {
    width: 860; height: 570; visible: true; color: "#18242d"
    title: "米家矢量图标验证"
    Grid {
        anchors.centerIn: parent; columns: 8; spacing: 10
        Repeater {
            model: NAMES
            delegate: Item {
                required property string modelData
                width: 90; height: 78
                AppIcon {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 4
                    width: 34; height: 34; name: parent.modelData; color: "#54ccb0"
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 49
                    text: parent.modelData; color: "#dce9ec"; font.pixelSize: 10
                }
            }
        }
    }
}'''.replace("NAMES", names)
engine.loadData(qml.encode(), QUrl.fromLocalFile(str(icons / "Gallery.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
assert isinstance(window, QQuickWindow)
QTest.qWait(240)
assert not warnings, warnings
if native:
    image = window.grabWindow()
    assert not image.isNull()
    folder = root / ".shots"
    folder.mkdir(exist_ok=True)
    assert image.save(str(folder / "ui-icons-native.png"))
window.close()
engine.deleteLater()
app.processEvents()
print("UI ICONS PASS: 43 offline SVG paths, native QML shapes, license and emoji-free buttons")
