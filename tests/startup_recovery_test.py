# SPDX-License-Identifier: GPL-3.0-or-later
"""启动恢复与状态同步的回归测试（离屏、离线、隔离数据目录）。

覆盖：损坏配置改名留底而不是被默认值覆盖；auth.json 损坏或读不了时
不让进程启动失败；断网不算未登录；部分批次读数失败只影响那几台设备；
主题控制器启动时记住已保存的模式；详情页 Toast 有出口；开关变化
不再触发整张设备列表重算。
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
DATA_DIR = isolate()

import builtins
import json
from pathlib import Path
from unittest.mock import patch

import requests
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

app = QApplication([])

from app.core import _json_store, board_store, schedule_store, settings_store, tray_store
from app.core.models import DeviceInfo
from app.core.service import MijiaService, ServiceError
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.ui import si_theme
from app.ui.theme_service import ThemeController, apply_theme
from tests.fakes import FakeJobs

DATA = Path(DATA_DIR)


def backups(name: str) -> list[Path]:
    return sorted(DATA.glob(f"{name}.*.corrupt"))


def reset(name: str) -> Path:
    path = _json_store.data_file(name)
    path.unlink(missing_ok=True)
    for old in backups(name):
        old.unlink()
    return path


# ---------- C1：损坏或不认识的配置先留底，再按默认值启动 ----------

def test_corrupt_json_is_kept_aside():
    path = reset("schedules.json")
    path.write_text('{"version": 1, "rules": [', encoding="utf-8")
    original = path.read_bytes()
    assert schedule_store.load() == []
    assert not path.exists(), "损坏文件留在原地，下一次保存会把它覆盖"
    saved = backups("schedules.json")
    assert len(saved) == 1 and saved[0].read_bytes() == original
    # 之后的保存只写新文件，不碰留底
    schedule_store.save([])
    assert path.exists() and saved[0].read_bytes() == original


def test_unknown_version_is_kept_aside():
    path = reset("board.json")
    newer = {"version": 2, "devices": ["lamp"], "enabled": True}
    path.write_text(json.dumps(newer), encoding="utf-8")
    original = path.read_bytes()
    assert board_store.load_devices() == []
    saved = backups("board.json")
    assert len(saved) == 1 and saved[0].read_bytes() == original
    board_store.set_enabled(True)
    assert saved[0].read_bytes() == original


def test_top_level_not_object_is_kept_aside():
    path = reset("tray.json")
    path.write_text("[1, 2, 3]", encoding="utf-8")
    assert tray_store.load() == []
    assert len(backups("tray.json")) == 1


def test_bom_encoded_file_is_read():
    path = reset("settings.json")
    path.write_text(json.dumps({"version": 1, "theme": "dark"}), encoding="utf-8-sig")
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert settings_store.get_theme_mode() == "dark", "记事本带 BOM 保存的设置读不出来"
    assert path.exists() and not backups("settings.json")


def test_bad_device_entry_drops_only_itself():
    path = reset("tray.json")
    scene = {"scene_id": "s1", "name": "回家", "home_id": "h", "home_name": "家"}
    path.write_text(json.dumps({"version": 1, "devices": ["a", 7, "", "b"],
                                "scenes": [scene], "order": []}), encoding="utf-8")
    assert tray_store.load() == ["a", "b"]
    assert [s["scene_id"] for s in tray_store.load_scenes()] == ["s1"], \
        "一个坏设备项连带清空了托盘场景"
    assert path.exists() and not backups("tray.json")


def test_settings_defaults_are_not_shared():
    path = reset("settings.json")
    path.write_text(json.dumps({"version": 1}), encoding="utf-8")
    raw = settings_store._read_raw()
    raw["room_order"].append("客厅")
    raw["metrics_selection"]["d1"] = ["power"]
    assert settings_store._DEFAULTS["room_order"] == []
    assert settings_store._DEFAULTS["metrics_selection"] == {}
    assert settings_store.get_room_order() == []


# ---------- C2：auth.json 不可用时降级为未登录，不让构造失败 ----------

def test_corrupt_auth_is_isolated():
    auth = DATA / "auth-corrupt" / "auth.json"
    auth.parent.mkdir()
    auth.write_text('{"userId": ', encoding="utf-8")
    original = auth.read_bytes()
    service = MijiaService(auth_path=auth)
    assert not auth.exists()
    assert (auth.parent / "auth.json.corrupt").read_bytes() == original
    assert "serviceToken" not in service._api.auth_data
    assert Path(service._api.auth_data_path) == auth, "扫码后的凭据要写回原路径"
    assert service.login_status() is False


def test_unreadable_auth_is_left_in_place():
    auth = DATA / "auth-locked" / "auth.json"
    auth.parent.mkdir()
    auth.write_text(json.dumps({"userId": "1"}), encoding="utf-8")
    original = auth.read_bytes()
    real_open = builtins.open

    def locked_open(file, *args, **kwargs):
        if Path(file) == auth:
            raise PermissionError(13, "被其它程序占用", str(file))
        return real_open(file, *args, **kwargs)

    with patch("mijiaAPI.apis.open", locked_open, create=True):
        service = MijiaService(auth_path=auth)
    assert auth.read_bytes() == original, "读不了不代表坏了，凭据不能被挪走"
    assert not (auth.parent / "auth.json.corrupt").exists()
    assert "serviceToken" not in service._api.auth_data
    assert Path(service._api.auth_data_path) == auth
    assert service.login_status() is False


# ---------- C3：断网不算未登录 ----------

def test_login_status_survives_network_errors():
    service = MijiaService(auth_path=DATA / "auth-network" / "auth.json")
    api = service._api
    api.auth_data = {key: "x" for key in ("ua", "ssecurity", "userId", "cUserId", "serviceToken")}
    for error in (requests.ConnectionError("offline"), requests.Timeout("slow")):
        with patch.object(api, "check_new_msg", side_effect=error):
            assert service.login_status() is True, f"{type(error).__name__} 把已登录用户赶去扫码"
    with patch.object(api, "check_new_msg", side_effect=RuntimeError("401 token expired")):
        assert service.login_status() is False
    with patch.object(api, "check_new_msg", return_value={}):
        assert service.login_status() is True
    del api.auth_data["serviceToken"]
    with patch.object(api, "check_new_msg") as check:
        assert service.login_status() is False
        check.assert_not_called()


# ---------- C4：部分批次失败只影响那几台设备 ----------

def test_read_metrics_partial_failure():
    service = MijiaService(auth_path=DATA / "auth-metrics" / "auth.json")
    spec = {"properties": [{"name": "temperature", "rw": "r",
                            "method": {"siid": 2, "piid": 1}}]}
    dids = [f"d{i}" for i in range(25)]  # 每台一个查询：两批，20 + 5
    service._specs_for = lambda ids: {did: spec for did in ids}

    def first_batch_fails(batch):
        if any(query["did"] == "d0" for query in batch):
            raise RuntimeError("batch timeout")
        return [{"did": q["did"], "siid": 2, "piid": 1, "code": 0, "value": 21.5}
                for q in batch]

    climate = {}
    with patch.object(service._api, "get_devices_prop", side_effect=first_batch_fails, create=True):
        result = service.read_metrics(dids, climate_out=climate)
    failed, ok = dids[:20], dids[20:]
    assert not any(did in result or did in climate for did in failed), \
        "失败批次的设备被当成「没有读数」，调用方会清掉上一份读数"
    assert all(result[did] for did in ok)
    assert all(climate[did] == {"temperature": 21.5} for did in ok)

    with patch.object(service._api, "get_devices_prop",
                      side_effect=RuntimeError("offline"), create=True):
        try:
            service.read_metrics(dids)
        except ServiceError:
            pass
        else:
            raise AssertionError("全部批次失败应走调用方的失败分支")


# ---------- W1：主题控制器记住已保存的固定模式 ----------

def test_theme_controller_keeps_saved_mode():
    reset("settings.json")
    settings_store.set_theme_mode("dark")
    apply_theme("dark")
    controller = ThemeController()
    assert controller.mode() == "dark"
    themes = []
    controller.theme_changed.connect(themes.append)
    controller._on_system_scheme_changed(Qt.ColorScheme.Light)
    assert themes == [] and si_theme.current_theme() == "dark", \
        "系统切到浅色时覆盖了用户固定的深色"

    settings_store.set_theme_mode("system")
    follower = ThemeController()
    assert follower.mode() == "system"
    follower.theme_changed.connect(themes.append)
    follower._on_system_scheme_changed(Qt.ColorScheme.Light)
    assert len(themes) == 1, "跟随系统时应当随系统切换"


# ---------- Q1 / Q3：详情页 Toast 有出口；开关变化不重算整张列表 ----------

class Service:
    def __init__(self):
        self.calls = []
        self.without_functions = set()

    def spec_has_published_functions(self, spec_type):
        return spec_type not in self.without_functions

    def set_power_state(self, did, state):
        self.calls.append((did, state))


def make_vm():
    service, jobs = Service(), FakeJobs()
    vm = AppVM(service, jobs, FakeJobs())
    for name in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics",
                 "_load_card_icons", "load_scenes"):
        setattr(vm, name, lambda *a, **kw: None)
    vm._set_state(STATE_READY, "")
    vm._apply_devices([
        DeviceInfo("a", "台灯", "", "家", "客厅", True, spec_type="spec-a", home_id="h", room_id="r"),
        DeviceInfo("b", "插座", "", "家", "客厅", True, spec_type="spec-b", home_id="h", room_id="r"),
    ], {"a": False, "b": True})
    return vm, service, jobs


def test_detail_toast_reaches_main_window():
    vm, _service, _jobs = make_vm()
    toasts = []
    vm.toastRequested.connect(lambda message, kind: toasts.append((message, kind)))
    vm.detail_vm.toastRequested.emit("设置失败：超时", "error")
    assert toasts == [("设置失败：超时", "error")], "详情页的失败提示没有任何出口"


def test_power_changes_skip_list_rebuild():
    reset("settings.json")
    vm, service, jobs = make_vm()
    counts = {"devices": 0, "cards": 0, "power": 0}
    vm.devicesChanged.connect(lambda: counts.__setitem__("devices", counts["devices"] + 1))
    vm.homeCardsChanged.connect(lambda: counts.__setitem__("cards", counts["cards"] + 1))
    vm.powerSummaryChanged.connect(lambda: counts.__setitem__("power", counts["power"] + 1))
    assert vm.onCount == 1

    vm.toggle_power("a")
    jobs.drain()
    assert service.calls == [("a", True)] and vm.onCount == 2
    assert counts["devices"] == 0 and counts["cards"] == 0, \
        f"一次开关触发了整张列表重算：{counts}"
    assert counts["power"] >= 1, "开机数量没有收到变化通知"

    seen = counts["power"]
    vm._apply_power_states({"a": False}, {"a": vm.device("a").gen})
    assert vm.onCount == 1 and counts["power"] == seen + 1
    assert counts["devices"] == 0

    # 「隐藏无功能设备」开着时，轮询拉到规格后可见列表会变，这时必须刷新
    settings_store.set_hide_no_func_devices(True)
    counts["devices"] = 0
    service.without_functions.add("spec-b")
    vm._apply_power_states({}, {}, ["a", "b"])
    assert counts["devices"] == 1 and [d.did for d in vm.visibleDevices] == ["a"]
    vm._apply_power_states({}, {}, ["a"])
    assert counts["devices"] == 1, "可见列表没变却又重算了一次"


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"startup recovery: {len(tests)} passed")
