"""Regression contracts for the architecture audit. Entirely offline/isolated."""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
isolate()

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import logging
import threading
import time

from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

app = QGuiApplication([])

from app import setup_logging
from app.core import _json_store, name_override_store, schedule_store, settings_store, board_store, tray_store
from app.core.commands import DeviceCommandCoordinator
from app.core.jobs import JobExecutor
from app.core.models import DeviceDetail, DeviceInfo, PropInfo
from app.core.power_poll import PowerPollPolicy
from app.core.schedule_coordinator import ScheduleCoordinator
from app.core.service import MijiaService
from app.core.single_instance import SingleInstance
from app.qml_board import _BoardSettings
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.detail_vm import DeviceDetailVM
from tests.fakes import FakeJobs


class Service:
    def __init__(self):
        self.calls = []

    def set_power_state(self, did, state):
        self.calls.append((did, state))

    def power_states(self, dids):
        return {did: True for did in dids}

    def spec_has_published_functions(self, _spec_type):
        return True

    def scene_list(self):
        return []

    def read_metrics(self, *args):
        return {}

    def consumable_items(self):
        raise RuntimeError("temporary consumables outage")


def test_persistence():
    path = _json_store.data_file("atomic.json")
    _json_store.write_json(path, {"old": True})
    with patch("app.core._json_store.os.replace", side_effect=PermissionError("denied")):
        try:
            _json_store.write_json(path, {"old": False})
        except _json_store.PersistenceError:
            pass
        else:
            raise AssertionError("durability failure was swallowed")
    assert _json_store.read_json(path, {}) == {"old": True}
    assert not list(path.parent.glob("atomic.json.*.tmp"))
    with patch("app.core._json_store.os.replace", side_effect=PermissionError("save denied")), \
            patch.object(Path, "unlink", side_effect=PermissionError("cleanup denied")):
        try:
            _json_store.write_json(path, {"old": False})
        except _json_store.PersistenceError as error:
            assert "save denied" in str(error), "cleanup masked the persistence failure"
        else:
            raise AssertionError("durability failure was swallowed")
    for temporary in path.parent.glob("atomic.json.*.tmp"):
        temporary.unlink()

    settings_store.set_hide_offline_devices(False)
    settings_store.get_hide_offline_devices()
    with patch.object(Path, "read_text", wraps=Path.read_text) as read:
        for _ in range(10):
            assert settings_store.get_hide_offline_devices() is False
        # Warm cache from the durable write, at most one read, never 10.
        assert read.call_count <= 1

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: settings_store.set_hide_offline_devices(True), range(20)))
        list(pool.map(lambda _: settings_store.set_hide_no_func_devices(True), range(20)))
    assert settings_store.get_hide_offline_devices()
    assert settings_store.get_hide_no_func_devices()

    bridge = _BoardSettings()
    with patch("app.core.board_store.set_opacity", wraps=__import__(
            "app.core.board_store", fromlist=["set_opacity"]).set_opacity) as save:
        for i in range(10):
            bridge.set_opacity(0.4 + i * 0.01)
        assert save.call_count == 0
        assert abs(bridge.opacity - 0.49) < 0.001
        bridge.flush_preferences()
        assert save.call_count == 1


def test_identity_names_and_notifications():
    service = Service()
    jobs, web = FakeJobs(), FakeJobs()
    vm = AppVM(service, jobs, web)
    vm._set_state(STATE_READY, "")
    infos = [DeviceInfo("d1", "Cloud", "", "同名家", "客厅", True, home_id="h1", room_id="r1"),
             DeviceInfo("d2", "Other", "", "同名家", "客厅", True, home_id="h2", room_id="r2")]
    vm._apply_devices(infos, {})
    jobs.drain()
    assert len(vm.homes) == 2 and len(vm.rooms) == 1
    assert vm.turn_off_room(infos[1].room_key) == 0, "foreign-home rooms must not be controllable"
    assert vm.turn_off_room(infos[0].room_key) == 1
    jobs.drain()
    assert service.calls == [("d1", False)]

    vm.rename_device("d1", "Custom")
    assert vm.device("d1").cloud_name == "Cloud"
    vm.rename_device("d1", "")
    assert vm.device("d1").name == "Cloud"
    name_override_store.set_name("d1", "Saved")
    vm._apply_devices(infos, {})
    assert vm.device("d1").name == "Saved"
    signals = []
    vm.device("d1").onlineChanged.connect(lambda: signals.append(True))
    vm._apply_devices([DeviceInfo("d1", "Cloud", "", "同名家", "客厅", False,
                                 home_id="h1", room_id="r1"), infos[1]], {})
    assert signals == [True]

    with patch("app.core._json_store.os.replace", side_effect=PermissionError("denied")):
        assert vm.add_schedule("d1", "07:30", "on") is False
        vm.rename_device("d1", "Unsaved")
    assert name_override_store.get("d1") == "Saved"
    from app.ui.theme_service import ThemeController
    vm.set_theme_controller(ThemeController())
    vm.set_theme_mode("light")
    vm.set_accent("#123456")
    assert settings_store.get_theme_mode() == "light"
    assert settings_store.get_theme_accent() == "#123456"
    vm._refresh_consumables()
    jobs.drain()
    assert vm.consumablesError and not vm.consumablesLoaded
    vm.shutdown()


def test_schedule_validity():
    moment = [datetime(2026, 11, 28, 7, 0, 15)]
    created = schedule_store.add("d1", "08:00", "on", now=moment[0])
    assert created and created["revision"]
    assert created == next(rule for rule in schedule_store.load() if rule["id"] == created["id"])
    service, jobs, commands = Service(), FakeJobs(), DeviceCommandCoordinator()
    coordinator = ScheduleCoordinator(jobs, lambda: service, lambda _: True,
                                      commands, clock=lambda: moment[0])
    fired, failed = [], []

    def enqueue():
        rule = {"id": "due", "did": "d1", "time": "07:00", "action": "on",
                "enabled": True, "last_fired": ""}
        schedule_store.save([rule])
        coordinator.reload()
        coordinator.submit(coordinator.rules()[0], fired.append, failed.append)

    enqueue()
    schedule_store.set_enabled("due", False)
    coordinator.reload()
    jobs.drain()
    assert not service.calls and not coordinator.pending
    enqueue()
    schedule_store.remove("due")
    jobs.drain()
    assert not service.calls
    enqueue()
    moment[0] += timedelta(minutes=5)
    jobs.drain()
    assert not service.calls, "expired queued rule executed"
    moment[0] -= timedelta(minutes=5)
    enqueue()
    before = commands.revision("d1")
    with patch("app.core.schedule_store.mark_fired", side_effect=OSError("disk full")):
        jobs.drain()
    assert service.calls == [("d1", True)] and commands.revision("d1") > before
    assert isinstance(fired[-1], OSError) and not failed
    coordinator.submit(coordinator.rules()[0], fired.append, failed.append)
    jobs.drain()
    assert len(service.calls) == 1, "durability error caused a second physical command"
    coordinator.shutdown()


def test_scene_home_identity():
    service = MijiaService()
    homes = [{"id": "h1", "name": "同名家"}, {"home_id": "h2", "name": "同名家"}]
    api = SimpleNamespace(
        get_homes_list=lambda: homes,
        get_scenes_list=lambda home_id: [
            {"scene_id": "s1", "home_id": "h1", "name": "Scene 1"},
            {"scene_id": "s2", "home_id": "h2", "name": "Scene 2"}],
        get_devices_list=lambda: [], get_shared_devices_list=lambda: [])
    service._api = api
    scenes = service.scene_list()
    assert [(scene.home_id, scene.home_name) for scene in scenes] == [
        ("h1", "同名家"), ("h2", "同名家")]
    assert service.scene_list(home_name="同名家") == []
    homes[1]["name"] = "Renamed"
    service.list_devices()
    assert service.scene_list()[1].home_name == "Renamed"


def test_panel_content_atomicity_and_tray_injection():
    order = [{"type": "device", "id": "d1"}, {"type": "scene", "id": "s1"}]
    scenes = [{"scene_id": "s1", "home_id": "h1"}]
    for store in (board_store, tray_store):
        with patch.object(store, "_write_raw", wraps=store._write_raw) as write:
            store.save_content(["d1", "d1"], scenes=scenes, order=order)
            assert write.call_count == 1
        path = _json_store.data_file(store._FILENAME)
        original = path.read_bytes()
        with patch("app.core._json_store.os.replace", side_effect=PermissionError("denied")):
            try:
                store.save_content(["d2"], scenes=[], order=[])
            except _json_store.PersistenceError:
                pass
            else:
                raise AssertionError("failed compound save reported success")
        assert path.read_bytes() == original, "membership and ordering were partially saved"

    from app.ui.tray.controller import TrayController
    controller = TrayController.__new__(TrayController)
    controller._commands = DeviceCommandCoordinator()
    controller._service, controller._jobs = Service(), FakeJobs()
    controller._quick = SimpleNamespace(hide=lambda: None)
    opened = []
    controller._main = SimpleNamespace(open_device_detail=lambda did, parent: opened.append((did, parent)))
    # 托盘详情交给主窗口打开（命令协调器、回传信号都在那里接），parent 为 None
    controller._open_device_detail("d1")
    assert opened == [("d1", None)]


def test_property_race_and_retry():
    jobs, commands = FakeJobs(), DeviceCommandCoordinator()
    service = SimpleNamespace(write_prop=lambda *args: None)
    detail = DeviceDetailVM(service, jobs, commands=commands)
    detail._did = "d1"
    detail._request_generation = 1
    prop = PropInfo("brightness", "亮度", "uint8", True, True, (1, 100, 1))
    service.read_props = lambda *args: {"brightness": 20}
    detail._on_loaded(DeviceDetail("d1", "Lamp", "", [prop], []), 1, "d1")
    read_fn, read_success, _ = jobs.tasks.pop(0)
    old = read_fn()
    detail.write("brightness", 80)
    read_success(old)
    jobs.drain()
    assert detail.props[0].value == 80 and not detail.props[0].busy
    assert commands.revision("d1") > 0

    clock = [0.0]
    policy = PowerPollPolicy(lambda: clock[0])
    policy.record(["transient", "unsupported"], {"unsupported": None})
    assert policy.select(["transient", "unsupported"]) == []
    clock[0] = 3.1
    assert policy.select(["transient", "unsupported"]) == ["transient"]
    policy.reset()
    assert len(policy.select(["transient", "unsupported"])) == 2

    svc = MijiaService()
    svc._device_index["d1"] = ("", "urn:test", "")
    spec = {"properties": [{"name": "on", "type": "bool", "rw": "rw",
                             "method": {"siid": 2, "piid": 1}}]}
    with patch.object(svc, "_fetch_spec", side_effect=[None, spec]) as fetch:
        assert svc.power_states(["d1"]) == {}
        assert "urn:test" not in svc._spec_cache
        svc.reset_capability_retries()
        assert svc._specs_for(["d1"])["d1"] == spec and fetch.call_count == 2


def test_executor_resources_and_startup():
    from tools.nuitka_command import utf8_vswhere
    assert utf8_vswhere([r"C:\VS\vswhere.exe", "-latest"])[1] == "-utf8"
    assert utf8_vswhere(("vswhere.exe", "-utf8")) == ("vswhere.exe", "-utf8")
    assert utf8_vswhere(["cl.exe", "test.c"]) == ["cl.exe", "test.c"]
    executor, results = JobExecutor(), []
    entered, release = threading.Event(), threading.Event()
    executor.submit(lambda: (entered.set(), release.wait(2)), priority=0)
    assert entered.wait(1)
    executor.submit(lambda: results.append("idle"), priority=2)
    executor.submit(lambda: results.append("control"), priority=0)
    cancelled = executor.submit(lambda: results.append("cancelled"))
    cancelled.cancel()
    executor.submit(lambda: results.append("expired"), deadline=time.monotonic() - 1)
    release.set()
    for _ in range(100):
        QTest.qWait(10)
        if len(results) == 2:
            break
    assert results == ["control", "idle"], results
    executor.shutdown(wait=1)

    service = MijiaService()
    entered.clear()
    release.clear()
    def resource(*args):
        entered.set()
        release.wait(2)
    with patch.object(service._resources, "icon_file", resource):
        thread = threading.Thread(target=lambda: service.icon_file("model", "url"))
        thread.start()
        assert entered.wait(1)
        assert service._lock.acquire(timeout=0.05), "external HTTP still owns control lock"
        service._lock.release()
        release.set()
        thread.join(2)

    name = "mihome-isolated-" + str(os.getpid())
    first, second = SingleInstance(name=name), SingleInstance(name=name)
    assert first.acquire()
    assert not second.acquire(), "second frontend acquired the same ownership"
    first.release()
    assert second.acquire(restarting=True)
    second.release()

    # Logging must create a missing directory and rotate instead of growing forever.
    path = _json_store.data_dir() / "new" / "debug.log"
    with patch("app.core._json_store.data_file", return_value=path):
        assert setup_logging() == path
    assert path.is_file()
    for handler in list(logging.getLogger().handlers):
        if getattr(handler, "_mihome_file", False):
            handler.close()
            logging.getLogger().removeHandler(handler)


for test in (test_persistence, test_identity_names_and_notifications,
             test_schedule_validity, test_scene_home_identity,
             test_panel_content_atomicity_and_tray_injection, test_property_race_and_retry,
             test_executor_resources_and_startup):
    test()
    print(test.__name__, "PASS", flush=True)
print("TECHNICAL DEBT CONTRACTS PASS")
