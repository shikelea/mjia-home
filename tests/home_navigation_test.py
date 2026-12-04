"""Account/home scoped navigation, local room semantics and durable failure behavior."""

import copy
import os
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication
from app.core import settings_store
from app.core.device_categories import is_light
from app.core.models import DeviceInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM, STATE_READY, STATE_LOGGED_OUT
from tests.fakes import FakeJobs

app = QCoreApplication([])
account = account_scope("navigation-test")
homes = [{"id": key, "name": "同名家庭", "roomlist": [
    {"id": "living", "name": "客厅"}, {"id": "bed", "name": "卧室"},
    {"id": "empty", "name": "空房间"}]} for key in ("a", "b")]
devices = [DeviceInfo(key, "灯", "yeelink.light.test", "同名家庭", "客厅", True,
    home_id=key, room_id="living") for key in ("a", "b")]


class Service:
    pass


vm = AppVM(Service(), FakeJobs(), FakeJobs())
for name in ("_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kw: None)
vm._room_catalog = make_catalog(account, homes)
vm._set_state(STATE_READY, "")
vm._apply_devices(devices, {})
assert vm.navigationEditable and vm.currentHome == "home:a"
assert vm.room_label("home:a/room:living") == "客厅"
assert vm.binding_for_room("home:a/room:living")["roomId"] == "living"
original_catalog = vm.roomCatalog
original = vm.rooms[:]
order = original[::-1]
hidden = ["home:a/room:empty"]
assert vm.save_navigation(order, hidden)
assert vm.rooms == order and hidden[0] not in vm.navigationRooms
vm.select_room("home:a/room:living")
assert vm.save_navigation(order, [vm.currentRoom]) and vm.currentRoom == ""
assert vm.name_navigation_room("书房", "home:a/room:living")
assert vm.room_label("home:a/room:living") == "书房"
assert vm.roomCatalog == original_catalog, "A local alias modified the cloud catalogue"
assert not vm.name_navigation_room("卧室", ""), "Duplicate room label was accepted"
local = vm.name_navigation_room("儿童房", "")
assert local.startswith("home:a/local:") and local in vm.rooms
assert vm.binding_for_room(local) == {}, "A local room pretended to be a cloud room"
vm.select_room(local)
assert not vm.visibleDevices and len(vm.devices) == 1
assert vm.name_navigation_room("儿童房改名", local) == local
assert not vm.name_navigation_room("", "") and not vm.name_navigation_room("长" * 31, "")
before = copy.deepcopy(vm.navigationPreferences)
assert not vm.save_navigation(order, []) and vm.navigationPreferences == before, "Stale order dropped an added room"
assert not vm.save_navigation(vm.rooms + [vm.rooms[0]], [])
assert not vm.save_navigation(vm.rooms, ["home:b/room:living"])
with patch.object(settings_store, "set_home_navigation", side_effect=OSError("disk full")):
    assert not vm.save_navigation(vm.rooms[::-1], [])
    assert not vm.name_navigation_room("失败的房间", "")
assert vm.navigationPreferences == before, "A failed durable save mutated live navigation"
assert vm.select_home("home:b") and local not in vm.rooms
assert vm.navigationPreferences["hidden"] == []
assert vm.room_label("home:b/room:living") == "客厅"
assert vm.select_home("home:a") and local in vm.rooms
assert vm.navigationPreferences == before
# Logging out or starting a new catalogue load cannot mutate the previous scope.
vm._set_state(STATE_LOGGED_OUT, "")
assert not vm.navigationEditable and not vm.name_navigation_room("上个账号", "")
vm._room_catalog = make_catalog(account, homes)
vm._set_state(STATE_READY, "")
vm._apply_devices(devices, {})
# Reloading devices and cloud room display names preserves stable local IDs.
vm._apply_devices(devices, {})
assert vm.navigationPreferences == before
vm._room_catalog = make_catalog(account_scope("other-user"), homes)
vm._apply_devices(devices, {})
assert local not in vm.rooms and vm.navigationPreferences["hidden"] == []
vm._room_catalog = {"account": "", "rooms": []}
vm._apply_devices(devices, {})
assert not vm.navigationEditable and not vm.name_navigation_room("未登录", "")

lamp = copy.copy(devices[0])
assert is_light(lamp)
lamp.model, lamp.name = "test.aircondition.v1", "带灯的空调"
assert not is_light(lamp)
lamp.spec_type = "urn:miot-spec-v2:device:light:0000:test:1"
assert is_light(lamp)
lamp.spec_type = "urn:miot-spec-v2:device:air-conditioner:0000:test:1"
lamp.model = "yeelink.light.test"
assert not is_light(lamp), "A model fallback overrode an authoritative non-light type"
vm.shutdown()
print("HOME NAVIGATION PASS: scoped persistence, order, hiding, aliases, local IDs, stale saves, failed writes and light categories")
