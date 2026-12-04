# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline process-triggered automation rules and value validation."""

import os
import copy
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from pathlib import Path

from tests._isolate import isolate
DATA = isolate()

from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from app.core import orchestration_canvas, orchestration_store
from app.core.models import DeviceDetail, DeviceInfo, PropInfo, SceneInfo
from app.core.process_monitor import normalize_process_name, process_counts
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.orchestration_controller import (
    OrchestrationController, property_option, validate_property_value,
)
from tests.fakes import FakeJobs

app = QCoreApplication.instance() or QCoreApplication([])


class Service:
    def __init__(self):
        self.scene_calls = []
        self.writes = []
        self.props = [
            PropInfo("on", "开关", "bool", True, True),
            PropInfo("mode", "模式", "uint", True, True,
                     value_list=[{"value": 0, "description": "自动"},
                                 {"value": 1, "description": "制冷"}]),
            PropInfo("brightness", "亮度", "int", True, True, (1, 100, 5)),
            PropInfo("temperature", "温度", "int", True, False, (16, 30, 1)),
            PropInfo("unbounded", "无范围", "int", True, True),
        ]

    def device_detail(self, did):
        return DeviceDetail(did, "书房灯", "test.light", list(self.props), [])

    def run_scene(self, scene):
        self.scene_calls.append((scene.scene_id, scene.home_id))

    def write_prop(self, did, name, value):
        self.writes.append((did, name, value))


def make_controller(process_names):
    orchestration_store.save([])
    service, jobs = Service(), FakeJobs()
    vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
    vm._homes = [{"key": "home:h1", "homeId": "h1", "name": "家"},
                 {"key": "home:h2", "homeId": "h2", "name": "另一家庭"}]
    vm._current_home = "home:h2"
    vm._devices = [DeviceVM(DeviceInfo("lamp", "书房灯", "test.light", "家", "书房",
                                       True, home_id="h1"), False, parent=vm,
                            commands=vm._commands)]
    vm._by_did = {device.did: device for device in vm._devices}
    vm._scenes = [SceneInfo("scene-home-1", "回家", "h1", "家")]
    vm._set_state(STATE_READY, "")
    controller = OrchestrationController(
        vm, process_scanner=lambda: list(process_names), scan_jobs=FakeJobs(), auto_start=False)
    controller._read_processes(detect=False)
    controller._scan_jobs.drain()
    return vm, service, jobs, controller


def check_process_names():
    assert normalize_process_name(r"C:\Program Files\Editor\Editor.EXE") == "editor.exe"
    assert not normalize_process_name("  ")
    assert process_counts(["Editor.exe", "editor.EXE", "other.exe", ""]) == [
        {"name": "Editor.exe", "key": "editor.exe", "count": 2},
        {"name": "other.exe", "key": "other.exe", "count": 1}]


def check_property_values():
    service = Service()
    options = {prop.name: property_option(prop) for prop in service.props}
    assert options["on"]["type"] == "bool"
    assert options["mode"]["options"] == [
        {"value": 0, "label": "自动"}, {"value": 1, "label": "制冷"}]
    assert options["brightness"]["integer"]
    assert options["temperature"] is None and options["unbounded"] is None
    assert validate_property_value(options["on"], True) is True
    assert validate_property_value(options["on"], 1) is None
    assert validate_property_value(options["mode"], 1) == 1
    assert validate_property_value(options["mode"], "1") is None
    assert validate_property_value(options["brightness"], 27) is None
    assert validate_property_value(options["brightness"], 31.0) == 31
    assert validate_property_value(options["brightness"], 101) is None


def check_store_and_revision():
    rule = orchestration_store.add({
        "process_name": r"C:\Apps\Editor.EXE", "process_label": "Editor.EXE",
        "action_type": "scene", "scene_id": "s1", "home_id": "h1",
        "scene_name": "回家", "enabled": True,
    })
    assert rule["process_name"] == "editor.exe" and rule["revision"]
    assert orchestration_store.set_enabled(rule["id"], False)
    disabled = orchestration_store.load()[0]
    assert not disabled["enabled"] and disabled["revision"] != rule["revision"]
    assert orchestration_store.remove(rule["id"])
    assert orchestration_store.load() == []
    saved = Path(DATA, "orchestrations.json").read_bytes()
    with patch("app.core._json_store.os.replace", side_effect=PermissionError("file locked")):
        try:
            orchestration_store.add({
                "process_name": "editor.exe", "action_type": "scene",
                "scene_id": "s1", "home_id": "h1"})
        except OSError:
            pass
        else:
            raise AssertionError("failed automation save reported success")
    assert orchestration_store.load() == []
    assert Path(DATA, "orchestrations.json").read_bytes() == saved
    assert not list(Path(DATA).glob("orchestrations.json.*.tmp"))


def check_scene_process_edge_and_cancellation():
    vm, service, jobs, controller = make_controller(["Explorer.EXE", "MiHome.exe"])
    assert controller.add_rule({
        "process_name": "editor.exe", "process_label": "Editor.EXE",
        "action_type": "scene", "scene_id": "scene-home-1", "home_id": "h1"})
    assert controller.rules[0]["available"]

    names = ["Explorer.EXE", "MiHome.exe", "EDITOR.EXE"]
    controller._scanner = lambda: list(names)
    controller._poll_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 1
    jobs.drain()
    assert service.scene_calls == [("scene-home-1", "h1")]
    assert not vm._running_scenes

    controller._poll_processes()
    controller._scan_jobs.drain()
    assert not jobs.tasks, "a second process instance triggered the same start edge"
    names.remove("EDITOR.EXE")
    controller._poll_processes()
    controller._scan_jobs.drain()
    names.append("editor.exe")
    controller._poll_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 1
    rule_id = controller.rules[0]["id"]
    assert controller.set_rule_enabled(rule_id, False)
    jobs.drain()
    assert service.scene_calls == [("scene-home-1", "h1")], \
        "a queued rule ran after being disabled"
    assert not vm._running_scenes and "失败" not in controller.message
    controller.shutdown()
    vm.shutdown()


def check_device_property_process_action():
    vm, service, jobs, controller = make_controller(["explorer.exe"])
    controller.load_device_properties("lamp")
    assert controller.propertiesLoading
    jobs.drain()
    assert controller.propertiesDid == "lamp"
    assert [item["name"] for item in controller.properties] == ["on", "mode", "brightness"]
    assert controller.add_rule({
        "process_name": "editor.exe", "action_type": "property", "did": "lamp",
        "property": "brightness", "value": 31})
    names = ["explorer.exe", "editor.exe"]
    controller._scanner = lambda: list(names)
    controller._poll_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 1
    jobs.drain()
    assert service.writes == [("lamp", "brightness", 31)]
    assert vm._commands.revision("lamp", "brightness") >= 2
    controller.shutdown()
    vm.shutdown()


def check_manual_scan_detects_new_process():
    vm, service, jobs, controller = make_controller(["explorer.exe"])
    controller.add_rule({
        "process_name": "editor.exe", "action_type": "scene",
        "scene_id": "scene-home-1", "home_id": "h1"})
    controller._scanner = lambda: ["explorer.exe", "editor.exe"]
    controller.scan_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 1
    jobs.drain()
    assert service.scene_calls == [("scene-home-1", "h1")]
    controller.shutdown()
    vm.shutdown()


def check_parallel_scene_rules_survive_catalog_updates():
    vm, service, jobs, controller = make_controller(["explorer.exe"])
    vm._scenes.append(SceneInfo("scene-home-2", "离家", "h1", "家"))
    for process_name, scene_id, scene_name in (
        ("editor.exe", "scene-home-1", "回家"),
        ("browser.exe", "scene-home-2", "离家"),
    ):
        assert controller.add_rule({
            "process_name": process_name, "action_type": "scene",
            "scene_id": scene_id, "home_id": "h1", "scene_name": scene_name})
    names = ["explorer.exe", "editor.exe", "browser.exe"]
    controller._scanner = lambda: list(names)
    controller._poll_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 2
    vm.devicesChanged.emit()
    vm.scenesChanged.emit()
    assert all(not handle.cancelled for handle in jobs._handles)
    jobs.drain()
    assert service.scene_calls == [("scene-home-2", "h1"), ("scene-home-1", "h1")]
    assert not vm._running_scenes and not controller._pending
    controller.shutdown()
    vm.shutdown()


def check_removed_device_and_logged_out_scene_are_not_executed():
    vm, service, jobs, controller = make_controller(["explorer.exe"])
    controller.load_device_properties("lamp")
    jobs.drain()
    assert controller.add_rule({
        "process_name": "editor.exe", "action_type": "property", "did": "lamp",
        "property": "brightness", "value": 31})
    controller._scanner = lambda: ["explorer.exe", "editor.exe"]
    controller._poll_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 1
    vm._devices.clear()
    vm._by_did.clear()
    vm.devicesChanged.emit()
    jobs.drain()
    assert service.writes == []
    assert not controller._pending
    controller.shutdown()
    vm.shutdown()

    vm, service, jobs, controller = make_controller(["explorer.exe"])
    assert controller.add_rule({
        "process_name": "editor.exe", "action_type": "scene",
        "scene_id": "scene-home-1", "home_id": "h1"})
    controller._scanner = lambda: ["explorer.exe", "editor.exe"]
    controller._poll_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 1
    vm._set_state("logged_out", "已退出")
    jobs.drain()
    assert service.scene_calls == []
    assert not vm._running_scenes and not controller._pending
    controller.shutdown()
    vm.shutdown()


def check_canvas_migration_atomicity_and_execution():
    vm, service, jobs, controller = make_controller(["explorer.exe"])
    assert controller.add_rule({"process_name": "editor.exe", "action_type": "scene",
                                "scene_id": "scene-home-1", "home_id": "h1"})
    old_rule = controller.rules[0]
    canvas = controller.canvas
    assert len(canvas["nodes"]) == 2 and len(canvas["edges"]) == 1
    canvas["nodes"][0]["x"] = 180
    assert controller.save_canvas(canvas)
    assert controller.rules[0]["revision"] == old_rule["revision"], "Moving nodes invalidated a queued execution"
    assert controller.canvas["nodes"][0]["x"] == 180
    controller.load_device_properties("lamp"); jobs.drain()
    source = canvas["nodes"][0]["id"]
    for identifier, prop, value in (("power-node", "on", True), ("bright-node", "brightness", 31)):
        canvas["nodes"].append({"id": identifier, "kind": "property", "x": 500, "y": 400,
                                "config": {"did": "lamp", "property": prop, "value": value}})
        canvas["edges"].append({"id": identifier + "-edge", "source": source, "target": identifier, "enabled": True})
    assert controller.save_canvas(canvas)
    previous = controller.rules
    controller._scanner = lambda: ["explorer.exe", "editor.exe"]
    controller.scan_processes()
    controller._scan_jobs.drain()
    assert len(jobs.tasks) == 3, "Power-on suppressed the brightness node on the same device"
    jobs.drain()
    assert service.scene_calls == [("scene-home-1", "h1")]
    assert service.writes == [("lamp", "on", True), ("lamp", "brightness", 31)]
    assert not controller._pending and not vm.device("lamp").busy
    # Old entry points can still enable/remove rules while retaining geometry.
    assert controller.set_rule_enabled(old_rule["id"], False)
    assert controller.canvas["nodes"][0]["x"] == 180
    canvas = controller.canvas
    assert not canvas["edges"][0]["enabled"]
    snapshot = Path(DATA, "orchestrations.json").read_bytes()
    canvas["nodes"][0]["x"] = 300
    with patch("app.core._json_store.os.replace", side_effect=PermissionError("locked")):
        assert not controller.save_canvas(canvas)
    assert Path(DATA, "orchestrations.json").read_bytes() == snapshot
    assert controller.canvas["nodes"][0]["x"] == 180
    # An invalid target/range must reject the entire graph, preserving all rules.
    canvas["nodes"][-1]["config"]["value"] = 27
    assert not controller.save_canvas(canvas)
    assert Path(DATA, "orchestrations.json").read_bytes() == snapshot
    for mutate in (lambda item: item["edges"].append(dict(item["edges"][0])),
                   lambda item: item["edges"][0].update(target="missing"),
                   lambda item: item["nodes"][0].update(x=float("nan")),
                   lambda item: item["edges"][0].update(source=item["nodes"][1]["id"])):
        invalid = copy.deepcopy(controller.canvas)
        mutate(invalid)
        assert not controller.save_canvas(invalid)
        assert Path(DATA, "orchestrations.json").read_bytes() == snapshot
    vm.device("lamp").set_online(False)
    assert controller.save_canvas(controller.canvas), "Existing offline nodes could not be moved/disabled"
    assert len(controller.rules) == len(previous)
    assert orchestration_canvas.from_rules([]) == {"nodes": [], "edges": []}
    controller.shutdown(); vm.shutdown()


def check_canvas_parallel_capability_loading():
    vm, service, jobs, controller = make_controller(["explorer.exe"])
    second = DeviceVM(DeviceInfo("lamp2", "另一盏灯", "test.light", "家", "书房", True,
                                home_id="h1"), False, parent=vm, commands=vm._commands)
    vm._devices.append(second); vm._by_did["lamp2"] = second
    controller.load_device_properties("lamp")
    controller.load_device_properties("lamp2")
    controller.load_device_properties("lamp")
    assert len(jobs.tasks) == 2, "Repeated node selection duplicated capability requests"
    jobs.drain()
    assert controller.device_property_options("lamp") and controller.device_property_options("lamp2")
    assert controller.propertiesDid == "lamp" and not controller.propertiesLoading
    controller.shutdown(); vm.shutdown()


for check in (check_process_names, check_property_values, check_store_and_revision,
              check_scene_process_edge_and_cancellation,
              check_device_property_process_action,
              check_manual_scan_detects_new_process,
              check_parallel_scene_rules_survive_catalog_updates,
              check_removed_device_and_logged_out_scene_are_not_executed,
              check_canvas_migration_atomicity_and_execution, check_canvas_parallel_capability_loading):
    check()
    print(check.__name__, "PASS", flush=True)
print("PROCESS ORCHESTRATION PASS")
