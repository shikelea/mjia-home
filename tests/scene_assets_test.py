# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene asset import, licensing metadata and GLB runtime contracts."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import os
import struct
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest

from app.qmlbridge.asset_catalog import ASSET_ROOT, AssetCatalog, FURNITURE_ASSETS
from app.qmlbridge.scene_geometry import RoundedBoxGeometry, register_scene_types
from tools.import_scene_assets import import_assets, validate_glb
from tools.scene_glb import read_glb, scene_bounds

app = QGuiApplication([])
register_scene_types()
_ROOT = Path(__file__).resolve().parents[1]
_WRAPPER = _ROOT / "app/qml/prototype/AssetFurniture.qml"


def _minimal_glb() -> bytes:
    binary = struct.pack("<9f3H", 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 1, 2)
    binary += b"\0" * (-len(binary) % 4)
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "buffers": [{"byteLength": 42}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 36, "target": 34962},
            {"buffer": 0, "byteOffset": 36, "byteLength": 6, "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
             "min": [0, 0, 0], "max": [1, 1, 1]},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    encoded = json.dumps(document, separators=(",", ":")).encode("utf-8")
    encoded += b" " * (-len(encoded) % 4)
    total = 12 + 8 + len(encoded) + 8 + len(binary)
    return (struct.pack("<4sII", b"glTF", 2, total)
            + struct.pack("<I4s", len(encoded), b"JSON") + encoded
            + struct.pack("<I4s", len(binary), b"BIN\0") + binary)


def _evaluate(engine: QQmlEngine, root, expression: str):
    qml_expression = QQmlExpression(QQmlEngine.contextForObject(root), root, expression)
    value, undefined = qml_expression.evaluate()
    assert not qml_expression.hasError(), qml_expression.error().toString()
    assert not undefined, f"Undefined QML expression: {expression}"
    return value


def check_importer_and_catalog():
    with tempfile.TemporaryDirectory(prefix="mihome-assets-") as temporary:
        root = Path(temporary)
        source, output = root / "source", root / "output"
        source.mkdir()
        glb = _minimal_glb()
        (source / "bedDouble.glb").write_bytes(glb)
        (source / "LICENSE.txt").write_text(
            "Creative Commons Zero (CC0)\n", encoding="utf-8")
        (source / "manifest.json").write_text(json.dumps({
            "package": "Test Kit", "license": "CC0-1.0", "asset_count": 1,
            "models": [],
        }), encoding="utf-8")

        imported = import_assets(source, output, ("bed",))
        target = output / "bedDouble.glb"
        assert target.read_bytes() == glb
        assert imported["license"] == "CC0-1.0"
        assert imported["furniture_types"]["bed"]["file"] == "bedDouble.glb"
        model = next(model for model in imported["models"]
                     if model["file"] == "bedDouble.glb")
        assert model["bytes"] == len(glb)
        assert model["sha256"] == hashlib.sha256(glb).hexdigest()
        assert model["bounds"] == {"min": [0, 0, 0], "max": [1, 1, 1]}
        assert import_assets(source, output, ("bed",)) == imported, \
            "Repeating an offline import must preserve metadata and asset hashes"

        bridge = AssetCatalog(asset_root=output)
        metadata = bridge.assetFor("bed")
        assert metadata["license"] == "CC0-1.0"
        runtime_file = imported["furniture_types"]["bed"].get("runtime_file", target.name)
        assert Path(metadata["source"].toLocalFile()).resolve() == (output / runtime_file).resolve()
        assert metadata["minimum"].toTuple() == (0, 0, 0)
        assert metadata["maximum"].toTuple() == (1, 1, 1)
        assert bridge.assetFor("unknown") == {}
        assert AssetCatalog(asset_root=root / "missing").assetFor("bed") == {}

        bad = source / "not-a-glb.glb"
        bad.write_bytes(b"glTF\x02\x00\x00\x00")
        try:
            validate_glb(bad.read_bytes(), bad.name)
        except ValueError:
            pass
        else:
            raise AssertionError("Malformed GLB passed validation")
        try:
            import_assets(source, output, ("not-a-furniture-type",))
        except ValueError:
            pass
        else:
            raise AssertionError("Unknown furniture types passed validation")


def _write_bed_manifest(directory: Path, *, yaw: float = 0, bounds=None):
    model = {"file": "bedDouble.glb", "bounds": bounds or {
        "min": [0, 0, 0], "max": [1, 1, 1],
    }}
    manifest = {
        "package": "Test Kit", "license": "CC0-1.0", "asset_count": 1,
        "models": [model],
        "furniture_types": {"bed": {"file": "bedDouble.glb", "yaw_offset": yaw}},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def check_shipped_asset_integrity():
    manifest = json.loads((ASSET_ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["license"] == "CC0-1.0"
    assert manifest["asset_count"] == len(manifest["models"])
    assert {entry["file"] for entry in manifest["models"]} == {
        path.name for path in ASSET_ROOT.glob("*.glb")
    }
    for entry in manifest["models"]:
        data = (ASSET_ROOT / entry["file"]).read_bytes()
        assert entry["bytes"] == len(data), entry["file"]
        assert entry["sha256"] == hashlib.sha256(data).hexdigest(), entry["file"]
        document, binary = read_glb(data)
        minimum, maximum = scene_bounds(document, binary)
        assert entry["bounds"] == {"min": minimum, "max": maximum}, entry["file"]
        if "variant" in entry:
            variant = entry["variant"]
            data = (ASSET_ROOT / variant["file"]).read_bytes()
            assert variant["bytes"] == len(data), variant["file"]
            assert variant["sha256"] == hashlib.sha256(data).hexdigest(), variant["file"]
            recolored, recolored_binary = read_glb(data)
            assert recolored_binary == binary, variant["file"]
            assert scene_bounds(recolored, recolored_binary) == [minimum, maximum]


def check_manifest_bounds_and_missing_metadata():
    document, binary = read_glb((ASSET_ROOT / "bookcaseClosedDoors.glb").read_bytes())
    lower, upper = scene_bounds(document, binary)
    assert len(document["meshes"]) > 1
    for actual, expected in zip(lower + upper, [0, 0, -0.25, 0.4, 0.85, 0]):
        assert math.isclose(actual, expected, abs_tol=1e-6), \
            "The complete bookcase bounds must include its body and both door nodes"
    catalog = AssetCatalog()
    metadata = catalog.assetFor("wardrobe")
    for actual, expected in zip(metadata["minimum"].toTuple(), lower):
        assert math.isclose(actual, expected, abs_tol=1e-6)
    for actual, expected in zip(metadata["maximum"].toTuple(), upper):
        assert math.isclose(actual, expected, abs_tol=1e-6)

    with tempfile.TemporaryDirectory(prefix="mihome-asset-metadata-") as temporary:
        directory = Path(temporary)
        (directory / "bedDouble.glb").write_bytes(_minimal_glb())
        assert AssetCatalog(asset_root=directory).assetFor("bed") == {}, \
            "A file without validated manifest bounds must use the fallback"
        cases = (
            {"min": [0, 0, 0], "max": [0, 1, 1]},
            {"min": [0, 0, 0], "max": [-1, 1, 1]},
            {"min": [0, 0, 0], "max": [math.inf, 1, 1]},
            {"min": [0, math.nan, 0], "max": [1, 1, 1]},
            {"min": [0, 0], "max": [1, 1, 1]},
        )
        for bounds in cases:
            _write_bed_manifest(directory, bounds=bounds)
            assert AssetCatalog(asset_root=directory).assetFor("bed") == {}, bounds
        (directory / "manifest.json").write_text("{broken", encoding="utf-8")
        assert AssetCatalog(asset_root=directory).assetFor("bed") == {}
        for malformed in ([], None, {"license": "CC0-1.0", "models": [],
                                    "furniture_types": []}):
            (directory / "manifest.json").write_text(json.dumps(malformed), encoding="utf-8")
            assert AssetCatalog(asset_root=directory).assetFor("bed") == {}


def _create_wrapper(engine: QQmlEngine, kind: str = "bed"):
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(_WRAPPER)))
    assert component.isReady(), [error.toString() for error in component.errors()]
    root = component.createWithInitialProperties({
        "type": kind, "w": 1.2, "d": 0.64, "h": 0.78,
    })
    assert root is not None, [error.toString() for error in component.errors()]
    return component, root


def _wait_for_asset(root, expected: bool):
    for _ in range(300):
        app.processEvents()
        if root.property("usingAsset") is expected:
            return
        QTest.qWait(10)
    assert root.property("usingAsset") is expected, \
        f"GLB runtime did not reach expected state; error={root.property('assetError')}"


def _flush_deletions():
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _assert_transformed_bounds(engine: QQmlEngine, root):
    minimum = root.property("sourceMinimum")
    maximum = root.property("sourceMaximum")
    corners = []
    for coords in itertools.product(*zip(minimum.toTuple(), maximum.toTuple())):
        expression = "imported.mapPositionToScene(Qt.vector3d(%s, %s, %s))" % coords
        corners.append(_evaluate(engine, root, expression).toTuple())
    actual_min = [min(point[axis] for point in corners) for axis in range(3)]
    actual_max = [max(point[axis] for point in corners) for axis in range(3)]
    for actual, expected in zip(actual_min, [-60, 0, -32]):
        assert math.isclose(actual, expected, abs_tol=1e-3), (actual_min, actual_max)
    for actual, expected in zip(actual_max, [60, 78, 32]):
        assert math.isclose(actual, expected, abs_tol=1e-3), (actual_min, actual_max)


def check_yaw_normalization():
    with tempfile.TemporaryDirectory(prefix="mihome-asset-yaw-") as temporary:
        directory = Path(temporary)
        (directory / "bedDouble.glb").write_bytes((ASSET_ROOT / "bedDouble.glb").read_bytes())
        document, binary = read_glb((directory / "bedDouble.glb").read_bytes())
        minimum, maximum = scene_bounds(document, binary)
        for yaw in (0, 90, -90, 180):
            _write_bed_manifest(directory, yaw=yaw, bounds={"min": minimum, "max": maximum})
            engine = QQmlEngine()
            catalog = AssetCatalog(engine, asset_root=directory)
            engine.rootContext().setContextProperty("SceneAssets", catalog)
            component, root = _create_wrapper(engine)
            _wait_for_asset(root, True)
            _assert_transformed_bounds(engine, root)
            root.deleteLater()
            component.deleteLater()
            engine.deleteLater()
            _flush_deletions()


def check_runtime_loader_and_fallback():
    engine = QQmlEngine()
    warnings: list[str] = []
    engine.warnings.connect(
        lambda errors: warnings.extend(error.toString() for error in errors))
    catalog = AssetCatalog(engine)
    engine.rootContext().setContextProperty("SceneAssets", catalog)
    component, root = _create_wrapper(engine)
    _wait_for_asset(root, True)

    extents = [_evaluate(engine, root, name) for name in
               ("extentX", "extentY", "extentZ")]
    assert all(value > 0 for value in extents)
    scale = _evaluate(engine, root, "fitScale")
    assert all(math.isfinite(value) and value > 0 for value in scale.toTuple())
    _assert_transformed_bounds(engine, root)
    assert root.property("showingFallback") is False
    for _ in range(20):
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not root.findChildren(RoundedBoxGeometry), \
        "Successful GLB load retained the procedural fallback geometry"
    assert not warnings, warnings

    # The sample floor plan can deliberately select the maintained rounded
    # presentation for soft goods while keeping the catalogue metadata ready.
    root.setProperty("preferAsset", False)
    app.processEvents()
    assert root.property("usingAsset") is False
    assert root.property("showingFallback") is True
    assert root.findChildren(RoundedBoxGeometry), \
        "Soft presentation did not activate the procedural furniture"

    root.deleteLater()
    component.deleteLater()
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    # An omitted package asset returns empty catalog data and still creates a
    # procedural model without waiting for an import or showing an error.
    with tempfile.TemporaryDirectory(prefix="mihome-missing-asset-") as temporary:
        missing_engine = QQmlEngine()
        _write_bed_manifest(Path(temporary))
        missing_catalog = AssetCatalog(missing_engine, asset_root=Path(temporary))
        missing_engine.rootContext().setContextProperty("SceneAssets", missing_catalog)
        missing_component, missing_root = _create_wrapper(missing_engine)
        app.processEvents()
        assert missing_root.property("usingAsset") is False
        assert missing_root.property("showingFallback") is True
        assert not missing_root.property("assetError")
        assert missing_root.findChildren(RoundedBoxGeometry), \
            "Missing catalogue asset did not create the procedural fallback"
        missing_root.deleteLater()
        missing_component.deleteLater()
        missing_engine.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    # A bad file still has a catalogue entry, but RuntimeLoader must expose the
    # existing procedural furniture while its source is in the error state.
    with tempfile.TemporaryDirectory(prefix="mihome-bad-asset-") as temporary:
        root_dir = Path(temporary)
        (root_dir / "bedDouble.glb").write_bytes(b"not a GLB")
        _write_bed_manifest(root_dir)
        error_engine = QQmlEngine()
        error_catalog = AssetCatalog(error_engine, asset_root=root_dir)
        error_engine.rootContext().setContextProperty("SceneAssets", error_catalog)
        error_component, error_root = _create_wrapper(error_engine)
        for _ in range(300):
            app.processEvents()
            if error_root.property("assetError"):
                break
            QTest.qWait(10)
        assert error_root.property("usingAsset") is False
        assert error_root.property("showingFallback") is True
        assert error_root.property("assetError"), "Invalid GLB did not report an error"
        assert error_root.findChildren(RoundedBoxGeometry), \
            "Failed GLB did not create the procedural fallback geometry"
        error_root.deleteLater()
        error_component.deleteLater()
        error_engine.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


assert FURNITURE_ASSETS
assert all((ASSET_ROOT / spec.filename).is_file()
           for spec in FURNITURE_ASSETS.values()), "A curated Kenney GLB is missing"
check_importer_and_catalog()
check_shipped_asset_integrity()
check_manifest_bounds_and_missing_metadata()
check_yaw_normalization()
check_runtime_loader_and_fallback()
print("SCENE ASSETS PASS: import metadata, complete bounds, yaw normalization and safe fallback")
