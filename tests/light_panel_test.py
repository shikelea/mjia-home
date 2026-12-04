"""Capability-based light UI, native slider input and hidden secondary settings."""

import os
from pathlib import Path

native = os.environ.get("MIHOME_LIGHT_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication, QMetaObject, QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest

from app.core.device_panels import light_roles
from app.core import name_store
from app.core.models import ActionInfo, DeviceDetail, DeviceInfo, PropInfo
from app.core.room_bindings import account_scope, make_catalog
from app.ui import si_theme
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

if native:
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
root = Path(__file__).resolve().parents[1]


class Service:
    def __init__(self):
        self.calls = []

    def device_snapshot(self):
        return ([DeviceInfo("light", "Lightctl Light", "yeelink.light.lamp22", "测试家", "客厅", True,
                            home_id="h", room_id="r")], make_catalog(account_scope("light-test"), [
                                {"id": "h", "name": "测试家", "roomlist": [{"id": "r", "name": "客厅"}]}]))

    def spec_has_published_functions(self, _): return True

    def device_detail(self, did):
        return DeviceDetail(did, "Lightctl Light", "yeelink.light.lamp22", [
            PropInfo("on", "开关", "bool", True, True),
            PropInfo("brightness", "亮度", "uint", True, True, (1, 100, 1)),
            PropInfo("color-temperature", "色温", "uint", True, True, (2700, 6500, 50)),
            PropInfo("mode", "模式", "uint", True, True, value_list=[
                {"value": 5, "desc_zh_cn": "阅读"}, {"value": 6, "desc_zh_cn": "办公"}]),
            PropInfo("default-power-on-state", "默认上电状态", "bool", True, True),
            PropInfo("firmware-revision", "固件版本", "string", True, False),
        ], [ActionInfo("toggle", "切换开关")])

    def read_props(self, did, names):
        return {"on": True, "brightness": 53, "color-temperature": 4000, "mode": 5,
                "default-power-on-state": False, "firmware-revision": "test-only"}

    def write_prop(self, did, name, value): self.calls.append((did, name, value))


service, jobs = Service(), FakeJobs()
vm = AppVM(service, jobs, FakeJobs())
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kwargs: None)
vm.load_devices(); jobs.drain()
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
theme = ThemeBridge()
for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme)):
    engine.rootContext().setContextProperty(name, value)
engine.loadData(b'''import QtQuick
import QtQuick.Controls
ApplicationWindow {
    visible: true; width: 900; height: 850
    color: Theme.panelBg
    DeviceControlDialog { id: dialog }
}''', QUrl.fromLocalFile(str(root / "app/qml/app/components/LightPanelTest.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
dialog = window.findChild(QObject, "deviceControlDialog")


def find(name, parent=None):
    parent = parent or window.contentItem()
    if parent.objectName() == name: return parent
    for child in parent.childItems():
        result = find(name, child)
        if result is not None: return result
    return None


def point(item, fraction=0.5):
    return item.mapToScene(QPointF(item.width()*fraction, item.height()/2)).toPoint()


def click(item):
    assert item is not None and item.isVisible()
    scroll = find("devicePageControlsScroll")
    parent = item.parentItem()
    while parent is not None and parent is not scroll:
        parent = parent.parentItem()
    if parent is scroll:
        y = item.mapToItem(scroll, QPointF(0, 0)).y()
        delta = min(0, y-8) if y < 8 else max(0, y+item.height()+8-scroll.height())
        scroll.setProperty("contentY", max(0, min(scroll.property("contentHeight")-scroll.height(),
                                                 scroll.property("contentY")+delta)))
        QTest.qWait(20)
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point(item))
    QTest.qWait(30)


def shot(name):
    if native:
        (root / ".shots").mkdir(exist_ok=True)
        QTest.qWait(150)
        assert window.grabWindow().save(str(root / ".shots" / name))


vm.open_device("light"); jobs.drain()
assert QMetaObject.invokeMethod(dialog, "open")
QTest.qWait(80)
detail = vm.detail_vm
assert detail.isLight and not detail.isClimate
assert set(detail.lightControls) == {"power", "brightness", "colorTemperature", "mode"}
assert {prop.name for prop in detail.advancedProps} == {"default-power-on-state", "firmware-revision"}
assert find("devicePageControls").isVisible() is False
assert find("deviceAdvancedControls") is None, "Hidden settings were eagerly created"
assert find("lightBrightnessValue").property("text") == "53%"
assert find("lightTemperatureValue").property("text") == "4000 K"
assert vm.device("light").name == "智能灯" and detail.name == "智能灯"
assert find("devicePageDeviceName").property("text") == "智能灯"
vm.rename_device("light", "Reading corner")
assert find("devicePageDeviceName").property("text") == "Reading corner"
assert vm.rename_info("light")["cloud"] == "智能灯"
name_store.save({"yeelink.light.lamp22": "米家智能吸顶灯"})
assert vm.rename_info("light")["cloud"] == "米家智能吸顶灯"
vm.rename_device("light", "")
assert vm.device("light").name == "米家智能吸顶灯"
assert find("devicePageDeviceName").property("text") == "米家智能吸顶灯"
preview = find("lightColorPreviewSpace")
panel = find("lightControlPanel")
backdrop = find("deviceLightBackdrop")
neutral = backdrop.property("glowColor")
assert backdrop.property("strength") > 0 and preview.isVisible() and preview.height() >= 80
panel_height_with_preview = panel.property("implicitHeight")
assert dialog.property("cornerRadius") == backdrop.property("radius") == 32
assert find("lightPowerButton").property("radius") == 24
detail.lightControls["colorTemperature"].set_value(2700); QTest.qWait(20)
warm = backdrop.property("glowColor")
assert warm != neutral
shot("light-panel-warm-native.png")
detail.lightControls["colorTemperature"].set_value(6500); QTest.qWait(20)
assert backdrop.property("glowColor") != warm
shot("light-panel-cool-native.png")
detail.lightControls["colorTemperature"].set_value(4000); QTest.qWait(20)
shot("light-panel-wide-native.png")
si_theme.set_theme("light"); theme.refresh(); QTest.qWait(30)
shot("light-panel-light-theme-native.png")
si_theme.set_theme("dark"); theme.refresh(); QTest.qWait(30)

click(find("lightPowerButton"))
assert service.calls == [] and detail.lightControls["power"].value is False
assert backdrop.property("strength") == 0, "The preview stayed illuminated after power-off"
assert not preview.isVisible() and preview.height() == 0, "Power-off left a blank preview gap"
assert panel.property("implicitHeight") <= panel_height_with_preview - 80, \
    "Power-off kept the hidden preview space in the light panel"
jobs.drain()
assert service.calls == [("light", "on", False)]
detail.lightControls["power"].set_value(True)

slider = find("lightBrightnessSlider")
service.calls.clear()
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, point(slider, 0.4))
QTest.mouseMove(window, point(slider, 0.8), delay=40)
assert not service.calls and not jobs.tasks, "Dragging a slider flooded the command queue"
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, point(slider, 0.8))
QTest.qWait(30); jobs.drain()
assert len(service.calls) == 1 and service.calls[0][1] == "brightness"
assert 1 <= service.calls[0][2] <= 100 and isinstance(service.calls[0][2], (float, int))

service.calls.clear()
temperature_slider = find("lightTemperatureSlider")
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, point(temperature_slider, 0.3))
QTest.mouseMove(window, point(temperature_slider, 0.643), delay=30)
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, point(temperature_slider, 0.643))
QTest.qWait(20); jobs.drain()
assert len(service.calls) == 1 and service.calls[0][1] == "color-temperature"
assert (service.calls[0][2] - 2700) % 50 == 0, "Pointer input ignored the real device's color-temperature step"

service.calls.clear()
click(find("lightMode_6")); jobs.drain()
assert service.calls == [("light", "mode", 6)]
click(find("deviceAdvancedToggle"))
assert find("deviceAdvancedControls") is not None
assert {child.property("prop").name for child in find("deviceAdvancedControls").childItems()
        if child.property("prop") is not None} == {"default-power-on-state", "firmware-revision"}
click(find("deviceAdvancedToggle"))
assert find("deviceAdvancedControls") is None
find("devicePageControlsScroll").setProperty("contentY", 0)

window.resize(360, 650); QTest.qWait(70)
assert dialog.property("width") <= 312
assert find("lightBrightnessSlider").width() < 280
shot("light-panel-narrow-native.png")
scroll = find("devicePageControlsScroll")
scroll.setProperty("contentY", max(0, scroll.property("contentHeight")-scroll.height()))
QTest.qWait(30)
click(find("deviceAdvancedToggle"))
assert find("deviceAdvancedControls") is not None, "Narrow-window secondary settings are unreachable"
click(find("deviceAdvancedToggle"))
scroll.setProperty("contentY", 0); QTest.qWait(20)
vm.device("light").set_online(False)
QTest.qWait(20)
assert not find("lightPowerButton").isEnabled() and not find("lightBrightnessSlider").isEnabled()
assert backdrop.property("strength") == 0, "An offline device showed a current light color"
assert not preview.isVisible() and preview.height() == 0, "An offline light left a blank preview gap"
vm.device("light").set_online(True)
detail.lightControls["colorTemperature"].set_value(None); QTest.qWait(20)
assert backdrop.property("strength") == 0, "A null color temperature was shown as a lamp color"
assert not preview.isVisible() and preview.height() == 0, "An unavailable color left a blank preview gap"
detail.lightControls["brightness"].set_value(None)
QTest.qWait(20)
assert find("lightBrightnessValue").property("text") == "—" and not find("lightBrightnessSlider").isEnabled()

# A key called on-2 may be a physical button, not the light's power state.
assert "power" not in light_roles([PropInfo("on-2", "按键", "bool", True, True)])
assert light_roles([PropInfo("lowest-brightness", "最低亮度", "uint", True, True, (0,1000,1))]) == {}
assert "brightness" not in light_roles([
    PropInfo("brightness-2", "通道一", "uint", True, True, (1,100,1)),
    PropInfo("brightness-3", "通道二", "uint", True, True, (1,100,1))]), "An ambiguous channel was chosen as the main light"
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(30)
assert not detail.did and not dialog.property("visible")
assert not warnings, warnings
window.close(); vm.shutdown(); engine.deleteLater(); QCoreApplication.sendPostedEvents()
print("LIGHT PANEL PASS: genuine controls, lazy settings, single-write sliders and adaptive layout")
