# SPDX-License-Identifier: GPL-3.0-or-later
"""QML-facing floor plan state and persistence status."""

from __future__ import annotations

import tempfile
from pathlib import Path

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine

from app.core.floor_plan_store import FloorPlanStore
from app.qmlbridge.floor_plan_controller import FloorPlanController

app = QGuiApplication([])


def sample_plan() -> dict:
    return {
        "wallHeight": 2.15,
        "wallThickness": 0.028,
        "floor": {"w": 4.0, "d": 5.0, "color": "#7b90b9",
                  "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                              {"x": 4, "z": 5}, {"x": 0, "z": 5}],
                  "regions": [{"id": "living", "name": "Living", "color": "#8194bc",
                               "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                                           {"x": 4, "z": 2}, {"x": 0, "z": 2}]}]},
        "walls": [{"x1": 0, "z1": 0, "x2": 0, "z2": 5, "kind": "exterior",
                   "openings": [{"type": "window", "at": 0.4, "w": 1.0,
                                 "h": 1.2, "sill": 0.5}]}],
        "furniture": [{"type": "sofa", "cx": 2, "cz": 3.1, "w": 2.2,
                       "d": 0.9, "h": 0.8, "rot": -90, "color": "#a2aec5"}],
    }


def check_initialize_prefers_saved_plan_and_is_one_shot() -> None:
    with tempfile.TemporaryDirectory(prefix="mihome-controller-") as temporary:
        store = FloorPlanStore(Path(temporary) / "floor_plan.json")
        saved = sample_plan()
        saved["floor"]["color"] = "#123456"
        store.save(saved)
        default = sample_plan()
        default["floor"]["color"] = "#abcdef"
        controller = FloorPlanController(store=store)
        changed: list[str] = []
        controller.planChanged.connect(lambda: changed.append("plan"))
        controller.statusChanged.connect(lambda: changed.append("status"))
        controller.hasSavedPlanChanged.connect(lambda: changed.append("saved"))
        controller.initialize(default)
        assert controller.plan["floor"]["color"] == "#123456"
        assert controller.hasSavedPlan is True
        assert controller.status == "已载入本地户型"
        assert set(changed) == {"plan", "status", "saved"}
        count = len(changed)
        controller.initialize(default)
        assert len(changed) == count, "Repeated QML initialization must be ignored"
        exposed = controller.plan
        exposed["floor"]["color"] = "#ffffff"
        assert controller.plan["floor"]["color"] == "#123456", \
            "QML getter must return a detached plan snapshot"


def check_save_reload_and_failure_status() -> None:
    with tempfile.TemporaryDirectory(prefix="mihome-controller-save-") as temporary:
        path = Path(temporary) / "floor_plan.json"
        store = FloorPlanStore(path)
        plan = sample_plan()
        controller = FloorPlanController(plan, store=store)
        initial_plan = controller.plan
        assert controller.status == "默认户型（尚未保存）"
        assert controller.hasSavedPlan is False
        assert controller.validationError(plan) == ""
        invalid_geometry = sample_plan()
        invalid_geometry["floor"]["regions"][0]["outline"][1]["x"] = 5.0
        validation_error = controller.validationError(invalid_geometry)
        assert "floor.regions[0].outline" in validation_error
        assert controller.status == "默认户型（尚未保存）"
        assert controller.plan == initial_plan, \
            "Draft validation changed the stored controller plan"

        changed = sample_plan()
        changed["walls"].clear()
        changed["floor"]["color"] = "#d2c7ba"
        assert controller.save(changed) is True
        assert controller.status == "户型已保存"
        assert controller.hasSavedPlan is True
        assert controller.plan["floor"]["color"] == "#d2c7ba"
        changed["floor"]["color"] = "#ffffff"
        assert controller.plan["floor"]["color"] == "#d2c7ba"

        path.write_text("{broken", encoding="utf-8")
        assert controller.reload() is False
        assert controller.hasSavedPlan is False
        assert "原文件已保留" in controller.status
        preserved = path.read_bytes()
        assert controller.save(changed) is False
        assert "保存失败" in controller.status
        assert path.read_bytes() == preserved, "Failed Save overwrote damaged user data"

        path.unlink()
        assert controller.reload() is False
        assert controller.plan["floor"]["color"] == "#7b90b9"
        assert controller.status == "默认户型（尚未保存）"


def check_initialization_with_bad_default_is_reported() -> None:
    with tempfile.TemporaryDirectory(prefix="mihome-controller-invalid-") as temporary:
        controller = FloorPlanController(store=FloorPlanStore(
            Path(temporary) / "floor_plan.json"))
        controller.initialize({"floor": []})
        assert not controller.plan
        assert "默认户型无效" in controller.status
        assert controller.save(sample_plan()) is True


def check_qml_variant_map_list_conversion() -> None:
    qml_plan = """
import QtQml
QtObject {
    property var sample: ({
        wallHeight: 2.15,
        wallThickness: 0.028,
        floor: ({
            w: 4, d: 5, color: "#7b90b9",
            outline: [{x: 0, z: 0}, {x: 4, z: 0}, {x: 4, z: 5}, {x: 0, z: 5}],
            regions: []
        }),
        walls: [{
            x1: 0, z1: 0, x2: 0, z2: 5, kind: "exterior",
            openings: [{type: "door", at: 0.5, w: 0.8, h: 2, sill: 0, frame: false}]
        }],
        furniture: [{
            type: "bed", cx: 2, cz: 2.5, w: 1.5, d: 2, h: 0.6, rot: 90, color: "#b7b0b6"
        }]
    })
    property bool saved: false
    Component.onCompleted: {
        FloorPlanStore.initialize(sample)
        saved = FloorPlanStore.save(sample)
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="mihome-qml-plan-") as temporary:
        store = FloorPlanStore(Path(temporary) / "floor_plan.json")
        controller = FloorPlanController(store=store)
        engine = QQmlEngine()
        engine.rootContext().setContextProperty("FloorPlanStore", controller)
        component = QQmlComponent(engine)
        component.setData(qml_plan.encode("utf-8"),
                          QUrl.fromLocalFile(str(Path(temporary) / "PlanTest.qml")))
        assert component.status() == QQmlComponent.Status.Ready, \
            "QML test component failed to parse: " + component.errorString()
        obj = component.create()
        assert obj is not None, "QML test component failed to create: " + component.errorString()
        assert obj.property("saved") is True, "QML QVariantMap did not reach save()"
        assert controller.hasSavedPlan is True
        saved = controller.plan
        assert saved["floor"]["outline"][2] == {"x": 4.0, "z": 5.0}
        assert saved["walls"][0]["openings"][0]["frame"] is False
        assert saved["furniture"][0]["type"] == "bed"
        engine.deleteLater()



check_initialize_prefers_saved_plan_and_is_one_shot()
check_save_reload_and_failure_status()
check_initialization_with_bad_default_is_reported()
check_qml_variant_map_list_conversion()
print("FLOOR PLAN CONTROLLER PASS: QML conversion, initialization and recovery")
