"""Pointer-level regression for design, floors and overlaid scene panels."""

import copy
import json
import math
import os
from pathlib import Path

if os.environ.get("MIHOME_DESIGN_NATIVE") == "1":
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem, QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest

from app.core.floor_plan_store import FloorPlanError, FloorPlanStore, validate_plan
from app.core.models import DeviceDetail, DeviceInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

if os.environ.get("MIHOME_DESIGN_NATIVE") == "1":
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
register_scene_types()
root = Path(__file__).resolve().parents[1]
account = account_scope("design-test")
binding = {"account": account, "homeId": "h", "roomId": "living"}
plan = {"wallHeight": 2.4, "wallThickness": 0.08,
    "floor": {"w": 6, "d": 6, "color": "#7b90b9",
        "outline": [{"x":0,"z":0},{"x":6,"z":0},{"x":6,"z":6},{"x":0,"z":6}],
        "regions": [{"id":"living", "name":"客厅", "color":"#8194bc", "roomBinding":binding,
            "outline":[{"x":0,"z":0},{"x":3,"z":0},{"x":3,"z":6},{"x":0,"z":6}]},
            {"id":"bedroom", "name":"卧室", "color":"#ded5d1",
            "outline":[{"x":3,"z":0},{"x":6,"z":0},{"x":6,"z":6},{"x":3,"z":6}]}]},
    "walls": [], "furniture": []}


class Service:
    def device_snapshot(self):
        return ([DeviceInfo(str(i), "灯具" + str(i), "test.light.v1", "测试家庭", "客厅", True,
                            home_id="h", room_id="living") for i in range(24)] +
                [DeviceInfo("alt", "另一家庭的灯", "fake", "另一家庭", "书房", True,
                            home_id="alt", room_id="study")],
                make_catalog(account, [{"id":"h", "name":"测试家庭", "roomlist":[
                    {"id":"living", "name":"客厅"}, {"id":"bed", "name":"卧室"},
                    {"id":"kitchen", "name":"厨房"}]}, {"id":"alt", "name":"另一家庭", "roomlist":[
                    {"id":"study", "name":"书房"}]}, {"id":"empty", "name":"空家庭", "roomlist":[]}]))
    def spec_has_published_functions(self, _spec): return True
    def device_detail(self, did): return DeviceDetail(did, "测试灯具", "fake", [], [])
    def set_power_state(self, did, power): pass


jobs, web_jobs = FakeJobs(), FakeJobs()
vm = AppVM(service=Service(), jobs=jobs, web_jobs=web_jobs)
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kwargs: None)
vm.load_devices(); jobs.drain()
engine = QQmlApplicationEngine()
warnings = []
engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
path = Path(os.environ["MIHOME_DATA_DIR"]) / "interaction-plan.json"
controller = FloorPlanController(plan, parent=engine, store=FloorPlanStore(path))
assert controller.save(plan)
theme, assets = ThemeBridge(), AssetCatalog(engine)
board = BoardController(engine, vm, engine)
for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                    ("SceneAssets", assets), ("BoardController", board), ("FloorPlanStore", controller)):
    engine.rootContext().setContextProperty(name, value)
engine.load(QUrl.fromLocalFile(str(root / "app/qml/app/main.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]
QTest.qWait(120)


def evaluate(obj, source):
    expr = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expr.evaluate()
    assert not expr.hasError(), expr.error().toString()
    assert not undefined, source
    return value.toVariant() if hasattr(value, "toVariant") else value


def find(name, parent=None):
    parent = parent or window.contentItem()
    if parent.objectName() == name: return parent
    for child in parent.childItems():
        item = find(name, child)
        if item is not None: return item
    return None


def click(name):
    item = find(name)
    for _ in range(15):
        if item is not None and item.isVisible(): break
        QTest.qWait(20)
        item = find(name)
    assert item is not None and item.isVisible(), name
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
    app.processEvents()
    QTest.qWait(25)


def wheel(point, delta=-120):
    point = QPointF(point)
    event = QWheelEvent(point, QPointF(window.mapToGlobal(point.toPoint())),
        QPoint(), QPoint(0, delta), Qt.NoButton, Qt.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QCoreApplication.sendEvent(window, event)
    QTest.qWait(30)


def center(item): return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()


def screenshot(name):
    if os.environ.get("MIHOME_DESIGN_NATIVE") != "1": return
    QTest.qWait(160)
    shot = root / ".shots" / name
    shot.parent.mkdir(exist_ok=True)
    assert window.grabWindow().save(str(shot)), shot


# Both pages expose the same weather controller and an explicit address picker.
assert find("weatherLocationButton") is not None
weather = find("homeWeatherBadge")
family = find("homeFamilySelector")
assert weather.property("alignRight")
assert weather.mapToScene(QPointF()).x() > window.width()/2
assert weather.mapToScene(QPointF()).x() > family.x() + family.width()
assert family.property("text") == vm.currentHomeName, "The family trigger still has an extra button/arrow"
assert not find("homeFamilyName").property("truncated"), "A short family name was clipped"
all_homes = vm._homes
vm._homes = all_homes[:1]; vm.homesChanged.emit()
click("homeFamilySelector")
assert not window.findChild(QObject, "homeFamilyMenu").property("visible"), "One home still opened a switcher"
vm._homes = all_homes; vm.homesChanged.emit()
screenshot("home-weather-right-native.png")
window.resize(960, 630); QTest.qWait(50)
assert weather.mapToScene(QPointF()).x() > family.x() + family.width()
assert center(find("homeQuickMenuButton")).x() > find("homeRoomFilters").x() + find("homeRoomFilters").width()
screenshot("home-small-weather-right-native.png")
window.resize(1400, 920); QTest.qWait(50)
click("homeQuickMenuButton")
QTest.qWait(60)
menu = window.findChild(QObject, "homeRoomNavigationMenu")
assert menu.property("opened"), "Quick menu did not open room navigation"
screenshot("home-room-navigation-native.png")
click("homeNavigationRoom_" + str(vm.navigationRooms.index("home:h/room:living")+1))
assert vm.currentRoom == "home:h/room:living" and not menu.property("visible")
click("homeQuickMenuButton"); click("homeNavigationEditButton")
QTest.qWait(60)
navigation = find("homeNavigation")
navigation_popup = window.findChild(QObject, "homeNavigationEditor")
assert navigation_popup.property("opened")
screenshot("home-navigation-editor-native.png")
preferences = copy.deepcopy(vm.navigationPreferences)
click("navigationSortButton")
evaluate(navigation, "moveRoom(0, 2); true")
click("navigationRoomAction_0")
click("navigationBackButton")
assert vm.navigationPreferences == preferences, "Cancelling navigation sort persisted draft changes"
click("navigationSortButton")
before_order = vm.rooms[:]
handle = find("navigationDrag_0")
target = find("navigationDrag_1")
assert handle.isVisible() and target.isVisible() and navigation.property("mode") == "sort", (
    handle.isVisible(), target.isVisible(), navigation.property("mode"))
screenshot("home-navigation-sort-before-native.png")
sort_end = center(target)
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, center(handle))
drag_input = find("navigationDragInput_0")
assert drag_input.property("pressed"), (drag_input.isVisible(), drag_input.isEnabled(), drag_input.width(), drag_input.height(), center(drag_input))
QTest.mouseMove(window, sort_end, 80)
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, sort_end)
app.processEvents()
assert evaluate(navigation_popup, "roomDraft.get(1).roomKey") == before_order[0], (
    "Drag handle failed to reorder rooms", before_order,
    evaluate(navigation_popup, "[roomDraft.get(0).roomKey, roomDraft.get(1).roomKey, roomDraft.get(2).roomKey]"),
    center(handle), center(target), warnings)
QTest.qWait(30)
# A fast release must work even without an intermediate rendered pointer frame.
fast_key = evaluate(navigation_popup, "roomDraft.get(0).roomKey")
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, center(find("navigationDrag_0")))
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, center(find("navigationDrag_2")))
app.processEvents()
assert evaluate(navigation_popup, "roomDraft.get(2).roomKey") == fast_key, "Fast release lost the final sort position"
click("navigationRoomAction_0")
screenshot("home-navigation-sort-native.png")
click("navigationSaveButton")
assert vm.rooms != before_order and len(vm.navigationPreferences["hidden"]) == 1
click("navigationAddButton")
find("navigationRoomNameInput").setProperty("text", "办公室")
screenshot("home-navigation-add-native.png")
click("navigationSaveButton")
assert any("/local:" in key and vm.room_label(key) == "办公室" for key in vm.rooms)
click("navigationBackButton")
assert not navigation_popup.property("visible")
click("homeQuickMenuButton"); click("homeAllDevicesButton")
assert vm.currentRoom == ""
# The light sheet counts lights, keeps controls live and closes before opening detail.
vm.device("0").set_power(True)
vm.device("1").set_power(True)
ac_info = copy.copy(vm.device("2").info)
ac_info.spec_type = "urn:miot-spec-v2:device:air-conditioner:0000:test:1"
vm.device("2").apply_info(ac_info)
vm.device("2").set_power(True)
app.processEvents()
assert find("homeDashboard").property("lightsOn") == 2
click("homeStat_light")
lights_popup = window.findChild(QObject, "homeLightsDialog")
assert lights_popup.property("opened") and lights_popup.property("lightsOn") == 2
screenshot("home-lights-grouped-native.png")
light_power = find("homeDevicePower_0", lights_popup.property("contentItem"))
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center(light_power))
jobs.drain(); app.processEvents()
assert not vm.device("0").power and lights_popup.property("lightsOn") == 1
click("homeLightsCloseButton")
click("homeStat_light")
light_card = find("homeDevice_0", lights_popup.property("contentItem"))
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center(light_card))
jobs.drain(); QTest.qWait(50)
assert not lights_popup.property("visible") and window.property("currentPage") == "home"
assert window.findChild(QObject, "deviceControlDialog").property("opened")
click("devicePageBackButton")
vm.device("0").set_power(None); vm.device("1").set_power(None); vm.device("2").set_power(None)
click("homeFamilySelector")
click("familyChoice_1")
assert vm.currentHome == "home:alt" and len(vm.devices) == 1
assert evaluate(find("homeDashboard"), "devices.length") == 1
click("homeFamilySelector"); click("familyChoice_2")
assert vm.currentHome == "home:empty" and not vm.devices
click("homeFamilySelector"); click("familyChoice_0")
assert vm.currentHome == "home:h" and len(vm.devices) == 24
# Rename is a visible, clickable modal above a full-page device loader.
vm.open_device("0"); jobs.drain(); app.processEvents()
click("devicePageRenameButton"); QTest.qWait(220)
assert evaluate(window, "renameDialog.open && renameDialog.modalActive")
find("renameNameInput").setProperty("text", "主窗改名测试")
screenshot("design-main-rename-native.png")
click("renameConfirmButton"); QTest.qWait(220)
assert vm.device("0").name == "主窗改名测试"
assert not evaluate(window, "renameDialog.open")
click("devicePageBackButton")
click("openThreeDPageButton")
assert find("sceneLoadingOverlay").isVisible(), "Entering 3D must show its loading cover"
if os.environ.get("MIHOME_DESIGN_NATIVE") == "1":
    (root / ".shots").mkdir(exist_ok=True)
    QTest.qWait(40)
    assert window.grabWindow().save(str(root / ".shots/design-loading-native.png"))
for _ in range(150):
    QTest.qWait(20)
    if evaluate(window, "floorPlanLoader.item !== null") and not window.property("sceneLoading"):
        break
scene = evaluate(window, "floorPlanLoader.item")
assert scene is not None and find("toggleRoomDevicesButton").isVisible()
assert not find("sceneLoadingOverlay").isVisible(), "Loading cover never completed"
assert center(find("toggleRoomDevicesButton")).y() < window.height()/4
assert not find("sceneFloorChoice").isVisible(), "One floor must not show a floor switcher"
assert not window.property("roomDevicesOpen")
# 「设备与视图」面板打开并停在「设备」页时才建设备网格，收起后释放
assert find("deviceGridRoomTabs") is None, "设备与视图面板没打开就建好了设备网格"
window.setProperty("utilitiesOpen", True); app.processEvents()
assert find("deviceGridRoomTabs") is not None, "打开设备与视图面板后没有设备网格"
window.setProperty("utilityPage", "scenes"); app.processEvents()
assert find("deviceGridRoomTabs") is None, "切到场景页后设备网格仍常驻"
window.setProperty("utilityPage", "devices")
window.setProperty("utilitiesOpen", False); QTest.qWait(260)
assert find("deviceGridRoomTabs") is None, "收起设备与视图面板后设备网格仍常驻"
click("weatherLocationButton")
QTest.qWait(180)
assert find("weatherLocationQuery") is not None
find("weatherLocationQuery").setProperty("text", "海淀区")
click("searchWeatherLocationButton")
assert len(vm._weather.results) == 1 and "海淀" in vm._weather.results[0]["label"], (
    vm._weather.searchStatus, vm._weather.results, find("weatherLocationQuery").property("text"))
screenshot("design-weather-picker-native.png")
weather_popup = window.findChild(QObject, "weatherLocationDialog")
# One weather instance belongs to each page; close all opened popups.
for popup in window.findChildren(QObject, "weatherLocationDialog"):
    if popup.property("opened"): evaluate(popup, "close(); true")

point = evaluate(scene, "projectFloorPoint(1.5, 3)")
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, QPoint(round(point["x"]), round(point["y"])))
app.processEvents()
assert window.property("roomDevicesOpen") and vm.currentRoom == "home:h/room:living"
assert len(vm.visibleDevices) == 24
panel = find("roomDevicePanel")
device_list = find("roomDeviceList")
zoom = scene.property("zoom")
wheel(center(device_list), -240)
assert scene.property("zoom") == zoom
assert device_list.property("contentY") > 0, "Device list failed to scroll"
device_list.setProperty("contentY", max(0, device_list.property("contentHeight") - device_list.height()))
wheel(center(device_list), -240)
assert scene.property("zoom") == zoom, "List boundary leaked wheel input"
drawer = find("roomDevicesDrawer")
wheel(drawer.mapToScene(QPointF(3, 3)))
assert scene.property("zoom") == zoom, "Drawer padding leaked wheel input"
screenshot("design-room-panel-native.png")

# The same device controls can live in a genuine independent native window.
click("detachDevicesButton")
detached = window.findChild(QQuickWindow, "detachedDeviceWindow")
assert detached is not None and detached.isVisible()
assert window.property("roomDevicesDetached") and not find("roomDevicesDrawer").isVisible()
for _ in range(150):
    if find("roomDevicePanel", detached.contentItem()) is not None: break
    QTest.qWait(20)
popout_panel = find("roomDevicePanel", detached.contentItem())
assert popout_panel is not None
assert evaluate(popout_panel, "devices.length") == 24
popout_list = find("roomDeviceList", detached.contentItem())
popout_list.setProperty("contentY", 90)
assert not warnings, warnings
if os.environ.get("MIHOME_DESIGN_NATIVE") == "1":
    QTest.qWait(100)
    assert detached.grabWindow().save(str(root / ".shots/design-devices-window-native.png"))
# A real click on a card inside the detached window keeps the detail there.
QTest.qWait(40)
list_top = popout_list.mapToScene(QPointF(0, 0)).y()
list_bottom = list_top + popout_list.height()
popout_card = None
for index in range(24):
    candidate = find(f"roomDevice_{index}", detached.contentItem())
    if candidate is None or not candidate.isVisible():
        continue
    top = candidate.mapToScene(QPointF(0, 0)).y()
    if top >= list_top and top + candidate.height() <= list_bottom:
        popout_card = candidate
        break
assert popout_card is not None, "No fully visible card in the detached list"
QTest.mouseClick(detached, Qt.LeftButton, Qt.NoModifier,
                 popout_card.mapToScene(QPointF(14, 14)).toPoint())
jobs.drain(); app.processEvents()
assert vm.detailOrigin == "detached", vm.detailOrigin
assert detached.property("detailPresented") and window.property("currentPage") == "3d"
assert not evaluate(window, "deviceDialog.visible"), "Detached card opened the main window's dialog"
assert not warnings, warnings
back = find("devicePageBackButton", detached.contentItem())
assert back is not None and back.isVisible()
QTest.mouseClick(detached, Qt.LeftButton, Qt.NoModifier, center(back)); app.processEvents()
assert not detached.property("detailPresented")
assert find("roomDeviceList", detached.contentItem()) is popout_list
assert popout_list.property("contentY") == 90, "Returning from details reset the list"
vm.open_device_from("0", "detached"); jobs.drain(); app.processEvents()
# Cloud display-name refresh updates every title without closing this detail.
catalog = copy.deepcopy(vm._room_catalog)
catalog["homes"][0]["name"] = "家庭改名测试"
vm._room_catalog = catalog
vm._apply_devices([device.info for device in vm._devices], {})
app.processEvents()
assert find("sceneFamilySelector").property("text").startswith("家庭改名测试")
assert find("homeFamilyName", find("homeDashboard")).property("text").startswith("家庭改名测试")
assert detached.title() == "家庭改名测试 · 设备"
assert detached.property("detailPresented") and vm.detail_vm.did == "0"
# Rename stays in the detached window even while the main window is hidden.
window.hide(); app.processEvents()
button = find("devicePageRenameButton", detached.contentItem())
QTest.mouseClick(detached, Qt.LeftButton, Qt.NoModifier, center(button)); QTest.qWait(220)
assert not window.isVisible() and not evaluate(window, "renameDialog.open")
detached_rename = find("detachedRenameDialog", detached.contentItem())
assert detached_rename.property("open") and detached_rename.property("modalActive")
find("renameNameInput", detached.contentItem()).setProperty("text", "独立窗改名测试")
if os.environ.get("MIHOME_DESIGN_NATIVE") == "1":
    assert detached.grabWindow().save(str(root / ".shots/design-detached-rename-native.png"))
button = find("renameConfirmButton", detached.contentItem())
QTest.mouseClick(detached, Qt.LeftButton, Qt.NoModifier, center(button)); QTest.qWait(220)
assert vm.device("0").name == "独立窗改名测试" and not window.isVisible()
assert not detached_rename.property("open")
window.show(); window.requestActivate(); app.processEvents()
scroll_after_refresh = popout_list.property("contentY")
back = find("devicePageBackButton", detached.contentItem())
assert back is not None and back.isVisible()
QTest.mouseClick(detached, Qt.LeftButton, Qt.NoModifier, center(back)); app.processEvents()
assert not detached.property("detailPresented")
assert find("roomDeviceList", detached.contentItem()) is popout_list
assert popout_list.property("contentY") == scroll_after_refresh, "Returning from details reset the list"
assert not warnings, warnings
window.setProperty("currentPage", "home"); app.processEvents()
reattach = find("reattachDevicesButton", detached.contentItem())
QTest.mouseClick(detached, Qt.LeftButton, Qt.NoModifier, center(reattach))
app.processEvents()
assert not window.property("roomDevicesDetached") and not detached.isVisible()
assert window.property("currentPage") == "3d", "Reattachment must reveal the main panel"
assert find("roomDevicesDrawer").isVisible()
assert not warnings, warnings
# Native close while showing details also reattaches and releases the detail session.
for _ in range(150):
    if not window.property("sceneLoading"): break
    QTest.qWait(20)
assert not window.property("sceneLoading")
for attempt in range(3):
    click("detachDevicesButton")
    assert window.property("roomDevicesDetached")
    if attempt == 0:
        # Main-window entries (home cards, board, tray) present in the main
        # window even while the device list is detached.
        vm.open_device("0"); jobs.drain(); app.processEvents(); QTest.qWait(40)
        assert evaluate(window, "deviceDialog.visible"), "Main entry did not open the main dialog"
        assert not detached.property("detailPresented"), "Main entry was hijacked by the detached window"
        # Then a detached-window entry takes over; the shared detail stays open.
        vm.open_device_from("0", "detached"); jobs.drain(); app.processEvents(); QTest.qWait(260)
        assert detached.property("detailPresented") and vm.detail_vm.did == "0"
        assert not evaluate(window, "deviceDialog.visible"), "Main dialog stayed open after hand-off"
        vm.open_device("0"); jobs.drain(); app.processEvents(); QTest.qWait(260)
        assert evaluate(window, "deviceDialog.visible") and vm.detail_vm.did == "0",             "Handing the detail back to the main window closed it"
        assert not detached.property("detailPresented")
        evaluate(window, "deviceDialog.close(); true"); QTest.qWait(260)
        assert not vm.detail_vm.did
    vm.open_device_from("0", "detached"); jobs.drain(); app.processEvents()
    assert detached.property("detailPresented")
    assert detached.close()
    app.processEvents()
    assert not window.property("roomDevicesDetached") and not detached.isVisible()
    assert not vm.detail_vm.did and find("roomDevicesDrawer").isVisible()
    assert not warnings, warnings
# Rapidly collapse/reopen the docked list before its buffered cards finish loading.
for _ in range(3):
    click("closeRoomDevicesButton")
    click("toggleRoomDevicesButton")
    assert not warnings, warnings
panel = find("roomDevicePanel")

# An unbound room has an empty, accurately titled panel, never stale devices.
evaluate(scene, "regionSelected('bedroom'); true")
assert evaluate(panel, "devices.length") == 0
assert find("roomDevicePanelTitle").property("text") == "卧室"
# A background refresh keeps the hint instead of falling back to all-home devices.
vm.load_devices(); app.processEvents()
assert vm.loginState == "ready" and vm.devicesRefreshing and window.property("roomDevicesOpen")
assert window.property("selectedPlanRegion") == "bedroom" and evaluate(panel, "devices.length") == 0
jobs.drain(); app.processEvents()
assert not vm.devicesRefreshing and window.property("selectedPlanRegion") == "bedroom"
assert evaluate(panel, "devices.length") == 0 and find("roomDevicePanelTitle").property("text") == "卧室",     "后台刷新后未绑定区域退回成了全屋设备"
# A bound region picked mid-refresh (no catalog yet) resolves once the new catalog lands.
vm.load_devices(); app.processEvents()
evaluate(scene, "regionSelected('living'); true")
assert not window.property("regionDevicesAvailable")
jobs.drain(); app.processEvents()
assert window.property("selectedPlanRegion") == "living" and window.property("regionDevicesAvailable")
assert vm.currentRoom == "home:h/room:living" and evaluate(panel, "devices.length") == 24
evaluate(scene, "regionSelected('bedroom'); true")
# 离开 3D 页时释放房间设备面板，回来时按原来的展开状态重建
window.setProperty("currentPage", "home"); app.processEvents()
assert find("roomDevicePanel") is None, "离开 3D 页后房间设备面板仍常驻"
window.setProperty("currentPage", "3d"); app.processEvents()
assert window.property("roomDevicesOpen") and find("roomDevicePanel") is not None
assert find("roomDevicePanelTitle").property("text") == "卧室"
for _ in range(150):
    if not window.property("sceneLoading"): break
    QTest.qWait(20)
assert not window.property("sceneLoading") and not warnings, warnings
click("closeRoomDevicesButton")
wheel(QPoint(760, 400), 120)
assert scene.property("zoom") > zoom

window.setProperty("floorPlanEditorOpen", True)
app.processEvents()
editor = evaluate(window, "floorPlanEditorLoader.item")
assert editor is not None


def current(): return evaluate(editor, "draft")


def screen(x, z):
    return QPoint(round(evaluate(editor, "planCanvasLeft + (planWidth - " + str(x) + ") * pixelsPerMetre")),
                  round(evaluate(editor, "planCanvasTop + (planDepth - " + str(z) + ") * pixelsPerMetre")))


def drag(start, end):
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(window, end, 80)
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
    app.processEvents()


before_preview = copy.deepcopy(current())
editor.setTool("wall")
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(1, 5))
QTest.mouseMove(window, screen(2.8, 5.7), 60)
QTest.qWait(40)
assert find("wallLengthBadge").isVisible()
assert find("wallLengthLabel").property("text") == "1.80 米"
screenshot("home-wall-measure-native.png")
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert not find("wallLengthBadge").isVisible() and current() == before_preview

click("furnitureToolButton")
scroll = find("editorToolScroll")
# Both old and new palettes can exceed the viewport. Wait for the new layout
# to settle instead of sending wheel input against the previous content size.
last_height, stable_frames = -1, 0
for _ in range(100):
    QTest.qWait(20)
    content_height = scroll.property("contentHeight")
    stable_frames = stable_frames + 1 if content_height == last_height else 0
    if stable_frames >= 2 and content_height > scroll.height(): break
    last_height = content_height
assert editor.property("editorMode") == "furniture"
assert scroll.property("contentHeight") > scroll.height()
editor_zoom, scene_zoom = editor.property("zoom"), scene.property("zoom")
wheel(center(scroll), -240)
assert scroll.property("contentY") > 0, (
    editor.property("editorMode"), scroll.property("contentHeight"), scroll.height(), window.isActive())
assert editor.property("zoom") == editor_zoom and scene.property("zoom") == scene_zoom
scroll.setProperty("contentY", max(0, scroll.property("contentHeight") - scroll.height()))
wheel(center(scroll), -240)
assert editor.property("zoom") == editor_zoom
scroll.setProperty("contentY", 0)
app.processEvents()
tile = find("furniture_small_dining_table")
drag(center(tile), screen(4, 3.4))
assert len(current()["furniture"]) == 1, "Palette drag did not place furniture"
assert editor.property("tool") == "select"
fixed = copy.deepcopy(current()["furniture"][0])
QTest.mouseMove(window, screen(4.7, 3.8), 40)
assert current()["furniture"][0] == fixed, "Furniture followed the pointer after release"
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(fixed["cx"], fixed["cz"]))
app.processEvents()
assert find("furnitureActions").isVisible() and find("furnitureRotationRing").isVisible()
assert not editor.property("furnitureMoveEnabled"), "The first click must only select the furniture"
QTest.mouseMove(window, screen(4.7, 3.4), 40); QTest.qWait(40)
assert current()["furniture"][0] == fixed, "A selecting click picked the furniture up"
# Clicking the selected piece picks it up; it follows the pointer until the next click.
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(fixed["cx"], fixed["cz"]))
app.processEvents()
assert editor.property("furnitureMoveEnabled"), "Clicking the selected furniture must begin pointer-follow movement"
assert find("moveFurnitureButton") is None
QTest.mouseMove(window, screen(4.7, 3.4), 40)
QTest.qWait(40)
assert current()["furniture"][0]["cx"] > fixed["cx"]
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(4.7, 3.4))
app.processEvents()
assert not editor.property("furnitureMoveEnabled")
moved = copy.deepcopy(current()["furniture"][0])
QTest.mouseMove(window, screen(4.8, 3.6), 40); QTest.qWait(30)
assert current()["furniture"][0] == moved, "Second click must fix the furniture"
history_count = len(evaluate(editor, "undoStack"))
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(moved["cx"], moved["cz"]))
QTest.mouseMove(window, screen(4.3, 3.1), 40); QTest.qWait(40)
assert current()["furniture"][0] != moved
# Global dialogs have priority without committing or cancelling the move beneath.
evaluate(window, "showSettings(); true"); QTest.qWait(180)
assert evaluate(window, "settingsDialog.open")
# Modal focus blocks document mutation shortcuts and wheel events underneath.
modal_draft = copy.deepcopy(current())
modal_zoom = editor.property("zoom")
for key, modifiers in ((Qt.Key_Delete, Qt.NoModifier), (Qt.Key_Z, Qt.ControlModifier),
                       (Qt.Key_Y, Qt.ControlModifier)):
    QTest.keyClick(window, key, modifiers); app.processEvents()
assert current() == modal_draft, "A modal allowed an editor mutation shortcut"
wheel(QPoint(760, 400), 120)
assert editor.property("zoom") == modal_zoom, "A modal leaked wheel input"
# Verify actual hit testing above the editor, not only the open flag.
click("sceneQuality_low")
assert vm.sceneQuality == "low"
click("sceneQuality_medium")
assert vm.sceneQuality == "medium"
assert window.property("floorPlanEditorOpen") and editor.property("furnitureMoveEnabled")
screenshot("design-editor-settings-native.png")
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert not evaluate(window, "settingsDialog.open")
assert editor.property("furnitureMoveEnabled") and window.property("floorPlanEditorOpen")
QTest.qWait(220)  # The closing transition still owns modal input until hidden.
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert current()["furniture"][0] == moved and not editor.property("furnitureMoveEnabled")
assert len(evaluate(editor, "undoStack")) == history_count, "Cancelled movement added undo history"
rotation = find("furnitureRotationHandle")
ring = find("furnitureRotationRing")
assert rotation.isVisible()
rotation_center = center(ring)
# About 95 degrees on the ring snaps to the 15-degree step at 90.
drag(center(rotation), rotation_center + QPoint(round(ring.width()/2), round(ring.width() * 0.045)))
assert current()["furniture"][0]["rot"] == 90, current()["furniture"][0]["rot"]
click("resetFurnitureButton")
assert current()["furniture"][0]["rot"] == fixed["rot"]
assert current()["furniture"][0]["cx"] == moved["cx"], "Reset must preserve the moved position"
assert current()["furniture"][0]["cz"] == moved["cz"]
history_count = len(evaluate(editor, "undoStack"))
click("rotateFurnitureButton")
assert current()["furniture"][0]["rot"] == (fixed["rot"] + 90) % 360
assert len(evaluate(editor, "undoStack")) == history_count + 1
assert evaluate(editor, "undo()") and current()["furniture"][0]["rot"] == fixed["rot"]

# Press-and-drag moves a piece directly, selected or not, and commits on release.
for selected, offset in ((False, -0.3), (True, 0.3)):
    if not selected:
        evaluate(editor, "clearSelection(); true")
    history_count = len(evaluate(editor, "undoStack"))
    before_drag = copy.deepcopy(current()["furniture"][0])
    drag(screen(before_drag["cx"], before_drag["cz"]),
         screen(before_drag["cx"] + offset, before_drag["cz"]))
    after_drag = copy.deepcopy(current()["furniture"][0])
    assert not editor.property("furnitureMoveEnabled"), "A drag must commit on release"
    assert abs(after_drag["cx"] - before_drag["cx"] - offset) < 0.06, (selected, before_drag, after_drag)
    assert after_drag["cz"] == before_drag["cz"]
    assert len(evaluate(editor, "undoStack")) == history_count + 1
    QTest.mouseMove(window, screen(before_drag["cx"], before_drag["cz"] + 0.3), 40); QTest.qWait(40)
    assert current()["furniture"][0] == after_drag, "The dragged piece kept following the pointer"
screenshot("design-furniture-actions-native.png")
click("furnitureActionDelete")
assert current()["furniture"] == []

# Click-to-place also commits on release, then exits placement mode.
scroll.setProperty("contentY", 0); app.processEvents()
click("furniture_desk")
count = len(current()["furniture"])
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, screen(4.5, 2.5))
assert len(current()["furniture"]) == count
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, screen(4.5, 2.5))
assert len(current()["furniture"]) == count + 1 and editor.property("tool") == "select"
assert evaluate(editor, "setGridSpacing(0.5)")
assert evaluate(editor, "snappedPoint(1.26, 2.24)") == {"x": 1.5, "z": 2}
assert find("zoomInButton") is None and find("zoomOutButton") is None
old_zoom = editor.property("zoom")
anchor_before = evaluate(editor, "canvasPoint(800,300)")
wheel(QPoint(800, 300), 120)
assert editor.property("zoom") > old_zoom and scene.property("zoom") == scene_zoom
anchor_after = evaluate(editor, "canvasPoint(800,300)")
assert math.isclose(anchor_before["x"], anchor_after["x"], abs_tol=1e-6)
assert math.isclose(anchor_before["z"], anchor_after["z"], abs_tol=1e-6)
unchanged = current()
pan_before = editor.property("panX")
QTest.mousePress(window, Qt.RightButton, Qt.NoModifier, QPoint(900,300))
QTest.mouseMove(window, QPoint(950,330), 40)
QTest.mouseRelease(window, Qt.RightButton, Qt.NoModifier, QPoint(950,330))
assert editor.property("panX") > pan_before and current() == unchanged

# Clear is explicit, undoable and durable. New floors start genuinely empty.
before_clear = copy.deepcopy(current())
click("clearFloorButton"); QTest.qWait(180)
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(180)
assert not evaluate(editor, "clearFloorDialog.visible")
assert current() == before_clear and window.property("floorPlanEditorOpen")
click("clearFloorButton")
assert evaluate(editor, "clearFloorDialog.opened")
evaluate(editor, "clearFloorDialog.accept(); true")
assert current()["floor"]["outline"] == [] and current()["furniture"] == []
assert evaluate(editor, "undo()") and current()["furniture"]
assert evaluate(editor, "redo()") and current()["floor"]["outline"] == []
# Draw from a blank canvas without first drawing an outer rectangle.
click("drawWallButton")
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(1, 1)); app.processEvents()
assert evaluate(editor, "pendingStart !== null")
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert editor.property("tool") == "wall" and not evaluate(editor, "pendingStart !== null"), \
    "Esc on a pending segment must keep the drawing tool"
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert editor.property("tool") == "select"
assert not current()["walls"] and window.property("floorPlanEditorOpen")
click("drawWallButton")
drag(screen(1, 1), screen(5, 1))
assert len(current()["walls"]) == 1 and current()["floor"]["outline"] == []
assert current()["floor"]["wallLayout"]
click("addWindowButton")
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(3, 1)); app.processEvents()
assert len(current()["walls"][0]["openings"]) == 1
click("drawWallButton")
drag(screen(5, 1), screen(5, 5)); drag(screen(5, 5), screen(1, 5)); drag(screen(1, 5), screen(1, 1))
assert len(current()["floor"]["regions"]) == 1
click("matchRoomButton")
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen(3, 3)); app.processEvents()
assert evaluate(editor, "roomMatchDialog.opened")
click("roomType_0")
matched_region = current()["floor"]["regions"][0]
assert matched_region["name"] in [vm.room_label(key) for key in vm.navigationRooms]
assert matched_region.get("roomBinding") or any("/local:" in key
    and vm.room_label(key) == matched_region["name"] for key in vm.navigationRooms)
validate_plan(current())
screenshot("design-wall-workflow-native.png")
evaluate(editor, "clearFloor(); true")
click("savePlanButton")
assert FloorPlanStore(path).load()["floor"]["outline"] == []
reopened = FloorPlanController(plan, store=FloorPlanStore(path))
assert reopened.hasSavedPlan and reopened.plan["floor"]["outline"] == []
assert math.isfinite(evaluate(scene, "fittedMagnification"))
assert not evaluate(editor, "hasUnsavedChanges()")
# Draw past the old 30 metre cap, including negative world coordinates.
assert evaluate(editor, "createOutline({x:-35,z:-2}, {x:5,z:8})")
assert current()["floor"]["w"] >= 40
validate_plan(current())
click("savePlanButton")
ground = copy.deepcopy(controller.plan)
click("floorLevelButton")
click("addFloorButton")
assert evaluate(editor, "addFloorDialog.opened")
evaluate(editor, "addFloorDialog.accept(); true")
assert editor.property("activeFloor") == 1
assert current()["floor"]["outline"] == [] and current()["walls"] == []
assert evaluate(editor, "exportPlan().floor.outline") == ground["floor"]["outline"]
assert evaluate(editor, "createOutline({x:1,z:1}, {x:5,z:5})")
assert evaluate(editor, "placeFurniture('chair',3,3)")
click("generate3DButton")
assert not window.property("floorPlanEditorOpen") and window.property("sceneFloorIndex") == 1
saved = FloorPlanStore(path).load()
assert saved["floor"] == ground["floor"] and not saved["furniture"]
assert len(saved["upperFloors"]) == 1 and len(saved["upperFloors"][0]["plan"]["furniture"]) == 1
assert find("sceneFloorChoice").isVisible()
assert evaluate(scene, "floorPlan.furniture.length") == 1
window.setProperty("sceneFloorIndex", 0); app.processEvents()
assert evaluate(scene, "floorPlan.furniture.length") == 0
assert math.isfinite(evaluate(scene, "fittedMagnification"))
window.setProperty("sceneFloorIndex", 1); app.processEvents()
screenshot("design-upper-floor-native.png")

# Save-on-leave must export every floor, not replace the building with the
# particular floor currently visible in the editor.
window.setProperty("floorPlanEditorOpen", True); app.processEvents()
editor = evaluate(window, "floorPlanEditorLoader.item")
assert editor.property("activeFloor") == 1
evaluate(editor, "clearFloor(); true")
evaluate(window, "requestPlanAction('close', ''); true")
assert evaluate(window, "pendingPlanAction.kind") == "close"
evaluate(window, "resolveDraftAction(true); true")
saved = FloorPlanStore(path).load()
assert saved["floor"] == ground["floor"]
assert saved["upperFloors"][0]["plan"]["floor"]["outline"] == []
assert not window.property("floorPlanEditorOpen")
assert math.isfinite(evaluate(scene, "perspectiveDistance"))
window.setProperty("floorPlanEditorOpen", True); app.processEvents()
window.resize(960, 630); app.processEvents()
save = find("savePlanButton")
assert save.isVisible() and center(save).x() < window.width()
assert find("editorModeSwitch").width() < 470
screenshot("design-small-editor-native.png")
# Idle Escape still uses the existing save/discard guard; cancelling keeps the draft.
editor = evaluate(window, "floorPlanEditorLoader.item")
evaluate(editor, "setTool('select'); clearSelection(); true")
assert evaluate(editor, "setGridSpacing(0.2)")
draft_before_escape = copy.deepcopy(evaluate(editor, "exportPlan()"))
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(180)
assert evaluate(window, "draftDialog.opened") and window.property("floorPlanEditorOpen")
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(180)
assert not evaluate(window, "draftDialog.visible") and window.property("floorPlanEditorOpen")
assert evaluate(editor, "exportPlan()") == draft_before_escape
QTest.keyClick(window, Qt.Key_Escape); QTest.qWait(180)
assert evaluate(window, "draftDialog.opened")
evaluate(window, "resolveDraftAction(false); true")
assert not window.property("floorPlanEditorOpen")

# Reject corrupted/nested floor records without replacing a valid document.
before = path.read_bytes()
bad = copy.deepcopy(saved)
bad["upperFloors"][0]["plan"]["upperFloors"] = []
assert not controller.save(bad) and path.read_bytes() == before
assert json.loads(before)["version"] == 5
assert not warnings, warnings
window.setVisible(False)
board.shutdown(); vm.shutdown(); engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
app.processEvents()
print("HOME DESIGN PASS: native pointer placement/actions, wheel isolation, blank persistence and independent floors")
