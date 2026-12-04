# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise QML board runtime switches without network or a real account."""

import os
from pathlib import Path
from unittest.mock import patch

if os.environ.get("MIHOME_QML_RUNTIME_NATIVE") == "1":
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import (
    QCoreApplication, QEvent, QMetaObject, QObject, QPoint, QPointF, Property,
    QTimer, Qt, QUrl, Signal,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import (
    QQmlApplicationEngine, QQmlComponent, QQmlEngine, QQmlExpression,
)
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from shiboken6 import isValid

app = QGuiApplication([])
app.setQuitOnLastWindowClosed(False)

from app import qml_board
from app.core import board_store, settings_store
from app.core.models import DeviceDetail, DeviceInfo, PropInfo
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.orchestration_controller import OrchestrationController
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.card_brightness_vm import CardBrightnessVM, brightness_property
from app.qmlbridge.detail_vm import DeviceDetailVM
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.theme import ThemeBridge


class FakeApp(QObject):
    devicesChanged = Signal()
    settingsChanged = Signal()

    devices = Property("QVariantList", lambda self: [], notify=devicesChanged)
    loggedIn = Property(bool, lambda self: True, constant=True)
    themeMode = Property(str, lambda self: "dark", notify=settingsChanged)
    hideOffline = Property(bool, lambda self: False, notify=settingsChanged)
    hideNoFunc = Property(bool, lambda self: False, notify=settingsChanged)
    minimizeToTray = Property(bool, lambda self: False, notify=settingsChanged)
    startMinimized = Property(bool, lambda self: False, notify=settingsChanged)
    checkUpdate = Property(bool, lambda self: False, notify=settingsChanged)
    voiceFab = Property(bool, lambda self: False, notify=settingsChanged)
    voiceCommands = Property(QObject, lambda self: None, constant=True)


class FakeTheme(QObject):
    accent = Property(str, lambda self: "#3dbba4", constant=True)
    panelBg = Property(str, lambda self: "#202124", constant=True)
    panelCard = Property(str, lambda self: "#2b2c30", constant=True)
    panelText = Property(str, lambda self: "#e8e8ea", constant=True)
    panelTextDim = Property(str, lambda self: "#9a9ca3", constant=True)
    panelBorder = Property(str, lambda self: "#42454b", constant=True)


engine = QQmlEngine()
fake_app = FakeApp()
fake_theme = FakeTheme()
engine.rootContext().setContextProperty("App", fake_app)
engine.rootContext().setContextProperty("Theme", fake_theme)
controller = BoardController(engine, fake_app, engine)
engine.rootContext().setContextProperty("BoardController", controller)
notifications = []
controller.changed.connect(lambda: notifications.append(controller.enabled))

real_factory = qml_board.create_board_window
created_with = []


def record_factory(engine_arg, vm_arg):
    created_with.append((engine_arg, vm_arg))
    return real_factory(engine_arg, vm_arg)


with patch.object(qml_board, "create_board_window", record_factory):
    assert controller.enabled is False and not board_store.get_enabled()
    controller.restore()
    controller.set_enabled(False)
    assert controller.window is None and created_with == []
    assert notifications == [], "重复写入关闭状态不应发出通知"

    controller.set_enabled(True)
    app.processEvents()
    window = controller.window
    assert isinstance(window, QQuickWindow) and window.isVisible()
    assert controller.enabled is True and board_store.get_enabled()
    assert created_with == [(engine, fake_app)], "挂件未复用运行时 AppVM/引擎"
    assert notifications == [True]
    controller.set_enabled(True)
    assert controller.window is window and len(created_with) == 1
    assert notifications == [True], "重复启用不应重复发出通知"

    assert QMetaObject.invokeMethod(window, "openManager")
    app.processEvents()
    manager = window.property("managerWindow")
    assert isinstance(manager, QQuickWindow) and manager.isVisible()
    controller.set_enabled(False)
    app.processEvents()
    assert not window.isVisible() and not manager.isVisible()
    assert not controller.enabled and not board_store.get_enabled()
    assert notifications == [True, False]

    controller.set_enabled(True)
    app.processEvents()
    assert controller.window is window and window.isVisible()
    assert len(created_with) == 1, "重新启用创建了第二个挂件窗口"
    assert notifications == [True, False, True]

    # Native close hides the session, retaining the startup preference.
    assert QMetaObject.invokeMethod(window, "openManager")
    window.close()
    app.processEvents()
    assert not manager.isVisible(), "挂件关闭后仍遗留管理窗口"
    assert controller.enabled and board_store.get_enabled()
    controller.restore()
    assert window.isVisible() and len(created_with) == 1

    # The settings Toggle is bound to the controller and calls its public slot.
    settings_path = Path("app/qml/app/components/SettingsDialog.qml").resolve()
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(settings_path)))
    assert component.isReady(), [error.toString() for error in component.errors()]
    settings = component.create()
    assert settings is not None, [error.toString() for error in component.errors()]
    toggle = settings.findChild(QQuickItem, "boardEnabledToggle")
    assert toggle is not None and toggle.property("checked") is True
    toggle.toggled.emit(False)
    app.processEvents()
    assert not controller.enabled and not window.isVisible()
    assert toggle.property("checked") is False
    toggle.toggled.emit(True)
    app.processEvents()
    assert controller.enabled and window.isVisible() and len(created_with) == 1

    controller.shutdown()
    assert not window.isVisible() and board_store.get_enabled(), \
        "shutdown 不应修改下次启动偏好"

# A new controller reads the saved enabled preference and creates on restore.
restored = BoardController(engine, fake_app, engine)
assert restored.enabled is True and restored.window is None
restored.restore()
assert restored.window is not None and restored.window.isVisible()
restored.set_enabled(False)
assert not board_store.get_enabled()

# A failed factory rolls back both memory and persisted state.
with patch.object(qml_board, "create_board_window", return_value=None):
    failed = BoardController(engine, fake_app, engine)
    failed.set_enabled(True)
    assert not failed.enabled and failed.window is None
    assert not board_store.get_enabled()
    board_store.set_enabled(True)
    failed_restore = BoardController(engine, fake_app, engine)
    failed_notifications = []
    failed_restore.changed.connect(lambda: failed_notifications.append(False))
    failed_restore.restore()
    assert not failed_restore.enabled and not board_store.get_enabled()
    assert failed_notifications == [False]

# The store reports errors through logging; a silent write failure is detected.
with patch.object(board_store, "set_enabled", return_value=None):
    unsaved = BoardController(engine, fake_app, engine)
    unsaved.set_enabled(True)
    assert not unsaved.enabled and unsaved.window is None
    assert not board_store.get_enabled()

settings.deleteLater()
controller.shutdown()
restored.shutdown()
assert not engine._mihome_board_runtimes, "shutdown retained board runtimes"
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()


from tests.fakes import FakeJobs


class FakeService:
    did = "runtime-device-001"
    bedroom_did = "runtime-bedroom-002"
    failing_did = "runtime-failing-003"
    offline_did = "runtime-offline-004"

    def __init__(self):
        self.power_writes = []
        self.brightness_values = {}
        self.brightness_writes = []
        self.fail_brightness_write = False

    def login_status(self):
        return True

    def list_devices(self):
        return [
            DeviceInfo(self.did, "客厅测试灯", "test.light.v1",
                       "测试家庭", "客厅", True),
            DeviceInfo(self.bedroom_did, "卧室测试灯", "test.light.v1",
                       "测试家庭", "卧室", True),
            DeviceInfo(self.failing_did, "客厅故障灯", "test.light.v1",
                       "测试家庭", "客厅", True),
            DeviceInfo(self.offline_did, "离线测试灯", "test.light.v1",
                       "测试家庭", "客厅", False),
        ]

    def spec_has_published_functions(self, _spec_type):
        return True

    def power_states(self, dids):
        return {did: False for did in dids}

    def set_power_state(self, did, state):
        self.power_writes.append((did, state))
        if did == self.failing_did:
            raise RuntimeError("测试设备拒绝关闭")

    def read_metrics(self, dids, _selections, climate, candidates):
        readings = {
            self.did: {"temperature": 21.1, "relative-humidity": 51},
            self.bedroom_did: {"temperature": 22.5, "humidity": 48},
        }
        climate.update({did: readings[did] for did in candidates if did in readings})
        return {did: None for did in dids}

    def icon_urls(self, _models):
        return {}

    def scene_list(self):
        return []

    def consumable_items(self):
        return [{
            "did": self.did,
            "name": "测试灯耗材",
            "description": "测试耗材",
            "value": 4,
            "threshold": 10,
            "low": True,
        }]

    def device_detail(self, did):
        return DeviceDetail(did, "测试灯", "test.light.v1", [
            PropInfo("brightness", "brightness / 亮度", "int", True, True,
                     (0, 100, 1)),
            # Should not replace the primary card slider or be inferred as a
            # second independently controllable brightness capability.
            PropInfo("lowest-brightness", "最低亮度", "int", True, True,
                     (1, 20, 1)),
        ], [])

    def read_props(self, did, names):
        return {name: self.brightness_values.get(did, 80)
                for name in names}

    def write_prop(self, did, name, value):
        self.brightness_writes.append((did, name, value))
        if self.fail_brightness_write:
            raise RuntimeError("测试设备拒绝设置亮度")
        self.brightness_values[did] = value


# Out-of-order capability and property reads must stay bound to the device
# whose request started them, even when a person changes devices quickly.
race_jobs = FakeJobs(pump_events=True)
race_service = FakeService()
race_service.brightness_values = {
    race_service.did: 23,
    race_service.bedroom_did: 77,
}
race_detail = DeviceDetailVM(race_service, race_jobs)
race_detail.open(race_service.did)
first_device_load = race_jobs.tasks.pop(0)
race_detail.open(race_service.bedroom_did)
second_device_load = race_jobs.tasks.pop(0)
second_device_load[1](second_device_load[0]())
first_device_load[1](first_device_load[0]())
assert race_detail._detail.did == race_service.bedroom_did, \
    "较晚返回的旧设备能力覆盖了当前设备"
first_property_read = race_jobs.tasks.pop(0)
race_detail.open(race_service.did)
current_device_load = race_jobs.tasks.pop(0)
current_device_load[1](current_device_load[0]())
second_property_read = race_jobs.tasks.pop(0)
first_property_read[1](first_property_read[0]())
assert race_detail.props[0].value is None, \
    "旧设备属性读取污染了当前设备的控件值"
second_property_read[1](second_property_read[0]())
assert race_detail.props[0].value == 23, \
    "当前设备的属性读取没有更新控制页"
race_detail.write("brightness", 31)
pending_write = race_jobs.tasks.pop(0)
race_detail.open(race_service.bedroom_did)
pending_write[0]()
pending_write[1](None)
assert race_service.brightness_writes[-1] == (
    race_service.did, "brightness", 31), \
    "切换设备后在途写入串到了新的设备"


def find_visual_item(parent, name):
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        found = find_visual_item(child, name)
        if found is not None:
            return found
    return None


def click_board_card(board_window, card):
    # The left side belongs to the card, away from its power button.
    point = card.mapToScene(QPointF(card.width() * 0.2, card.height() * 0.5))
    QTest.mouseClick(board_window, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier,
                     QPoint(round(point.x()), round(point.y())))
    app.processEvents()


def click_visual_item(window, item):
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier,
                     QPoint(round(point.x()), round(point.y())))
    app.processEvents()


# Load the entire production main.qml with real bridge objects. Only the service
# and executors are fake; disabling the floor plan avoids 3D/GPU initialization.
live_engine = QQmlApplicationEngine()
register_scene_types()
live_jobs = FakeJobs(pump_events=True)
live_web_jobs = FakeJobs(pump_events=True)
live_service = FakeService()
live_vm = AppVM(service=live_service, jobs=live_jobs, web_jobs=live_web_jobs)
live_automation = OrchestrationController(
    live_vm, process_scanner=lambda: ["explorer.exe"], auto_start=False)
live_theme = ThemeBridge()
board_store.save_devices([live_service.did])
board_store.set_enabled(True)
live_controller = BoardController(live_engine, live_vm, live_engine)
live_floor_plan_controller = FloorPlanController(parent=live_engine)
live_engine.rootContext().setContextProperty("App", live_vm)
live_engine.rootContext().setContextProperty("Detail", live_vm.detail_vm)
live_engine.rootContext().setContextProperty("Theme", live_theme)
live_engine.rootContext().setContextProperty("BoardController", live_controller)
live_engine.rootContext().setContextProperty("Automation", live_automation)
live_engine.rootContext().setContextProperty("FloorPlanStore", live_floor_plan_controller)
include_three_d = os.environ.get("MIHOME_QML_RUNTIME_3D") == "1"
live_engine.setInitialProperties({"showFloorPlan": include_three_d})
qml_warnings = []
live_engine.warnings.connect(
    lambda warnings: qml_warnings.extend(error.toString() for error in warnings))
live_engine.load(QUrl.fromLocalFile(str(Path("app/qml/app/main.qml").resolve())))
assert len(live_engine.rootObjects()) == 1, qml_warnings
main_window = live_engine.rootObjects()[0]
assert isinstance(main_window, QQuickWindow)
assert main_window.property("showFloorPlan") is include_three_d
assert main_window.property("currentPage") == "home", \
    "QML 主窗启动后没有进入设备总览页"
assert main_window.property("sceneVisited") is False, \
    "主窗初始不应加载尚未访问的独立 3D 页面"
assert len(live_floor_plan_controller.plan["walls"]) >= 16, \
    "QML 主窗未用完整样板初始化本地户型"
assert "name" not in live_floor_plan_controller.plan["floor"]["regions"][0], \
    "户型初始化应保留房间用途映射而不将稳定 ID 当作显示名称"

main_window.setProperty("currentPage", "3d")
editor_entry = find_visual_item(main_window.contentItem(), "floorPlanEditorEntry")
assert editor_entry is not None, "生产 QML 主窗缺少户型编辑入口"
click_visual_item(main_window, editor_entry)
assert main_window.property("floorPlanEditorOpen") is True
floor_plan_editor = find_visual_item(main_window.contentItem(), "floorPlanEditor")
assert floor_plan_editor is not None, "主窗未加载 2D 户型编辑器"
assert floor_plan_editor.property("planValidator") is not None, \
    "主窗没有为几何编辑接入户型合同校验器"
editor_top_bar = find_visual_item(floor_plan_editor, "editorTopBar")
editor_mode_switch = find_visual_item(floor_plan_editor, "editorModeSwitch")
assert editor_top_bar and editor_top_bar.x() == 0 and editor_top_bar.y() == 0 \
    and editor_top_bar.width() == floor_plan_editor.width() \
    and editor_top_bar.height() == 92, \
    "生产主窗里的编辑器顶部操作区域布局异常"
assert editor_top_bar.metaObject().indexOfProperty("color") < 0, \
    "生产主窗编辑器顶部操作区域不应绘制背景色"
assert editor_mode_switch and editor_mode_switch.width() == 470 \
    and editor_mode_switch.height() == 50, \
    "生产主窗编辑器没有加载顶部模式切换"
editor_save = find_visual_item(floor_plan_editor, "savePlanButton")
editor_generate = find_visual_item(floor_plan_editor, "generate3DButton")
assert editor_save and editor_generate, "编辑器缺少保存或生成 3D 操作"
assert editor_save.isVisible() and editor_generate.isVisible(), \
    "生产主窗编辑器的保存或生成入口未显示在顶部"

# Use a small, distinctive edited plan so this regression proves that concrete
# 2D changes—not merely the original sample—reach the saved and preview plans.
edited_plan = {
    "wallHeight": 2.4,
    "wallThickness": 0.06,
    "floor": {
        "w": 4.0,
        "d": 3.0,
        "color": "#7b90b9",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 3}, {"x": 0, "z": 3}],
        "regions": [{
            "id": "edited_room",
            "name": "Edited room",
            "color": "#d8d2c9",
            "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                        {"x": 4, "z": 3}, {"x": 0, "z": 3}],
        }],
    },
    "walls": [{
        "id": "edited_divider",
        "x1": 2.25, "z1": 0, "x2": 2.25, "z2": 3,
        "kind": "interior",
        "openings": [{"type": "door", "at": 0.35, "w": 0.85,
                      "h": 2.05, "sill": 0}],
    }],
    "furniture": [{"type": "sofa", "cx": 1.1, "cz": 1.5,
                    "w": 1.8, "d": 0.8, "h": 0.8, "rot": 15,
                    "color": "#a2aec5"}],
}
floor_plan_editor.setProperty("draft", edited_plan)
click_visual_item(main_window, editor_save)
assert live_floor_plan_controller.hasSavedPlan, "编辑器没有调用持久化桥接"
saved_plan = live_floor_plan_controller.plan
assert saved_plan["floor"]["outline"] == edited_plan["floor"]["outline"]
assert saved_plan["floor"]["regions"][0]["id"] == "edited_room"
assert saved_plan["walls"][0]["x1"] == 2.25
assert saved_plan["walls"][0]["openings"][0]["w"] == 0.85
assert saved_plan["furniture"][0]["cx"] == 1.1
assert main_window.property("previewPlan") == saved_plan, \
    "保存后的 2D 编辑没有立即更新 3D 预览数据"

# Change the draft after Save and prove Generate sends that newer version to
# persistence and the plan consumed by FloorPlan3D.
generated_plan = dict(edited_plan)
generated_plan["floor"] = dict(edited_plan["floor"])
generated_plan["floor"]["w"] = 4.4
generated_plan["floor"]["color"] = "#8194bc"
generated_plan["floor"]["outline"] = [
    {"x": 0, "z": 0}, {"x": 4.4, "z": 0},
    {"x": 4.4, "z": 3}, {"x": 0, "z": 3},
]
generated_plan["floor"]["regions"] = [dict(edited_plan["floor"]["regions"][0])]
generated_plan["floor"]["regions"][0]["color"] = "#8194bc"
generated_plan["floor"]["regions"][0]["outline"] = list(generated_plan["floor"]["outline"])
floor_plan_editor.setProperty("draft", generated_plan)
click_visual_item(main_window, editor_generate)
assert main_window.property("floorPlanEditorOpen") is False
rendered_plan = main_window.property("previewPlan")
assert rendered_plan["floor"]["w"] == 4.4
assert rendered_plan["floor"]["outline"] == generated_plan["floor"]["outline"]
assert rendered_plan["floor"]["regions"][0]["color"] == "#8194bc"
assert rendered_plan["walls"] == live_floor_plan_controller.plan["walls"]
assert rendered_plan["furniture"] == live_floor_plan_controller.plan["furniture"]
assert main_window.property("currentFloorPlan") == rendered_plan, \
    "生成后 3D 当前户型没有切换到最新编辑结果"
assert live_floor_plan_controller.plan["floor"]["outline"] == generated_plan["floor"]["outline"]

live_vm.start()
live_jobs.drain()
assert live_vm.loginState == STATE_READY
live_vm._poll_timer.stop()
live_vm._metrics_timer.stop()
live_vm._schedule_timer.stop()
assert len(live_vm.devices) == 4 and isinstance(live_vm.devices[0], DeviceVM)
assert live_vm.climateMeasurements[live_service.did]["temperature"] == 21.1
assert live_vm.climateMeasurements[live_service.did]["relative-humidity"] == 51
assert live_vm.climateMeasurements[live_service.bedroom_did]["humidity"] == 48
assert live_vm._get_effective_scene_style() in ("day", "night")
assert live_vm.consumablesLoaded and live_vm.consumables[0]["low"]

# The dedicated bottom tab opens the canvas and keeps its draft across tabs.
main_window.setProperty("currentPage", "home")
app.processEvents()
automation_entry = find_visual_item(main_window.contentItem(), "automationNavigationButton")
assert automation_entry is not None and automation_entry.isVisible()
click_visual_item(main_window, automation_entry)
assert main_window.property("currentPage") == "automation"
automation_page = find_visual_item(main_window.contentItem(), "automationPage")
assert automation_page is not None
main_window.resize(960, 630)
app.processEvents()
automation_canvas = find_visual_item(automation_page, "automationCanvas")
assert automation_page.width() == 960 and automation_page.height() == 630
assert automation_canvas is not None and automation_canvas.width() >= 500 and automation_canvas.height() >= 300
palette_entry = find_visual_item(automation_page, "automationPalette_process")
click_visual_item(main_window, palette_entry)
assert automation_page.property("dirty")
return_home = find_visual_item(automation_page, "homeNavigationButton")
click_visual_item(main_window, return_home)
assert main_window.property("currentPage") == "home"
click_visual_item(main_window, automation_entry)
assert find_visual_item(main_window.contentItem(), "automationPage") is automation_page
assert automation_page.property("dirty"), "切换底部导航丢失编排草稿"
click_visual_item(main_window, find_visual_item(automation_page, "homeNavigationButton"))
main_window.resize(1400, 920)
app.processEvents()

live_vm.load_card_brightness(live_service.did)
live_jobs.drain()
brightness_vm = live_vm.device(live_service.did).brightnessVM
assert isinstance(brightness_vm, CardBrightnessVM)
assert brightness_vm.available and brightness_vm.hasValue
assert brightness_vm.propertyName == "brightness"
assert brightness_vm.value == 80 and brightness_vm.percentage == 80
assert brightness_vm.normalize_write(80.5) is None, \
    "亮度写入没有按设备规格步进校验"
assert brightness_vm.normalize_write(101) is None, \
    "亮度写入允许超出设备实际范围"
assert brightness_property([
    PropInfo("brightness", "亮度", "int", True, False, (0, 100, 1)),
    PropInfo("brightness", "亮度", "int", False, True, (0, 100, 1)),
    PropInfo("color-temperature", "色温", "int", True, True, (1700, 6500, 1)),
    PropInfo("lowest-brightness", "最低亮度", "int", True, True, (0, 20, 1)),
    PropInfo("bad-brightness", "亮度", "int", True, True, (0, 100, 0)),
]) is None, "卡片控制选择了不安全或有歧义的亮度属性"
assert brightness_property([
    PropInfo("brightness", "亮度", "int", True, True, (0, 100, 1)),
    PropInfo("color-temperature", "色温", "int", True, True, (1700, 6500, 1)),
]).name == "brightness", "卡片没有优先选择亮度属性"
main_window.setProperty("currentPage", "home")
main_window.show()
app.processEvents()
QTest.qWait(100)
home_dashboard = find_visual_item(main_window.contentItem(), "homeDashboard")
assert home_dashboard is not None and home_dashboard.isVisible(), \
    "登录后没有显示独立设备总览页面"
home_grid = find_visual_item(home_dashboard, "homeDeviceGrid")
assert home_grid is not None and home_grid.property("count") == len(live_vm.devices), \
    "设备总览没有用真实设备列表生成网格"
assert home_grid.property("columns") == 4 and home_grid.property("horizontalOffset") > 0, \
    "少量设备没有以合适列宽居中排列"
assert home_grid.property("cellWidth") < 205, \
    "设备数量较少时卡片宽度超出设计尺寸"
for button_name, label in (("homeNavigationButton", "米家"),
                           ("threeDNavigationButton", "3D 中控"),
                           ("settingsNavigationButton", "我的"),
                           ("automationNavigationButton", "编排")):
    button = find_visual_item(home_dashboard, button_name)
    label_item = find_visual_item(home_dashboard, "homeNavigationLabel_" + label)
    assert button and label_item and button.width() >= 68 and button.height() >= 50, \
        f"小窗口底部导航的焦点区域过小: {button_name}"
    assert label_item.property("font").pixelSize() >= 12, \
        f"底部导航标签字号过小: {label}"
assert find_visual_item(home_dashboard, "homeNavigationLabel_3D 中控").opacity() >= 0.9, \
    "未选中底部导航文字对比度过低"
assert home_dashboard.property("temperatureText") == "21.1°"
assert home_dashboard.property("humidityText") == "51%"
assert home_dashboard.property("lightsOn") == 0
consumable_stat = find_visual_item(home_dashboard, "homeStat_offline")
assert consumable_stat is not None, "设备总览没有显示耗材状态摘要"
assert home_dashboard.property("consumablesLowCount") == 1, \
    f"耗材计数不匹配: count={home_dashboard.property('consumablesLowCount')}, " \
    f"room={live_vm.currentRoom!r}, items={live_vm.consumables!r}, " \
    f"device_room={live_vm.device(live_service.did).room!r}"
original_size = main_window.size()
main_window.resize(960, 630)
app.processEvents()
minimum_home_screenshot = main_window.grabWindow()
minimum_home_path = Path(__file__).resolve().parents[1] \
    / ".shots/home-dashboard-minimum-offscreen.png"
assert not minimum_home_screenshot.isNull() \
    and minimum_home_screenshot.save(str(minimum_home_path)), \
    f"无法生成最小尺寸设备总览截图: {minimum_home_path}"
assert home_grid.width() > 0 and home_grid.height() > 0 \
    and home_grid.y() + home_grid.height() <= main_window.height(), \
    "最小窗口尺寸下设备网格超出视口"
main_window.resize(original_size)
app.processEvents()
home_screenshot = main_window.grabWindow()
home_screenshot_path = Path(__file__).resolve().parents[1] \
    / ".shots/home-dashboard-offscreen.png"
home_screenshot_path.parent.mkdir(parents=True, exist_ok=True)
assert not home_screenshot.isNull() \
    and home_screenshot.save(str(home_screenshot_path)), \
    f"无法生成设备总览截图: {home_screenshot_path}"
home_to_three_d = find_visual_item(home_dashboard, "openThreeDPageButton")
assert home_to_three_d is not None, "设备总览没有明确的 3D 页面入口"
click_visual_item(main_window, home_to_three_d)
assert main_window.property("currentPage") == "3d", \
    "设备总览的 3D 入口没有进入独立中控页面"
assert main_window.property("sceneVisited") is True
QTest.qWait(100)
if include_three_d:
    QTest.qWait(900)
    floor_plan_loader = find_visual_item(main_window.contentItem(), "floorPlanLoader")
    scene_item = floor_plan_loader.property("item") if floor_plan_loader else None
    scene_background = find_visual_item(scene_item, "sceneBackground") \
        if scene_item else None
    assert scene_background is not None and scene_background.isVisible(), \
        f"独立 3D 页面没有显示户型场景: " \
        f"loader={floor_plan_loader.isVisible() if floor_plan_loader else None}, " \
        f"item={scene_item}, warnings={qml_warnings}"
    three_d_screenshot = main_window.grabWindow()
    three_d_screenshot_path = Path(__file__).resolve().parents[1] \
        / ".shots/three-d-page-native.png"
    assert not three_d_screenshot.isNull() \
        and three_d_screenshot.save(str(three_d_screenshot_path)), \
        f"无法生成 3D 独立页面截图: {three_d_screenshot_path}"
panel_screenshot = main_window.grabWindow()
panel_screenshot_path = Path(__file__).resolve().parents[1] \
    / ".shots/room-device-panel-offscreen.png"
panel_screenshot_path.parent.mkdir(parents=True, exist_ok=True)
assert not panel_screenshot.isNull() \
    and panel_screenshot.save(str(panel_screenshot_path)), \
    f"无法生成房间设备侧栏截图: {panel_screenshot_path}"
real_device = live_vm.devices[0]
assert main_window.property("roomDevicesOpen") is False, "3D 设备面板应默认收起"
toggle_room_devices = find_visual_item(main_window.contentItem(), "toggleRoomDevicesButton")
assert toggle_room_devices is not None and toggle_room_devices.isVisible()
click_visual_item(main_window, toggle_room_devices)
room_panel = find_visual_item(main_window.contentItem(), "roomDevicePanel")
assert room_panel is not None and room_panel.isVisible(), \
    "登录后 3D 主场景没有显示房间设备侧栏"
room_device_card = find_visual_item(room_panel, "roomDevice_" + live_service.did)
assert room_device_card is not None, "房间设备侧栏没有创建设备卡片"
room_device_list = find_visual_item(room_panel, "roomDeviceList")
assert room_device_list is not None
room_device_list.setProperty("contentY", max(0, room_device_card.y()))
app.processEvents()
brightness_slider = find_visual_item(
    room_panel, "roomBrightnessSlider_" + live_service.did)
assert brightness_slider is not None and brightness_slider.isVisible(), \
    "符合设备真实规格的亮度滑块没有显示在房间卡片"
assert brightness_slider.isEnabled(), "已读到的设备亮度滑块不可操作"
live_vm.set_card_brightness(live_service.did, 65)
assert brightness_vm.value == 65 and brightness_vm.busy, \
    "卡片亮度变化没有按设备维度乐观更新"
live_jobs.drain()
assert live_service.brightness_writes[-1] == (
    live_service.did, "brightness", 65), \
    "卡片亮度写入没有使用目标设备和真实规格属性名"
assert brightness_vm.value == 65 and not brightness_vm.busy
live_service.fail_brightness_write = True
live_vm.set_card_brightness(live_service.did, 42)
live_jobs.drain()
assert brightness_vm.value == 65 and not brightness_vm.busy, \
    "卡片亮度写入失败没有回滚"
live_service.fail_brightness_write = False
write_count = len(live_service.brightness_writes)
brightness_start = brightness_slider.mapToScene(
    QPointF(brightness_slider.width() * 0.65, brightness_slider.height() / 2))
brightness_end = brightness_slider.mapToScene(
    QPointF(brightness_slider.width() * 0.30, brightness_slider.height() / 2))
start_point = QPoint(round(brightness_start.x()), round(brightness_start.y()))
end_point = QPoint(round(brightness_end.x()), round(brightness_end.y()))
QTest.mousePress(main_window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, start_point)
QTest.mouseMove(main_window, end_point, 10)
QTest.mouseRelease(main_window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, end_point)
app.processEvents()
live_jobs.drain()
assert len(live_service.brightness_writes) == write_count + 1, \
    "卡片内实际拖动没有触发亮度写入"
assert live_service.brightness_writes[-1][0:2] == (
    live_service.did, "brightness"), \
    "卡片内实际拖动没有写入真实亮度属性"
assert live_vm.detail_vm.did == "", \
    "操作卡片亮度滑块误打开了设备详情抽屉"
temperature_reading = find_visual_item(
    room_panel, "roomTemperature_" + live_service.did)
humidity_reading = find_visual_item(room_panel, "roomHumidity_" + live_service.did)
assert temperature_reading is not None and temperature_reading.property("text") == "21.1°C"
assert humidity_reading is not None and humidity_reading.property("text") == "51%"

settings_dialog = find_visual_item(main_window.contentItem(), "settingsDialog")
settings_entry = find_visual_item(main_window.contentItem(), "settingsEntry")
assert settings_dialog is not None and settings_entry is not None
click_visual_item(main_window, settings_entry)
assert settings_dialog.property("open") is True
settings_content = settings_dialog.property("contentItem")
scene_night = find_visual_item(settings_content, "sceneStyle_night")
scene_day = find_visual_item(settings_content, "sceneStyle_day")
scene_system = find_visual_item(settings_content, "sceneStyle_system")
assert scene_night and scene_day and scene_system, "设置页没有夜晚/白天/跟随系统选项"
quality_low = find_visual_item(settings_content, "sceneQuality_low")
quality_medium = find_visual_item(settings_content, "sceneQuality_medium")
quality_high = find_visual_item(settings_content, "sceneQuality_high")
edit_view = find_visual_item(settings_content, "edit3DViewButton")
projection_standard = find_visual_item(settings_content, "sceneProjection_standard")
projection_perspective = find_visual_item(settings_content, "sceneProjection_perspective")
assert quality_low and quality_medium and quality_high and edit_view, \
    "设置页缺少画质档位或 3D 视图编辑入口"
assert projection_standard and projection_perspective, "设置页缺少标准/透视视角选择"
click_visual_item(main_window, scene_night)
assert live_vm.sceneStyle == "night" and live_vm.effectiveSceneStyle == "night"
assert settings_store.get_scene_style() == "night", "场景夜晚风格没有持久化"
assert main_window.property("effectiveSceneStyle") == "night"
click_visual_item(main_window, scene_day)
assert live_vm.sceneStyle == "day" and live_vm.effectiveSceneStyle == "day"
assert settings_store.get_scene_style() == "day", "场景白天风格没有持久化"
click_visual_item(main_window, scene_system)
assert live_vm.sceneStyle == "system"
assert settings_store.get_scene_style() == "system", "跟随系统风格没有持久化"
assert live_vm.effectiveSceneStyle in ("day", "night")
click_visual_item(main_window, quality_low)
assert live_vm.sceneQuality == "low" and settings_store.get_scene_quality() == "low"
click_visual_item(main_window, quality_high)
assert live_vm.sceneQuality == "high" and settings_store.get_scene_quality() == "high"
click_visual_item(main_window, quality_medium)
assert live_vm.sceneQuality == "medium" and settings_store.get_scene_quality() == "medium"
click_visual_item(main_window, projection_perspective)
assert live_vm.sceneProjection == "perspective"
assert settings_store.get_scene_projection() == "perspective"
click_visual_item(main_window, projection_standard)
assert live_vm.sceneProjection == "standard"
assert settings_store.get_scene_projection() == "standard"
click_visual_item(main_window, edit_view)
QTest.qWait(230)
assert main_window.property("utilitiesOpen") is True
assert main_window.property("utilityPage") == "view", \
    "设置中的 3D 视图入口没有打开场景视图工具"
main_window.setProperty("utilitiesOpen", False)
settings_dialog.setProperty("open", False)
QTest.qWait(220)
room_option = find_visual_item(room_panel, "roomFilterOption_2")
assert room_option is not None, "房间选择器没有显示真实设备房间"
click_visual_item(main_window, room_option)
assert live_vm.room_label(live_vm.currentRoom) == "客厅", "侧栏房间选择没有更新真实设备筛选"
assert room_panel.property("selectedRoom") == live_vm.currentRoom
panel_device_ids = {device.did for device in room_panel.property("devices")}
assert panel_device_ids == {
    live_service.did, live_service.failing_did, live_service.offline_did,
}, f"房间筛选没有应用到实际设备列表: {panel_device_ids}"
bedroom_device = live_vm.device(live_service.bedroom_did)
failing_device = live_vm.device(live_service.failing_did)
offline_device = live_vm.device(live_service.offline_did)
real_device.set_power(True)
bedroom_device.set_power(True)
failing_device.set_power(True)
offline_device.set_power(True)
live_vm.devicesChanged.emit()
room_off = find_visual_item(room_panel, "roomPowerOffAction")
assert room_off is not None and room_panel.property("roomPowerOffCount") == 2, \
    "房间批量关闭错误计入其它房间、离线设备或已关闭设备"
click_visual_item(main_window, room_off)
assert real_device.busy and not real_device.power \
    and failing_device.busy and not failing_device.power, \
    "房间批量关闭没有立即更新目标设备的乐观状态"
assert bedroom_device.power and offline_device.power, \
    "房间批量关闭影响了其它房间或离线设备"
live_jobs.drain()
assert live_service.power_writes == [
    (live_service.did, False), (live_service.failing_did, False),
], f"房间批量关闭下发了错误的设备操作: {live_service.power_writes}"
assert not real_device.busy and not real_device.power
assert not failing_device.busy and failing_device.power, \
    "关闭失败的设备没有回滚到原状态"
assert bedroom_device.power and offline_device.power

# Empty climate output represents a failed refresh from read_metrics; retain
# the last good values so the header and climate card stay stable.
last_climate = dict(live_vm.climateMeasurements[live_service.did])
live_vm._apply_metrics_result(({}, {}))
assert dict(live_vm.climateMeasurements[live_service.did]) == last_climate, \
    "温湿度刷新失败清空了上一份有效读数"
live_vm._apply_metrics_result(({}, {live_service.did: {}}))
assert live_service.did not in live_vm.climateMeasurements, \
    "成功刷新确认设备无温湿度后仍保留过期读数"
live_vm._apply_metrics_result(({}, {live_service.did: last_climate}))

# Selecting another device from the large room card must continue to use the
# established details flow, just like the compact device grid.
room_device_card = find_visual_item(
    room_panel, "roomDevice_" + live_service.did)
assert room_device_card is not None
click_visual_item(main_window, room_device_card)
assert live_vm.detail_vm.did == live_service.did, \
    "房间侧栏设备卡片没有打开真实设备详情"
assert main_window.property("currentPage") == "3d", \
    "设备弹窗改变了底层 3D 页面"
assert main_window.findChild(QObject, "deviceControlDialog").property("opened")
device_page = find_visual_item(main_window.contentItem(), "deviceControlPage")
assert device_page is not None and device_page.isVisible(), \
    "设备卡片仍以抽屉方式打开详情"
live_jobs.drain()
device_page_name = find_visual_item(device_page, "devicePageDeviceName")
device_page_controls = find_visual_item(device_page, "devicePageControls")
assert device_page_name and device_page_controls, "独立设备页面没有显示名称或属性控件"
assert device_page.property("vm").did == live_service.did
main_window.resize(960, 630)
app.processEvents()
minimum_device_screenshot = main_window.grabWindow()
minimum_device_path = Path(__file__).resolve().parents[1] \
    / ".shots/device-control-page-minimum-offscreen.png"
assert not minimum_device_screenshot.isNull() \
    and minimum_device_screenshot.save(str(minimum_device_path)), \
    f"无法生成最小尺寸设备控制截图: {minimum_device_path}"
main_window.resize(original_size)
app.processEvents()
device_page_screenshot = main_window.grabWindow()
device_page_screenshot_path = Path(__file__).resolve().parents[1] \
    / ".shots/device-control-page-offscreen.png"
assert not device_page_screenshot.isNull() \
    and device_page_screenshot.save(str(device_page_screenshot_path)), \
    f"无法生成独立设备控制页面截图: {device_page_screenshot_path}"
device_page_back = find_visual_item(device_page, "devicePageBackButton")
assert device_page_back is not None
click_visual_item(main_window, device_page_back)
assert main_window.property("currentPage") == "3d", \
    "设备控制返回没有恢复进入前的 3D 页面"
assert live_vm.room_label(live_vm.currentRoom) == "客厅", "离开和返回设备页后丢失房间筛选"

# The home overview also opens the same standalone control page and returns to
# the exact source page without changing the active room filter.
return_home = find_visual_item(main_window.contentItem(), "returnHomeButton")
assert return_home is not None
click_visual_item(main_window, return_home)
assert main_window.property("currentPage") == "home"
home_dashboard = find_visual_item(main_window.contentItem(), "homeDashboard")
home_device_card = find_visual_item(home_dashboard, "homeDevice_" + live_service.did)
assert home_device_card is not None and home_device_card.isVisible(), \
    "设备总览的设备卡片没有保留在房间筛选中"
click_visual_item(main_window, home_device_card)
assert main_window.property("currentPage") == "home"
assert main_window.findChild(QObject, "deviceControlDialog").property("opened")
device_page = find_visual_item(main_window.contentItem(), "deviceControlPage")
assert device_page is not None
live_jobs.drain()
device_page_back = find_visual_item(device_page, "devicePageBackButton")
assert device_page_back is not None
click_visual_item(main_window, device_page_back)
assert main_window.property("currentPage") == "home", \
    "从设备总览进入详情后返回到了错误页面"
assert live_vm.room_label(live_vm.currentRoom) == "客厅"
assert real_device.metaObject().indexOfProperty("did") >= 0, \
    "DeviceVM.did 缺少 Qt Property，Python @property 不能用于 QML"
did_expression = QQmlExpression(live_engine.rootContext(), None,
                                f"App.device('{live_service.did}').did")
did_value, did_is_undefined = did_expression.evaluate()
assert not did_expression.hasError(), did_expression.error().toString()
assert did_value == live_service.did and not did_is_undefined, \
    f"QML 无法读取真实 DeviceVM.did: {did_value}"
live_controller.restore()
app.processEvents()
live_board = live_controller.window
assert isinstance(live_board, QQuickWindow) and live_board.isVisible()
real_card = find_visual_item(live_board.contentItem(), "device_" + live_service.did)
assert real_card is not None, "挂件没有按真实 DeviceVM.did 渲染选中卡片"

# Clicking an actual board card restores both hidden and minimized main windows.
main_window.hide()
assert not main_window.isVisible()
click_board_card(live_board, real_card)
live_jobs.drain()
assert live_vm.detail_vm.did == live_service.did
assert main_window.isVisible(), "挂件打开详情后主窗口仍隐藏"
assert main_window.visibility() == QQuickWindow.Visibility.Windowed
main_window.showMinimized()
app.processEvents()
assert main_window.visibility() == QQuickWindow.Visibility.Minimized
click_board_card(live_board, real_card)
live_jobs.drain()
assert main_window.visibility() == QQuickWindow.Visibility.Windowed, \
    "挂件打开详情后主窗口仍最小化"
assert live_vm.detail_vm.did == live_service.did
# A maximized window stays maximized, including when restored from minimized.
main_window.showMaximized()
app.processEvents()
assert main_window.visibility() == QQuickWindow.Visibility.Maximized
click_board_card(live_board, real_card)
live_jobs.drain()
assert main_window.visibility() == QQuickWindow.Visibility.Maximized, \
    "打开详情把最大化的主窗口缩回了普通尺寸"
main_window.showMinimized()
app.processEvents()
click_board_card(live_board, real_card)
live_jobs.drain()
assert main_window.visibility() == QQuickWindow.Visibility.Maximized, \
    "从最小化唤回时没有还原成最大化"
main_window.showNormal()
app.processEvents()

assert QMetaObject.invokeMethod(live_board, "openManager")
app.processEvents()
live_manager = live_board.property("managerWindow")
assert isinstance(live_manager, QQuickWindow) and live_manager.isVisible()

# Match qml_app.run: Qt.quit from main.qml emits engine.quit; the application
# quit signal releases the board/manager and shuts down the existing executors.
quit_events = []
live_engine.quit.connect(lambda: quit_events.append(True))
app.aboutToQuit.connect(live_controller.shutdown)
app.aboutToQuit.connect(live_automation.shutdown)
app.aboutToQuit.connect(live_vm.shutdown)
quit_timed_out = []
quit_timeout = QTimer()
quit_timeout.setSingleShot(True)
quit_timeout.timeout.connect(lambda: (quit_timed_out.append(True), app.quit()))
quit_timeout.start(5_000)
QTimer.singleShot(0, main_window.close)
app.exec()
quit_timeout.stop()
assert not quit_timed_out, "关闭主窗口没有退出 Qt 事件循环"
assert quit_events == [True], "主窗口关闭未发出一次 engine.quit"
assert not main_window.isVisible()
assert (not isValid(live_board) or not live_board.isVisible()) \
    and (not isValid(live_manager) or not live_manager.isVisible()), \
    "主窗口退出后仍遗留挂件或管理窗口"
assert live_controller.enabled and board_store.get_enabled(), \
    "关闭主窗口修改了桌面挂件启动偏好"
assert live_jobs.shutdown_calls == live_web_jobs.shutdown_calls == 1
assert not qml_warnings, qml_warnings

app.aboutToQuit.disconnect(live_controller.shutdown)
app.aboutToQuit.disconnect(live_automation.shutdown)
app.aboutToQuit.disconnect(live_vm.shutdown)
main_window.deleteLater()
assert live_controller.window is None and not live_engine._mihome_board_runtimes
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
assert not isValid(live_board) and not isValid(live_manager), \
    "退出后仍需测试代码手动销毁挂件窗口"
live_engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
live_vm.deleteLater()
live_theme.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
print("QML RUNTIME PASS: switches, real main bridges, device cards and quit cleanup")
