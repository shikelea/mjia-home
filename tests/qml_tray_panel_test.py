# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated real-QML tray controls, persistence, races and resource ownership."""

import copy
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

NATIVE = os.environ.get("MIHOME_TRAY_NATIVE") == "1"
if NATIVE:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate

DATA = Path(isolate())

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlContext, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from shiboken6 import isValid

from app.core import _json_store, board_store, settings_store, tray_store
from app.core.floor_plan_store import FloorPlanStore
from app.core.models import DeviceDetail, DeviceInfo, SceneInfo
from app.qmlbridge.app_vm import AppVM, STATE_LOGGED_OUT, STATE_READY
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.hot_reload import HotReloader
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.session_controller import SessionController
from app.qmlbridge.theme import ThemeBridge
from app.qmlbridge import tray_panel_controller as tray_module
from app.qmlbridge.tray_panel_controller import TrayPanelController, popup_geometry
from app.ui.theme_service import apply_theme
from tests.fakes import FakeJobs

ROOT = Path(__file__).resolve().parents[1]
if NATIVE:
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
app.setDoubleClickInterval(100)
register_scene_types()
warnings = []


class FakeTray(QObject):
    activated = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.available = True
        self.visible = False
        self._icon = QIcon()

    def setToolTip(self, text): pass
    def setContextMenu(self, menu): pass
    def setIcon(self, icon): self._icon = icon
    def icon(self): return self._icon
    def isSystemTrayAvailable(self): return self.available
    def isVisible(self): return self.visible
    def show(self): self.visible = True
    def hide(self): self.visible = False
    def geometry(self): return QRect()


class Service:
    def __init__(self):
        self.writes = []
        self.scene_calls = []
        self.fail_power = False
        self.fail_scene = False
        self.scenes = [SceneInfo("scene-1", "回家", "home-1", "家"),
                       SceneInfo("scene-2", "离家", "home-1", "家")]

    def set_power_state(self, did, value):
        self.writes.append((did, value))
        if self.fail_power:
            raise RuntimeError("设备拒绝开关")

    def scene_list(self): return self.scenes

    def run_scene(self, scene):
        self.scene_calls.append(scene)
        if self.fail_scene:
            raise RuntimeError("场景执行失败")

    def device_detail(self, did):
        return DeviceDetail(did, "客厅灯", "test.lamp", [], [])


def drain():
    for _ in range(4):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def evaluate(obj, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return value.toVariant() if hasattr(value, "toVariant") else value


def find_visual(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find_visual(child, name)
        if found is not None:
            return found
    return None


def click(window, name):
    item = find_visual(window.contentItem(), name)
    assert item is not None and item.isVisible() and item.isEnabled(), name
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(round(point.x()), round(point.y())))
    drain()
    return item


def drag(window, source_name, target_name, *, target_y, release_y=None):
    source = find_visual(window.contentItem(), source_name)
    target = find_visual(window.contentItem(), target_name)
    assert source is not None and source.isVisible(), source_name
    assert target is not None and target.isVisible(), target_name
    start = source.mapToScene(QPointF(source.width() / 2, source.height() / 2))
    finish = (target.mapToScene(QPointF(target.width() / 2, target.height() * target_y))
              if release_y is None else QPointF(start.x(), release_y))
    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(round(start.x()), round(start.y())))
    QTest.mouseMove(window, QPoint(round(finish.x()), round(finish.y())), 80)
    QTest.qWait(100)
    assert evaluate(window, "manager.dragInProgress"), (
        source_name, start, finish, source.x(), source.y(),
        source.parentItem().objectName(),
    )
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                       QPoint(round(finish.x()), round(finish.y())))
    drain()


def fixture():
    board_store.set_enabled(False)
    settings_store.set_minimize_to_tray(True)
    settings_store.set_start_minimized(True)
    settings_store.set_tray_columns(2)
    service, jobs, web_jobs = Service(), FakeJobs(), FakeJobs()
    vm = AppVM(service=service, jobs=jobs, web_jobs=web_jobs)
    devices = [DeviceInfo("lamp", "客厅灯", "test.lamp", "家", "客厅", True, home_id="home-1"),
               DeviceInfo("offline", "离线设备", "test.plug", "家", "卧室", False, home_id="home-1"),
               DeviceInfo("sensor", "温度传感器", "test.sensor", "家", "客厅", True, home_id="home-1")]
    vm._devices = [DeviceVM(info, False if info.did != "sensor" else None,
                            parent=vm, commands=vm._commands) for info in devices]
    vm._by_did = {device.did: device for device in vm._devices}
    vm._current_home = "home:home-1"
    vm._homes = [{"key": "home:home-1", "homeId": "home-1", "name": "家"}]
    vm._set_state(STATE_READY, "")
    vm._scenes = copy.deepcopy(service.scenes)
    tray_store.save_content(["lamp", "offline", "missing"],
        scenes=[vars(service.scenes[0]), {"scene_id": "stale", "name": "旧场景",
                                        "home_id": "other-home", "home_name": "旧家庭"}],
        order=[{"type": "device", "id": "lamp"}, {"type": "scene", "id": "scene-1"},
               {"type": "device", "id": "offline"}, {"type": "device", "id": "missing"},
               {"type": "scene", "id": "stale"}])
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
    session = SessionController(app, engine, tray_factory=FakeTray)
    panel = TrayPanelController(engine, vm, anchor=session.tray_geometry)
    assert panel.window is None and not jobs.tasks
    session.quickRequested.connect(panel.set_visible)
    panel.visibilityChanged.connect(session.set_quick_visible)
    panel.mainRequested.connect(session.activate_main)
    theme, board, assets = ThemeBridge(), BoardController(engine, vm, engine), AssetCatalog(engine)
    plan = FloorPlanController(parent=engine, store=FloorPlanStore(DATA / "plan.json"))
    for name, obj in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                      ("BoardController", board), ("SceneAssets", assets),
                      ("FloorPlanStore", plan), ("WindowSession", session)):
        engine.rootContext().setContextProperty(name, obj)
    engine.setInitialProperties({"showFloorPlan": False})
    engine.load(QUrl.fromLocalFile(str(ROOT / "app/qml/app/main.qml")))
    assert len(engine.rootObjects()) == 1, warnings
    main = engine.rootObjects()[0]
    session.attach_window(main)
    return SimpleNamespace(**locals())


def cleanup(f):
    f.panel.shutdown()
    f.session.shutdown()
    f.board.shutdown()
    f.vm.shutdown()
    f.engine.deleteLater()
    drain()
    f.vm.deleteLater()
    f.theme.deleteLater()
    drain()


def check_content_and_geometry():
    _json_store.write_json(DATA / "tray.json", {
        "version": 1, "devices": ["a", "a", "b"],
        "scenes": [{"scene_id": "s", "home_id": "h"}],
        "order": [{"type": "scene", "id": "s"}, {"type": "device", "id": "unknown"},
                  {"type": "scene", "id": "s"}]})
    before = (DATA / "tray.json").read_bytes()
    content = tray_store.load_content()
    assert content["devices"] == ["a", "b"]
    assert content["order"] == [{"type": "scene", "id": "s"},
                                {"type": "device", "id": "a"}, {"type": "device", "id": "b"}]
    assert (DATA / "tray.json").read_bytes() == before
    for area in (QRect(0, 0, 1920, 1040), QRect(-1920, -1080, 1920, 1040),
                 QRect(100, 100, 270, 240)):
        for anchor in (QRect(), QRect(area.left(), area.top() - 40, 30, 30),
                       QRect(area.right() - 20, area.bottom() + 1, 20, 40)):
            geometry = popup_geometry(QSize(536, 560), area, anchor)
            assert area.contains(geometry), (area, anchor, geometry)


def check_controls_and_focus():
    f = fixture()
    assert f.panel.window is None, "panel must stay lazy"
    f.jobs.tasks.clear()  # Main-window bindings may initialize their own optional controls.
    f.session.show_quick()
    drain()
    window = f.panel.window
    assert window.isVisible() and not f.main.isVisible()
    assert not f.jobs.tasks, "opening the tray submitted extra I/O"
    assert f.panel.items[0]["device"] is f.vm.device("lamp")
    assert f.panel.items[-1]["available"] is False
    changed = []
    f.panel.itemsChanged.connect(lambda: changed.append(True))
    lamp = f.vm.device("lamp")
    item = find_visual(window.contentItem(), "trayItem_device_lamp")
    item.forceActiveFocus()
    previous_gen = lamp.gen
    f.service.fail_power = True
    QTest.keyClick(window, Qt.Key.Key_Space)
    drain()
    assert lamp.power and lamp.busy and lamp.gen == previous_gen + 1
    assert item.hasActiveFocus() and not changed
    f.panel.toggle_device("lamp")
    assert len(f.jobs.tasks) == 1, "busy command was duplicated"
    f.vm._apply_power_states({"lamp": False}, {"lamp": previous_gen})
    assert lamp.power, "old poll overwrote the tray command"
    f.jobs.drain()
    drain()
    assert not lamp.power and not lamp.busy and "设备拒绝" in f.panel.message
    assert find_visual(window.contentItem(), "trayItem_device_lamp") is item
    assert item.hasActiveFocus() and not changed, "poll/write completion rebuilt focused delegates"
    f.service.fail_power = False
    click(window, "trayAction_device_lamp")
    f.jobs.drain()
    assert lamp.power and not lamp.busy
    count = len(f.service.writes)
    f.panel.toggle_device("offline")
    f.panel.toggle_device("sensor")
    f.panel.toggle_device("missing")
    assert not f.jobs.tasks and len(f.service.writes) == count

    f.service.fail_scene = True
    click(window, "trayAction_scene_scene-1")
    f.panel.run_scene("scene-1")
    assert f.vm.scene_running("scene-1") and len(f.jobs.tasks) == 1
    f.jobs.drain()
    assert not f.vm.scene_running("scene-1") and "场景执行失败" in f.panel.message
    f.panel.run_scene("stale")
    assert not f.jobs.tasks
    # Same ID in another home must never silently replace the saved target.
    f.vm._scenes[0].home_id = "different-home"
    f.vm.scenesChanged.emit()
    f.panel.run_scene("scene-1")
    assert not f.jobs.tasks
    f.vm._scenes[0].home_id = "home-1"
    f.vm.scenesChanged.emit()
    if NATIVE:
        capture(f, "tray-quick-native.png")
    item = find_visual(window.contentItem(), "trayItem_device_lamp")
    item.forceActiveFocus()
    QTest.keyClick(window, Qt.Key.Key_Return)
    drain()
    assert f.main.isVisible() and not window.isVisible()
    assert f.main.findChild(QObject, "deviceControlDialog").property("opened") and f.vm.detail_vm.did == "lamp"
    f.jobs.drain()

    # A saved device from another home switches the normal home selection
    # before opening. The ordinary AppVM entry still rejects foreign cards.
    f.vm._homes.append({"key": "home:home-2", "homeId": "home-2", "name": "另一家庭"})
    assert f.vm.select_home("home:home-2")
    f.vm.open_device("lamp")
    assert f.vm.detail_vm.did == ""
    f.panel.open_device("lamp")
    assert f.vm.currentHome == "home:home-1" and f.vm.detail_vm.did == "lamp"
    f.jobs.drain()
    f.vm._homes = f.vm._homes[1:]
    assert f.vm.select_home("home:home-2")
    f.panel.open_device("lamp")
    assert f.vm.currentHome == "home:home-2" and f.vm.detail_vm.did == ""
    assert "家庭暂不可用" in f.panel.message
    assert not f.jobs.tasks
    cleanup(f)


def check_management_and_failures():
    f = fixture()
    f.panel.set_visible(True)
    drain()
    window = f.panel.window
    click(window, "trayManage")
    assert window.property("managing")
    click(window, "traySelect_device_lamp")
    assert not f.panel.selected("device", "lamp") and tray_store.load() == ["offline", "missing"]
    assert len(tray_store.load_scenes()) == 2, "device selection lost unavailable scene snapshots"
    search = find_visual(window.contentItem(), "traySearch")
    search.setProperty("text", "传感器")
    drain()
    click(window, "traySelect_device_sensor")
    assert f.panel.selected("device", "sensor")
    old = tray_store.load_content()
    assert f.panel.move_item("device", "sensor", -1)
    assert tray_store.load_order()[-2] == {"type": "device", "id": "sensor"}
    assert f.panel.move_item("device", "sensor", 1)
    assert tray_store.load_content() == old

    search.setProperty("text", "")
    drain()
    before_drag = tray_store.load_order()
    drag(window, "trayDragHandle_device_sensor", "trayManage_scene_scene-1",
         target_y=0.5, release_y=105)
    assert tray_store.load_order() == before_drag, "releasing outside the list changed its order"
    with patch.object(tray_store, "save_content", side_effect=OSError("磁盘拒绝")):
        drag(window, "trayDragHandle_device_sensor", "trayManage_scene_scene-1", target_y=0.85)
    assert tray_store.load_order() == before_drag, "failed drag save changed the displayed order"
    assert f.panel.message == "保存托盘项目失败：磁盘拒绝"
    drag(window, "trayDragHandle_device_sensor", "trayManage_scene_scene-1", target_y=0.85)
    assert tray_store.load_order() == [before_drag[0],
                                        {"type": "device", "id": "sensor"},
                                        *before_drag[1:-1]]

    before = [entry["id"] for entry in f.panel.items]
    durable = (DATA / "tray.json").read_bytes()
    with patch.object(tray_store, "save_content", side_effect=OSError("磁盘拒绝")):
        assert not f.panel.set_selected("scene", "scene-2", True)
        assert not f.panel.move_item("scene", "scene-1", 1)
        assert not f.panel.reorder_item("device", "sensor", "scene", "scene-1", False)
    assert not f.panel.reorder_item("device", "sensor", "scene", "missing-scene", False)
    assert (DATA / "tray.json").read_bytes() == durable
    assert [e["id"] for e in f.panel.items] == before
    assert "磁盘拒绝" in f.panel.message
    with patch.object(settings_store, "set_tray_columns", side_effect=OSError("配置拒绝")):
        assert not f.panel.set_columns(1)
    assert f.panel.columns == settings_store.get_tray_columns() == 2
    assert f.panel.set_selected("scene", "scene-2", True)
    assert f.panel.set_columns(1)
    assert f.panel.columns == settings_store.get_tray_columns() == 1
    # Reopen reads one fresh durable snapshot, including edits from another UI.
    tray_store.add("lamp")
    expected_reopened = tray_store.load_content()["order"]
    f.panel.hide()
    f.panel.set_visible(True)
    drain()
    assert f.panel.selected("device", "lamp")
    assert [{"type": entry["type"], "id": entry["id"]} for entry in f.panel.items] \
        == expected_reopened
    search.setProperty("text", "")
    window.setProperty("managing", False)
    drain()
    if NATIVE:
        capture(f, "tray-single-native.png")
        window.setProperty("managing", True)
        f.panel.set_columns(2)
        capture(f, "tray-manager-native.png")
        apply_theme("light")
        f.theme.refresh()
        capture(f, "tray-manager-light-native.png")
    f.vm._set_state(STATE_LOGGED_OUT, "")
    before = len(f.jobs.tasks)
    f.panel.toggle_device("lamp")
    f.panel.open_device("lamp")
    f.panel.run_scene("scene-1")
    assert not f.panel.ready and len(f.jobs.tasks) == before
    cleanup(f)


def check_session_and_lifetime():
    f = fixture()
    f.session._tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    QTest.qWait(130)
    assert f.panel.window is not None and f.panel.window.isVisible()
    window = f.panel.window
    f.session._tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    QTest.qWait(130)
    assert not window.isVisible(), "single click did not toggle the panel closed"
    f.session.show_quick()
    drain()
    assert window.isActive(), "focus-loss precondition: tray panel never activated"
    outsider = QQuickWindow()
    outsider.show()
    outsider.requestActivate()
    QTest.qWait(160)
    assert not window.isVisible(), ("focus leaving the panel did not dismiss it",
        window.isActive(), window.property("hadActivation"), outsider.isActive(),
        evaluate(window, "dismissTimer.running"))
    outsider.deleteLater()
    drain()
    f.session.show_quick()
    f.session._tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    f.session._tray.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)
    QTest.qWait(130)
    assert f.main.isVisible() and not window.isVisible(), "double click reopened the quick panel"
    f.main.hide()
    f.panel.set_visible(True)
    f.session._tray.available = False
    f.session._sync_availability()
    assert f.main.isVisible() and not window.isVisible(), "tray loss left a floating panel"
    f.session._tray.available = True
    f.session._sync_availability()
    f.panel.set_visible(True)
    reloader = HotReloader(f.engine, ROOT / "app/qml/app/main.qml")
    reloader.rootReplaced.connect(f.session.attach_window)
    reloader._watcher.blockSignals(True)
    reloader._reload()
    drain()
    assert f.panel.window is window and isValid(window), "main reload recreated the independent panel"
    # External destruction removes the context/component owner and supports recreation.
    window.deleteLater()
    drain()
    assert f.panel.window is None and not f.panel.findChildren(QQmlContext)
    f.panel.set_visible(True)
    drain()
    assert f.panel.window is not window
    replacement = f.panel.window
    f.panel.shutdown()
    drain()
    assert not isValid(replacement)
    count = len(f.jobs.tasks)
    f.panel.set_visible(True)
    f.panel.toggle_device("lamp")
    f.panel.shutdown()
    assert f.panel.window is None and len(f.jobs.tasks) == count
    cleanup(f)


def check_creation_failure_and_engine_disposal():
    f = fixture()
    broken = DATA / "BrokenTray.qml"
    broken.write_text("import QtQuick\nWindow { invalid syntax }", encoding="utf-8")
    # Expected parser errors are logged by the component, not production QML warnings.
    with patch.object(tray_module, "TRAY_QML", broken):
        for _ in range(4):
            f.panel.set_visible(True)
            drain()
            assert f.panel.window is None
            assert not f.panel.findChildren(QQmlContext), "failed creation leaked a context"
            assert not f.panel.findChildren(QQmlComponent), "failed creation leaked a component"
    wrong_root = DATA / "NotAWindow.qml"
    wrong_root.write_text("import QtQml\nQtObject {}", encoding="utf-8")
    for failure in (patch.object(tray_module, "TRAY_QML", wrong_root),
                    patch.object(QQmlComponent, "createWithInitialProperties", return_value=None),
                    patch.object(QQmlComponent, "createWithInitialProperties",
                                 side_effect=RuntimeError("injected creation exception"))):
        with failure:
            f.panel.set_visible(True)
            drain()
            assert f.panel.window is None
            assert not f.panel.findChildren(QQmlContext)
    assert f.main.isVisible(), "failed panel creation hid the main entry"
    f.panel.set_visible(True)
    drain()
    window, panel, session = f.panel.window, f.panel, f.session
    f.engine.deleteLater()
    drain()
    assert not isValid(window) and not isValid(panel) and not isValid(session)
    f.vm.shutdown()
    f.vm.deleteLater()
    f.theme.deleteLater()
    drain()


def check_scene_generation():
    service, jobs = Service(), FakeJobs()
    vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
    vm._current_home = "home:home-1"
    vm._homes = [{"key": "home:home-1", "homeId": "home-1", "name": "家"}]
    vm._set_state(STATE_READY, "")
    vm.load_scenes()
    old_load = jobs.tasks.pop()
    vm._set_state(STATE_LOGGED_OUT, "")
    vm._set_state(STATE_READY, "")
    vm.load_scenes()
    old_load[1](service.scenes)
    assert not vm.scenes and vm._loading_scenes, "stale load completed the new session's request"
    old_load[2](RuntimeError("old failure"))
    assert vm._loading_scenes
    jobs.drain()
    assert len(vm.scenes) == 2
    vm.run_scene("scene-1")
    old_run = jobs.tasks.pop()
    vm._set_state(STATE_LOGGED_OUT, "")
    old_run[0]()
    assert not service.scene_calls, "queued scene executed after the session changed"
    vm._set_state(STATE_READY, "")
    vm._scenes = copy.deepcopy(service.scenes)
    vm.run_scene("scene-1")
    old_run[1](None)
    old_run[2](RuntimeError("late failure"))
    assert vm.scene_running("scene-1"), "old completion cleared the new scene's busy state"
    jobs.drain()
    assert not vm.scene_running("scene-1") and len(service.scene_calls) == 1
    vm.shutdown()
    vm.deleteLater()
    drain()


def capture(f, name):
    f.panel.set_visible(True)
    QTest.qWait(180)
    path = ROOT / ".shots" / name
    path.parent.mkdir(exist_ok=True)
    assert f.panel.window.grabWindow().save(str(path))


for check in (check_content_and_geometry, check_controls_and_focus,
              check_management_and_failures, check_session_and_lifetime,
              check_creation_failure_and_engine_disposal, check_scene_generation):
    check()
    print(check.__name__, "PASS", flush=True)
assert not warnings, warnings
print("QML TRAY PANEL PASS: shared commands, focus, management, persistence, races and lifecycle")
