"""One-family presentation and command isolation using live catalogue IDs."""

import os
import copy
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication
from app.core.models import DeviceInfo, SceneInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM, STATE_READY
from tests.fakes import FakeJobs

app = QCoreApplication([])
account = account_scope("home-scope-test")
homes = [{"id": "a", "name": "我的家", "roomlist": [{"id": "r", "name": "客厅"}]},
         {"id": "b", "name": "我的家", "roomlist": [{"id": "r", "name": "客厅"}]},
         {"id": "empty", "name": "空家庭", "roomlist": [{"id": "empty", "name": "空房间"}]}]
devices = [DeviceInfo("lamp-a", "灯", "test", "我的家", "客厅", True, home_id="a", room_id="r"),
           DeviceInfo("lamp-b", "灯", "test", "我的家", "客厅", True, home_id="b", room_id="r")]


class Service:
    def __init__(self): self.calls = []
    def spec_has_published_functions(self, _spec): return True
    def set_power_state(self, did, state): self.calls.append((did, state))
    def run_scene(self, scene): self.calls.append(("scene", scene.home_id))


jobs, service = FakeJobs(), Service()
vm = AppVM(service, jobs, FakeJobs())
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *a, **kw: None)
vm._room_catalog = make_catalog(account, homes)
vm._set_state(STATE_READY, "")
vm._apply_devices(devices, {"lamp-a": True, "lamp-b": True})
vm._scenes = [SceneInfo("scene-a", "回家", "a"), SceneInfo("scene-b", "回家", "b")]
assert vm.currentHome == "home:a" and vm.currentHomeName
assert len(vm.homes) == 3 and len(vm.devices) == 1 and vm.deviceCount == 1
assert vm.onCount == 1 and vm.rooms == ["home:a/room:r"]
assert [s["scene_id"] for s in vm.scenes] == ["scene-a"]
assert vm.turn_off_room("home:b/room:r") == 0
assert vm.turn_off_room("") == 1
jobs.drain()
assert service.calls == [("lamp-a", False)], "Whole-home action escaped the selected family"
vm.run_scene("scene-b")
assert not jobs.tasks, "A hidden foreign-home scene was executable"
assert not vm.select_bound_room({"account":account,"homeId":"b","roomId":"r"})
assert vm.currentHome == "home:a" and vm.currentRoom == ""
vm.select_room("home:b/room:r")
assert vm.currentRoom == ""
assert not vm.select_home("invalid") and vm.currentHome == "home:a"
assert vm.select_home("home:b")
assert [d.did for d in vm.visibleDevices] == ["lamp-b"]
assert vm.rooms == ["home:b/room:r"] and vm.currentRoom == ""
assert [s["scene_id"] for s in vm.scenes] == ["scene-b"]
vm.run_scene("scene-b"); jobs.drain()
assert service.calls[-1] == ("scene", "b")
assert vm.select_home("home:empty") and not vm.devices and not vm.visibleDevices
assert vm.rooms == ["home:empty/room:empty"]
assert vm.deviceCount == 0 and vm.onCount == 0 and not vm.scenes
assert vm.turn_off_room("") == 0
vm._apply_devices(devices, {})
assert vm.currentHome == "home:empty", "Refreshing reset a still-valid empty family"
# Removing a home explicitly selects one available family and clears its room.
vm._room_catalog = make_catalog(account, homes[:2])
vm._apply_devices(devices, {})
assert vm.currentHome == "home:a" and vm.currentRoom == ""
# A display-name refresh is distinct from selecting another home. It must
# notify QML without firing the selection signal (which closes detail pages).
home_events, name_events = [], []
vm.currentHomeChanged.connect(lambda: home_events.append(vm.currentHome))
vm.currentHomeNameChanged.connect(lambda: name_events.append(vm.currentHomeName))
renamed_homes = copy.deepcopy(homes[:2])
renamed_homes[0]["name"] = "新的家庭名称"
vm._room_catalog = make_catalog(account, renamed_homes)
vm.select_room("home:a/room:r")
vm._apply_devices(devices, {})
assert vm.currentHomeName == "新的家庭名称" and name_events == ["新的家庭名称"]
assert not home_events and vm.currentRoom == "home:a/room:r"
vm._apply_devices(devices, {})
assert name_events == ["新的家庭名称"], "An unchanged refresh emitted a name change"
assert vm.select_home("home:b")
assert home_events == ["home:b"] and name_events[-1] == vm.currentHomeName
vm.shutdown()
print("HOME SCOPE PASS: same-name homes, empty homes, devices, rooms, scenes, bindings, command scope and refresh")
