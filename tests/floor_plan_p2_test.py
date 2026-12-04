# SPDX-License-Identifier: GPL-3.0-or-later
"""户型编辑器 P2 回归（全部离线、临时数据）。

- 门窗：按住边缘拖动保持抓取偏移，不跳到光标；不足系统拖动距离的抖动不改图、不记撤销。
- 家具：贴墙家具在自身范围内点得中；墙体容差随缩放保持屏幕像素一致。
- 自由墙楼层：凸包外轮廓不画成地板，也不再显示可拖的边界手柄。
- 3D：未闭合墙稿不叠「尚未设计」提示；旋转中心取实际内容而不是楼层 w/d。
- 视图：草稿另存为新视图复制草稿本身，文件被其他窗口改过也能保留草稿。
- 独立原型编辑器：「退出」遇到未保存草稿先询问。
"""

from __future__ import annotations

import copy
import os
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
os.environ.setdefault("QSG_RENDER_LOOP", "basic")

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from app.core.floor_plan_store import FloorPlanStore, validate_plan
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types

ROOT = Path(__file__).resolve().parents[1]
register_scene_types()
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
TEMP = Path(tempfile.mkdtemp(prefix="mihome-floor-p2-"))

RECT = [{"x": 0, "z": 0}, {"x": 6, "z": 0}, {"x": 6, "z": 5}, {"x": 0, "z": 5}]
PLAN = validate_plan({
    "wallHeight": 2.6,
    "wallThickness": 0.12,
    "floor": {"w": 6, "d": 5, "color": "#d7deeb", "outline": RECT,
              "regions": [{"id": "living", "name": "客厅", "color": "#e8e1d8", "outline": RECT}]},
    "walls": [
        {"x1": 0, "z1": 0, "x2": 6, "z2": 0, "kind": "exterior",
         "openings": [{"type": "door", "at": 0.5, "w": 0.9, "h": 2.0}]},
        {"x1": 6, "z1": 0, "x2": 6, "z2": 5, "kind": "exterior", "openings": []},
        {"x1": 6, "z1": 5, "x2": 0, "z2": 5, "kind": "exterior", "openings": []},
        {"x1": 0, "z1": 5, "x2": 0, "z2": 0, "kind": "exterior", "openings": []},
    ],
    # Back edge 1 cm from the wall surface (wall line at z = 5, half thickness 0.06).
    "furniture": [{"type": "wardrobe", "cx": 3, "cz": 4.63, "w": 1.2, "d": 0.6, "h": 2.0,
                   "rot": 0, "color": "#c8bfb4"}],
})


def plan_value(value):
    return value.toVariant() if hasattr(value, "toVariant") else value


def find(parent, name):
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        found = find(child, name)
        if found is not None:
            return found
    return None


# ---------------------------------------------------------------- editor
engine = QQmlEngine()
warnings: list[str] = []
engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
controller = FloorPlanController(PLAN, store=FloorPlanStore(TEMP / "editor.json"))
engine.rootContext().setContextProperty("FloorPlanStore", controller)
component = QQmlComponent(engine, QUrl.fromLocalFile(str(ROOT / "app/qml/scene/FloorPlanEditor.qml")))
assert component.isReady(), [error.toString() for error in component.errors()]
editor = component.createWithInitialProperties({"width": 1280, "height": 820, "floorPlan": PLAN,
                                                "planValidator": controller})
assert isinstance(editor, QQuickItem), [error.toString() for error in component.errors()]
window = QQuickWindow()
window.resize(1280, 820)
editor.setParentItem(window.contentItem())
window.show()
QTest.qWait(260)
edits: list = []
editor.planEdited.connect(edits.append)


def evaluate(expression):
    script = QQmlExpression(QQmlEngine.contextForObject(editor), editor, expression)
    value, undefined = script.evaluate()
    assert not script.hasError(), script.error().toString()
    assert not undefined, expression
    return plan_value(value)


def current():
    return plan_value(editor.property("draft"))


def screen(x, z):
    return QPoint(round(evaluate(f"planCanvasLeft + (planWidth - {x}) * pixelsPerMetre")),
                  round(evaluate(f"planCanvasTop + (planDepth - {z}) * pixelsPerMetre")))


def gesture(start, end, delay=120):
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(window, end, delay)
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
    app.processEvents()


def door():
    return next(o for w in current()["walls"] for o in w.get("openings", []) if o["type"] == "door")


def test_wall_adjacent_furniture_and_zoomed_hit_tolerance():
    evaluate("setTool('select'), true")
    # 7.5 cm from the wall line, inside the wardrobe: the 0.18 m wall band used
    # to win, so a piece against a wall could only be picked by its far half.
    assert evaluate("chooseAt(3, 4.925)") == "furniture"
    assert evaluate("chooseAt(3, 5.0)") == "wall"
    assert evaluate("chooseAt(3, 4.925, true)") == "wall", "Door/window placement must still prefer walls"
    base_zoom = editor.property("zoom")
    try:
        # Zoomed in (400 px/m) the band shrinks to the drawn wall plus 2 cm,
        # like the 14 px handles; 0.12 m from the wall is the room itself.
        editor.setProperty("zoom", 400 / evaluate("baseScale"))
        assert evaluate("chooseAt(1.5, 0.12)") == "room"
        editor.setProperty("zoom", 60 / evaluate("baseScale"))
        assert evaluate("chooseAt(1.5, 0.12)") == "wall", "Zoomed out, walls must keep the 0.18 m band"
    finally:
        editor.setProperty("zoom", base_zoom)
        app.processEvents()


def test_opening_drag_keeps_grab_offset_and_ignores_jitter():
    evaluate("setTool('select'), true")
    centre = door()["at"] * 6
    edge = screen(centre + 0.45 - 0.08, 0)
    before, undo_count, edit_count = current(), evaluate("undoStack.length"), len(edits)
    gesture(edge, edge + QPoint(1, 0), 30)
    assert current() == before, "A click with 1 px of jitter moved the door"
    assert evaluate("undoStack.length") == undo_count and len(edits) == edit_count, \
        "A click on a door added undo history or marked the draft as edited"
    gesture(edge, screen(centre + 0.45 - 0.08 + 0.5, 0))
    moved = door()["at"] * 6
    assert abs(moved - (centre + 0.5)) < 0.03, f"The door jumped to the cursor: {centre} -> {moved}"
    assert evaluate("undoStack.length") == undo_count + 1
    assert evaluate("undo()") and abs(door()["at"] * 6 - centre) < 1e-9


def test_free_wall_outline_is_not_floor_or_editable():
    blank = {"wallHeight": 2.6, "wallThickness": 0.12,
             "floor": {"w": 10, "d": 10, "color": "#d7deeb", "outline": [], "regions": [],
                       "wallLayout": True},
             "walls": [], "furniture": []}
    editor.loadPlan(validate_plan(blank))
    app.processEvents()
    try:
        check_free_wall_outline()
    finally:
        evaluate("setTool('select'), true")
        editor.loadPlan(PLAN)
        app.processEvents()


def check_free_wall_outline():
    for x1, z1, x2, z2 in ((1, 1, 5, 1), (5, 1, 5, 3), (5, 3, 3, 3), (3, 3, 3, 5),
                           (3, 5, 1, 5), (1, 5, 1, 1)):
        assert evaluate(f"addDivider({x1}, {z1}, {x2}, {z2}, false, true)"), evaluate("notice")
    plan = current()
    assert plan["floor"]["wallLayout"] and len(plan["floor"]["regions"]) == 1
    hull = plan["floor"]["outline"]
    assert {"x": 5, "z": 3} in hull and {"x": 3, "z": 5} in hull, hull
    evaluate("setTool('geometry'), true")
    assert evaluate("findOutlineVertexAt(5, 1)") == -1, "The derived hull still has boundary handles"
    window.requestUpdate()
    QTest.qWait(120)
    image = window.grabWindow()

    def pixel(x, z):
        point = screen(x, z)
        return image.pixelColor(point.x(), point.y()).rgba()

    # Inside the hull but outside the L-shaped room vs. outside the hull.
    assert pixel(3.57, 3.57) == pixel(4.57, 4.57), "The L-shaped notch is painted as floor"
    assert pixel(2.07, 2.07) != pixel(4.57, 4.57), "The closed room itself is no longer painted"


# ---------------------------------------------------------------- 3D
scene_component = QQmlComponent(engine, QUrl.fromLocalFile(str(ROOT / "app/qml/prototype/FloorPlan3D.qml")))


def scene_for(plan):
    assert scene_component.isReady(), [error.toString() for error in scene_component.errors()]
    scene = scene_component.createWithInitialProperties({"width": 1200, "height": 800, "floorPlan": plan})
    assert isinstance(scene, QQuickItem), [error.toString() for error in scene_component.errors()]
    app.processEvents()
    return scene


def dispose(scene):
    scene.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_3d_hint_and_orbit_centre_follow_drawn_content():
    open_walls = {"wallHeight": 2.6, "wallThickness": 0.12,
                  "floor": {"w": 10, "d": 10, "color": "#d7deeb", "outline": [], "regions": [],
                            "wallLayout": True},
                  "walls": [{"x1": 6, "z1": 6, "x2": 9, "z2": 6, "kind": "solid", "color": "#dedbd6", "openings": []},
                            {"x1": 9, "z1": 6, "x2": 9, "z2": 8, "kind": "solid", "color": "#dedbd6", "openings": []}],
                  "furniture": []}
    scene = scene_for(open_walls)
    hint = find(scene, "emptyFloorHint")
    assert hint is not None and not hint.property("visible"), \
        "The 'not designed yet' hint covers an open wall draft"
    centre = scene.property("sceneCenter")
    assert (round(centre.x()), round(centre.z())) == (750, 700), (centre.x(), centre.z())
    dispose(scene)

    empty = copy.deepcopy(open_walls)
    empty["walls"] = []
    scene = scene_for(empty)
    assert find(scene, "emptyFloorHint").property("visible"), "A blank floor lost its hint"
    centre = scene.property("sceneCenter")
    assert (round(centre.x()), round(centre.z())) == (500, 500)
    dispose(scene)

    corner = [{"x": 6, "z": 6}, {"x": 9, "z": 6}, {"x": 9, "z": 9}, {"x": 6, "z": 9}]
    small = {"wallHeight": 2.6, "wallThickness": 0.12,
             "floor": {"w": 10, "d": 10, "color": "#d7deeb", "outline": corner,
                       "regions": [{"id": "r", "color": "#e8e1d8", "outline": corner}]},
             "walls": [], "furniture": []}
    scene = scene_for(small)
    centre = scene.property("sceneCenter")
    assert (round(centre.x()), round(centre.z())) == (750, 750), \
        "The camera orbits the 10 x 10 floor instead of the small home in its corner"
    dispose(scene)


# ---------------------------------------------------------------- views
def test_save_as_keeps_the_draft_after_an_external_change():
    path = TEMP / "views.json"
    window_a = FloorPlanController(PLAN, store=FloorPlanStore(path))
    assert window_a.save(PLAN)
    window_b = FloorPlanController(PLAN, store=FloorPlanStore(path))
    assert window_a.renameView("default", "别处改过的名字")
    draft = copy.deepcopy(PLAN)
    draft["floor"]["color"] = "#abcdef"
    assert not window_b.save(draft) and "其他操作修改" in window_b.status
    assert window_b.createViewFromPlan("保留的草稿", draft), window_b.status
    library = FloorPlanStore(path).load_library()
    assert [view["name"] for view in library["views"]] == ["别处改过的名字", "保留的草稿"], \
        "Save As overwrote the other window's change"
    assert library["views"][1]["plan"]["floor"]["color"] == "#abcdef", "Save As copied the saved plan"
    assert window_b.currentViewName == "保留的草稿" and window_b.plan["floor"]["color"] == "#abcdef"
    original = path.read_bytes()
    broken = copy.deepcopy(draft)
    broken["furniture"][0]["type"] = "spaceship"
    assert not window_b.createViewFromPlan("坏草稿", broken)
    assert path.read_bytes() == original and len(window_b.views) == 2


def test_prototype_exit_asks_before_dropping_a_draft():
    proto = QQmlApplicationEngine()
    proto_warnings: list[str] = []
    proto.warnings.connect(lambda errors: proto_warnings.extend(error.toString() for error in errors))
    store = FloorPlanController(parent=proto, store=FloorPlanStore(TEMP / "prototype.json"))
    proto.rootContext().setContextProperty("SceneAssets", AssetCatalog(proto))
    proto.rootContext().setContextProperty("FloorPlanStore", store)
    proto.setInitialProperties({"editorOpen": True})
    proto.load(QUrl.fromLocalFile(str(ROOT / "app/qml/prototype/main.qml")))
    assert len(proto.rootObjects()) == 1, proto_warnings
    win = proto.rootObjects()[0]
    QTest.qWait(200)

    def press(name):
        item = None
        for _ in range(20):
            item = find(win.contentItem(), name)
            if item is not None and item.isVisible():
                break
            QTest.qWait(20)
        assert item is not None and item.isVisible(), name
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, point)
        app.processEvents()
        QTest.qWait(30)

    def dirty_editor(color):
        item = find(win.contentItem(), "floorPlanEditor")
        assert item is not None
        draft = plan_value(item.property("draft"))
        draft["floor"]["color"] = color
        item.setProperty("draft", draft)
        return item

    dirty_editor("#123456")
    press("closeEditorButton")
    assert win.property("editorOpen"), "Exit dropped an unsaved draft without asking"
    press("prototypeCancelLeaveButton")
    assert win.property("editorOpen")
    assert plan_value(find(win.contentItem(), "floorPlanEditor").property("draft"))["floor"]["color"] == "#123456"
    press("closeEditorButton")
    press("prototypeSaveDraftButton")
    assert not win.property("editorOpen") and store.plan["floor"]["color"] == "#123456"

    win.setProperty("editorOpen", True)
    QTest.qWait(100)
    dirty_editor("#654321")
    press("closeEditorButton")
    press("prototypeDiscardDraftButton")
    assert not win.property("editorOpen") and store.plan["floor"]["color"] == "#123456"
    # A clean editor still exits at once.
    win.setProperty("editorOpen", True)
    QTest.qWait(100)
    press("closeEditorButton")
    assert not win.property("editorOpen")
    assert not proto_warnings, proto_warnings
    win.setVisible(False)
    proto.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


TESTS = [
    test_wall_adjacent_furniture_and_zoomed_hit_tolerance,
    test_opening_drag_keeps_grab_offset_and_ignores_jitter,
    test_free_wall_outline_is_not_floor_or_editable,
    test_3d_hint_and_orbit_centre_follow_drawn_content,
    test_save_as_keeps_the_draft_after_an_external_change,
    test_prototype_exit_asks_before_dropping_a_draft,
]

if __name__ == "__main__":
    for test in TESTS:
        test()
        print("PASS", test.__name__, flush=True)
    assert not warnings, warnings
    print("FLOOR PLAN P2 PASS")
