"""Scoped, durable card edits plus mixed-span geometry and stable drop targets."""

from pathlib import Path
from unittest.mock import patch

from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine

from app.core import settings_store
from app.core.home_cards import HomeCards
from app.core.models import DeviceInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM, STATE_LOGGED_OUT, STATE_READY
from tests.fakes import FakeJobs

app = QCoreApplication([])
account = account_scope("card-layout-test")
homes = [{"id": home, "name": "同名家庭", "roomlist": [
    {"id": "r1", "name": "客厅"}, {"id": "r2", "name": "卧室"}]} for home in ("a", "b")]
devices = [DeviceInfo(str(i), "设备"+str(i), "test.light.v1", "同名家庭", "客厅" if i % 2 == 0 else "卧室",
                       True, home_id="a", room_id="r1" if i % 2 == 0 else "r2") for i in range(6)]
devices.append(DeviceInfo("b", "别家的设备", "test", "同名家庭", "客厅", True, home_id="b", room_id="r1"))


class Service:
    def spec_has_published_functions(self, spec): return True


vm = AppVM(Service(), FakeJobs(), FakeJobs())
for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons", "load_scenes"):
    setattr(vm, name, lambda *args, **kwargs: None)
vm._room_catalog = make_catalog(account, homes)
vm._set_state(STATE_READY, "")
vm._apply_devices(devices, {})
scope = vm.homeCardScope
assert vm.homeCardsEditable and scope and not vm.homeCardSizes
original = [device.did for device in vm.homeCardDevices]
assert original == [str(i) for i in range(6)]
new_order = ["3", "0", "1", "2", "5", "4"]
assert vm.reorder_home_cards(scope, new_order)
assert [device.did for device in vm.homeCardDevices] == new_order
assert [device.did for device in vm.visibleDevices] == original, "Homepage edits changed the 3D device list"
for size in ("wide", "tall", "large", "normal"):
    assert vm.resize_home_card(scope, "0", size)
    assert vm.homeCardSizes.get("0", "normal") == size
assert vm.resize_home_card(scope, "0", "large")
snapshot = settings_store.get_home_cards(account, "home:a")
snapshot["sizes"]["0"] = "bad"
assert vm.homeCardSizes["0"] == "large", "A caller mutated live card state"

# Sorting a filtered room replaces only that room's slots in the whole home.
vm.select_room("home:a/room:r1")
assert [device.did for device in vm.homeCardDevices] == ["0", "2", "4"]
assert vm.reorder_home_cards(scope, ["4", "0", "2"])
vm.select_room("")
assert [device.did for device in vm.homeCardDevices] == ["3", "4", "1", "0", "5", "2"]
before = settings_store.get_home_cards(account, "home:a")
assert not vm.reorder_home_cards(scope, ["0", "0"])
assert not vm.reorder_home_cards(scope, original[:-1])
assert not vm.resize_home_card(scope, "b", "large")
assert not vm.resize_home_card(scope, "0", "giant")
with patch.object(settings_store, "set_home_cards", side_effect=OSError("disk full")):
    assert not vm.reorder_home_cards(scope, original)
    assert not vm.resize_home_card(scope, "0", "wide")
assert settings_store.get_home_cards(account, "home:a") == before
assert vm.homeCardSizes["0"] == "large"
vm.device("3").set_online(False); vm.devicesChanged.emit()
assert vm.homeCardDevices[0].did == "3", "An offline transition lost the user's explicit order"
vm._apply_devices(devices, {})
assert vm.homeCardSizes["0"] == "large"
assert settings_store.get_home_cards(account, "home:a") == before
assert vm.select_home("home:b") and not vm.homeCardSizes
assert vm.homeCardScope != scope and not vm.resize_home_card(scope, "b", "large")
assert vm.resize_home_card(vm.homeCardScope, "b", "tall")
assert vm.select_home("home:a") and vm.homeCardSizes["0"] == "large"
vm._room_catalog = make_catalog(account_scope("different-user"), homes)
vm._apply_devices(devices, {})
assert not vm.homeCardSizes and [device.did for device in vm.homeCardDevices] == original
vm._room_catalog = make_catalog(account, homes)
vm._apply_devices(devices, {})
assert vm.homeCardSizes["0"] == "large"
vm._set_state(STATE_LOGGED_OUT, "")
assert not vm.homeCardsEditable and not vm.homeCardScope
assert not vm.resize_home_card(scope, "0", "wide")
vm.shutdown()
fresh = HomeCards()
fresh.refresh(account, "home:a", original)
assert fresh.preference == before, "A new session did not restore card preferences"
settings_store.set_home_cards(account, "home:b", {"order": ["b", "b", None, 8],
    "sizes": {"b": "tall", "invalid": [], "unknown": "giant"}})
fresh.refresh(account, "home:b", ["b"])
assert fresh.preference == {"order": ["b"], "sizes": {"b": "tall"}}

engine = QJSEngine()
script = (Path(__file__).resolve().parents[1]/"app/qml/app/components/HomeCardLayout.js").read_text(encoding="utf-8")
result = engine.evaluate(script.replace(".pragma library", ""))
assert not result.isError(), result.toString()


def evaluate(source):
    result = engine.evaluate(source)
    assert not result.isError(), result.toString()
    return result.toVariant()


for columns in (2, 3, 4, 5, 6):
    data = evaluate(f"pack(['a','b','c','d','e','f'],{{a:'large',b:'tall',c:'wide',d:'normal'}},{columns},180,190)")
    positions = list(data["positions"].values())
    previous = (-1, -1)
    for index, rect in enumerate(positions):
        assert rect["x"] >= 0 and rect["x"]+rect["width"] <= columns*180
        assert rect["y"]+rect["height"] <= data["height"]
        assert (rect["y"], rect["x"]) >= previous, "Packing reversed reading order"
        previous = (rect["y"], rect["x"])
        for other in positions[index+1:]:
            assert (rect["x"]+rect["width"] <= other["x"] or other["x"]+other["width"] <= rect["x"]
                    or rect["y"]+rect["height"] <= other["y"] or other["y"]+other["height"] <= rect["y"]), "Cards overlap"
assert evaluate("pack([],{},2,180,190).height") == 0
assert evaluate("span('unknown')") == {"columns": 1, "rows": 1}
assert evaluate("reorderAt(['a','b','c'],pack(['a','b','c'],{},3,180,190).positions,'a',440,90)") == ["b", "c", "a"]
assert evaluate("reorderAt(['a','b','c'],pack(['a','b','c'],{},3,180,190).positions,'c',20,90)") == ["c", "a", "b"]
print("HOME CARDS PASS: durable scoped edits, filtered slots, rollback, reload and mixed-span packing")
