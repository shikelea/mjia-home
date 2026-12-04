# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene integration contracts without a window, rendering, or an account.

The component must create its full scene graph from injected plan data; camera
checks describe behavior rather than pinning a particular reference image.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import (
    QCoreApplication, QEvent, QMetaObject, QObject, QPoint, Qt, QUrl,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from app.qmlbridge.scene_geometry import (
    FloorGeometry, RoundedBoxGeometry, register_scene_types,
)

app = QGuiApplication([])
register_scene_types()
engine = QQmlEngine()
warnings: list[str] = []
engine.warnings.connect(
    lambda errors: warnings.extend(error.toString() for error in errors))
scene_path = Path(__file__).resolve().parents[1] / "app/qml/prototype/FloorPlan3D.qml"
component = QQmlComponent(engine, QUrl.fromLocalFile(str(scene_path)))
assert component.isReady(), [error.toString() for error in component.errors()]


def evaluate(scene: QQuickItem, source: str):
    """Read Quick 3D properties in QML; some Python wrappers lack their type."""
    expression = QQmlExpression(QQmlEngine.contextForObject(scene), scene, source)
    value, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, f"Undefined QML expression: {source}"
    return value


def create_scene(properties: dict | None = None) -> QQuickItem:
    scene = component.createWithInitialProperties({
        "width": 1400, "height": 920, **(properties or {}),
    })
    assert isinstance(scene, QQuickItem), [error.toString() for error in component.errors()]
    app.processEvents()
    assert scene.window() is None, "The scene unexpectedly requires a native window"
    assert not warnings, warnings
    return scene


def check_geometry_buffers(scene: QQuickItem):
    floors = scene.findChildren(FloorGeometry)
    furniture = scene.findChildren(RoundedBoxGeometry)
    assert floors, "The scene created no floor geometry"
    for geometry in [*floors, *furniture]:
        assert geometry.vertexData().size() > 0, "A scene mesh has no vertices"
        assert geometry.indexData().size() > 0, "A scene mesh has no triangles"
    return floors, furniture


# Deliberately provide no App or Theme context properties. Scene rendering is a
# standalone layer and must not require the production account/theme bridges.
scene = create_scene()
assert evaluate(scene, "autoRotate") is False
assert evaluate(scene, "showMarkers") is False
assert math.isfinite(evaluate(scene, "fittedMagnification"))
key_light = next((obj for obj in scene.findChildren(QObject)
                  if obj.objectName() == "sceneKeyLight"), None)
glow_canvas = next((obj for obj in scene.findChildren(QObject)
                    if obj.objectName() == "sceneGlowCanvas"), None)
assert key_light is not None and glow_canvas is not None, \
    "3D scene key light or background glow is missing"
base_paint_requests = glow_canvas.property("paintRequestCount")
day_brightness = key_light.property("brightness")
scene.setProperty("sceneStyle", "night")
app.processEvents()
night_brightness = key_light.property("brightness")
assert night_brightness < day_brightness, \
    "Night scene style did not lower the actual 3D key light"
assert glow_canvas.property("paintRequestCount") > base_paint_requests, \
    "Background glow Canvas was not asked to repaint for the night palette"
scene.setProperty("sceneStyle", "day")
app.processEvents()
assert math.isclose(key_light.property("brightness"), day_brightness, rel_tol=1e-6)
scene.setProperty("sceneQuality", "low")
app.processEvents()
assert evaluate(scene, "view.environment.aoStrength") == 0, \
    "Low scene quality did not disable ambient occlusion"
assert evaluate(scene, "view.environment.antialiasingMode") == 0, \
    "Low scene quality did not disable MSAA"
assert key_light.property("castsShadow") is False, \
    "Low scene quality did not disable the key-light shadow pass"
scene.setProperty("sceneQuality", "high")
app.processEvents()
assert evaluate(scene, "view.environment.aoStrength") == 30, \
    "High scene quality did not restore full ambient occlusion"
assert evaluate(scene, "view.environment.antialiasingQuality") == 8, \
    "High scene quality did not enable highest MSAA quality"
ortho_camera = next((obj for obj in scene.findChildren(QObject)
                     if obj.objectName() == "orthographicSceneCamera"), None)
perspective_camera = next((obj for obj in scene.findChildren(QObject)
                           if obj.objectName() == "perspectiveSceneCamera"), None)
assert ortho_camera is not None and perspective_camera is not None
scene.setProperty("projectionMode", "perspective")
app.processEvents()
assert evaluate(scene, "view.camera === perspectiveCamera") is True, \
    "Perspective projection did not select the perspective camera"
assert math.isfinite(evaluate(scene, "perspectiveDistance")) \
    and evaluate(scene, "perspectiveDistance") > 0
scene.setProperty("projectionMode", "standard")
app.processEvents()
assert evaluate(scene, "view.camera === camera") is True, \
    "Standard projection did not restore the fitted orthographic camera"
floors, furniture_geometry = check_geometry_buffers(scene)
assert len(floors) == evaluate(scene, "1 + (floorPlan.floor.regions || []).length"), \
    "Not all floor regions were instantiated"
assert furniture_geometry, "The populated floor plan did not create furniture meshes"
assert evaluate(
    scene,
    "floorPlan.floor.regions.some(r => r.id === 'balcony' && r.outline.length === 4"
    " && r.outline.every(p => p.x >= 4.42 && p.x <= 6.65"
    " && p.z >= 1.45 && p.z <= 3.0))",
) is True, "The reference plan's balcony region is missing"

# Repeaters must instantiate all supplied walls/furniture, not only the base
# slab. Match their public component contracts instead of generated QML names.
objects = scene.findChildren(QObject)
walls = [obj for obj in objects
         if obj.metaObject().indexOfProperty("sortedOpenings") >= 0
         and obj.metaObject().indexOfProperty("segments") >= 0]
furniture = [obj for obj in objects
             if obj.metaObject().indexOfProperty("knownTypes") >= 0
             and obj.metaObject().indexOfProperty("type") >= 0]
assert len(walls) == evaluate(scene, "(floorPlan.walls || []).length"), \
    "The complete wall graph failed to instantiate"
assert evaluate(
    scene,
    "floorPlan.walls.some(w => w.kind === 'interior'"
    " && w.x1 === 4.42 && w.x2 === 4.42"
    " && w.z1 === 1.45 && w.z2 === 3"
    " && (w.openings || []).some(o => o.type === 'door'))",
) is True, "The master bedroom east partition or its doorway is missing"
assert len(furniture) == evaluate(scene, "(floorPlan.furniture || []).length"), \
    "The complete furniture graph failed to instantiate"

base_zoom = evaluate(scene, "zoom")
base_pitch = evaluate(scene, "camPitch")
base_yaw = evaluate(scene, "camYawBase")
base_magnification = evaluate(scene, "camera.horizontalMagnification")
assert base_magnification > 0
frame_bounds = {
    name: evaluate(scene, "projectedBounds." + name)
    for name in ("left", "right", "bottom", "top")
}
scene.setProperty("dragging", True)
drag_yaw = evaluate(scene, "(orbitFromDrag(140, 120), yawOffset)")
drag_pitch = evaluate(scene, "camPitch")
assert drag_yaw < 0 and drag_pitch < base_pitch, \
    "Dragging right/down should move the visible floor plan with the pointer"
assert all(math.isclose(evaluate(scene, "projectedBounds." + name), value,
                          abs_tol=1e-6)
           for name, value in frame_bounds.items()), \
    "Orbit drag recomputed the camera fit bounds on every pointer update"
scene.setProperty("dragging", False)
assert QMetaObject.invokeMethod(scene, "resetView")
app.processEvents()
base_magnification = evaluate(scene, "camera.horizontalMagnification")
scene.setProperty("zoom", base_zoom * 1.5)
app.processEvents()
fitted = evaluate(scene, "fittedMagnification")
horizontal = evaluate(scene, "camera.horizontalMagnification")
vertical = evaluate(scene, "camera.verticalMagnification")
assert horizontal > base_magnification, "Increasing zoom shrank the orthographic camera"
assert math.isclose(horizontal, fitted * evaluate(scene, "zoom"), rel_tol=1e-6)
assert math.isclose(vertical, horizontal, rel_tol=1e-6), "Camera aspect magnifications diverged"

scene.setProperty("autoRotate", True)
scene.setProperty("spin", 17.0)
scene.setProperty("yawOffset", 21.0)
scene.setProperty("camPitch", base_pitch + 8)
scene.setProperty("camYawBase", base_yaw + 12)
assert QMetaObject.invokeMethod(scene, "resetView")
app.processEvents()
assert evaluate(scene, "autoRotate") is False
for name, expected in (("zoom", base_zoom), ("camPitch", base_pitch),
                       ("camYawBase", base_yaw), ("spin", 0), ("yawOffset", 0)):
    assert math.isclose(evaluate(scene, name), expected, abs_tol=1e-6), \
        f"resetView did not restore {name}"
assert math.isclose(evaluate(scene, "camera.horizontalMagnification"),
                    base_magnification, rel_tol=1e-6), \
    f"resetView changed fitted magnification: {evaluate(scene, 'camera.horizontalMagnification')} vs {base_magnification}; frame={evaluate(scene, 'frameYaw')},{evaluate(scene, 'framePitch')}"

# A plain rectangle needs no explicit outline, regions, furniture or walls.
# This exercises the injection contract and the optional-array fallbacks.
rectangle = create_scene({
    "floorPlan": {
        "floor": {"w": 4.0, "d": 3.0, "color": "#8194bc"},
        "wallHeight": 2.4,
        "wallThickness": 0.06,
    },
})
assert evaluate(rectangle, "sceneW") == 4.0
assert evaluate(rectangle, "sceneD") == 3.0
assert evaluate(rectangle, "outline.length") == 4
assert evaluate(rectangle, "outline.every(point => point.x >= 0 && point.x <= sceneW"
                " && point.z >= 0 && point.z <= sceneD)") is True
rectangle_floors, rectangle_furniture = check_geometry_buffers(rectangle)
assert len(rectangle_floors) == 1 and rectangle_furniture == []
assert evaluate(rectangle, "camera.horizontalMagnification") > 0

# The editor's new-room operation stores sibling floor polygons and an
# interior divider in the existing renderer contract. Verify the 3D scene
# accepts both regions independently without adding a new schema layer.
split_room_plan = {
    "floor": {
        "w": 4.4,
        "d": 3.0,
        "color": "#8194bc",
        "outline": [{"x": 0, "z": 0}, {"x": 4.4, "z": 0},
                    {"x": 4.4, "z": 3}, {"x": 0, "z": 3}],
        "regions": [
            {"id": "living", "color": "#d8d2c9",
             "outline": [{"x": 0, "z": 0}, {"x": 2.2, "z": 0},
                         {"x": 2.2, "z": 3}, {"x": 0, "z": 3}]},
            {"id": "new_room", "color": "#d8d2c9",
             "outline": [{"x": 2.2, "z": 0}, {"x": 4.4, "z": 0},
                         {"x": 4.4, "z": 3}, {"x": 2.2, "z": 3}]},
        ],
    },
    "wallHeight": 2.4,
    "wallThickness": 0.06,
    "walls": [{"id": "divider", "x1": 2.2, "z1": 0, "x2": 2.2, "z2": 3,
               "kind": "interior",
                "openings": [{"type": "door", "at": 0.35, "w": 0.85,
                              "h": 2.05, "sill": 0, "hinge": -1},
                             {"type": "window", "at": 0.75, "w": 0.65,
                              "h": 1.0, "sill": 0.55}]}],
    "furniture": [],
}
split_scene = create_scene({"floorPlan": split_room_plan})
split_floors, split_furniture = check_geometry_buffers(split_scene)
assert len(split_floors) == 3, "The 3D scene omitted the newly split room surface"
assert split_furniture == []
assert evaluate(split_scene, "sceneW") == 4.4
assert evaluate(split_scene, "floorPlan.floor.outline[1].x") == 4.4, \
    "The edited perimeter did not reach the 3D scene"
assert evaluate(split_scene, "floorPlan.floor.regions[1].outline[1].x") == 4.4, \
    "The edited room boundary did not reach the 3D scene"
assert evaluate(split_scene, "(floorPlan.floor.regions || []).length") == 2
base_floor_outlines = [
    [(point["x"], point["z"]) for point in geometry.property("outline")]
    for geometry in split_floors
]
assert ([(0, 0), (4.4, 0), (4.4, 3), (0, 3)] in base_floor_outlines), \
    "The 3D base floor mesh does not use the edited perimeter"
rendered_region_outlines = {
    tuple((point["x"], point["z"]) for point in geometry.property("outline"))
    for geometry in split_floors if geometry.property("thickness") == 0
}
assert rendered_region_outlines == {
    ((0, 0), (2.2, 0), (2.2, 3), (0, 3)),
    ((2.2, 0), (4.4, 0), (4.4, 3), (2.2, 3)),
}, "The rendered room meshes do not use both edited room boundaries"
split_walls = [obj for obj in split_scene.findChildren(QObject)
               if obj.metaObject().indexOfProperty("sortedOpenings") >= 0
               and obj.metaObject().indexOfProperty("segments") >= 0]
assert len(split_walls) == 1, "The new room divider was not injected into the wall graph"
assert split_walls[0].property("x1") == 2.2
assert split_walls[0].property("x2") == 2.2
assert split_walls[0].property("z2") == 3.0
assert split_walls[0].property("kind") == "interior"
rendered_openings = split_walls[0].property("sortedOpenings").toVariant()
assert len(rendered_openings) == 2, \
    f"The renderer did not retain both edited wall openings: {rendered_openings!r}"
rendered_door = next(opening for opening in rendered_openings
                     if opening["type"] == "door")
rendered_window = next(opening for opening in rendered_openings
                       if opening["type"] == "window")
assert math.isclose(rendered_door["w"], 0.85) \
    and math.isclose(rendered_door["h"], 2.05), \
    f"The edited wall opening did not reach the 3D wall geometry: {rendered_openings!r}"
assert rendered_door["hinge"] == -1, \
    "The 3D opening contract dropped the edited door hinge"
assert math.isclose(rendered_window["h"], 1.0) \
    and math.isclose(rendered_window["sill"], 0.55), \
    "Edited window height or sill was not applied in the 3D wall geometry"
door_leaf = [obj for obj in split_scene.findChildren(QObject)
             if obj.objectName() == "doorLeafPivot"]
assert door_leaf and door_leaf[0].property("visible") is True, \
    "A door hinge setting did not produce the 3D door leaf"
assert not warnings, warnings

# Exercise the same full-window MouseArea that users drag in production.
drag_window = QQuickWindow()
drag_window.resize(1400, 920)
drag_scene = create_scene()
drag_scene.setParentItem(drag_window.contentItem())
drag_scene.setSize(drag_window.size())
drag_window.show()
app.processEvents()
drag_area = next((obj for obj in drag_scene.findChildren(QObject)
                  if obj.objectName() == "sceneOrbitMouseArea"), None)
assert drag_area is not None and drag_area.isEnabled()
start_pitch = evaluate(drag_scene, "camPitch")
QTest.mousePress(drag_window, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, QPoint(300, 300))
QTest.mouseMove(drag_window, QPoint(400, 420), 20)
QTest.mouseRelease(drag_window, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier, QPoint(400, 420))
app.processEvents()
assert evaluate(drag_scene, "yawOffset") < 0, \
    "Dragging right moved the camera in the same direction as the pointer"
assert evaluate(drag_scene, "camPitch") < start_pitch, \
    "Dragging down moved the camera in the same direction as the pointer"
drag_window.close()
drag_window.deleteLater()
drag_scene.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()

scene.deleteLater()
rectangle.deleteLater()
split_scene.deleteLater()
component.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
print("SCENE RUNTIME PASS: complete graph, camera zoom/reset and standalone plan injection")
