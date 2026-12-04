"""Actual long-press, reorder, resize and cancellation on the homepage."""

import copy
import os
from pathlib import Path
from unittest.mock import patch

native = os.environ.get("MIHOME_CARDS_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication, QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QJSEngine, QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest

from app.core import settings_store
from app.core.models import DeviceDetail, DeviceInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.theme import ThemeBridge
from app.ui import si_theme
from tests.fakes import FakeJobs

if native:
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
root = Path(__file__).resolve().parents[1]
account = account_scope("card-pointer-test")


class Service:
    def __init__(self): self.calls = []

    def device_snapshot(self):
        return ([DeviceInfo(str(i), ["客厅大灯", "米家温湿度计", "落地灯", "智能插座"][i % 4] + f" {i:02}",
                            "test.light.v1", "测试家庭", "客厅" if i % 2 == 0 else "卧室", True,
                            home_id="h", room_id="living" if i % 2 == 0 else "bed") for i in range(24)]
                + [DeviceInfo("other", "另一家庭的灯", "test.light.v1", "另一家庭", "客厅", True, home_id="other", room_id="r")],
                make_catalog(account, [{"id": "h", "name": "测试家庭", "roomlist": [
                    {"id": "living", "name": "客厅"}, {"id": "bed", "name": "卧室"}]},
                    {"id": "other", "name": "另一家庭", "roomlist": [{"id": "r", "name": "客厅"}]}]))

    def spec_has_published_functions(self, spec): return True
    def set_power_state(self, did, power): self.calls.append((did, power))
    def device_detail(self, did): return DeviceDetail(did, "测试灯具", "test.light.v1", [], [])


service, jobs = Service(), FakeJobs()
vm = AppVM(service, jobs, FakeJobs())
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kwargs: None)
vm.load_devices(); jobs.drain()
for device in vm.devices: device.set_power(False)
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
theme = ThemeBridge()
for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme)):
    engine.rootContext().setContextProperty(name, value)
engine.loadData(b'''import QtQuick
import QtQuick.Controls
ApplicationWindow {
    visible: true; width: 1400; height: 920
    HomeDashboard { anchors.fill: parent; uiScale: Math.max(0.68, Math.min(parent.width/1400, parent.height/920)) }
}''', QUrl.fromLocalFile(str(root/"app/qml/app/components/HomeCardsTest.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
QTest.qWait(100)


def find(name, parent=None):
    parent = parent or window.contentItem()
    if parent.objectName() == name: return parent
    for child in parent.childItems():
        item = find(name, child)
        if item is not None: return item
    return None


def evaluate(obj, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return value.toVariant() if hasattr(value, "toVariant") else value


layout_engine = QJSEngine()
layout_source = (root / "app/qml/app/components/HomeCardLayout.js").read_text(encoding="utf-8")
assert not layout_engine.evaluate(layout_source.removeprefix(".pragma library")).isError()
assert layout_engine.evaluate('''[0, NaN, Infinity].every(columns =>
    pack(["lamp"], {}, columns, 100, 100).height === 0)''').toVariant() is True
assert layout_engine.evaluate('pack(["lamp"], {}, 2, 0, 100).height === 0').toVariant() is True
assert layout_engine.evaluate('''pack(["__proto__", "lamp"],
    {lamp: "large"}, 2, 100, 100).positions.lamp.y === 100''').toVariant() is True


def point(item, x=0.5, y=0.5): return item.mapToScene(QPointF(item.width()*x, item.height()*y)).toPoint()


def click(item):
    assert item is not None and item.isVisible()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point(item))
    QTest.qWait(40)


def hold(item):
    QTest.qWait(140)
    location = point(item)
    QTest.mouseMove(window, location); QTest.qWait(25)
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, location)
    QTest.qWait(520)
    assert grid.property("dragActive"), (
        f"Long-press did not grab {item.objectName()}, size={item.property('cardSize')}, "
        f"visible={item.isVisible()}, position=({item.x()}, {item.y()}), "
        f"grid=({grid.width()}, {grid.height()}), columns={grid.property('columns')}, "
        f"cell={grid.property('cellWidth')}, offset={grid.property('horizontalOffset')}, "
        f"scope={grid.property('scope')!r}, editable={grid.property('editable')}"
    )
    assert not vm.detail_vm.did and not service.calls, "Long-press sent a device command or opened detail"


def release_at(location):
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, location)
    QTest.qWait(60)


def snapshot(): return copy.deepcopy(settings_store.get_home_cards(account, "home:h"))


def shot(name):
    if native:
        (root/".shots").mkdir(exist_ok=True)
        QTest.qWait(180)
        assert window.grabWindow().save(str(root/".shots"/name))


grid = find("homeDeviceGrid")
popup = window.findChild(QObject, "homeCardSizeDialog")
assert grid.property("count") == 24 and grid.property("editable")
assert find("homeDevice_0") is not None
assert find("homeDevice_22") is None, "Offscreen cards were eagerly created"
original = [device.did for device in vm.homeCardDevices]
did = original[0]
card = find("homeDevice_"+did)
for size in ("wide", "tall", "large", "normal"):
    before = snapshot()
    hold(card)
    assert snapshot() == before, "Long-press wrote preferences before a user choice"
    release_at(point(card))
    assert popup.property("opened"), "A stationary long-press did not open size choices"
    if size == "wide":
        shot("home-card-size-choices-native.png")
        si_theme.set_theme("light"); theme.refresh()
        shot("home-card-size-choices-light-native.png")
        si_theme.set_theme("dark"); theme.refresh()
    click(find("homeCardSize_"+size))
    assert not popup.property("visible")
    assert vm.homeCardSizes.get(did, "normal") == size
    assert card.property("cardSize") == size
    cw, ch = grid.property("cellWidth"), grid.property("cellHeight")
    gap = 12 * grid.property("uiScale")
    assert abs(card.width()+gap-cw*(2 if size in ("wide", "large") else 1)) < 0.1
    assert abs(card.height()+gap-ch*(2 if size in ("tall", "large") else 1)) < 0.1

# A failed durable resize keeps the previous size and lets the user retry.
before = snapshot()
hold(card); release_at(point(card))
with patch.object(settings_store, "set_home_cards", side_effect=OSError("test disk full")):
    click(find("homeCardSize_wide"))
assert popup.property("opened") and snapshot() == before
assert card.property("cardSize") == "normal"
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(35)

before = snapshot()
target = find("homeDevice_"+original[3])
destination = point(target)
hold(card)
QTest.mouseMove(window, destination, delay=30); QTest.qWait(160)
assert evaluate(grid, "order[3]") == did, "Dragging did not preview the new order"
assert snapshot() == before, "Dragging wrote preferences on every move"
# Routine power/status refresh keeps the same delegate and pointer grab.
vm.devicesChanged.emit(); QTest.qWait(25)
assert grid.property("dragActive") and find("homeDevice_"+did) is card
release_at(destination)
expected = original[1:4]+[did]+original[4:]
assert [device.did for device in vm.homeCardDevices] == expected
assert not popup.property("visible") and not vm.detail_vm.did and not service.calls

# An ordinary scroll gesture does not enter editing or open the device.
before = snapshot()
card = find("homeDevice_"+expected[0])
start = point(card)
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
QTest.mouseMove(window, start+QPointF(0, -95).toPoint(), delay=80)
release_at(start+QPointF(0, -95).toPoint())
assert not grid.property("dragActive") and not popup.property("visible")
assert not vm.detail_vm.did and snapshot() == before
evaluate(grid, "cancelFlick(); true")
grid.setProperty("contentY", 0); QTest.qWait(50)

# Escape and resizing cancel a drag without saving or clicking the device.
before = snapshot()
card = find("homeDevice_"+expected[0])
hold(card)
destination = point(find("homeDevice_"+expected[2]))
QTest.mouseMove(window, destination, delay=25)
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(30)
assert not grid.property("dragActive")
release_at(destination)
assert snapshot() == before and not popup.property("visible") and not vm.detail_vm.did
hold(card)
outside = grid.mapToScene(QPointF(grid.width()/2, -35)).toPoint()
QTest.mouseMove(window, outside, delay=30)
release_at(outside)
assert snapshot() == before and not popup.property("visible") and not vm.detail_vm.did
hold(card)
window.resize(960, 630); QTest.qWait(70)
assert not grid.property("dragActive")
release_at(point(card))
assert snapshot() == before and not vm.detail_vm.did
window.resize(1400, 920); QTest.qWait(60)

# Holding a power button also edits the card; a short tap still toggles once.
power = find("homeDevicePower_"+expected[0])
hold(power)
release_at(point(power))
assert popup.property("opened") and not service.calls
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(40)
click(power); jobs.drain()
assert service.calls == [(expected[0], True)]
service.calls.clear()

# Dragging near the viewport edge scrolls the layout and can be canceled.
hold(card)
edge = grid.mapToScene(QPointF(grid.width()/2, grid.height()-3)).toPoint()
QTest.mouseMove(window, edge, delay=30); QTest.qWait(220)
assert grid.property("contentY") > 0, "A held card could not reach cards below the viewport"
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(25); release_at(edge)
assert snapshot() == before
grid.setProperty("contentY", 0); QTest.qWait(25)

# A failed drop restores the saved arrangement rather than leaving a false preview.
card = find("homeDevice_"+expected[0])
hold(card)
destination = point(find("homeDevice_"+expected[2]))
QTest.mouseMove(window, destination, delay=25)
with patch.object(settings_store, "set_home_cards", side_effect=OSError("test disk full")):
    release_at(destination)
assert snapshot() == before and evaluate(grid, "order") == expected

# Mixed sizes retain large radii and survive filtering, refresh and a new scope.
scope = vm.homeCardScope
for device, size in zip(vm.homeCardDevices[:4], ("large", "wide", "tall", "normal")):
    assert vm.resize_home_card(scope, device.did, size)
QTest.qWait(60)
shot("home-cards-mixed-native.png")
window.resize(960, 630); QTest.qWait(60)
shot("home-cards-minimum-native.png")
window.resize(1400, 920); QTest.qWait(60)
grid.setProperty("contentY", 0)
large = vm.homeCardDevices[0].did
wide = vm.homeCardDevices[1].did
hold(find("homeDevice_"+large))
destination = point(find("homeDevice_"+wide))
QTest.mouseMove(window, destination, delay=35); QTest.qWait(150)
release_at(destination)
assert vm.homeCardDevices[1].did == large and not popup.property("visible"), "Mixed-span cards could not be reordered"
before = snapshot()
first = vm.homeCardDevices[0].did
card = find("homeDevice_"+first)
hold(card)
assert vm.select_home("home:other")
QTest.qWait(40)
release_at(point(grid))
assert not grid.property("dragActive") and not popup.property("visible")
assert grid.property("count") == 1 and not vm.homeCardSizes and snapshot() == before
assert vm.select_home("home:h"); QTest.qWait(40)
assert snapshot() == before and vm.homeCardSizes
vm.select_room("home:h/room:bed"); QTest.qWait(40)
assert grid.property("count") == 12
vm.select_room(""); QTest.qWait(40)
grid.setProperty("contentY", grid.property("cellHeight")); QTest.qWait(30)
offset = grid.property("contentY")
vm.devicesChanged.emit(); QTest.qWait(30)
assert grid.property("contentY") == offset, "A status refresh jumped the viewport"
grid.setProperty("contentY", 0); QTest.qWait(30)
card = find("homeDevice_"+first)
hold(card)
all_devices, _ = service.device_snapshot()
vm._apply_devices([device for device in all_devices if device.did != first], {})
QTest.qWait(40); release_at(point(grid))
assert not grid.property("dragActive") and snapshot() == before

# The same production grid can be constructed before it has a usable width,
# and must resume packing as soon as the layout gives it real dimensions.
engine.loadData(b'''import QtQuick
Window {
    visible: true; width: 500; height: 350
    HomeCardGrid { objectName: "recoveringGrid"; width: 0; height: 350 }
}''', QUrl.fromLocalFile(str(root/"app/qml/app/components/LayoutRecoveryTest.qml")))
recovery_window = engine.rootObjects()[-1]
recovering = recovery_window.findChild(QObject, "recoveringGrid")
QTest.qWait(30)
assert recovering.property("count") > 0 and recovering.property("contentHeight") == 0
recovering.setWidth(500)
QTest.qWait(50)
assert recovering.property("contentHeight") > 0
assert find("homeDevice_"+vm.homeCardDevices[0].did, recovering) is not None
recovery_window.close()
assert not warnings, warnings
window.close(); vm.shutdown(); engine.deleteLater(); QCoreApplication.sendPostedEvents()
print("HOME CARD INTERACTION PASS: long-press, four sizes, drop save, cancellation, auto-scroll and scope changes")
