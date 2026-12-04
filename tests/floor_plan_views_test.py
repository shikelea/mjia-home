# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline named-view migration, atomicity, isolation and production UI flows."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if os.environ.get("MIHOME_VIEW_NATIVE") == "1":
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
os.environ.setdefault("QSG_RENDER_LOOP", "basic")

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest

from app.core import floor_plan_store
from app.core.floor_plan_store import MAX_VIEWS, FloorPlanError, FloorPlanStore, validate_plan
from app.core.room_bindings import account_scope
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

if os.environ.get("MIHOME_VIEW_NATIVE") == "1":
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
register_scene_types()
ROOT = Path(__file__).resolve().parents[1]


def plan(color="#7b90b9"):
    return {
        "wallHeight": 2.4, "wallThickness": 0.08,
        "floor": {"w": 4, "d": 4, "color": color, "outline": [
            {"x": 0, "z": 0}, {"x": 4, "z": 0}, {"x": 4, "z": 4}, {"x": 0, "z": 4}],
            "regions": [{"id": "living", "name": "客厅", "color": "#8194bc", "outline": [
                {"x": 0, "z": 0}, {"x": 4, "z": 0}, {"x": 4, "z": 4}, {"x": 0, "z": 4}],
                "roomBinding": {"account": account_scope("offline-view-test"),
                                "homeId": "home-a", "roomId": "room-a"}}]},
        "walls": [], "furniture": [],
    }


def rejected(operation):
    try:
        operation()
    except (FloorPlanError, OSError):
        return
    raise AssertionError("Invalid or failed mutation was accepted")


def check_legacy_and_schema():
    with tempfile.TemporaryDirectory(prefix="mihome-view-legacy-") as temporary:
        path = Path(temporary) / "plan.json"
        for version in (1, 2):
            original = json.dumps({"version": version, "plan": plan()}, ensure_ascii=False).encode()
            path.write_bytes(original)
            store = FloorPlanStore(path)
            library = store.load_library()
            assert library["activeViewId"] == "default" and len(library["views"]) == 1
            assert path.read_bytes() == original, "Read migrated legacy data"
            library["views"][0]["name"] = "家中"
            saved = store.save_library(library)
            assert json.loads(path.read_bytes())["version"] == 5
            assert saved == FloorPlanStore(path).load_library()
            assert saved["views"][0]["plan"]["floor"]["regions"][0]["roomBinding"]["homeId"] == "home-a"

        valid = store.load_library()
        malformed = []
        for active in ("missing", 123, None):
            malformed.append({**valid, "activeViewId": active})
        malformed.append({**valid, "views": valid["views"] * 2})
        malformed.append({**valid, "views": [{**valid["views"][0], "extra": True}]})
        for name in ("", " ", "a\nb", "x" * 41, None):
            malformed.append({**valid, "views": [{**valid["views"][0], "name": name}]})
        malformed.append({**valid, "views": [
            {"id": str(i), "name": str(i), "plan": plan()} for i in range(MAX_VIEWS + 1)]})
        broken_plan = copy.deepcopy(valid)
        broken_plan["views"][0]["plan"]["floor"]["w"] = -1
        malformed.append(broken_plan)
        original = path.read_bytes()
        for invalid in malformed:
            rejected(lambda: store.save_library(invalid))
            assert path.read_bytes() == original
            path.write_text(json.dumps({"version": 3, **invalid}), encoding="utf-8")
            corrupted = path.read_bytes()
            rejected(store.load_library)
            rejected(lambda: store.save_library(valid))
            assert path.read_bytes() == corrupted, "Malformed library was overwritten"
            path.write_bytes(original)

        detached = store.load_library()
        detached["views"][0]["plan"]["floor"]["color"] = "#000000"
        assert store.load_library()["views"][0]["plan"]["floor"]["color"] != "#000000"
        metadata = {"activeViewId": "default", "views": [{"id": "default", "name": "改名"}]}
        rejected(lambda: store.save_view_metadata(
            {**metadata, "views": [{**metadata["views"][0], "plan": plan()}]},
            expected_library=store.load_library()))
        rejected(lambda: store.save_view_metadata(
            {"activeViewId": "missing", "views": [{"id": "missing", "name": "新建"}]},
            expected_library=store.load_library()))
        assert path.read_bytes() == original
        # A same-size replacement, even with a restored timestamp, must not
        # serve cached geometry or pass the optimistic snapshot precondition.
        previous = store.load_library()
        stamp = path.stat()
        replaced = original.replace(b"#7b90b9", b"#abcdef")
        assert len(replaced) == len(original) and replaced != original
        path.write_bytes(replaced)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        rejected(lambda: store.save_view_metadata(metadata, expected_library=previous))
        assert store.load()["floor"]["color"] == "#abcdef"
        assert path.read_bytes() == replaced


def check_controller_lifecycle_and_failures():
    with tempfile.TemporaryDirectory(prefix="mihome-view-controller-") as temporary:
        store = FloorPlanStore(Path(temporary) / "plan.json")
        controller = FloorPlanController(plan(), store=store)
        first_id = controller.currentViewId
        assert not controller.hasSavedPlan
        assert controller.save(plan())
        assert controller.renameView(first_id, " 家中 ")
        assert controller.currentViewName == "家中"
        assert controller.createView("周末住处")
        second_id = controller.currentViewId
        assert second_id != first_id and len(controller.views) == 2
        changed = controller.plan
        changed["floor"]["color"] = "#123456"
        changed["floor"]["regions"][0]["roomBinding"]["homeId"] = "home-b"
        assert controller.save(changed)
        assert controller.selectView(first_id)
        assert controller.plan["floor"]["color"] == "#7b90b9"
        assert controller.plan["floor"]["regions"][0]["roomBinding"]["homeId"] == "home-a"
        exposed = controller.views
        exposed.clear()
        assert len(controller.views) == 2
        assert controller.selectView(second_id)
        restarted = FloorPlanController(plan(), store=FloorPlanStore(store.path))
        assert restarted.currentViewId == second_id and restarted.plan == changed
        before = store.path.read_bytes()
        previous = (controller.views, controller.currentViewId, controller.plan)
        for operation in (lambda: controller.createView(" 家中 "),
                          lambda: controller.renameView(second_id, "家中"),
                          lambda: controller.selectView("missing"),
                          lambda: controller.deleteView("missing")):
            assert not operation()
            assert store.path.read_bytes() == before
            assert (controller.views, controller.currentViewId, controller.plan) == previous

        changes = []
        controller.planChanged.connect(lambda: changes.append("plan"))
        controller.viewsChanged.connect(lambda: changes.append("views"))
        controller.currentViewChanged.connect(lambda: changes.append("current"))
        for operation in (lambda: controller.selectView(first_id),
                          lambda: controller.createView("新视图"),
                          lambda: controller.renameView(second_id, "新名字"),
                          lambda: controller.deleteView(second_id),
                          lambda: controller.save(plan("#ffffff"))):
            with patch.object(floor_plan_store.os, "replace", side_effect=PermissionError("injected")):
                assert not operation()
            assert (controller.views, controller.currentViewId, controller.plan) == previous
            assert not changes, "Failed write emitted a committed-state notification"
            assert store.path.read_bytes() == before
            assert not list(store.path.parent.glob(".plan.json.*.tmp"))
        with patch.object(floor_plan_store.os, "fsync", side_effect=OSError("flush failed")):
            assert not controller.createView("新视图")
        assert not list(store.path.parent.glob(".plan.json.*.tmp")), "Failed flush leaked a temporary file"
        assert store.path.read_bytes() == before

        assert controller.deleteView(second_id) and controller.currentViewId == first_id
        assert controller.deleteView(first_id)
        assert not controller.hasSavedPlan and controller.plan == validate_plan(plan())
        assert store.load_library() == {"activeViewId": "", "views": []}
        restarted = FloorPlanController(plan(), store=FloorPlanStore(store.path))
        assert not restarted.hasSavedPlan and restarted.plan == controller.plan
        assert restarted.save(plan("#abcdef")), "Saving after deleting the last view failed"
        assert restarted.hasSavedPlan


def check_conflicts_limits_and_validation_cache():
    with tempfile.TemporaryDirectory(prefix="mihome-view-conflict-") as temporary:
        path = Path(temporary) / "plan.json"
        first = FloorPlanController(plan(), store=FloorPlanStore(path))
        assert first.save(plan())
        stale = FloorPlanController(plan(), store=FloorPlanStore(path))
        assert first.renameView(first.currentViewId, "最新名字")
        original = path.read_bytes()
        assert not stale.createView("过期复制")
        assert "其他操作修改" in stale.status and path.read_bytes() == original
        assert not stale.save(plan("#ffffff"))
        assert stale.reload() and stale.currentViewName == "最新名字"
        for index in range(MAX_VIEWS - 1):
            assert first.createView(f"视图 {index}")
        assert not first.createView("超出上限") and len(first.views) == MAX_VIEWS
        # Warm normalized snapshots, then metadata changes must avoid all exact
        # polygon/collision work; returning cached plans must still be detached.
        first._store.load_library()
        with patch.object(floor_plan_store, "validate_plan", side_effect=AssertionError("cache miss")):
            assert first.selectView("default")
            assert first.renameView("default", "重命名")
        assert first.deleteView(first.views[-1]["id"])
        assert first.currentViewId == "default", "Deleting a background view changed selection"


def evaluate(obj, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return value.toVariant() if hasattr(value, "toVariant") else value


def find_visual(root, name):
    if root.objectName() == name:
        return root
    for item in root.childItems():
        found = find_visual(item, name)
        if found is not None:
            return found
    return None


def click(window, name):
    item = find_visual(window.contentItem(), name)
    # The first native GPU frame may start the panel's fade after the initial
    # wait. Observe readiness rather than depending on a fixed startup delay.
    for _ in range(100):
        if item is not None and item.isVisible() and item.isEnabled():
            break
        QTest.qWait(30)
        item = find_visual(window.contentItem(), name)
    if os.environ.get("MIHOME_VIEW_NATIVE") == "1" and (item is None or not item.isVisible()):
        shot = ROOT / ".shots" / "view-management-diagnostic.png"
        shot.parent.mkdir(exist_ok=True)
        window.grabWindow().save(str(shot))
    assert item is not None and item.isVisible() and item.isEnabled(), (
        name, "missing" if item is None else (item.isVisible(), item.isEnabled(),
                                               item.width(), item.height()),
        window.property("utilitiesOpen"), window.property("utilityPage"))
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(round(point.x()), round(point.y())))
    app.processEvents()


def capture_native(window, filename):
    if os.environ.get("MIHOME_VIEW_NATIVE") == "1":
        QTest.qWait(200)
        shot = ROOT / ".shots" / filename
        shot.parent.mkdir(exist_ok=True)
        assert window.grabWindow().save(str(shot))


def check_production_ui():
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    vm = AppVM(service=SimpleNamespace(), jobs=FakeJobs(), web_jobs=FakeJobs())
    vm._set_state(STATE_READY, "")
    controller = FloorPlanController(plan(), parent=engine, store=FloorPlanStore(
        Path(os.environ["MIHOME_DATA_DIR"]) / "view-ui.json"))
    theme, board, assets = ThemeBridge(), BoardController(engine, vm, engine), AssetCatalog(engine)
    for name, obj in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                      ("FloorPlanStore", controller), ("BoardController", board), ("SceneAssets", assets)):
        engine.rootContext().setContextProperty(name, obj)
    engine.load(QUrl.fromLocalFile(str(ROOT / "app/qml/app/main.qml")))
    assert len(engine.rootObjects()) == 1, warnings
    window = engine.rootObjects()[0]
    if os.environ.get("MIHOME_VIEW_NATIVE") == "1":
        assert QTest.qWaitForWindowExposed(window, 5000)
    evaluate(window, "requestPlanAction('manage', ''); true")
    for _ in range(250):
        QTest.qWait(20)
        if not window.property("sceneLoading"):
            break
    assert controller.save(plan())
    first_id = controller.currentViewId
    click(window, "createFloorPlanViewButton")
    dialog = evaluate(window, "viewDialog")
    assert dialog.property("visible")
    name_input = find_visual(window.contentItem(), "floorPlanViewNameInput")
    assert name_input is not None
    name_input.setProperty("text", "周末住处")
    click(window, "confirmFloorPlanViewButton")
    assert len(controller.views) == 2 and controller.currentViewName == "周末住处"
    second_id = controller.currentViewId
    assert controller.save(plan("#123456"))
    selector = find_visual(window.contentItem(), "floorPlanViewSelector")
    selector.setProperty("currentIndex", 0)
    selector.activated.emit(0)
    app.processEvents()
    assert controller.currentViewId == first_id
    assert window.property("currentFloorPlan")["floor"]["color"] == "#7b90b9"
    scene = evaluate(window, "floorPlanLoader.item")
    assert scene.property("floorPlan") == controller.plan
    with patch.object(floor_plan_store.os, "replace", side_effect=OSError("injected switch failure")):
        selector.setProperty("currentIndex", 1)
        selector.activated.emit(1)
    assert selector.property("currentIndex") == 0
    assert controller.currentViewId == first_id and scene.property("floorPlan") == controller.plan

    click(window, "renameFloorPlanViewButton")
    name_input.setProperty("text", "周末住处")
    click(window, "confirmFloorPlanViewButton")
    assert dialog.property("visible") and "已存在" in dialog.property("errorText")
    name_input.setProperty("text", "家中 · 一层")
    click(window, "confirmFloorPlanViewButton")
    assert controller.currentViewName == "家中 · 一层"
    # Renaming must preserve transient camera framing; changing view resets it.
    scene.setProperty("zoom", 1.7)
    assert controller.renameView(first_id, "家中 · 一层（新）")
    assert scene.property("zoom") == 1.7

    # Dirty editor: cancellation and failed save both keep its exact draft.
    window.setProperty("floorPlanEditorOpen", True)
    app.processEvents()
    editor = evaluate(window, "floorPlanEditorLoader.item")
    assert not evaluate(editor, "hasUnsavedChanges()")
    evaluate(editor, "snapshot(); let next = clonePlan(draft); next.floor.color = '#ffffff'; "
                     "finishEdit(next); undo(); true")
    assert not evaluate(editor, "hasUnsavedChanges()"), "Undo to the saved snapshot stayed dirty"
    editor.setProperty("draft", plan("#abcdef"))
    assert evaluate(editor, "hasUnsavedChanges()")
    # Native close events must respect the same guard as the explicit exit.
    quit_events = []
    engine.quit.connect(lambda: quit_events.append(True))
    assert not window.close()
    assert not quit_events and window.isVisible()
    guard = evaluate(window, "draftDialog")
    assert guard.property("visible")
    click(window, "cancelFloorPlanDraftButton")
    click(window, "manageEditorViewsButton")
    guard = evaluate(window, "draftDialog")
    assert guard.property("visible")
    capture_native(window, "view-management-draft-dialog.png")
    click(window, "cancelFloorPlanDraftButton")
    assert window.property("floorPlanEditorOpen")
    assert editor.property("draft")["floor"]["color"] == "#abcdef"
    evaluate(window, "requestPlanAction('manage', ''); true")
    with patch.object(floor_plan_store.os, "replace", side_effect=OSError("injected draft failure")):
        click(window, "saveFloorPlanDraftButton")
    assert guard.property("visible") and "失败" in guard.property("errorText")
    assert window.property("floorPlanEditorOpen") and evaluate(editor, "hasUnsavedChanges()")
    click(window, "saveFloorPlanDraftButton")
    assert not window.property("floorPlanEditorOpen")
    assert controller.plan["floor"]["color"] == "#abcdef"
    assert window.property("currentFloorPlan") == controller.plan

    window.setProperty("floorPlanEditorOpen", True)
    app.processEvents()
    editor = evaluate(window, "floorPlanEditorLoader.item")
    editor.setProperty("draft", plan("#ffffff"))
    evaluate(window, "requestPlanAction('switch', '" + second_id + "'); true")
    click(window, "discardFloorPlanDraftButton")
    assert controller.currentViewId == second_id and not window.property("floorPlanEditorOpen")
    assert controller.plan["floor"]["color"] == "#123456"
    assert window.property("currentFloorPlan") == controller.plan
    assert scene.property("zoom") == 1

    # Delete requires confirmation; both cancel and write failure preserve state.
    click(window, "deleteFloorPlanViewButton")
    capture_native(window, "view-management-delete-dialog.png")
    click(window, "cancelFloorPlanViewButton")
    assert len(controller.views) == 2
    click(window, "deleteFloorPlanViewButton")
    with patch.object(floor_plan_store.os, "replace", side_effect=OSError("injected delete failure")):
        click(window, "confirmFloorPlanViewButton")
    assert dialog.property("visible") and len(controller.views) == 2
    click(window, "confirmFloorPlanViewButton")
    assert len(controller.views) == 1 and controller.currentViewId == first_id
    click(window, "deleteFloorPlanViewButton")
    click(window, "confirmFloorPlanViewButton")
    assert not controller.hasSavedPlan
    assert controller._store.load_library() == {"activeViewId": "", "views": []}

    # Save a fresh pair to show the actual production controls at both sizes.
    assert controller.save(plan()) and controller.createView("周末住处")
    assert controller.renameView("default", "家中 · 一层")
    assert controller.selectView("default")

    # A save rejected because another window changed the file used to leave
    # only "discard": reload dropped the draft and Save As copied the saved
    # view. The guard now offers Save As for the draft itself.
    window.setProperty("floorPlanEditorOpen", True)
    app.processEvents()
    editor = evaluate(window, "floorPlanEditorLoader.item")
    editor.setProperty("draft", plan("#00aa88"))
    other_window = FloorPlanController(plan(), store=FloorPlanStore(controller._store.path))
    assert other_window.renameView("default", "另一个窗口改的名字")
    evaluate(window, "requestPlanAction('manage', ''); true")
    guard = evaluate(window, "draftDialog")
    click(window, "saveFloorPlanDraftButton")
    assert guard.property("visible") and "其他操作修改" in guard.property("errorText")
    click(window, "saveAsFloorPlanDraftButton")
    assert not guard.property("visible") and dialog.property("visible")
    name_input.setProperty("text", "保留的草稿")
    click(window, "confirmFloorPlanViewButton")
    assert not dialog.property("visible") and not window.property("floorPlanEditorOpen")
    assert [view["name"] for view in controller.views] == ["另一个窗口改的名字", "周末住处", "保留的草稿"]
    assert controller.currentViewName == "保留的草稿"
    assert controller.plan["floor"]["color"] == "#00aa88", "Save As copied the saved view, not the draft"
    assert controller.selectView("default")
    if os.environ.get("MIHOME_VIEW_NATIVE") == "1":
        QTest.qWait(2800)  # Let the actual success toast finish its lifecycle.
        for width, height, filename in ((1400, 920, "view-management-native.png"),
                                         (960, 630, "view-management-compact.png")):
            window.resize(width, height)
            QTest.qWait(400)
            capture_native(window, filename)
    assert not warnings, warnings
    window.setVisible(False)
    board.shutdown()
    vm.shutdown()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


for check in (check_legacy_and_schema, check_controller_lifecycle_and_failures,
              check_conflicts_limits_and_validation_cache, check_production_ui):
    check()
    print(check.__name__, "PASS", flush=True)
print("FLOOR PLAN VIEWS PASS: migration, atomic library, draft guards and production controls")
