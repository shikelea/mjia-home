# SPDX-License-Identifier: GPL-3.0-or-later
"""Production QML automation page, process picker and local rule flow."""

import os
native = os.environ.get("MIHOME_AUTOMATION_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate
isolate()

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QKeyEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QApplication

from app.core import orchestration_store
from app.core.models import DeviceInfo, PropInfo, SceneInfo, DeviceDetail
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.orchestration_controller import OrchestrationController
from app.qmlbridge.theme import ThemeBridge
from app.ui import si_theme
from tests.fakes import FakeJobs

ROOT = Path(__file__).resolve().parents[1]
app = QApplication.instance() or QApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
warnings = []


class Service:
    def __init__(self):
        self.scene_calls = []
        self.writes = []
        self.scenes = [SceneInfo("scene-1", "打开专注模式", "home-1", "家")]

    def device_detail(self, did):
        return DeviceDetail(did, "书房灯", "test.light",
                            [PropInfo("on", "开关", "bool", True, True),
                             PropInfo("mode", "模式", "uint", True, True,
                                      value_list=[{"value": 0, "description": "自动"},
                                                  {"value": 1, "description": "制冷"}]),
                             PropInfo("brightness", "亮度", "int", True, True,
                                      (1, 100, 1)),
                             PropInfo("temperature", "温度", "int", True, True,
                                      (16, 30, 1))], [])

    def run_scene(self, scene):
        self.scene_calls.append(scene.scene_id)

    def write_prop(self, did, name, value):
        self.writes.append((did, name, value))


def drain():
    for _ in range(4):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def find_visual(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find_visual(child, name)
        if found is not None:
            return found
    return None


def click(window, name):
    root = window.findChild(QQuickItem, "automationPage")
    item = find_visual(root, name) if root is not None else None
    assert item is not None and item.isVisible() and item.isEnabled(), name
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(round(point.x()), round(point.y())))
    drain()
    return item


def evaluate(obj, expression):
    result = QQmlExpression(QQmlApplicationEngine.contextForObject(obj), obj, expression)
    value, undefined = result.evaluate()
    assert not result.hasError(), result.error().toString()
    assert not undefined, expression
    return value.toVariant() if hasattr(value, "toVariant") else value


def run_page():
    service, jobs = Service(), FakeJobs()
    vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
    vm._homes = [{"key": "home:home-1", "homeId": "home-1", "name": "家"}]
    vm._current_home = "home:home-1"
    vm._devices = [DeviceVM(DeviceInfo("lamp", "书房灯", "test.light", "家", "书房",
                                       True, home_id="home-1"), False, parent=vm,
                            commands=vm._commands)]
    vm._by_did = {device.did: device for device in vm._devices}
    vm._scenes = list(service.scenes)
    vm._set_state(STATE_READY, "")
    process_names = ["explorer.exe", "Editor.EXE"]
    automation = OrchestrationController(
        vm, vm, process_scanner=lambda: list(process_names), scan_jobs=FakeJobs(), auto_start=False)
    automation._read_processes(detect=False)
    automation._scan_jobs.drain()
    theme = ThemeBridge()
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    context = engine.rootContext()
    context.setContextProperty("App", vm)
    context.setContextProperty("Automation", automation)
    context.setContextProperty("Theme", theme)
    component = QQmlComponent(engine)
    source_url = QUrl.fromLocalFile(str(ROOT / "app/qml/app/AutomationHost.qml"))
    source = b'''import QtQuick
import QtQuick.Controls
import "components"
ApplicationWindow {
    objectName: "automationHost"
    width: 960
    height: 630
    visible: true
    AutomationPage { anchors.fill: parent }
}'''
    component.setData(source, source_url)
    window = component.create(context)
    assert window is not None, [error.toString() for error in component.errors()]
    drain()
    return SimpleNamespace(**locals())


state = run_page()
window, vm, jobs = state.window, state.vm, state.jobs
automation, service, engine, theme = state.automation, state.service, state.engine, state.theme
page = window.findChild(QQuickItem, "automationPage")
assert page is not None

# Add a trigger by dragging from the palette into the canvas.
def point(item, x=0.5, y=0.5):
    return item.mapToScene(QPointF(item.width()*x, item.height()*y)).toPoint()


def drag(item, destination):
    start = point(item)
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
    for step in range(1, 9):
        QTest.mouseMove(window, start + (destination-start)*step/8, delay=15)
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, destination)
    QTest.qWait(40)
    drain()


canvas = find_visual(page, "automationCanvas")
palette = find_visual(page, "automationPalette_process")
assert canvas is not None and canvas.width() > 500
page.setProperty("zoom", 0.8)
drag(palette, point(canvas, 0.12, 0.12))
assert evaluate(page, "document().nodes.length") == 1
trigger = evaluate(page, "document().nodes[0].id")
trigger_node = find_visual(page, "automationNode_"+trigger)
assert trigger_node and trigger_node.isVisible(), warnings
# Use the production picker activation, then verify text editing preserves focus.
picker = find_visual(page, "automationProcessPicker_"+trigger)
click(window, picker.objectName())
QTest.keyClick(window, Qt.Key_Down)
QTest.keyClick(window, Qt.Key_Return)
drain()
assert evaluate(page, "document().nodes[0].config.process_name") == "editor.exe"
field = find_visual(page, "automationProcessName_"+trigger)
click(window, field.objectName())
QTest.keyClick(window, Qt.Key_A, Qt.ControlModifier)
for character in "Editor.exe":
    QCoreApplication.sendEvent(window, QKeyEvent(QEvent.KeyPress, 0, Qt.NoModifier, character))
    QCoreApplication.sendEvent(window, QKeyEvent(QEvent.KeyRelease, 0, Qt.NoModifier, character))
assert field.hasActiveFocus() and field.property("text") == "Editor.exe"
assert evaluate(page, "document().nodes[0].config.process_label") == "Editor.exe"

# An action is dropped separately and configured inside its node.
drag(find_visual(page, "automationPalette_scene"), point(canvas, 0.56, 0.12))
action = evaluate(page, "document().nodes[1].id")
scene_picker = find_visual(page, "automationScene_"+action)
click(window, scene_picker.objectName())
QTest.keyClick(window, Qt.Key_Down)
QTest.keyClick(window, Qt.Key_Return)
drain()
assert evaluate(page, "document().nodes[1].config.scene_id") == "scene-1"
# Connect using the real output and input ports.
out_port = find_visual(page, "automationPort_"+trigger)
in_port = find_visual(page, "automationPort_"+action)
drag(out_port, point(in_port))
assert evaluate(page, "edges.length") == 1, evaluate(page, "localMessage")
# Moving a node preserves the link and writes its new position to the document.
header = find_visual(page, "automationNodeHeader_"+action)
old_y = evaluate(page, "document().nodes[1].y")
drag(header, point(header)+QPoint(0, 90))
assert evaluate(page, "document().nodes[1].y") > old_y+70
assert evaluate(page, "edges.length") == 1
click(window, "automationSaveButton")
assert len(automation.rules) == 1 and not page.property("dirty"), automation.message
saved = orchestration_store.load_canvas()
assert abs(saved["nodes"][1]["y"] - evaluate(page, "document().nodes[1].y")) < 0.01
assert not service.scene_calls, "Saving a running process must not execute it"
state.process_names[:] = ["explorer.exe"]
automation._poll_processes()
automation._scan_jobs.drain()
state.process_names.append("Editor.exe")
click(window, "automationScanButton")
automation._scan_jobs.drain()
jobs.drain()
assert service.scene_calls == ["scene-1"]

# Add a second action on the same trigger. Number/enum/bool controls use the
# real per-device capabilities and keep the first connection intact.
prop_id = evaluate(page, 'addNode("property", 400, 350)')
prop_node = find_visual(page, "automationNode_"+prop_id)
evaluate(prop_node, 'selectDevice("lamp"); true')
jobs.drain(); drain()
evaluate(prop_node, 'selectProperty("temperature"); true')
assert evaluate(prop_node, "option.unit") == "°C"
evaluate(page, 'updateConfig("'+prop_id+'", "value", 21); true')
evaluate(page, 'beginConnection("'+trigger+'"); connectTo("'+prop_id+'")')
assert evaluate(page, "edges.length") == 2
assert evaluate(page, "saveCanvas()"), automation.message
assert len(automation.rules) == 2
# Capture both supported window sizes while the canvas has two linked actions.
(ROOT / ".shots").mkdir(exist_ok=True)
suffix = "-native" if native else ""
window.resize(1400, 920); QTest.qWait(100)
evaluate(page, "fitCanvas(); true"); QTest.qWait(120)
assert window.grabWindow().save(str(ROOT / ".shots" / f"automation-canvas{suffix}.png"))
si_theme.set_theme("light"); theme.refresh(); QTest.qWait(80)
assert window.grabWindow().save(str(ROOT / ".shots" / f"automation-canvas-light{suffix}.png"))
si_theme.set_theme("dark"); theme.refresh()
window.resize(960, 630); QTest.qWait(100)
evaluate(page, "fitCanvas(); true"); QTest.qWait(120)
assert window.grabWindow().save(str(ROOT / ".shots" / f"automation-canvas-small{suffix}.png"))
number_rule = next(item for item in automation.rules if item["action_type"] == "property")
assert number_rule["value"] == 21 and number_rule["action_summary"].count("°C") == 1
state.process_names[:] = ["explorer.exe"]
automation._poll_processes()
automation._scan_jobs.drain()
state.process_names.append("Editor.exe")
automation.scan_processes()
automation._scan_jobs.drain()
jobs.drain()
assert service.scene_calls == ["scene-1", "scene-1"]
assert service.writes == [("lamp", "temperature", 21)]
evaluate(prop_node, 'selectProperty("on"); true')
assert find_visual(page, "automationBoolValue_"+prop_id).isVisible()
evaluate(prop_node, 'selectProperty("mode"); true')
assert find_visual(page, "automationEnumValue_"+prop_id).isVisible()
assert evaluate(prop_node, "option.options.length") == 2

# A failed atomic save retains the previous executable rules and the new draft.
evaluate(page, 'updateConfig("'+prop_id+'", "value", 1); true')
old_rules = orchestration_store.load()
with patch("app.core._json_store.os.replace", side_effect=PermissionError("file locked")):
    assert not evaluate(page, "saveCanvas()")
assert page.property("dirty") and orchestration_store.load() == old_rules
assert automation.messageIsError
assert "失败" in find_visual(page, "automationMessage").property("text")
assert evaluate(page, "saveCanvas()")
# Reopening restores positions, selected values and both connections.
evaluate(page, "loadCanvas(); true")
assert evaluate(page, "edges.length") == 2
assert evaluate(page, 'nodeData("'+prop_id+'").config.value') == 1
# Disable one link, then remove its target; saving updates executable rules.
edge = evaluate(page, "edges[0].id")
library_scroll = find_visual(page, "automationLibraryScroll")
assert library_scroll.property("contentHeight") > library_scroll.height()
library_scroll.setProperty("contentY", library_scroll.property("contentHeight") - library_scroll.height())
QTest.qWait(50)
click(window, "automationEnabled_"+edge)
assert evaluate(page, "saveCanvas()")
assert sum(rule["enabled"] for rule in automation.rules) == 1
evaluate(page, 'removeNode("'+action+'"); saveCanvas()')
assert len(automation.rules) == 1 and evaluate(page, "edges.length") == 1

# The full scan remains searchable in the in-node selector.
state.process_names[:] = ["explorer.exe"] + [f"TestApp{index:02d}.exe" for index in range(12)]
automation._poll_processes()
automation._scan_jobs.drain()
library_scroll.setProperty("contentY", 0)
search = find_visual(page, "automationProcessSearch")
search.setProperty("text", "testapp10"); drain()
assert evaluate(page, "filteredProcesses.length") == 1
search.setProperty("text", "")
assert evaluate(page, "filteredProcesses.length") == 13
assert not warnings, warnings
automation.shutdown()
window.close()
engine.deleteLater()
drain()
vm.shutdown()
vm.deleteLater()
theme.deleteLater()
drain()
print("QML ORCHESTRATION PASS: palette/node/port drags, embedded editors, fan-out, persistence, rollback and responsive canvas")
