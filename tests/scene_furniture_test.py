# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile and switch furniture offline without a window, renderer or account.

The important contracts are one loaded type, disposal on switching and one
metre-to-centimetre conversion. Part counts deliberately remain flexible so
adding a cushion does not require rewriting this regression.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import (
    QCoreApplication, QEvent, QObject, QUrl, qInstallMessageHandler,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from shiboken6 import isValid

from app.qmlbridge.scene_geometry import RoundedBoxGeometry, register_scene_types

app = QGuiApplication([])
register_scene_types()

_CASES = (
    ("sofa", 2.2, 0.86, 0.78),
    ("bed", 1.7, 2.05, 0.95),
    ("nightstand", 0.46, 0.42, 0.50),
    ("wardrobe", 1.8, 0.58, 2.2),
    ("cabinet", 1.2, 0.45, 0.85),
    ("desk", 1.5, 0.66, 0.76),
    ("dining_table", 1.8, 0.83, 0.75),
    ("chair", 0.43, 0.43, 0.84),
    ("office_chair", 0.56, 0.54, 0.94),
    ("coffee_table", 1.5, 0.60, 0.34),
    ("tv_stand", 1.8, 0.40, 0.48),
    ("kitchen_counter", 1.6, 0.60, 0.85),
    ("stove", 0.80, 0.62, 0.85),
    ("fridge", 0.68, 0.67, 1.7),
    ("washing_machine", 0.65, 0.70, 0.90),
    ("toilet", 0.55, 0.80, 0.78),
)


def _flush_deletions():
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _models(root):
    return [child for child in root.findChildren(QObject)
            if child.metaObject().indexOfProperty("px") >= 0]


def _loaders(root):
    return [child for child in root.findChildren(QObject)
            if child.metaObject().className() == "QQuick3DLoader"]


def _loaded_component(model, loader):
    # QQuick3DObject's scene parent and QObject ownership are different APIs.
    # Ownership proves that Loader3D will actually dispose of this component.
    current = model
    while current is not None:
        owner = QObject.parent(current)
        if owner is loader:
            return current
        current = owner
    return None


def _assert_close(actual, expected, message):
    assert math.isclose(actual, expected, abs_tol=1e-5), \
        f"{message}: {actual} != {expected}"


def _check_active_type(root, name):
    loaders = _loaders(root)
    active = [loader for loader in loaders if loader.property("active")]
    assert len(active) == 1, f"{name}: multiple furniture loaders are active"
    models = _models(root)
    geometries = root.findChildren(RoundedBoxGeometry)
    assert models and geometries, f"{name}: furniture was not instantiated"
    loaded_root = _loaded_component(models[0], active[0])
    assert loaded_root is not None, f"{name}: active model is outside its loader"

    for model in models:
        assert _loaded_component(model, active[0]) is loaded_root, \
            f"{name}: an inactive type still created a model"
        position = model.property("position")
        for axis, local in zip((position.x(), position.y(), position.z()),
                               ("px", "py", "pz")):
            _assert_close(axis, model.property(local) * 100,
                          f"{name}: {local} metre/centimetre conversion")

    for geometry in geometries:
        model = QObject.parent(geometry)
        assert model in models, f"{name}: orphan furniture geometry"
        scale = model.property("scale")
        assert (scale.x(), scale.y(), scale.z()) == (1.0, 1.0, 1.0), \
            f"{name}: metric vertices were scaled a second time"
        lower, upper = geometry.boundsMin(), geometry.boundsMax()
        for dimension, low, high in zip(
                ("width", "height", "depth"),
                (lower.x(), lower.y(), lower.z()),
                (upper.x(), upper.y(), upper.z())):
            half_cm = geometry.property(dimension) * 50
            _assert_close(low, -half_cm, f"{name}: {dimension} lower bound")
            _assert_close(high, half_cm, f"{name}: {dimension} upper bound")
    return loaded_root, models, geometries


warnings = []
previous_handler = qInstallMessageHandler(
    lambda _kind, _context, message: warnings.append(message))
engine = QQmlEngine()
path = Path(__file__).resolve().parents[1] / "app/qml/prototype/Furniture.qml"
component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
assert component.isReady(), [error.toString() for error in component.errors()]
root = component.createWithInitialProperties({
    "type": "future_furniture", "w": 1.36, "d": 0.76, "h": 0.58,
})
assert root is not None, [error.toString() for error in component.errors()]

try:
    _flush_deletions()
    supported = root.property("knownTypes").toVariant()
    assert set(supported) == {case[0] for case in _CASES}, \
        "Furniture type contract and test cases disagree"

    loaded, models, geometries = _check_active_type(root, "future_furniture")
    assert len(models) == len(geometries) == 1, "Unknown type did not use one fallback block"
    fallback = models[0]
    _assert_close(fallback.property("position").y(), 29,
                  "Fallback centre must be 29 cm above ground")
    _assert_close(geometries[0].property("width"), 1.36,
                  "Fallback width no longer accepts metres")

    # Alphabetical order separates the wardrobe/cabinet and counter/TV aliases,
    # which intentionally share a component. Every step here changes the loaded
    # component. Re-enter a previous type, then finish on the unknown fallback.
    for name, width, depth, height in (*sorted(_CASES), _CASES[0],
                                      ("future_furniture", 1.36, 0.76, 0.58)):
        previous = [loaded, *models, *geometries]
        destroyed = []
        loaded.destroyed.connect(lambda *_args, bucket=destroyed: bucket.append(True))
        root.setProperty("type", name)
        for property_name, value in (("w", width), ("d", depth), ("h", height)):
            assert root.setProperty(property_name, value)
        _flush_deletions()
        assert destroyed, f"{name}: previous loaded component was not destroyed"
        assert all(not isValid(item) for item in previous), \
            f"{name}: previous models or meshes survived switching"
        loaded, models, geometries = _check_active_type(root, name)

    assert len(models) == len(geometries) == 1, "Fallback retained previous furniture"
    final_items = [loaded, *models, *geometries]
    root.deleteLater()
    _flush_deletions()
    assert not isValid(root) and all(not isValid(item) for item in final_items), \
        "Furniture destruction retained its final loaded component"
    assert not warnings, warnings
finally:
    if isValid(root):
        root.deleteLater()
    engine.deleteLater()
    _flush_deletions()
    qInstallMessageHandler(previous_handler)

print("SCENE FURNITURE PASS: 16 types, lazy loading, metric coordinates, "
      "unknown fallback and switch/disposal lifecycle")
