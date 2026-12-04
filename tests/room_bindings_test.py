# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline room identity, durable editor and standalone 3D selection regressions."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if os.environ.get("MIHOME_ROOM_BINDING_NATIVE") == "1":
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app.core.floor_plan_store import FloorPlanError, FloorPlanStore, validate_plan
from app.core.models import DeviceInfo
from app.core.room_bindings import (
    account_scope, binding_label, make_catalog, resolve_binding, validate_binding,
)
from app.core.service import MijiaService
from app.qmlbridge.app_vm import AppVM, STATE_LOGGED_OUT, STATE_READY
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

app = QGuiApplication([])
register_scene_types()
ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = account_scope("test-account-a")
HOMES = [
    {"id": "h1", "name": "同名家庭", "roomlist": [
        {"id": "r1", "name": "客厅", "dids": ["a"]},
        {"id": "empty", "name": "空房间", "dids": []}]},
    {"id": "h2", "name": "同名家庭", "roomlist": [
        {"id": "r1", "name": "客厅", "dids": ["b"]}]},
]
CATALOG = make_catalog(ACCOUNT, HOMES)
BINDING = {"account": ACCOUNT, "homeId": "h1", "roomId": "r1"}


def plan():
    return {
        "wallHeight": 2.4, "wallThickness": 0.08,
        "floor": {"w": 4, "d": 4, "color": "#7b90b9", "outline": [
            {"x": 0, "z": 0}, {"x": 4, "z": 0}, {"x": 4, "z": 4}, {"x": 0, "z": 4}],
            "regions": [
                {"id": "local-a", "name": "客厅", "color": "#8194bc", "outline": [
                    {"x": 0, "z": 0}, {"x": 2, "z": 0}, {"x": 2, "z": 4}, {"x": 0, "z": 4}]},
                {"id": "local-b", "name": "客厅", "color": "#8194bc", "outline": [
                    {"x": 2, "z": 0}, {"x": 4, "z": 0}, {"x": 4, "z": 4}, {"x": 2, "z": 4}]},
            ]}, "walls": [], "furniture": [],
    }


def evaluate(obj, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return value.toVariant() if hasattr(value, "toVariant") else value


def check_identity_and_storage():
    assert account_scope("test-account-a") == ACCOUNT
    assert ACCOUNT != account_scope("test-account-b")
    assert not account_scope(None) and not account_scope(True) and not account_scope(" ")
    assert len(CATALOG["rooms"]) == 3, "Empty rooms were dropped"
    assert len({room["label"] for room in CATALOG["rooms"]}) == 3
    assert resolve_binding(BINDING, CATALOG)["key"] == "home:h1/room:r1"
    assert resolve_binding(BINDING, make_catalog(account_scope("b"), HOMES)) is None
    assert resolve_binding(BINDING, make_catalog(ACCOUNT, HOMES[1:])) is None
    assert resolve_binding({}, CATALOG) is None
    assert not make_catalog(ACCOUNT, [{"name": "同名家庭", "roomlist": [{"name": "客厅"}]}])["rooms"]
    renamed = copy.deepcopy(HOMES)
    renamed[0]["roomlist"][0]["name"] = "新名称"
    assert "新名称" in binding_label(BINDING, make_catalog(ACCOUNT, renamed))
    assert "其他账号" in binding_label(BINDING, make_catalog(account_scope("b"), HOMES))

    with tempfile.TemporaryDirectory(prefix="mihome-binding-") as temporary:
        store = FloorPlanStore(Path(temporary) / "plan.json")
        # Read legacy geometry without modifying it; migrate only on an explicit save.
        legacy = json.dumps({"version": 1, "plan": plan()}, ensure_ascii=False)
        store.path.write_text(legacy, encoding="utf-8")
        assert store.load()["floor"]["regions"][0]["id"] == "local-a"
        assert store.path.read_text(encoding="utf-8") == legacy
        old = store.save(plan())
        assert json.loads(store.path.read_text(encoding="utf-8"))["version"] == 5
        assert "roomBinding" not in old["floor"]["regions"][0]
        bound = copy.deepcopy(old)
        bound["floor"]["regions"][0]["roomBinding"] = copy.deepcopy(BINDING)
        stored = store.save(bound)
        bound["floor"]["regions"][0]["roomBinding"]["homeId"] = "mutated"
        assert store.load() == stored
        stored["floor"]["regions"][0]["name"] = "改名不影响身份"
        assert store.save(stored)["floor"]["regions"][0]["roomBinding"] == BINDING
        assert "test-account-a" not in (Path(temporary) / "plan.json").read_text(encoding="utf-8")
        controller = FloorPlanController(plan(), store=store)
        before = controller.plan
        with patch.object(store, "save", side_effect=OSError("injected disk failure")):
            assert not controller.save(plan())
        assert controller.plan == before and "保存失败" in controller.status

        for bad in (None, {}, {**BINDING, "account": "raw-user-id"},
                    {**BINDING, "homeId": ""}, {**BINDING, "roomId": 123},
                    {**BINDING, "roomId": " r1"}, {**BINDING, "token": "not allowed"}):
            invalid = plan()
            invalid["floor"]["regions"][0]["roomBinding"] = bad
            try:
                validate_plan(invalid)
            except FloorPlanError:
                pass
            else:
                raise AssertionError(f"Malformed binding accepted: {bad}")
        assert validate_binding(BINDING) == BINDING
        for version in (True, 2.0, 99):
            damaged = json.dumps({"version": version, "plan": plan()})
            store.path.write_text(damaged, encoding="utf-8")
            try:
                store.save(plan())
            except FloorPlanError:
                pass
            else:
                raise AssertionError("Invalid version was overwritten")
            assert store.path.read_text(encoding="utf-8") == damaged


class SnapshotService:
    def __init__(self):
        self.catalog = copy.deepcopy(CATALOG)
        self.devices = [DeviceInfo("a", "设备甲", "test", "同名家庭", "客厅", True,
                                   home_id="h1", room_id="r1"),
                        DeviceInfo("b", "设备乙", "test", "同名家庭", "客厅", True,
                                   home_id="h2", room_id="r1")]

    def device_snapshot(self):
        return self.devices, self.catalog

    def spec_has_published_functions(self, _spec):
        return True


def check_service_adapter():
    service = MijiaService.__new__(MijiaService)
    service._device_index = {}
    service._api = SimpleNamespace(
        auth_data={"userId": "test-account-a"},
        get_homes_list=lambda: copy.deepcopy(HOMES),
        get_devices_list=lambda: [{"did": "a", "name": "设备甲", "isOnline": True}],
        get_shared_devices_list=lambda: [],
    )
    devices, catalog = service.device_snapshot()
    assert len(devices) == 1
    assert catalog == {**CATALOG, "profile": {"accountLabel": "小米账号 · ****nt-a"}}
    assert devices[0].room_key == resolve_binding(BINDING, catalog)["key"]
    service._api.auth_data["userId"] = "test-account-b"
    assert service.device_snapshot()[1]["account"] != ACCOUNT


def new_vm():
    jobs = FakeJobs()
    service = SnapshotService()
    vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
    # This suite isolates room flows from unrelated metrics, specs and resources.
    for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics",
                 "_load_card_icons", "load_scenes"):
        setattr(vm, name, lambda *args, **kwargs: None)
    vm.load_devices()
    jobs.drain()
    return vm, jobs, service


def check_live_catalog_and_invalidation():
    vm, jobs, service = new_vm()
    assert vm.loginState == STATE_READY and vm.roomCatalog == CATALOG
    assert vm.binding_for_room("home:h1/room:r1") == BINDING
    assert vm.binding_for_room("客厅") == {}, "Names must never create bindings"
    assert "home:h1/room:empty" in vm.rooms
    assert vm.select_bound_room(BINDING)
    assert [device.did for device in vm.visibleDevices] == ["a"]
    assert vm.select_bound_room({**BINDING, "roomId": "empty"})
    assert vm.visibleDevices == [], "An empty bound room exposed all-home devices"
    exposed = vm.roomCatalog
    exposed["rooms"].clear()
    assert len(vm.roomCatalog["rooms"]) == 3

    service.catalog = make_catalog(ACCOUNT, HOMES[1:])
    vm.load_devices()
    assert vm.roomCatalog["rooms"] == [] and vm.binding_for_room("home:h1/room:r1") == {}
    jobs.drain()
    assert vm.select_home("home:h2")
    vm.select_room("home:h2/room:r1")
    assert not vm.select_bound_room(BINDING)
    assert vm.currentRoom == "home:h2/room:r1", "Invalid binding changed the active filter"

    # A response from the previous login cannot restore its catalog or devices.
    vm.load_devices()
    fn, success, _ = jobs.tasks.pop(0)
    old_snapshot = fn()
    vm._set_state(STATE_LOGGED_OUT, "账号已切换")
    success(old_snapshot)
    assert vm.loginState == STATE_LOGGED_OUT and not vm.roomCatalog["account"]
    service.catalog = make_catalog(account_scope("test-account-b"), HOMES)
    vm.load_devices()
    jobs.drain()
    assert not vm.select_bound_room(BINDING)
    assert "其他账号" in vm.binding_label(BINDING)
    vm.shutdown()


def check_editor_and_scene():
    engine = QQmlEngine()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    vm, _jobs, _service = new_vm()
    floor_controller = FloorPlanController(plan())
    editor_component = QQmlComponent(engine, QUrl.fromLocalFile(str(ROOT / "app/qml/scene/FloorPlanEditor.qml")))
    assert editor_component.isReady(), editor_component.errorString()
    editor = editor_component.createWithInitialProperties({
        "width": 1400, "height": 920, "floorPlan": floor_controller.plan,
        "planValidator": floor_controller, "roomBindingSource": vm,
    })
    assert editor is not None, editor_component.errorString()
    editor.setProperty("selectedRegion", 0)
    assert evaluate(editor, "bindSelectedRoom('home:h1/room:r1')")
    assert evaluate(editor, "draft.floor.regions[0].roomBinding.account") == ACCOUNT
    evaluate(editor, "undo(); true")
    assert not evaluate(editor, "!!draft.floor.regions[0].roomBinding")
    evaluate(editor, "redo(); true")
    assert evaluate(editor, "draft.floor.regions[0].roomBinding.homeId") == "h1"
    editor.setProperty("selectedRegion", 0)
    assert evaluate(editor, "bindSelectedRoom('')")
    assert not evaluate(editor, "!!draft.floor.regions[0].roomBinding")
    evaluate(editor, "undo(); true")
    editor.setProperty("selectedRegion", 0)
    assert not evaluate(editor, "bindSelectedRoom('客厅')")
    assert evaluate(editor, "draft.floor.regions[0].roomBinding.homeId") == "h1"
    # Geometry splits retain the old region's binding and never copy it to a new room.
    assert evaluate(editor, "addDivider(1, 0, 1, 4, true)")
    assert evaluate(editor, "draft.floor.regions.length") == 3
    assert evaluate(editor, "!!draft.floor.regions[0].roomBinding")
    assert not evaluate(editor, "!!draft.floor.regions[2].roomBinding")
    draft = json.loads(evaluate(editor, "JSON.stringify(draft)"))
    assert floor_controller.save(draft)
    evaluate(editor, "acceptSavedPlan(" + json.dumps(floor_controller.plan) + "); true")
    new_id = evaluate(editor, "draft.floor.regions[2].id")
    assert new_id
    editor.setProperty("selectedRegion", 2)
    evaluate(editor, "setSelectedRegionName('保存后改名'); true")
    assert evaluate(editor, "draft.floor.regions[2].id") == new_id

    scene_component = QQmlComponent(engine, QUrl.fromLocalFile(str(ROOT / "app/qml/prototype/FloorPlan3D.qml")))
    assert scene_component.isReady(), scene_component.errorString()
    scene_plan = plan()
    # A concave notch must not be accepted just because it is inside the AABB.
    scene_plan["floor"]["regions"][0]["outline"] = [
        {"x": 0, "z": 0}, {"x": 2, "z": 0}, {"x": 2, "z": 2},
        {"x": 1, "z": 2}, {"x": 1, "z": 4}, {"x": 0, "z": 4}]
    scene = scene_component.createWithInitialProperties({
        "width": 1400, "height": 920, "floorPlan": scene_plan,
    })
    assert scene is not None, scene_component.errorString()
    selected = []
    scene.regionSelected.connect(selected.append)
    window = QQuickWindow()
    window.resize(1400, 920)
    scene.setParentItem(window.contentItem())
    window.show()
    app.processEvents()
    QTest.qWait(200)
    for mode in ("standard", "perspective"):
        scene.setProperty("projectionMode", mode)
        app.processEvents()
        QTest.qWait(80)
        for x, z, expected in ((0.5, 1, "local-a"), (3, 1, "local-b"), (1.5, 3, "")):
            point = evaluate(scene, f"projectFloorPoint({x}, {z})")
            assert evaluate(scene, f"regionAt({point['x']}, {point['y']})") == expected, (mode, point)
            if os.environ.get("MIHOME_ROOM_BINDING_NATIVE") == "1":
                native = evaluate(scene, "(() => { const p = view.camera.mapToViewport("
                                  f"Qt.vector3d({x * 100}, 0.2, {z * 100})); "
                                  "return {x: p.x * view.width, y: p.y * view.height, depth: p.z} })()")
                assert native["depth"] > 0, "The native renderer produced no projection"
                assert abs(point["x"] - native["x"]) < 1 and abs(point["y"] - native["y"]) < 1, (point, native)
        assert evaluate(scene, "regionAt(-10, -10)") == ""
        point = evaluate(scene, "projectFloorPoint(0.5, 1)")
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(round(point["x"]), round(point["y"])))
        app.processEvents()
        assert selected[-1:] == ["local-a"], (mode, selected)

    before = len(selected)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(400, 400))
    QTest.mouseMove(window, QPoint(500, 480), 20)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(500, 480))
    assert len(selected) == before, "Orbiting the scene selected a room"
    assert not warnings, warnings
    scene.setVisible(False)
    editor.setParentItem(window.contentItem())
    evaluate(editor, "loadPlan(" + json.dumps(plan()) + "); true")
    editor.setProperty("selectedRegion", 0)
    QTest.qWait(100)
    assert evaluate(editor, "bindingRoomChoice.currentIndex") == -1
    assert not editor.findChild(QObject, "bindRoomButton").property("enabled")
    choice = editor.findChild(QObject, "bindingRoomChoice")
    first_room_index = evaluate(editor, "roomCatalog.rooms.findIndex("
                               "room => room.key === 'home:h1/room:r1')")
    choice.setProperty("currentIndex", first_room_index)
    evaluate(editor, "toolScroll.contentY = Math.max(0, toolScroll.contentHeight - toolScroll.height); true")
    QTest.qWait(100)

    def click(name):
        button = editor.findChild(QObject, name)
        assert button is not None and button.property("enabled")
        point = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(round(point.x()), round(point.y())))
        app.processEvents()

    click("bindRoomButton")
    assert evaluate(editor, "draft.floor.regions[0].roomBinding.homeId") == "h1"
    click("unbindRoomButton")
    assert not evaluate(editor, "!!draft.floor.regions[0].roomBinding")
    assert evaluate(editor, "bindingRoomChoice.currentIndex") == -1
    choice.setProperty("currentIndex", first_room_index)
    click("bindRoomButton")
    assert not warnings, warnings
    if os.environ.get("MIHOME_ROOM_BINDING_NATIVE") == "1":
        QTest.qWait(150)
        shot = ROOT / ".shots/room-binding-editor-native.png"
        shot.parent.mkdir(exist_ok=True)
        assert window.grabWindow().save(str(shot))
    window.close()
    scene.deleteLater()
    editor.deleteLater()
    vm.shutdown()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def check_production_wiring():
    vm, _jobs, _service = new_vm()
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    controller = FloorPlanController(plan(), parent=engine, store=FloorPlanStore(
        Path(os.environ["MIHOME_DATA_DIR"]) / "production-plan.json"))
    theme = ThemeBridge()
    board = BoardController(engine, vm, engine)
    assets = AssetCatalog(engine)
    for name, obj in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                      ("FloorPlanStore", controller), ("BoardController", board),
                      ("SceneAssets", assets)):
        engine.rootContext().setContextProperty(name, obj)
    engine.load(QUrl.fromLocalFile(str(ROOT / "app/qml/app/main.qml")))
    assert len(engine.rootObjects()) == 1, warnings
    window = engine.rootObjects()[0]
    window.setProperty("currentPage", "3d")
    window.setProperty("floorPlanEditorOpen", True)
    app.processEvents()
    editor = evaluate(window, "floorPlanEditorLoader.item")
    assert editor is not None
    assert editor.property("roomBindingSource") is vm
    editor.setProperty("selectedRegion", 0)
    assert evaluate(editor, "bindSelectedRoom('home:h1/room:r1')")
    evaluate(editor, "save(); true")
    assert controller.plan["floor"]["regions"][0]["roomBinding"] == BINDING
    saved = controller.plan
    preview = window.property("previewPlan")
    assert evaluate(editor, "bindSelectedRoom('home:h2/room:r1')")
    with patch.object(controller._store, "save", side_effect=OSError("injected main save failure")):
        evaluate(editor, "save(); true")
    assert controller.plan == saved and window.property("previewPlan") == preview
    assert evaluate(editor, "draft.floor.regions[0].roomBinding.homeId") == "h2"
    window.setProperty("floorPlanEditorOpen", False)
    app.processEvents()
    for _ in range(250):
        QTest.qWait(20)
        if evaluate(window, "floorPlanLoader.item !== null"):
            break
    scene = evaluate(window, "floorPlanLoader.item")
    assert scene is not None
    scene.regionSelected.emit("local-a")
    assert vm.currentRoom == "home:h1/room:r1"
    assert window.property("selectedPlanRegion") == "local-a"
    assert [device.did for device in vm.visibleDevices] == ["a"]
    scene.regionSelected.emit("local-b")
    assert vm.currentRoom == "home:h1/room:r1", "An unbound region exposed whole-home devices"
    vm.select_room("")
    assert window.property("selectedPlanRegion") == ""
    title = window.findChild(QObject, "roomDevicePanelTitle")
    assert title is not None and title.property("text") == vm.room_label(vm.currentRoom)
    assert not warnings, warnings
    # Avoid main.qml's close handler (Qt.quit) while another test window exists.
    window.setVisible(False)
    board.shutdown()
    vm.shutdown()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


for check in (check_identity_and_storage, check_service_adapter,
              check_live_catalog_and_invalidation, check_editor_and_scene,
              check_production_wiring):
    check()
    print(check.__name__, "PASS", flush=True)
print("ROOM BINDINGS PASS: identities, persistence, stale login, editor undo and 3D selection")
