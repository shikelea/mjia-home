"""Keep real settings and common modals usable at the minimum window size."""

import os
from pathlib import Path

from tests._isolate import isolate
isolate()

native = os.environ.get("MIHOME_SETTINGS_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from PySide6.QtCore import QObject, QPoint, QPointF, QUrl, Qt
from PySide6.QtGui import QFont, QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
vm = AppVM(object(), FakeJobs(), FakeJobs())
theme = ThemeBridge()
board = BoardController(engine, vm, engine)
for name, value in (("App", vm), ("Theme", theme), ("BoardController", board)):
    engine.rootContext().setContextProperty(name, value)

root = Path(__file__).resolve().parents[1]
engine.loadData(b'''import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    width: 960; height: 630; visible: true
    SettingsDialog { id: settings }
    ModalDialog {
        id: shortDialog
        panelWidth: 320
        Text { text: "Short content" }
    }
    Component.onCompleted: settings.begin()
}''', QUrl.fromLocalFile(str(root / "app/qml/app/components/SettingsLayoutProbe.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
assert isinstance(window, QQuickWindow)


def evaluate(source):
    expression = QQmlExpression(QQmlEngine.contextForObject(window), window, source)
    result, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return result.toVariant() if hasattr(result, "toVariant") else result


settings = evaluate("settings")
popup = settings.findChild(QObject, "modalPopup")
scroll = settings.findChild(QObject, "modalContentScroll")
assert popup is not None and scroll is not None

for index, (width, height) in enumerate(((960, 630), (1400, 920), (960, 630))):
    window.resize(width, height)
    QTest.qWait(220)
    assert 0 <= popup.property("y")
    assert popup.property("y") + popup.property("height") <= height
    assert popup.property("height") <= height - 40
    assert scroll.property("clip")
    maximum = max(0, scroll.property("contentHeight") - scroll.property("height"))
    if maximum:
        if index == 0:
            point = scroll.mapToScene(QPointF(scroll.width()/2, scroll.height()/2))
            event = QWheelEvent(point, QPointF(window.mapToGlobal(point.toPoint())),
                                QPoint(), QPoint(0, -480), Qt.NoButton, Qt.NoModifier,
                                Qt.ScrollPhase.NoScrollPhase, False)
            app.sendEvent(window, event)
            QTest.qWait(80)
            assert scroll.property("contentY") > 0, "Overflowing settings did not scroll"
        scroll.setProperty("contentY", maximum)
        QTest.qWait(40)
        close_row = settings.property("contentItem").childItems()[-1]
        bottom = close_row.mapToScene(QPointF(0, close_row.height())).y()
        assert 0 < bottom <= height - 20, "The close button is still clipped"

if native:
    assert window.grabWindow().save(str(root / ".shots/review-settings-after.png"))

evaluate("settings.close_(); shortDialog.open = true; true")
QTest.qWait(220)
short = evaluate("shortDialog")
short_popup = short.findChild(QObject, "modalPopup")
short_scroll = short.findChild(QObject, "modalContentScroll")
assert short_popup.property("height") == short.property("contentItem").implicitHeight() + 40
assert short_scroll.property("contentHeight") <= short_scroll.property("height")
QTest.keyClick(window, Qt.Key_Escape)
QTest.qWait(220)
assert not short.property("open"), "Escape no longer dismissed the modal"
assert not warnings, warnings
window.close()
board.shutdown()
vm.shutdown()
engine.deleteLater()
app.processEvents()
print("SETTINGS LAYOUT PASS: minimum/normal/resized windows, wheel scrolling, reachable close, short modal and Escape")
