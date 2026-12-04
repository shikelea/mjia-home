# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the 2D plan editor against the renderer's injected-plan contract."""

from __future__ import annotations

import os
import json
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
os.environ.setdefault("QSG_RENDER_LOOP", "basic")

from tests._isolate import isolate

isolate()

from app.core.floor_plan_store import FloorPlanError, validate_plan

from PySide6.QtCore import (
    QCoreApplication, QEvent, QObject, QPoint, QPointF, Property, Qt, QUrl, Slot,
)
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import FloorGeometry, register_scene_types

register_scene_types()

app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
engine = QQmlEngine()
warnings: list[str] = []
engine.warnings.connect(
    lambda errors: warnings.extend(error.toString() for error in errors))
path = Path(__file__).resolve().parents[1] / "app/qml/scene/FloorPlanEditor.qml"

plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 6.65,
        "d": 10.0,
        "color": "#7b90b9",
        "outline": [{"x": 1.12, "z": 0}, {"x": 4.42, "z": 0},
                    {"x": 4.42, "z": 1.45}, {"x": 6.65, "z": 1.45},
                    {"x": 6.65, "z": 9.20}, {"x": 4.42, "z": 9.20},
                    {"x": 4.42, "z": 10}, {"x": 1.12, "z": 10},
                    {"x": 1.12, "z": 7.4}, {"x": 0, "z": 7.4},
                    {"x": 0, "z": 3}, {"x": 1.12, "z": 3}],
        "regions": [
            {"id": "main_bedroom", "color": "#ded5d1",
             "outline": [{"x": 1.12, "z": 0}, {"x": 4.42, "z": 0},
                         {"x": 4.42, "z": 3}, {"x": 3.3, "z": 3},
                         {"x": 1.12, "z": 3}]},
            {"id": "living_dining", "color": "#8194bc",
             "outline": [{"x": 4.42, "z": 1.45}, {"x": 6.65, "z": 1.45},
                         {"x": 6.65, "z": 9.2}, {"x": 4.42, "z": 9.2},
                         {"x": 4.42, "z": 10}, {"x": 3.3, "z": 10},
                         {"x": 3.3, "z": 3}, {"x": 4.42, "z": 3}]},
        ],
    },
    "walls": [
        {"x1": 1.12, "z1": 0, "x2": 4.42, "z2": 0,
         "kind": "exterior", "openings": []},
        {"x1": 3.3, "z1": 3, "x2": 4.42, "z2": 3,
         "kind": "interior", "openings": [{"type": "door", "at": 0.5,
                                               "w": 0.76, "h": 1.69}]},
        {"x1": 4.42, "z1": 1.45, "x2": 6.65, "z2": 1.45,
         "kind": "exterior", "openings": [{"type": "window", "at": 0.58,
                                                 "w": 1.32, "h": 1.22,
                                                 "sill": 0.50}]},
    ],
    "furniture": [
        {"type": "bed", "cx": 2.15, "cz": 1.05, "w": 1.7,
         "d": 2.0, "h": 0.64, "rot": 90, "color": "#b7b0b6"},
        {"type": "sofa", "cx": 6.14, "cz": 4.93, "w": 2.42,
         "d": 0.91, "h": 0.83, "rot": -90, "color": "#a2aec5"},
    ],
}

# Load the exact plan supplied to FloorPlan3D rather than a simplified test
# rectangle, so the smoke also verifies the stepped perimeter and real openings.
plan_loader = QQmlComponent(engine)
plan_loader.setData(
    b'import QtQuick\nimport "data/FloorPlan.js" as FloorPlan\n'
    b'Item { property var value: FloorPlan.plan }',
    QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]
                           / "app/qml/prototype/main.qml")))
assert plan_loader.isReady(), [error.toString() for error in plan_loader.errors()]
plan_object = plan_loader.create()
assert plan_object is not None, [error.toString() for error in plan_loader.errors()]
plan_value = plan_object.property("value")
assert hasattr(plan_value, "toVariant"), f"Unexpected plan value: {type(plan_value)}"
plan = plan_value.toVariant()
class CountingValidator(FloorPlanController):
    validation_calls = 0
    reject = False

    @Slot("QVariantMap", result=str)
    def validationError(self, plan):
        self.validation_calls += 1
        return "forced invalid commit" if self.reject else super().validationError(plan)


floor_plan_controller = CountingValidator(default_plan=plan)
engine.rootContext().setContextProperty("FloorPlanStore", floor_plan_controller)
component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
assert component.isReady(), [error.toString() for error in component.errors()]

editor = component.createWithInitialProperties({"width": 1280, "height": 820,
                                                "floorPlan": plan,
                                                "planValidator": floor_plan_controller})
assert isinstance(editor, QQuickItem), [error.toString() for error in component.errors()]
window = QQuickWindow()
window.resize(1280, 820)
window.setColor("#f3f2ef")
editor.setParentItem(window.contentItem())
editor.setWidth(window.width())
editor.setHeight(window.height())


def find_visual_item(parent: QQuickItem, object_name: str):
    if parent.objectName() == object_name:
        return parent
    for child in parent.childItems():
        found = find_visual_item(child, object_name)
        if found is not None:
            return found
    return None


window.show()
app.processEvents()
QTest.qWait(260)
window.requestUpdate()
QTest.qWait(120)
assert not warnings, warnings

canvas = editor.findChild(QQuickItem, "floorPlanCanvas")
assert canvas is not None, "A 2D plan canvas was not created"
assert canvas.width() > 500 and canvas.height() > 600, \
    f"Canvas did not fill the available workspace: {canvas.width()}x{canvas.height()}"
top_bar = editor.findChild(QQuickItem, "editorTopBar")
mode_switch = editor.findChild(QQuickItem, "editorModeSwitch")
generate_button = editor.findChild(QObject, "generate3DButton")
assert top_bar and top_bar.x() == 0 and top_bar.y() == 0 \
    and top_bar.width() == window.width() and top_bar.height() == 92, \
    "The editor's top action layer must span the full window at the reference height"
assert mode_switch and mode_switch.width() == 470 and mode_switch.height() == 50, \
    "The centered mode switch does not match the reference proportions"
assert generate_button and generate_button.property("tone") == "quiet", \
    "The generate action should remain a plain text action on the white header"
assert editor.findChild(QQuickItem, "structureToolButton"), \
    "The structure editing mode is missing"
assert editor.findChild(QQuickItem, "editBoundariesButton"), \
    "The boundary vertex editing tool is missing"
assert editor.findChild(QQuickItem, "furnitureToolButton"), \
    "The furniture editing mode is missing"
furniture_palette = editor.findChild(QObject, "furniturePaletteRepeater")
assert furniture_palette and furniture_palette.property("count") == 16, \
    "The complete 16-type scene furniture palette did not render"
editor.setProperty("editorMode", "furniture")
app.processEvents()
assert find_visual_item(editor, "furniture_sofa") is not None
assert find_visual_item(editor, "furniturePreviewLoader_sofa") is None, \
    "Palette switching must not synchronously create per-tile 3D renderers"
editor.setProperty("furnitureTab", "devices")
app.processEvents()
assert find_visual_item(editor, "appliance_fridge").isVisible()
editor.setProperty("furnitureTab", "furniture")
editor.setProperty("editorMode", "structure")
app.processEvents()

shot_path = Path(__file__).resolve().parents[1] / ".shots/floor-plan-editor.png"
default_image = window.grabWindow()
assert (default_image.pixelColor(2, 10).name().lower() != "#ffffff"
        and default_image.pixelColor(window.width() - 3, 10).name().lower() != "#ffffff"), \
    "The top action layer must not paint a white background across the window"
canvas_image = default_image.copy(226, 72,
                                  window.width() - 226 - 258,
                                  window.height() - 72)
sampled_colors = {
    canvas_image.pixelColor(x, y).rgba()
    for x in range(0, canvas_image.width(), 13)
    for y in range(0, canvas_image.height(), 13)
}
assert len(sampled_colors) > 12, \
    f"The floor plan drawing did not paint its grid and room shapes: {len(sampled_colors)} sampled colors"
shot_path.parent.mkdir(parents=True, exist_ok=True)
assert not default_image.isNull() and default_image.save(str(shot_path)), \
    f"Could not capture the default-plan editor: {shot_path}"

edit_events: list = []
save_events: list = []
generate_events: list = []
room_matches: list = []
editor.planEdited.connect(edit_events.append)
editor.saveRequested.connect(save_events.append)
editor.generateRequested.connect(generate_events.append)
editor.roomMatchRequested.connect(room_matches.append)


def evaluate(expression: str):
    script = QQmlExpression(QQmlEngine.contextForObject(editor), editor,
                            "editor." + expression)
    value, undefined = script.evaluate()
    assert not script.hasError(), script.error().toString()
    assert not undefined, f"Undefined expression: {expression}"
    return value


def current_plan() -> dict:
    result = editor.property("draft")
    if hasattr(result, "toVariant"):
        result = result.toVariant()
    assert isinstance(result, dict), f"Unexpected plan value: {type(result)}"
    return result


# The editor's view is flipped to match the official reference, while pointer
# coordinates still resolve to the canonical metric model used by the 3D view.
screen_to_plan_x = evaluate("canvasPoint(planCanvasLeft + (planWidth - 5.5) * pixelsPerMetre, "
                            "planCanvasTop + (planDepth - 2.1) * pixelsPerMetre).x")
screen_to_plan_z = evaluate("canvasPoint(planCanvasLeft + (planWidth - 5.5) * pixelsPerMetre, "
                            "planCanvasTop + (planDepth - 2.1) * pixelsPerMetre).z")
assert abs(float(screen_to_plan_x) - 5.5) < 0.051
assert abs(float(screen_to_plan_z) - 2.1) < 0.051
assert evaluate("chooseAt(3.1, 1.05)") == "furniture", \
    "The visible long axis of the rotated bed was not selectable"
assert evaluate("chooseAt(2.15, 2.0)") != "furniture", \
    "Furniture hit testing still uses the unrotated footprint"
editor.setProperty("selectedFurniture", -1)

# Exercise the room-splitting tool through an actual canvas drag as well as
# the direct edit method below. The end points land on the same living-region
# boundaries and the narrow strip avoids the sample furniture layout.
def screen_point(x: float, z: float) -> QPoint:
    return QPoint(round(float(evaluate("planCanvasLeft"))
                        + (float(evaluate("planWidth")) - x)
                        * float(evaluate("pixelsPerMetre"))),
                  round(float(evaluate("planCanvasTop"))
                        + (float(evaluate("planDepth")) - z)
                        * float(evaluate("pixelsPerMetre"))))


shared_vertex_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [
            {"id": "left-room", "color": "#ded5d1", "outline": [
                {"x": 0, "z": 0}, {"x": 2, "z": 0}, {"x": 2, "z": 2},
                {"x": 2, "z": 4}, {"x": 0, "z": 4}]},
            {"id": "right-room", "color": "#8194bc", "outline": [
                {"x": 2, "z": 0}, {"x": 4, "z": 0}, {"x": 4, "z": 4},
                {"x": 2, "z": 4}, {"x": 2, "z": 2}]},
        ],
    },
    "walls": [
        {"x1": 0, "z1": 0, "x2": 4, "z2": 0, "kind": "exterior", "openings": []},
        {"x1": 4, "z1": 0, "x2": 4, "z2": 4, "kind": "exterior", "openings": []},
        {"x1": 4, "z1": 4, "x2": 0, "z2": 4, "kind": "exterior", "openings": []},
        {"x1": 0, "z1": 4, "x2": 0, "z2": 0, "kind": "exterior", "openings": []},
        {"x1": 2, "z1": 0, "x2": 2, "z2": 2, "kind": "interior",
         "openings": [{"type": "door", "at": 0.5, "w": 0.6, "h": 2.0}]},
        {"x1": 2, "z1": 2, "x2": 2, "z2": 4, "kind": "interior", "openings": []},
    ],
    "furniture": [],
}
validate_plan(shared_vertex_plan)
editor.loadPlan(shared_vertex_plan)
editor.setProperty("selectedRegion", 0)
boundary_button = editor.findChild(QQuickItem, "editBoundariesButton")
button_center = boundary_button.mapToScene(
    QPointF(boundary_button.width() / 2, boundary_button.height() / 2))
QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, button_center.toPoint())
assert editor.property("tool") == "geometry"
app.processEvents()
QTest.qWait(100)
window.requestUpdate()
QTest.qWait(60)
boundary_shot = window.grabWindow()
boundary_shot_path = Path(__file__).resolve().parents[1] / ".shots/floor-plan-boundary-edit.png"
assert not boundary_shot.isNull() and boundary_shot.save(str(boundary_shot_path)), \
    f"Could not capture the boundary editing handles: {boundary_shot_path}"
shared_vertex_start = screen_point(2, 2)
shared_vertex_end = screen_point(2.3, 2)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, shared_vertex_start)
QTest.mouseMove(window, shared_vertex_end, 120)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, shared_vertex_end)
app.processEvents()
edited_vertex_plan = current_plan()
assert abs(edited_vertex_plan["floor"]["regions"][0]["outline"][2]["x"] - 2.3) < 1e-7
assert abs(edited_vertex_plan["floor"]["regions"][1]["outline"][4]["x"] - 2.3) < 1e-7, \
    "Dragging a shared room node opened a gap between adjacent rooms"
assert abs(edited_vertex_plan["walls"][4]["x2"] - 2.3) < 1e-7 \
    and abs(edited_vertex_plan["walls"][5]["x1"] - 2.3) < 1e-7, \
    "Dragging a room node left its connected partition endpoints behind"
validate_plan(edited_vertex_plan)
assert evaluate("undo()") is True
assert validate_plan(current_plan()) == validate_plan(shared_vertex_plan)
assert evaluate("redo()") is True
assert current_plan() == edited_vertex_plan

invalid_shared_plan = json.loads(json.dumps(shared_vertex_plan))
invalid_shared_plan["floor"]["regions"][1]["outline"].pop()
validate_plan(invalid_shared_plan)
editor.loadPlan(invalid_shared_plan)
assert evaluate("moveGeometryVertex('region', 0, 2, 2.1, 2)") is False, \
    "A room boundary was allowed to overlap its unshared neighbouring region"
assert validate_plan(current_plan()) == validate_plan(invalid_shared_plan)

# A room edge may be a single long segment on one side and several segments on
# the other. Moving only the intermediate node would detach the floor region
# and its shared wall, so reject the incomplete topology edit.
asymmetric_shared_edge_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [
            {"id": "segmented-side", "color": "#ded5d1", "outline": [
                {"x": 0, "z": 0}, {"x": 2, "z": 0}, {"x": 2, "z": 2},
                {"x": 2, "z": 4}, {"x": 0, "z": 4}]},
            {"id": "long-edge-side", "color": "#8194bc", "outline": [
                {"x": 2, "z": 0}, {"x": 4, "z": 0},
                {"x": 4, "z": 4}, {"x": 2, "z": 4}]},
        ],
    },
    "walls": [{"x1": 2, "z1": 0, "x2": 2, "z2": 4,
               "kind": "interior", "openings": []}],
    "furniture": [],
}
validate_plan(asymmetric_shared_edge_plan)
editor.loadPlan(asymmetric_shared_edge_plan)
assert evaluate("moveGeometryVertex('region', 0, 2, 1.8, 2)") is False, \
    "Moving a segmented room node detached a neighbor with a long shared edge"
assert "邻区共用边" in str(evaluate("notice")), \
    "A blocked mismatched shared node did not explain why it could not move"
assert current_plan() == asymmetric_shared_edge_plan, \
    "Rejecting a mismatched shared node changed the floor plan"
assert validate_plan(current_plan()) == validate_plan(asymmetric_shared_edge_plan)

t_junction_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [
            {"id": "left-lower", "color": "#ded5d1", "outline": [
                {"x": 0, "z": 0}, {"x": 2, "z": 0},
                {"x": 2, "z": 2}, {"x": 0, "z": 2}]},
            {"id": "right-lower", "color": "#8194bc", "outline": [
                {"x": 2, "z": 0}, {"x": 4, "z": 0},
                {"x": 4, "z": 2}, {"x": 2, "z": 2}]},
            {"id": "upper", "color": "#c8d9e6", "outline": [
                {"x": 0, "z": 2}, {"x": 4, "z": 2},
                {"x": 4, "z": 4}, {"x": 0, "z": 4}]},
        ],
    },
    "walls": [
        {"x1": 0, "z1": 0, "x2": 4, "z2": 0, "kind": "exterior", "openings": []},
        {"x1": 4, "z1": 0, "x2": 4, "z2": 4, "kind": "exterior", "openings": []},
        {"x1": 4, "z1": 4, "x2": 0, "z2": 4, "kind": "exterior", "openings": []},
        {"x1": 0, "z1": 4, "x2": 0, "z2": 0, "kind": "exterior", "openings": []},
        {"x1": 2, "z1": 0, "x2": 2, "z2": 2, "kind": "interior", "openings": []},
        {"x1": 0, "z1": 2, "x2": 4, "z2": 2, "kind": "interior", "openings": []},
    ],
    "furniture": [],
}
validate_plan(t_junction_plan)
editor.loadPlan(t_junction_plan)
assert evaluate("moveGeometrySharedWall(4, 0.1, 0)") is False, \
    "A shared edge joined to a third room was allowed to move independently"
assert current_plan() == t_junction_plan

split_shared_edge_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 6, "d": 6, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 6, "z": 0},
                    {"x": 6, "z": 6}, {"x": 0, "z": 6}],
        "regions": [
            {"id": "left-long-edge", "color": "#ded5d1", "outline": [
                {"x": 1, "z": 1}, {"x": 3, "z": 1},
                {"x": 3, "z": 5}, {"x": 1, "z": 5}]},
            {"id": "right-split-edge", "color": "#8194bc", "outline": [
                {"x": 3, "z": 1}, {"x": 5, "z": 1},
                {"x": 5, "z": 5}, {"x": 3, "z": 5},
                {"x": 3, "z": 3}]},
        ],
    },
    "walls": [{"x1": 3, "z1": 2, "x2": 3, "z2": 4,
               "kind": "interior",
               "openings": [{"type": "door", "at": 0.4,
                             "w": 0.6, "h": 2.0}]}],
    "furniture": [],
}
validate_plan(split_shared_edge_plan)
editor.loadPlan(split_shared_edge_plan)
assert evaluate("findSharedWallAt(3, 3) !== null") is True, \
    "A wall covered by two differently segmented room boundaries was not recognized"
split_edge_start = screen_point(3, 3)
split_edge_end = screen_point(3.3, 3)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, split_edge_start)
QTest.mouseMove(window, split_edge_end, 120)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, split_edge_end)
app.processEvents()
split_edge_edited_plan = current_plan()
left_ring = split_edge_edited_plan["floor"]["regions"][0]["outline"]
right_ring = split_edge_edited_plan["floor"]["regions"][1]["outline"]
assert {"x": 3.3, "z": 2} in left_ring and {"x": 3.3, "z": 4} in left_ring, \
    "The edit did not insert the wall endpoints into the first room's longer edge"
assert {"x": 3.3, "z": 2} in right_ring and {"x": 3.3, "z": 4} in right_ring, \
    "The edit did not insert the wall endpoints into the split neighboring edge"
assert {"x": 3.3, "z": 3} in right_ring, \
    "The existing intermediate split vertex did not move with the shared wall"
assert split_edge_edited_plan["walls"][0]["x1"] == 3.3 \
    and split_edge_edited_plan["walls"][0]["x2"] == 3.3
assert split_edge_edited_plan["walls"][0]["openings"][0]["at"] == 0.4
validate_plan(split_edge_edited_plan)
assert evaluate("undo()") is True
assert validate_plan(current_plan()) == validate_plan(split_shared_edge_plan)
assert evaluate("redo()") is True
assert current_plan() == split_edge_edited_plan
assert evaluate("generate()") is True
generated_split_plan = generate_events[-1]
assert generated_split_plan == split_edge_edited_plan
scene_path = Path(__file__).resolve().parents[1] / "app/qml/prototype/FloorPlan3D.qml"
scene_component = QQmlComponent(engine, QUrl.fromLocalFile(str(scene_path)))
assert scene_component.isReady(), [error.toString() for error in scene_component.errors()]
split_scene = scene_component.createWithInitialProperties({
    "width": 1200, "height": 800, "floorPlan": generated_split_plan,
})
assert isinstance(split_scene, QQuickItem), \
    [error.toString() for error in scene_component.errors()]
app.processEvents()
assert len(split_scene.findChildren(FloorGeometry)) == 3, \
    "The 3D scene failed to mesh a room boundary with inserted shared-wall vertices"
split_scene_walls = [obj for obj in split_scene.findChildren(QObject)
                     if obj.metaObject().indexOfProperty("sortedOpenings") >= 0
                     and obj.metaObject().indexOfProperty("segments") >= 0]
assert len(split_scene_walls) == 1 and split_scene_walls[0].property("x1") == 3.3
assert split_scene_walls[0].property("sortedOpenings").toVariant()[0]["type"] == "door"
split_scene.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()

editor.loadPlan(shared_vertex_plan)
editor.setProperty("selectedRegion", 0)
outline_drag_start = screen_point(0, 0)
outline_drag_end = screen_point(0.4, 0.4)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, outline_drag_start)
QTest.mouseMove(window, outline_drag_end, 120)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, outline_drag_end)
app.processEvents()
perimeter_edit = current_plan()
assert perimeter_edit["floor"]["outline"][0] == {"x": 0.4, "z": 0.4}
assert perimeter_edit["floor"]["regions"][0]["outline"][0] == {"x": 0.4, "z": 0.4}
assert abs(perimeter_edit["floor"]["regions"][0]["outline"][1]["x"] - 2.2) < 1e-7
assert abs(perimeter_edit["floor"]["regions"][0]["outline"][1]["z"] - 0.2) < 1e-7
assert abs(perimeter_edit["floor"]["regions"][1]["outline"][0]["x"] - 2.2) < 1e-7
assert abs(perimeter_edit["floor"]["regions"][1]["outline"][0]["z"] - 0.2) < 1e-7, \
    "Moving a perimeter corner left adjacent room boundary nodes misaligned"
assert perimeter_edit["walls"][0]["x1"] == 0.4 \
    and perimeter_edit["walls"][3]["x2"] == 0.4, \
    "Moving an exterior vertex left its connected wall endpoints behind"
validate_plan(perimeter_edit)
assert evaluate("undo()") is True
assert validate_plan(current_plan()) == validate_plan(shared_vertex_plan)
assert evaluate("redo()") is True
assert current_plan() == perimeter_edit
editor.loadPlan(plan)
app.processEvents()

# Splitting a room through an existing wall would create intersecting wall
# geometry. Keep the plan unchanged so the user can retry another divider.
crossing_wall_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [{"id": "single-room", "color": "#ded5d1",
                     "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                                 {"x": 4, "z": 4}, {"x": 0, "z": 4}]}],
    },
    "walls": [{"x1": 2, "z1": 0, "x2": 2, "z2": 4,
               "kind": "interior", "openings": []}],
    "furniture": [],
}
validate_plan(crossing_wall_plan)
editor.loadPlan(crossing_wall_plan)
assert evaluate("addDivider(0, 2, 4, 2, true)") is False, \
    "The new-room tool allowed a divider to cross an existing wall"
assert "现有墙体交叉" in str(evaluate("notice")), \
    "A rejected room divider did not explain the wall conflict"
assert current_plan() == crossing_wall_plan, \
    "Rejecting a crossing divider changed the floor plan"
assert validate_plan(current_plan()) == validate_plan(crossing_wall_plan)
assert evaluate("addDivider(0, 2, 4, 2, false)") is False, \
    "The regular wall tool allowed a wall to cross an existing wall"
assert "现有墙体交叉" in str(evaluate("notice")), \
    "A rejected regular wall did not explain the wall conflict"
assert current_plan() == crossing_wall_plan, \
    "Rejecting a regular crossing wall changed the floor plan"

# Furniture placement, movement, rotation and canvas dragging must respect
# wall thickness as well as the outer perimeter.
furniture_wall_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [],
    },
    "walls": [{"x1": 2, "z1": 0.5, "x2": 2, "z2": 3.5,
               "kind": "interior", "openings": []}],
    "furniture": [],
}
validate_plan(furniture_wall_plan)
editor.loadPlan(furniture_wall_plan)
assert evaluate("placeFurniture('chair', 2, 2)") is False, \
    "Furniture was placed across an existing wall"
assert "不能与墙体重叠" in str(evaluate("notice"))
assert not current_plan()["furniture"]
assert evaluate("placeFurniture('chair', 1.6, 2)") is True
undo_before_wall_drag = int(evaluate("undoStack.length"))
assert evaluate("moveFurniture(0, 2, 2)") is False, \
    "Furniture was moved through an existing wall"
assert abs(current_plan()["furniture"][0]["cx"] - 1.6) < 1e-7
assert evaluate("adjustSelectedFurnitureDimension('w', 0.5)") is False, \
    "Furniture was resized through an existing wall"
assert abs(current_plan()["furniture"][0]["w"] - 0.46) < 1e-7
editor.setProperty("tool", "select")
wall_drag_start = screen_point(1.6, 2)
wall_drag_end = screen_point(2, 2)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, wall_drag_start)
QTest.mouseMove(window, wall_drag_end, 120)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, wall_drag_end)
app.processEvents()
assert abs(current_plan()["furniture"][0]["cx"] - 1.6) < 1e-7, \
    "Dragging furniture through a wall changed its position"
assert int(evaluate("undoStack.length")) == undo_before_wall_drag, \
    "Rejecting a wall-crossing furniture drag added an undo step"

rotating_wall_plan = json.loads(json.dumps(furniture_wall_plan))
rotating_wall_plan["furniture"] = [
    {"id": "rotating-sofa", "type": "sofa", "cx": 1.7, "cz": 2,
     "w": 0.3, "d": 1.2, "h": 0.82, "rot": 0, "color": "#a2aec5"}
]
validate_plan(rotating_wall_plan)
editor.loadPlan(rotating_wall_plan)
editor.setProperty("selectedFurniture", 0)
assert evaluate("rotateFurniture(90)") is False, \
    "Furniture rotation was allowed to turn its footprint into an existing wall"
assert current_plan() == rotating_wall_plan

# This segment clips the padded corner of a rotated sofa in a way the former
# 5 cm sample points all missed; exact collision testing must reject it.
grazing_furniture_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [],
    },
    "walls": [],
    "furniture": [{"id": "rotated-sofa", "type": "sofa", "cx": 3,
                   "cz": 3, "w": 0.8, "d": 0.8, "h": 0.82, "rot": 15,
                   "color": "#a2aec5"}],
}
validate_plan(grazing_furniture_plan)
editor.loadPlan(grazing_furniture_plan)
assert evaluate("addDivider(1.8, 3.3, 2.6, 2.6, false)") is False, \
    "The wall tool missed a short rotated-furniture corner graze"
assert not current_plan()["walls"]
assert "不能穿过家具" in str(evaluate("notice"))

# Resume with the reference plan for the remaining wall/opening workflows.
editor.loadPlan(plan)
app.processEvents()


editor.setProperty("tool", "roomDivider")
regions_before_drag = len(current_plan()["floor"]["regions"])
drag_start = screen_point(3.3, 8.9)
drag_end = screen_point(6.65, 8.9)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, drag_start)
QTest.mouseMove(window, drag_end, 120)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, drag_end)
app.processEvents()
assert len(current_plan()["floor"]["regions"]) == regions_before_drag + 1, \
    f"Dragging the new-room tool across one region did not split its outline: {evaluate('notice')}"
editor.loadPlan(plan)
app.processEvents()

# A room split cannot cut through existing furniture; failure leaves both room
# and wall collections untouched so the user can retry another line.
regions_before_invalid_split = len(current_plan()["floor"]["regions"])
walls_before_invalid_split = len(current_plan()["walls"])
assert evaluate("addDivider(3.3, 5.0, 6.65, 5.0, true)") is False
assert len(current_plan()["floor"]["regions"]) == regions_before_invalid_split
assert len(current_plan()["walls"]) == walls_before_invalid_split

# Add a partition in metric space and verify that it can contain a genuine opening.
initial_wall_count = len(current_plan()["walls"])
initial_furniture_count = len(current_plan()["furniture"])
assert evaluate("addDivider(4.42, 3.0, 4.42, 5.4) ") is True
assert len(current_plan()["walls"]) == initial_wall_count + 1
assert current_plan()["walls"][-1]["kind"] == "interior"
assert evaluate("addOpening('door')") is True
assert current_plan()["walls"][-1]["openings"][-1]["type"] == "door"
assert abs(current_plan()["walls"][-1]["openings"][-1]["w"] - 0.82) < 1e-9

# Undo/redo move the opening and wall together while preserving prior geometry.
assert evaluate("undo()") is True
assert not current_plan()["walls"][-1]["openings"]
assert evaluate("redo()") is True
assert current_plan()["walls"][-1]["openings"][-1]["type"] == "door"
assert evaluate("chooseAt(4.42, 4.2)") == "opening"
assert evaluate("cycleSelectedOpeningHinge()") is True
assert current_plan()["walls"][-1]["openings"][-1]["hinge"] == -1
assert evaluate("undo()") is True
assert "hinge" not in current_plan()["walls"][-1]["openings"][-1]
assert evaluate("redo()") is True
assert current_plan()["walls"][-1]["openings"][-1]["hinge"] == -1
assert evaluate("chooseAt(4.42, 4.2)") == "opening"

# A room divider must split one existing region as well as adding its wall.
# The resulting concave plan is passed through the same store contract used by
# save/3D generation, which catches self-crossing or overlapping split rings.
simple_split_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 0, "z": 4}],
        "regions": [{"id": "split-room", "name": "客厅", "color": "#ded5d1",
                     "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                                 {"x": 4, "z": 4}, {"x": 0, "z": 4}]}],
    },
    "walls": [],
    "furniture": [],
}
editor.loadPlan(simple_split_plan)
region_count = len(current_plan()["floor"]["regions"])
assert evaluate("addDivider(0, 2, 4, 2, true)") is True
assert len(current_plan()["floor"]["regions"]) == region_count + 1
assert current_plan()["floor"]["regions"][-1]["name"] == "新房间"
assert len(current_plan()["walls"]) == 1
assert len(current_plan()["walls"][-1]["openings"]) == 0
checked_split = validate_plan(current_plan())
assert len(checked_split["floor"]["regions"]) == region_count + 1

# Furniture placement and rotation must keep the complete rotated footprint in
# the concave outer perimeter, matching the store contract.
concave_furniture_plan = {
    "wallHeight": 2.15,
    "wallThickness": 0.08,
    "floor": {
        "w": 4, "d": 4, "color": "#d7deeb",
        "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                    {"x": 4, "z": 4}, {"x": 3, "z": 4},
                    {"x": 3, "z": 1}, {"x": 1, "z": 1},
                    {"x": 1, "z": 4}, {"x": 0, "z": 4}],
        "regions": [],
    },
    "walls": [],
    "furniture": [{"id": "rotating-sofa", "type": "sofa", "cx": 0.7,
                   "cz": 1.3, "w": 0.5, "d": 0.9, "h": 0.82, "rot": 0,
                   "color": "#a2aec5"}],
}
validate_plan(concave_furniture_plan)
editor.loadPlan(concave_furniture_plan)
assert evaluate("placeFurniture('chair', 2, 3)") is False, \
    "Furniture was placed in a concave notch outside the floor outline"
assert len(current_plan()["furniture"]) == 1
assert "占地超出户型外轮廓" in str(evaluate("notice"))
editor.setProperty("selectedFurniture", 0)
undo_count_before_invalid_rotation = int(evaluate("undoStack.length"))
assert evaluate("rotateFurniture(45)") is False, \
    "Furniture rotation moved part of its footprint into the floor notch"
assert current_plan() == concave_furniture_plan
assert int(evaluate("undoStack.length")) == undo_count_before_invalid_rotation, \
    "Rejecting furniture rotation added an undo entry"

editor.loadPlan(plan)
app.processEvents()

# Rebuild a split room on the reference plan for the opening interaction checks.
regions_before_opening_split = len(current_plan()["floor"]["regions"])
assert evaluate("addDivider(3.3, 3.6, 6.65, 3.6, true)") is True
assert len(current_plan()["floor"]["regions"]) == regions_before_opening_split + 1
validate_plan(current_plan())

# Click placement follows the wall projection. Individual openings can be
# selected, moved and resized, then deleted and restored through undo.
assert evaluate("addOpening('window', 5.2, 3.6)") is True
opening = current_plan()["walls"][-1]["openings"][-1]
assert abs(opening["at"] - ((5.2 - 3.3) / (6.65 - 3.3))) < 0.04
editor.setProperty("tool", "select")
opening_at_before_drag = opening["at"]
opening_drag_start = screen_point(5.2, 3.6)
opening_drag_end = screen_point(5.6, 3.6)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, opening_drag_start)
QTest.mouseMove(window, opening_drag_end, 120)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, opening_drag_end)
app.processEvents()
opening = current_plan()["walls"][-1]["openings"][-1]
assert opening["at"] > opening_at_before_drag, \
    "Dragging an opening did not move it along its wall"
dragged_opening_at = opening["at"]
assert evaluate("undo()") is True
assert abs(current_plan()["walls"][-1]["openings"][-1]["at"] - opening_at_before_drag) < 1e-7, \
    "Undo did not restore a dragged opening"
assert evaluate("redo()") is True
assert abs(current_plan()["walls"][-1]["openings"][-1]["at"] - dragged_opening_at) < 1e-7, \
    "Redo did not restore the dragged opening position"
assert evaluate("chooseAt(5.6, 3.6)") == "opening"
original_opening = current_plan()["walls"][-1]["openings"][-1]
assert evaluate("adjustSelectedOpening(0.1, 0.1)") is True
moved_opening = current_plan()["walls"][-1]["openings"][-1]
assert moved_opening["at"] > original_opening["at"]
assert moved_opening["w"] > original_opening["w"]
old_height = moved_opening["h"]
old_sill = moved_opening["sill"]
assert evaluate("adjustSelectedOpeningVertical(0.1, 0.1)") is True
vertical_opening = current_plan()["walls"][-1]["openings"][-1]
assert vertical_opening["h"] > old_height
assert vertical_opening["sill"] > old_sill
validate_plan(current_plan())
assert evaluate("removeSelection()") is True
assert not current_plan()["walls"][-1]["openings"]
assert evaluate("undo()") is True
assert current_plan()["walls"][-1]["openings"]
redo_count = int(evaluate("redoStack.length"))
assert evaluate("removeSelection()") is False
assert int(evaluate("redoStack.length")) == redo_count, \
    "An invalid delete discarded the redo history"

# Furniture uses the schema expected by FloorPlan3D and respects grid snap.
assert evaluate("placeFurniture('coffee_table', 4.93, 5.17)") is True
assert len(current_plan()["furniture"]) == initial_furniture_count + 1
placed = current_plan()["furniture"][-1]
assert placed["type"] == "coffee_table"
assert abs(placed["cx"] * 10 - round(placed["cx"] * 10)) < 1e-7
assert abs(placed["cz"] * 10 - round(placed["cz"] * 10)) < 1e-7
assert evaluate("rotateFurniture(15)") is True
assert abs(current_plan()["furniture"][-1]["rot"] - 15) < 1e-7
placed_width = current_plan()["furniture"][-1]["w"]
placed_depth = current_plan()["furniture"][-1]["d"]
placed_height = current_plan()["furniture"][-1]["h"]
assert evaluate("adjustSelectedFurnitureDimension('w', 0.1)") is True
assert evaluate("adjustSelectedFurnitureDimension('d', 0.1)") is True
assert evaluate("adjustSelectedFurnitureDimension('h', 0.1)") is True
resized = current_plan()["furniture"][-1]
assert abs(resized["w"] - placed_width - 0.1) < 1e-7
assert abs(resized["d"] - placed_depth - 0.1) < 1e-7
assert abs(resized["h"] - placed_height - 0.1) < 1e-7
validate_plan(current_plan())
assert evaluate("undo()") is True
assert evaluate("redo()") is True
assert current_plan()["furniture"][-1] == resized
editor.setProperty("selectedFurniture", 0)
shrink_depth_button = editor.findChild(QQuickItem, "shrinkFurnitureDepthButton")
assert shrink_depth_button is not None and shrink_depth_button.property("visible"), \
    "Selected furniture did not expose the dimension controls"
tool_scroll = editor.findChild(QQuickItem, "editorToolScroll")
assert tool_scroll is not None and tool_scroll.property("contentHeight") \
    > tool_scroll.property("height"), \
    "Furniture dimension controls did not remain accessible in the inspector scroll area"
attribute_shot = window.grabWindow()
attribute_shot_path = Path(__file__).resolve().parents[1] \
    / ".shots/floor-plan-furniture-attributes.png"
assert not attribute_shot.isNull() and attribute_shot.save(str(attribute_shot_path)), \
    f"Could not capture the furniture dimension inspector: {attribute_shot_path}"

# Keyboard undo/redo/delete work both while the canvas owns focus and after a
# toolbar button takes focus; this verifies the real event route, not just QML methods.
furniture_count = len(current_plan()["furniture"])
assert evaluate("placeFurniture('chair', 3.8, 6.8)") is True
canvas_input = editor.findChild(QQuickItem, "editorCanvasInput")
canvas_input.forceActiveFocus()
app.processEvents()
QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
assert len(current_plan()["furniture"]) == furniture_count, \
    "Ctrl+Z did not undo while the canvas had focus"
save_button = editor.findChild(QQuickItem, "savePlanButton")
save_button.forceActiveFocus()
app.processEvents()
QTest.keyClick(window, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
assert len(current_plan()["furniture"]) == furniture_count + 1, \
    "Ctrl+Y did not redo while a toolbar button had focus"
assert evaluate("chooseAt(3.8, 6.8)") == "furniture"
QTest.keyClick(window, Qt.Key.Key_Delete)
app.processEvents()
assert len(current_plan()["furniture"]) == furniture_count, \
    "Delete did not remove the selection while a toolbar button had focus"
for furniture_type in (
    "sofa", "bed", "nightstand", "wardrobe", "cabinet", "desk",
    "dining_table", "chair", "office_chair", "coffee_table", "tv_stand",
    "kitchen_counter", "stove", "fridge", "washing_machine", "toilet",
):
    assert evaluate(f"placeFurniture('{furniture_type}', 5.3, 6.6)") is True
    assert current_plan()["furniture"][-1]["type"] == furniture_type
    assert evaluate("undo()") is True

# Room choice is kept with its region, emits the selected stable region id, and
# save/generate signals carry a detached copy of the same renderer contract.
from app.core.room_bindings import account_scope, make_catalog


class RoomSource(QObject):
    catalog = make_catalog(account_scope("editor-test"), [{"id": "editor", "name": "测试家庭",
        "roomlist": [{"id": "bed", "name": "主卧套房"}]}])
    navigationRooms = Property("QStringList", lambda self: ["home:editor/room:bed", "home:editor/local:study"], constant=True)
    roomCatalog = Property("QVariantMap", lambda self: self.catalog, constant=True)
    currentHome = Property(str, lambda self: "home:editor", constant=True)
    loginState = Property(str, lambda self: "ready", constant=True)

    @Slot(str, result=str)
    def room_label(self, key):
        return "主卧套房" if key == "home:editor/room:bed" else "工作间"

    @Slot(str, result="QVariantMap")
    def binding_for_room(self, key):
        return {"account": self.catalog["account"], "homeId": "editor", "roomId": "bed"} if key == "home:editor/room:bed" else {}

    @Slot("QVariantMap", result=str)
    def binding_label(self, binding):
        return "已绑定主卧套房" if binding else "未绑定"


room_source = RoomSource()
editor.setProperty("roomBindingSource", room_source)
evaluate("selectedRegion = 0")
app.processEvents()
room_name_field = editor.findChild(QObject, "inspectorRoomNameField")
assert room_name_field is not None and room_name_field.property("visible"), \
    "Selecting a room did not expose its name editor"
assert room_name_field.property("readOnly"), "Room names must be selected from the home navigation"
assert evaluate("beginRoomMatch()") is True
app.processEvents()
dialog = editor.findChild(QObject, "roomMatchDialog")
assert dialog is not None and dialog.property("visible"), \
    "Selecting room matching did not open the type dialog"
room_types = editor.findChild(QObject, "roomTypesRepeater")
assert room_types and room_types.property("count") == 2, \
    "Room matching did not use home navigation choices"
assert evaluate("matchRoom('home:editor/room:bed')") is True
assert current_plan()["floor"]["regions"][0]["name"] == "主卧套房"
assert current_plan()["floor"]["regions"][0]["roomBinding"]["roomId"] == "bed"
assert room_matches == ["main_bedroom"]
assert evaluate("matchRoom('home:other/room:bed')") is False
assert evaluate("matchRoom('home:editor/local:study')") is True
assert current_plan()["floor"]["regions"][0]["name"] == "工作间"
assert "roomBinding" not in current_plan()["floor"]["regions"][0], "A local name inherited a cloud binding"
assert evaluate("matchRoom('')") is True
# 「暂不命名」不能写空名称：存储层要求 name 非空，曾导致保存和生成都失败。
# 示例房间回到按 id 推导的默认名，与保存后重新载入看到的一致
assert "name" not in current_plan()["floor"]["regions"][0]
assert evaluate("regionLabel(draft.floor.regions[0])") == "主卧"
assert evaluate("regionLabel({id: 'drawn-1', outline: []})") == "未命名房间"
assert evaluate("save()") is True
assert evaluate("generate()") is True
assert len(save_events) == 1 and len(generate_events) >= 1
validate_plan(save_events[0])
validate_plan(generate_events[-1])
save_events[0]["walls"].clear()
assert current_plan()["walls"], "Save signal leaked a mutable draft copy"
assert edit_events, "Editing operations did not publish updated plans"

# Drag a complete internal shared edge through the actual canvas. Both room
# rings and the connected divider stay aligned; opening placement remains a
# fraction of the unchanged wall length. The whole gesture is one undo step.
editor.loadPlan(shared_vertex_plan)
editor.setProperty("tool", "geometry")
shared_edge_start = screen_point(2, 1)
shared_edge_end = screen_point(2.3, 1)
QTest.mousePress(window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, shared_edge_start)
validations_before_drag = floor_plan_controller.validation_calls
QTest.mouseMove(window, shared_edge_end, 120)
QTest.qWait(30)
assert floor_plan_controller.validation_calls == validations_before_drag, \
    "A drag preview performed full O(walls squared) Python validation"
QTest.mouseRelease(window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, shared_edge_end)
app.processEvents()
assert floor_plan_controller.validation_calls == validations_before_drag + 1, \
    "Releasing a geometry drag must validate its final snapshot exactly once"
shared_edge_plan = current_plan()
assert abs(shared_edge_plan["floor"]["regions"][0]["outline"][1]["x"] - 2.3) < 1e-7
assert abs(shared_edge_plan["floor"]["regions"][1]["outline"][0]["x"] - 2.3) < 1e-7, \
    "Dragging a shared wall opened a gap between the two room polygons"
assert shared_edge_plan["walls"][4]["x1"] == 2.3 \
    and shared_edge_plan["walls"][4]["x2"] == 2.3 \
    and shared_edge_plan["walls"][5]["x1"] == 2.3, \
    "Dragging a shared wall did not move its endpoints and connected wall"
assert shared_edge_plan["walls"][4]["openings"][0]["at"] == 0.5, \
    "Moving a shared wall changed the door's position along the wall"
validate_plan(shared_edge_plan)
assert evaluate("undoStack.length") == 1, \
    "One shared-wall drag did not produce exactly one undo step"
assert evaluate("undo()") is True
assert validate_plan(current_plan()) == validate_plan(shared_vertex_plan), \
    "Undo did not restore both room boundaries and the wall"
assert evaluate("redo()") is True
assert current_plan() == shared_edge_plan
before_invalid_move = current_plan()
assert evaluate("moveGeometrySharedWall(4, 3.0, 0)") is False, \
    "A shared wall was allowed to move beyond the floor bounds"
assert current_plan() == before_invalid_move, \
    "An invalid shared-wall move changed the current plan"

# Even if a lightweight preview looked usable, a failed final storage-contract
# validation must roll back the complete gesture and keep undo history intact.
floor_plan_controller.reject = True
undo_before_rejection = evaluate("undoStack.length")
QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 screen_point(2.3, 1))
QTest.mouseMove(window, screen_point(2.4, 1), 30)
QTest.qWait(30)
QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                   screen_point(2.4, 1))
app.processEvents()
floor_plan_controller.reject = False
assert current_plan() == before_invalid_move, "Invalid preview was committed"
assert evaluate("undoStack.length") == undo_before_rejection, "Rejected drag polluted undo history"

# Expanding beyond the original origin rebases all coordinates on release.
# A rejected commit must also restore the viewport, not leave the old house
# displaced by that temporary coordinate-system change.
floor_plan_controller.reject = True
pan_before_rebase = (evaluate("panX"), evaluate("panY"))
rebase_start, rebase_end = screen_point(0, 4), screen_point(-0.4, 4)
QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rebase_start)
QTest.mouseMove(window, rebase_end, 40)
QTest.qWait(30)
assert current_plan()["floor"]["outline"] != before_invalid_move["floor"]["outline"]
QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rebase_end)
app.processEvents()
floor_plan_controller.reject = False
assert current_plan() == before_invalid_move
assert (evaluate("panX"), evaluate("panY")) == pan_before_rebase
assert evaluate("undoStack.length") == undo_before_rejection

# Generate 3D from the exact plan emitted by the edited 2D editor, then check
# that the renderer receives both shifted room rings and the shifted wall.
assert evaluate("generate()") is True
generated_shared_plan = generate_events[-1]
assert generated_shared_plan == shared_edge_plan, \
    "The generate signal did not carry the edited metric plan"
scene = scene_component.createWithInitialProperties({
    "width": 1200, "height": 800, "floorPlan": generated_shared_plan,
})
assert isinstance(scene, QQuickItem), [error.toString() for error in scene_component.errors()]
app.processEvents()
assert len(scene.findChildren(FloorGeometry)) == 3, \
    "The 3D renderer did not build the base floor and both edited room surfaces"
scene_walls = [obj for obj in scene.findChildren(QObject)
               if obj.metaObject().indexOfProperty("sortedOpenings") >= 0
               and obj.metaObject().indexOfProperty("segments") >= 0]
assert len(scene_walls) == len(generated_shared_plan["walls"]), \
    "The 3D renderer did not instantiate the edited wall graph"
assert scene_walls[4].property("x1") == 2.3 \
    and scene_walls[4].property("x2") == 2.3, \
    "The edited 2D shared-wall position did not reach the 3D wall"
rendered_openings = scene_walls[4].property("sortedOpenings")
assert rendered_openings.toVariant()[0]["type"] == "door" \
    and rendered_openings.toVariant()[0]["w"] == 0.6, \
    "The generated 3D wall lost the edited door opening"
scene.deleteLater()
scene_component.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()

# Standalone hosts retain their own Escape route; only embedded hosts delegate it.
editor.loadPlan(furniture_wall_plan)
assert editor.property("escapeShortcutEnabled")
assert evaluate("placeFurniture('chair', 1, 2)") is True
before_cancel = current_plan()
undo_before_cancel = int(evaluate("undoStack.length"))
editor.beginFurnitureMove({"x": 1, "z": 2})
assert evaluate("moveFurniture(0, 1.3, 2)") is True
assert current_plan() != before_cancel
window.requestActivate(); QTest.qWait(30)
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert not editor.property("furnitureMoveEnabled") and current_plan() == before_cancel
assert int(evaluate("undoStack.length")) == undo_before_cancel
editor.setTool("wall")
QTest.keyClick(window, Qt.Key_Escape); app.processEvents()
assert editor.property("tool") == "select"

# History preserves the currently viewed world point across both positive
# bounds growth and negative-coordinate rebasing. Later camera changes belong
# to the user, rather than being undone along with a wall edit.
def first_wall_screen():
    return (
        float(evaluate("planCanvasLeft + (planWidth - draft.walls[0].x1) * pixelsPerMetre")),
        float(evaluate("planCanvasTop + (planDepth - draft.walls[0].z1) * pixelsPerMetre")),
    )


def assert_anchor(expected):
    actual = first_wall_screen()
    assert max(abs(a - b) for a, b in zip(actual, expected)) < 1e-6, (actual, expected)


for wall_end in ((14, 1), (-4, -3)):
    editor.clearFloor()
    # Reset history and coordinate provenance just as opening a saved view does.
    editor.loadPlan(current_plan())
    assert evaluate("addDivider(1, 1, 3, 1, false)") is True
    anchor = first_wall_screen()
    assert evaluate(f"addDivider(3, 1, {wall_end[0]}, {wall_end[1]}, false)") is True
    expanded_plan = current_plan()
    assert_anchor(anchor)
    assert evaluate("undo()") is True
    assert len(current_plan()["walls"]) == 1
    assert_anchor(anchor)
    assert evaluate("redo()") is True
    assert current_plan() == expanded_plan
    assert_anchor(anchor)
    editor.setProperty("panX", float(evaluate("panX")) + 57)
    editor.setProperty("panY", float(evaluate("panY")) - 31)
    editor.setProperty("zoom", float(evaluate("zoom")) * 0.7)
    moved_anchor = first_wall_screen()
    assert evaluate("undo()") is True
    assert_anchor(moved_anchor)
    assert evaluate("redo()") is True
    assert_anchor(moved_anchor)
    # Save acknowledgement and per-floor histories retain coordinate provenance.
    editor.acceptSavedPlan(current_plan())
    assert_anchor(moved_anchor)
    assert evaluate("undo()") is True
    assert_anchor(moved_anchor)
    assert evaluate("redo()") is True
    assert_anchor(moved_anchor)
    assert evaluate("addFloor()") is True
    assert evaluate("switchFloor(0)") is True
    floor_anchor = first_wall_screen()
    assert evaluate("undo()") is True
    assert_anchor(floor_anchor)
    assert evaluate("redo()") is True
    assert_anchor(floor_anchor)
    exported = evaluate("exportPlan()")
    exported = exported.toVariant() if hasattr(exported, "toVariant") else exported
    assert "coordinateOrigin" not in json.dumps(exported)
    validate_plan(exported)

# New wall gestures share one orthogonal grid constraint in preview and commit.
editor.clearFloor()
assert evaluate("setGridSpacing(0.25)")
editor.fitView()
app.processEvents()
editor.setTool("wall")
start_point, end_point = screen_point(1, 1), screen_point(4.2, 1.7)
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start_point)
QTest.mouseMove(window, end_point, 60)
QTest.qWait(35)
assert evaluate("pendingStart.z === pendingEnd.z") is True
assert abs(float(evaluate("pendingEnd.x")) - 4.25) < 1e-6
length_badge = find_visual_item(editor, "wallLengthBadge")
assert length_badge.isVisible() and abs(length_badge.property("metres") - 3.25) < 1e-6
assert find_visual_item(editor, "wallLengthLabel").property("text") == "3.25 米"
preview = evaluate("wallStroke(pendingStart, pendingEnd)").toVariant()
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end_point)
app.processEvents()
wall = current_plan()["walls"][-1]
assert wall["z1"] == wall["z2"] == preview["start"]["z"]
assert wall["x2"] == preview["end"]["x"] and not length_badge.isVisible()
# Two clicks also show a hover preview; zoom changes position, never metres.
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen_point(4.25, 1))
QTest.mouseMove(window, screen_point(4.8, 3.9), 60)
app.processEvents()
assert length_badge.isVisible() and abs(length_badge.property("metres") - 3.0) < 1e-6
assert evaluate("pendingStart.x === pendingEnd.x") is True
editor.setProperty("zoom", float(editor.property("zoom")) * 1.1)
app.processEvents()
assert abs(length_badge.property("metres") - 3.0) < 1e-6
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen_point(4.8, 3.9))
app.processEvents()
assert len(current_plan()["walls"]) == 2
wall = current_plan()["walls"][-1]
assert wall["x1"] == wall["x2"] == 4.25
assert wall["z2"] == 4 and not length_badge.isVisible()
assert evaluate("undo()") is True and len(current_plan()["walls"]) == 1
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, screen_point(2, 2))
QTest.mouseMove(window, screen_point(3, 2.25), 50)
app.processEvents()
assert length_badge.isVisible()
QTest.keyClick(window, Qt.Key_Escape)
app.processEvents()
assert not length_badge.isVisible() and len(current_plan()["walls"]) == 1
validate_plan(current_plan())

# ---- P1 regressions from the 2026-12-01 review (F2–F4, feedback banner, catalog) ----

def script(code: str):
    expression = QQmlExpression(QQmlEngine.contextForObject(editor), editor, code)
    value, _undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return value


def square_plan(furniture=None) -> dict:
    ring = [{"x": 0, "z": 0}, {"x": 4, "z": 0}, {"x": 4, "z": 4}, {"x": 0, "z": 4}]
    return {
        "wallHeight": 2.15,
        "wallThickness": 0.08,
        "floor": {"w": 4, "d": 4, "color": "#d7deeb", "outline": ring,
                  "regions": [{"id": "square-room", "color": "#ded5d1", "outline": ring}]},
        "walls": [
            {"x1": 0, "z1": 0, "x2": 4, "z2": 0, "kind": "exterior", "openings": []},
            {"x1": 4, "z1": 0, "x2": 4, "z2": 4, "kind": "exterior", "openings": []},
            {"x1": 4, "z1": 4, "x2": 0, "z2": 4, "kind": "exterior", "openings": []},
            {"x1": 0, "z1": 4, "x2": 0, "z2": 0, "kind": "exterior", "openings": []},
        ],
        "furniture": list(furniture or []),
    }


def store_accepts(plan_document: dict) -> bool:
    try:
        validate_plan(plan_document)
    except FloorPlanError:
        return False
    return True


# F2: a 0.72 m fridge touching either 0.08 m wall face. The editor's own check
# used to accept one side that the store rejects, and reject the other.
editor.loadPlan(square_plan())
for fridge_x in (0.4, 3.6, 0.5, 3.5):
    fridge = {"type": "fridge", "cx": fridge_x, "cz": 2.0, "w": 0.72, "d": 0.72,
              "h": 1.84, "rot": 0, "color": "#abb7ca"}
    editor_accepts = evaluate(f"furniturePlacementIssue({json.dumps(fridge)}, draft)") == ""
    assert editor_accepts == store_accepts(square_plan([fridge])), \
        f"Editor and store disagree about a fridge at cx={fridge_x}"
assert evaluate("placeFurniture('fridge', 0.4, 2.0, 'fridge')") is False
assert evaluate("placeFurniture('fridge', 3.6, 2.0, 'fridge')") is False
assert evaluate("placeFurniture('fridge', 0.5, 2.0, 'fridge')") is True
validate_plan(current_plan())

# F3: resizing while the piece still follows the pointer first commits the move
# as its own undo step; Esc afterwards cannot roll the resize back.
editor.loadPlan(square_plan())
assert evaluate("placeFurniture('cabinet', 2.0, 2.0, 'cabinet')") is True
placed = current_plan()["furniture"][-1]
undo_after_place = evaluate("undoStack.length")
script("beginFurnitureMove({x: 2.0, z: 2.0})")
assert evaluate("furnitureMoveEnabled") is True
assert evaluate("moveFurniture(selectedFurniture, 2.5, 2.0)") is True
assert evaluate("adjustSelectedFurnitureDimension('w', 0.1)") is True
assert evaluate("furnitureMoveEnabled") is False, "Resizing left the piece following the pointer"
assert evaluate("undoStack.length") == undo_after_place + 2, \
    "Move and resize were not recorded as two separate undo steps"
script("cancelInteraction()")
resized = current_plan()["furniture"][-1]
assert abs(resized["cx"] - 2.5) < 1e-7 and abs(resized["w"] - (placed["w"] + 0.1)) < 1e-7, \
    "Esc after a resize rolled back the committed move or resize"
assert evaluate("undo()") is True
after_first_undo = current_plan()["furniture"][-1]
assert abs(after_first_undo["cx"] - 2.5) < 1e-7 \
    and abs(after_first_undo["w"] - placed["w"]) < 1e-7, \
    "The first undo should revert only the resize"
assert evaluate("undo()") is True
assert abs(current_plan()["furniture"][-1]["cx"] - 2.0) < 1e-7, \
    "The second undo should return the piece to its confirmed position"

# F4: dragging a shared wall or a room node away and back onto its start shows
# the untouched plan again and records no undo step.
editor.loadPlan(shared_vertex_plan)
editor.setProperty("tool", "geometry")
for label, start, away in (("shared wall", (2, 1), (2.3, 1)),
                           ("room node", (2, 2), (2.3, 2))):
    editor.loadPlan(shared_vertex_plan)
    editor.setProperty("tool", "geometry")
    editor.setProperty("selectedRegion", 0)
    app.processEvents()
    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     screen_point(*start))
    QTest.mouseMove(window, screen_point(*away), 120)
    QTest.qWait(40)
    assert validate_plan(current_plan()) != validate_plan(shared_vertex_plan), \
        f"The {label} drag did not move anything"
    QTest.mouseMove(window, screen_point(*start), 60)
    QTest.qWait(40)
    assert validate_plan(current_plan()) == validate_plan(shared_vertex_plan), \
        f"Dragging the {label} back onto its start left it one grid step away"
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                       screen_point(*start))
    app.processEvents()
    assert evaluate("undoStack.length") == 0, \
        f"A {label} drag that ended at its start recorded an undo step"
editor.setProperty("selectedRegion", -1)
editor.setTool("select")

# Feedback banner: results reach the canvas even while a wall is selected
# (the side-panel hint is hidden then) and store errors read as Chinese.
editor.loadPlan(square_plan())
editor.setProperty("selectedWall", 0)
app.processEvents()
banner = find_visual_item(editor, "editorNoticeBanner")
tool_panel = find_visual_item(editor, "editorToolPanel")
script("showNotice('furniture[0] intersects walls[3]')")
app.processEvents()
assert banner is not None and banner.isVisible(), "Save feedback is not shown on the canvas"
banner_text = find_visual_item(editor, "editorNoticeText").property("text")
assert banner_text == "第 1 件家具与墙体重叠", banner_text
assert banner.x() >= tool_panel.x() + tool_panel.width() \
    and banner.y() + banner.height() < editor.height() / 2, \
    "The feedback banner must sit at the top of the canvas, clear of the side panel"
editor.setProperty("selectedWall", -1)

# Catalog entries sharing a stored type keep their own default size and
# highlight: the single bed is not the double bed.
window.resize(1280, 1400)
editor.setHeight(1400)
editor.setProperty("editorMode", "furniture")
editor.setProperty("furnitureTab", "furniture")
app.processEvents()
QTest.qWait(60)
single_tile = find_visual_item(editor, "furniture_single_bed")
double_tile = find_visual_item(editor, "furniture_double_bed")
tile_center = single_tile.mapToScene(QPointF(single_tile.width() / 2, single_tile.height() / 2))
assert 0 < tile_center.y() < window.height(), "The single-bed tile is off-screen"
QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 tile_center.toPoint())
app.processEvents()
assert editor.property("furnitureKey") == "single_bed"
assert single_tile.property("selected") is True and double_tile.property("selected") is False, \
    "Clicking one bed highlighted both bed entries"
assert evaluate("placeFurniture(furnitureType, 2.0, 2.0, furnitureKey)") is True
single_bed = current_plan()["furniture"][-1]
assert single_bed["type"] == "bed" and abs(single_bed["w"] - 1.2) < 1e-7, single_bed
editor.loadPlan(square_plan())
assert evaluate("placeFurniture('bed', 2.0, 2.0, 'double_bed')") is True
assert abs(current_plan()["furniture"][-1]["w"] - 1.65) < 1e-7
assert evaluate("placeFurniture('dining_table', 0.9, 0.9, 'small_dining_table')") is True
assert abs(current_plan()["furniture"][-1]["w"] - 1.2) < 1e-7
validate_plan(current_plan())
editor.setProperty("editorMode", "structure")
window.resize(1280, 820)
editor.setHeight(820)
app.processEvents()

# The smoke captures the unedited shape imported directly from FloorPlan.js.
window.hide()
window.close()
editor.deleteLater()
component.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
engine.deleteLater()
plan_loader.deleteLater()
plan_object.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
assert not warnings, warnings
print(f"FLOOR PLAN EDITOR PASS: geometry handles, openings, furniture, undo, match; "
      f"{boundary_shot_path}")
