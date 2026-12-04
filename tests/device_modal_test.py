"""Pointer-level isolation and adaptive sensor/control modals, with fake devices."""

import os
import time
from pathlib import Path

native = os.environ.get("MIHOME_MODAL_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication, QMetaObject, QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from app.core.models import DeviceDetail, DeviceInfo, PropInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

if native:
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
register_scene_types()
root = Path(__file__).resolve().parents[1]


class Service:
    calls = []

    def device_snapshot(self):
        return ([DeviceInfo("sensor", "Xiaomi Smart Temperature and Humidity Monitor 3", "test.sensor_ht.v3", "测试家庭", "客厅", True, home_id="h", room_id="r"),
                 DeviceInfo("light", "测试灯", "test.light.v1", "测试家庭", "客厅", True, home_id="h", room_id="r")],
                make_catalog(account_scope("modal-test"), [{"id": "h", "name": "测试家庭", "roomlist": [{"id": "r", "name": "客厅"}]}]))

    def spec_has_published_functions(self, _): return True

    def device_detail(self, did):
        props = ([PropInfo(name, name, "float", True, False) for name in ("temperature", "humidity", "battery-level")]
                 if did == "sensor" else [PropInfo("on", "开关", "bool", True, True),
                    PropInfo("brightness", "亮度", "int", True, True, (1, 100, 1)),
                    PropInfo("mode", "模式", "int", True, True, value_list=[
                        {"value": 1, "description": "这是一个很长的模式名称，用于验证窄窗口自动换行"}]),
                    PropInfo("label", "自定义文字名称", "string", True, True),
                    PropInfo("status", "状态", "string", True, False)])
        return DeviceDetail(did, "温湿度计" if did == "sensor" else "测试灯", "test", props, [])

    def read_props(self, did, names):
        return {"temperature": 20.8, "humidity": 51, "battery-level": 70} if did == "sensor" else {"on": True, "brightness": 50}

    def set_power_state(self, did, state): self.calls.append((did, state))

    def write_prop(self, did, name, value): self.calls.append((did, name, value))

    def climate_history_page(self, did, metric, start, end, source):
        return {"samples": [{"time": (start+(end-start)*index/5)*1000,
                             metric: (20+index/5) if metric == "temperature" else 48+index}
                            for index in range(6)], "nextEnd": None}


service, jobs = Service(), FakeJobs()
vm = AppVM(service, jobs, FakeJobs())
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kwargs: None)
vm.load_devices(); jobs.drain()
vm.device("light").set_power(True)
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
theme, controller = ThemeBridge(), FloorPlanController(parent=engine)
assets, board = AssetCatalog(engine), BoardController(engine, vm, engine)
for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                    ("FloorPlanStore", controller), ("SceneAssets", assets), ("BoardController", board)):
    engine.rootContext().setContextProperty(name, value)
engine.load(QUrl.fromLocalFile(str(root / "app/qml/app/main.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
QTest.qWait(100)


def find(name, parent=None):
    parent = parent or window.contentItem()
    if parent.objectName() == name: return parent
    for child in parent.childItems():
        result = find(name, child)
        if result is not None: return result
    return None


def center(item): return item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()


def click_item(item):
    assert item is not None and item.isVisible()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center(item))
    QTest.qWait(30)


def shot(name):
    if native:
        QTest.qWait(160)
        assert window.grabWindow().save(str(root / ".shots" / name))


probe_component = QQmlComponent(engine)
probe_component.setData(b'''import QtQuick
MouseArea {
    id: inputProbe
    property int clicks: 0
    property int wheels: 0
    property int taps: 0
    width: parent ? parent.width : 0; height: parent ? parent.height : 0
    z: 999
    onClicked: clicks++
    onWheel: wheel => { wheels++; wheel.accepted = true }
    TapHandler { onTapped: inputProbe.taps++ }
}''', QUrl())
probe = probe_component.create(); assert probe is not None, probe_component.errors()
probe.setParentItem(window.contentItem())
lights = window.findChild(QObject, "homeLightsDialog")
assert QMetaObject.invokeMethod(lights, "open")
QTest.qWait(40)
power = find("homeDevicePower_light", lights.property("contentItem"))
click_item(power); jobs.drain()
assert len(service.calls) == 1 and service.calls[0][0] == "light"
assert not vm.detail_vm.did and probe.property("clicks") == 0 and probe.property("taps") == 0, "A light switch clicked the page beneath"
blank = lights.property("background").mapToScene(QPointF(5, 90)).toPoint()
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, blank)
event = QWheelEvent(QPointF(blank), QPointF(window.mapToGlobal(blank)), QPoint(), QPoint(0,-120), Qt.NoButton, Qt.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
QCoreApplication.sendEvent(window, event)
assert probe.property("clicks") == 0 and probe.property("wheels") == 0 and probe.property("taps") == 0
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, QPoint(10,10))
QTest.qWait(30)
assert not lights.property("visible") and not probe.property("clicks"), "Outside dismissal leaked its click"
probe.setVisible(False)

vm.open_device("sensor"); jobs.drain(); QTest.qWait(50)
dialog = window.findChild(QObject, "deviceControlDialog")
assert dialog.property("opened") and window.property("currentPage") == "home"
QTest.keyClick(window, Qt.Key_D, Qt.ControlModifier)
assert not window.property("utilitiesOpen"), "A global shortcut operated beneath the device modal"
assert find("devicePageDeviceName").property("text") == "米家智能温湿度计3"
assert find("climateValue_temperature").property("text") == "20.8"
assert find("climateValue_humidity").property("text") == "51"
assert find("climateBattery").property("text") == "电量 70%"
assert center(find("temperatureTrendChart")).x() < center(find("humidityTrendChart")).x()
assert find("temperatureTrendChart").property("sourceLabel") == "云端历史"
assert len(vm.detail_vm.history.samples) == 6
click_item(find("climateHistoryPeriod_7")); jobs.drain(); QTest.qWait(25)
assert vm.detail_vm.history.days == 7
assert find("climateHistoryPeriod_7").property("selected")
sample_time = time.time()
for index in range(6):
    vm.detail_vm._history.observe("sensor", {"temperature": 20 + index/5, "humidity": 48 + index}, now=sample_time+index*60)
vm.detail_vm.climateChanged.emit()
click_item(find("climateHistoryPeriod_0"))
assert find("temperatureTrendChart").property("sourceLabel") == "本次运行记录"
click_item(find("climateHistoryPeriod_1")); jobs.drain(); QTest.qWait(25)
shot("device-modal-climate-wide-native.png")
window.resize(960, 630); QTest.qWait(40)
assert dialog.property("width") <= 912 and dialog.property("height") <= 582
shot("device-modal-climate-small-native.png")
vm.detail_vm._on_values({"temperature": None, "humidity": None}, vm.detail_vm._request_generation, "sensor")
assert find("climateValue_temperature").property("text") == "—", "A missing reading became a false zero"
click_item(find("devicePageBackButton"))
assert not vm.detail_vm.did and window.property("currentPage") == "home"
vm.open_device("light"); jobs.drain(); QTest.qWait(40)
assert not vm.detail_vm.isClimate and not find("temperatureTrendChart").isVisible()
controls = find("devicePageControls")
assert all(child.width() <= controls.width() for child in controls.childItems() if child.isVisible())
shot("device-modal-light-native.png")
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(40)
assert not dialog.property("visible") and not vm.detail_vm.did
window.setProperty("roomDevicesDetached", True)
detached = window.findChild(QObject, "detachedDeviceWindow")
detached.resize(360, 560)
vm.open_device_from("sensor", "detached"); jobs.drain(); QTest.qWait(60)
detached_dialog = detached.findChild(QObject, "detachedDeviceControlDialog")
assert detached_dialog.property("opened")
narrow_temperature = find("temperatureTrendChart", detached.contentItem())
narrow_humidity = find("humidityTrendChart", detached.contentItem())
assert narrow_temperature.width() <= 280 and center(narrow_temperature).y() < center(narrow_humidity).y()
narrow_scroll = find("devicePageControlsScroll", detached.contentItem())
assert narrow_scroll.property("contentHeight") > narrow_scroll.height()
narrow_scroll.setProperty("contentY", narrow_scroll.property("contentHeight") - narrow_scroll.height())
QTest.qWait(30)
assert narrow_humidity.mapToScene(QPointF()).y() < detached.height(), "The narrow humidity chart is unreachable"
if native:
    assert detached.grabWindow().save(str(root / ".shots/device-modal-climate-narrow-native.png"))
vm.open_device_from("light", "detached"); jobs.drain(); QTest.qWait(40)
narrow_controls = find("devicePageControls", detached.contentItem())
assert all(child.width() <= narrow_controls.width() for child in narrow_controls.childItems() if child.isVisible())
if native:
    assert detached.grabWindow().save(str(root / ".shots/device-modal-controls-narrow-native.png"))
QTest.keyClick(detached, Qt.Key_Escape); QTest.qWait(40)
assert not detached_dialog.property("visible") and not vm.detail_vm.did
window.setProperty("roomDevicesDetached", False)
assert find("settingsNavigationButton").property("label") == "我的"
assert not warnings, warnings
window.close(); board.shutdown(); vm.shutdown(); engine.deleteLater(); QCoreApplication.sendPostedEvents()
print("DEVICE MODAL PASS: input/wheel isolation, localized sensor data, two charts and adaptive controls")
