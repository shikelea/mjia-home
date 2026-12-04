"""Profile facts, household isolation, supplied branding and stroke animation."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

from tests._isolate import isolate
isolate()

native = os.environ.get("MIHOME_PROFILE_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app.core.service import MijiaService
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.session_controller import SessionController
from app.qmlbridge.theme import ThemeBridge
from app.ui import si_theme
from tests.fakes import FakeJobs

root = Path(__file__).resolve().parents[1]
app = QGuiApplication([])
app.setQuitOnLastWindowClosed(False)
app.setFont(QFont("Microsoft YaHei UI", 9))
register_scene_types()

homes = [{"id": "a", "name": "测试家庭甲", "roomlist": [
    {"id": "r1", "name": "客厅", "dids": ["a1", "a2"]},
    {"id": "r2", "name": "空房间", "dids": []}]},
    {"id": "b", "name": "测试家庭乙", "roomlist": [
    {"id": "r3", "name": "书房", "dids": ["b1"]}]}]
devices = [{"did": did, "name": "测试设备" + did, "model": "test.light.v1", "isOnline": online}
           for did, online in (("a1", True), ("a2", False), ("b1", True))]
adapter = MijiaService.__new__(MijiaService)
adapter._device_index = {}
adapter._api = SimpleNamespace(auth_data={"userId": "123456789", "serviceToken": "synthetic-secret"},
    get_homes_list=lambda: homes, get_devices_list=lambda: devices, get_shared_devices_list=lambda: [])
snapshot = adapter.device_snapshot()
catalog = snapshot[1]
assert catalog["profile"]["accountLabel"] == "小米账号 · ****6789"
serialized = json.dumps(catalog)
assert "123456789" not in serialized and "synthetic-secret" not in serialized
assert "serviceToken" not in serialized and "auth_data" not in serialized


class Service:
    def device_snapshot(self): return snapshot
    def spec_has_published_functions(self, _): return True


jobs = FakeJobs()
vm = AppVM(Service(), jobs, FakeJobs())
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kwargs: None)
vm.load_devices(); jobs.drain()
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
theme = ThemeBridge()
controller = FloorPlanController(parent=engine)
board = BoardController(engine, vm, engine)
assets = AssetCatalog(engine)
for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                    ("FloorPlanStore", controller), ("BoardController", board), ("SceneAssets", assets)):
    engine.rootContext().setContextProperty(name, value)
engine.load(QUrl.fromLocalFile(str(root / "app/qml/app/main.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
assert isinstance(window, QQuickWindow)
QTest.qWait(160)


def evaluate(obj, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    result, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return result.toVariant() if hasattr(result, "toVariant") else result


def find(name, parent=None):
    parent = parent or window.contentItem()
    if parent.objectName() == name: return parent
    for child in parent.childItems():
        found = find(name, child)
        if found is not None: return found
    return None


def click(item):
    assert item is not None and item.isVisible()
    point = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(80)


click(find("settingsNavigationButton"))
assert window.property("currentPage") == "mine"
page = find("myPage")
assert page and page.property("roomCount") == 2 and page.property("onlineCount") == 1
assert find("myAccountLabel").property("text") == "小米账号 · ****6789"
assert len(page.property("devices")) == 2
click(find("homeFamilySelector", page))
family_menu = page.findChild(QObject, "homeFamilyMenu")
assert family_menu and family_menu.property("visible")
menu_content = family_menu.property("contentItem")
menu_right = menu_content.mapToScene(QPointF(menu_content.width(), 0)).x()
assert menu_right <= window.width(), "Profile household menu overflowed the window"
click(find("familyChoice_1", menu_content))
assert vm.currentHome == "home:b"
QTest.qWait(50)
assert page.property("roomCount") == 1 and page.property("onlineCount") == 1
assert len(page.property("devices")) == 1
vm.select_home("home:a")

for mode in ("dark", "light"):
    si_theme.set_theme(mode); theme.refresh()
    for width, height in ((1400, 920), (960, 630)):
        window.resize(width, height)
        QTest.qWait(120)
        scroll = find("myPageScroll")
        assert scroll.width() > 0 and scroll.height() > 0
        if native:
            assert window.grabWindow().save(str(root / f".shots/my-page-{mode}-{width}.png"))
        evaluate(scroll, "contentY = Math.max(0, contentHeight-height); true")
        QTest.qWait(20)
        design_button = find("myDesignButton")
        bottom = design_button.mapToScene(QPointF(0, design_button.height())).y()
        assert 0 < bottom <= window.height(), "Profile tools are unreachable at the bottom"
        evaluate(scroll, "contentY=0; true")
click(find("myPageSettingsButton"))
assert window.findChild(QObject, "settingsDialog").property("open")
evaluate(window, "settingsDialog.close_(); true")
QTest.qWait(220)
click(find("myPageBackButton"))
assert window.property("currentPage") == "home" and find("myPage") is None

# The animation must remain a genuine path reveal: increasing white coverage,
# then the exact supplied image, followed by a completed non-running state.
engine.loadData(b'''import QtQuick
import "."
Window { visible:true; width:240; height:240; color:"#202124"
    MiHomeLogo { id:logo; objectName:"brandProbe"; anchors.fill:parent; progress:0 }
}''', QUrl.fromLocalFile(str(root / "app/qml/app/components/BrandProbe.qml")))
brand_window = engine.rootObjects()[-1]
logo = brand_window.findChild(QObject, "brandProbe")
counts = []
for index, progress in enumerate((0, 0.3, 0.65, 0.999, 1)):
    logo.setProperty("progress", progress)
    QTest.qWait(100)
    image = brand_window.grabWindow()
    assert not image.isNull()
    count = sum(image.pixelColor(x, y).red() > 240 and image.pixelColor(x, y).green() > 240
                and image.pixelColor(x, y).blue() > 240
                for y in range(image.height()) for x in range(image.width()))
    counts.append(count)
    if native:
        assert image.save(str(root / f".shots/mihome-logo-reveal-{index}.png"))
assert counts[0] == 0 and 0 < counts[1] < counts[2] < counts[-1], counts
assert abs(counts[-1]-counts[-2]) <= counts[-1] * .03, counts
evaluate(logo, "replay(); true")
QTest.qWait(1250)
assert logo.property("progress") == 1
assert not QIcon(str(root / "app/ui/mihome-logo.ico")).isNull()
session = SimpleNamespace(_startup_animation_pending=True)
assert SessionController.take_startup_animation(session)
assert not SessionController.take_startup_animation(session)
assert not warnings, warnings
brand_window.close(); window.close()
board.shutdown(); vm.shutdown()
engine.deleteLater(); app.processEvents()
print("PROFILE BRAND PASS: masked API facts, family-scoped profile, responsive themes, navigation, exact source icon and progressive reveal", counts)
