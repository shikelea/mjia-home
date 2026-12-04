# SPDX-License-Identifier: GPL-3.0-or-later
"""Widgets 前端 P1 修复的回归测试（离屏、离线、隔离数据目录）。

覆盖：
B1 托盘开关回传主窗口，托盘里的设备纳入开关轮询；
B2 挂件管理打开时不在界面线程同步拉场景，后台补齐且不丢已选快照；
B4 取消扫码登录后真正退出，不被「关闭到托盘」吞掉；
B5 定时任务里重名设备按 did 识别；
B6 工作台写入失败只提示并回读真实值，加载失败可以重试。
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
isolate()

from unittest.mock import patch

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Signal
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QWidget

app = QApplication([])

from app.core import cache as _device_cache
_device_cache.save = lambda *a, **k: None

from app.core import board_store, schedule_store, tray_store
from app.core.models import DeviceInfo, PropInfo, SceneInfo
from app.ui import main_window as main_window_mod
from app.ui.board_manager import BoardManagerDialog
from app.ui.main_window import _ALL_HOMES, MainWindow
from app.ui.schedule_dialog import ScheduleDialog
from app.ui.workbench_panel import WorkbenchPanel
from tests.fakes import FakeJobs

MainWindow._refresh_power_states = lambda self, force: None
MainWindow._refresh_metrics = lambda self: None
MainWindow._load_card_icons = lambda self: None
MainWindow._maybe_localize_names = lambda self: None
MainWindow._load_scenes = lambda self: None

DEVICES = [
    DeviceInfo("d1", "客厅灯", "m", "家", "客厅", True),
    DeviceInfo("d2", "卧室灯", "m", "家", "卧室", True),
    DeviceInfo("d3", "阳台灯", "m", "家", "阳台", False),
]


def make_window() -> MainWindow:
    win = MainWindow()
    win._apply_devices(list(DEVICES))
    app.processEvents()
    return win


def close_window(win: MainWindow) -> None:
    win._all_devices = []
    win._force_quit = True
    win.close()
    app.processEvents()


def flush_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def scene_dict(scene_id: str, name: str) -> dict:
    return {"scene_id": scene_id, "name": name, "home_id": "h1", "home_name": "家"}


# ---------- B1：托盘开关回传主窗口，托盘设备纳入轮询 ----------

def tray_power_button(quick, did: str):
    quick._rebuild()
    flush_deletes()
    buttons = [row._power_btn for row in quick.findChildren(QFrame)
               if shiboken6.isValid(row) and getattr(row, "_did", None) == did
               and getattr(row, "_power_btn", None) is not None]
    assert len(buttons) == 1, f"托盘里 {did} 的开关按钮数量不对：{len(buttons)}"
    return buttons[0]


def test_b1_tray_toggle_reaches_main_window():
    tray_store.save_content(["d2"], scenes=[], order=[{"type": "device", "id": "d2"}])
    win = make_window()
    try:
        assert win._tray is not None, "离屏环境下托盘控制器没有创建出来"
        quick = win._tray._quick
        jobs = FakeJobs()
        quick._jobs = jobs
        writes = []
        win._service.set_power_state = lambda did, on: writes.append((did, on))
        win._known_power["d2"] = False
        win._update_tray_devices()

        tray_power_button(quick, "d2").click()
        assert win._known_power["d2"] is True, "托盘的乐观值没有回传主窗口"
        jobs.drain()
        assert writes == [("d2", True)], writes
        assert win._known_power["d2"] is True

        # 主窗口下一次推送（轮询结束、设备刷新）用的是自己的副本。修复前
        # 主窗口还记着 False，托盘被推回关，第二次点击又写了一次「开」
        win._update_tray_devices()
        tray_power_button(quick, "d2").click()
        jobs.drain()
        assert writes == [("d2", True), ("d2", False)], writes
        assert win._known_power["d2"] is False

        # 写入失败：回滚值同样回传
        def fail(did, on):
            raise RuntimeError("断网")
        win._service.set_power_state = fail
        win._update_tray_devices()
        tray_power_button(quick, "d2").click()
        assert win._known_power["d2"] is True
        jobs.drain()
        assert win._known_power["d2"] is False, "写入失败后主窗口没有跟着回滚"

        # 主题切换会整窗重建托盘窗口，新窗口也要接上回传
        win._tray.retheme()
        win._tray._quick.power_changed.emit("d2", True)
        assert win._known_power["d2"] is True, "重建后的托盘窗口没有接上回传"
    finally:
        close_window(win)


def test_b1_tray_devices_join_power_poll():
    tray_store.save_content(
        ["d2", "d3"], scenes=[],
        order=[{"type": "device", "id": "d2"}, {"type": "device", "id": "d3"}])
    board_store.save_content([], order=[])
    win = make_window()
    try:
        win._update_tray_devices()
        # 主界面只显示客厅：卧室灯只在托盘里
        win._visible_devices = lambda: [DEVICES[0]]
        polled = win._poll_dids()
        assert sorted(polled) == ["d1", "d2"], \
            f"托盘里的在线设备没进轮询，或离线设备被拉了进来：{polled}"
        assert len(polled) == len(set(polled))
    finally:
        close_window(win)


# ---------- B2：挂件管理不在界面线程同步请求云端 ----------

class FakeBoardManager(QObject):
    opacity_preview = Signal(float)
    columns_preview = Signal(int)
    background_preview = Signal(object)
    topmost_preview = Signal(bool)
    lock_preview = Signal(bool)

    instances: list = []
    jobs: FakeJobs | None = None
    scene_calls: list = []

    def __init__(self, devices, parent=None, scenes=None):
        super().__init__()
        self.scenes = list(scenes or [])
        self.added: list[dict] = []
        # 构造时云端已经被请求过几次：修复前打开前就同步调用了 scene_list
        self.calls_at_open = len(FakeBoardManager.scene_calls)
        FakeBoardManager.instances.append(self)

    def exec(self):
        # 模态窗的事件循环里，后台任务照常回调
        if FakeBoardManager.jobs is not None:
            FakeBoardManager.jobs.drain()
        return QDialog.Rejected

    def add_available_scenes(self, scenes):
        self.added.extend(scenes)


def test_b2_board_manager_loads_scenes_in_background():
    win = make_window()
    jobs = FakeJobs()
    win._jobs = jobs
    calls = FakeBoardManager.scene_calls
    calls.clear()

    def scene_list(home_name=None, **_kw):
        calls.append(home_name)
        return [SceneInfo("s2", "回家", "h1", "家")]

    win._service.scene_list = scene_list
    FakeBoardManager.jobs = jobs
    try:
        with patch.object(main_window_mod, "BoardManagerDialog", FakeBoardManager):
            # 当前不是「全部家庭」：主界面的场景缓存不能直接用
            win._current_home = "家"
            win._scenes = [SceneInfo("s1", "离家", "h1", "家")]
            win.show_board_manager()
            dlg = FakeBoardManager.instances[-1]
            assert dlg.calls_at_open == 0, "打开对话框前在界面线程同步拉了场景"
            assert dlg.scenes == []
            assert calls == [None], f"后台应按全部家庭拉一次场景：{calls}"
            assert dlg.added == [scene_dict("s2", "回家")], dlg.added
            assert win._board_manager is None

            # 当前就是「全部家庭」且有缓存：直接用缓存，不再请求
            calls.clear()
            win._current_home = _ALL_HOMES
            win.show_board_manager()
            dlg = FakeBoardManager.instances[-1]
            assert calls == [], "有可用缓存时又去请求了云端"
            assert dlg.scenes == [scene_dict("s1", "离家")]
            assert dlg.added == []
    finally:
        FakeBoardManager.jobs = None
        close_window(win)


def test_b2_late_scenes_keep_saved_selection():
    board_store.save_content(
        ["d1"],
        order=[{"type": "device", "id": "d1"}, {"type": "scene", "id": "s1"}],
        scenes=[scene_dict("s1", "离家")])
    dlg = BoardManagerDialog(list(DEVICES), None, scenes=[])
    try:
        # 场景清单还没到，已选场景靠快照列出
        assert [s["scene_id"] for s in dlg.selected_scenes()] == ["s1"]
        dlg.add_available_scenes([scene_dict("s1", "离家"), scene_dict("s2", "回家")])
        assert dlg._scene_keys == ["s1", "s2"], f"已列出的场景被重复添加：{dlg._scene_keys}"
        assert [s["scene_id"] for s in dlg.selected_scenes()] == ["s1"], \
            "后到的场景被默认勾选了"
        assert {"type": "scene", "id": "s1"} in dlg.ordered_items()
        lay = dlg._scene_list_lay
        assert lay.itemAt(lay.count() - 1).spacerItem() is not None, \
            "新行没有排在末尾弹簧之前"
        # 重复送达同一批场景不应再加行
        dlg.add_available_scenes([scene_dict("s2", "回家")])
        assert dlg._scene_keys == ["s1", "s2"]
    finally:
        dlg.deleteLater()
        board_store.save_content([], order=[], scenes=[])


# ---------- B4：取消扫码登录后真正退出 ----------

def test_b4_cancel_login_really_quits():
    win = make_window()

    class FakeLogin:
        Accepted = 1

        def __init__(self, *args, **kwargs):
            pass

        def exec_and_wait(self):
            return 0

    class Box:
        shown: list = []

        @staticmethod
        def information(*args):
            Box.shown.append(args[1:])

    seen = {}
    quits = []
    win.close = lambda: seen.setdefault("force_quit", win._force_quit) or True
    app.quit = lambda: quits.append(True)
    try:
        with patch("app.ui.login_dialog.LoginDialog", FakeLogin), \
                patch.object(main_window_mod, "QMessageBox", Box):
            win._open_login_dialog()
        assert Box.shown, "取消登录没有提示"
        assert seen == {"force_quit": True}, \
            "close() 时还没标记强制退出，「关闭到托盘」会把窗口藏起来而不是退出"
        assert quits == [True], "没有退出事件循环"
    finally:
        del app.quit
        del win.close
        close_window(win)


# ---------- B5：定时任务按 did 识别重名设备 ----------

def test_b5_duplicate_names_resolve_by_did():
    lamps = [
        DeviceInfo("1001aaaaaa", "台灯", "m", "家", "卧室", True),
        DeviceInfo("1001bbbbbb", "台灯", "m", "家", "卧室", True),
        DeviceInfo("2002", "吊灯", "m", "家", "客厅", True),
    ]
    schedule_store.save([])
    dlg = ScheduleDialog(lamps)
    try:
        combo = dlg._device_combo
        texts = [combo.itemText(i) for i in range(combo.count())]
        assert texts == ["台灯 · 卧室（…aaaaaa）", "台灯 · 卧室（…bbbbbb）", "吊灯 · 客厅"], texts

        combo.setCurrentIndex(1)
        assert dlg._resolve_device().did == "1001bbbbbb"
        # 修复前标签相同，按文字找设备永远落到第一台
        dlg._on_add()
        assert [r["did"] for r in schedule_store.load()] == ["1001bbbbbb"], \
            "规则绑到了另一台同名设备上"

        # 手输的基础名同时命中两台：有歧义，不能随便挑一台
        combo.setEditText("台灯 · 卧室")
        assert dlg._resolve_device() is None
        combo.setEditText("bbbbbb")
        assert dlg._resolve_device().did == "1001bbbbbb"
        combo.setEditText("吊灯")
        assert dlg._resolve_device().did == "2002"
    finally:
        dlg.deleteLater()
        schedule_store.save([])


def test_b5_duplicate_names_across_homes_show_home():
    lamps = [
        DeviceInfo("a1", "台灯", "m", "家", "卧室", True),
        DeviceInfo("b2", "台灯", "m", "老家", "卧室", True),
    ]
    dlg = ScheduleDialog(lamps)
    try:
        combo = dlg._device_combo
        texts = [combo.itemText(i) for i in range(combo.count())]
        assert texts == ["台灯 · 卧室（家）", "台灯 · 卧室（老家）"], texts
        combo.setEditText("老家")
        assert dlg._resolve_device().did == "b2"
    finally:
        dlg.deleteLater()


# ---------- B6：工作台写入失败只提示并回读，加载失败可重试 ----------

class Section(QWidget):
    def __init__(self, prop: PropInfo):
        super().__init__()
        self.prop = prop
        self.values: list = []

    def refresh_value(self, value) -> None:
        self.values.append(value)


class PanelService:
    def __init__(self):
        self.detail_calls = 0
        self.reads: dict = {}
        self.fail_values: set = set()
        self.written: list = []

    def device_detail(self, did):
        self.detail_calls += 1
        raise RuntimeError("网络超时")

    def write_prop(self, did, name, value):
        if value in self.fail_values:
            raise RuntimeError("设备拒绝")
        self.written.append((name, value))

    def read_prop(self, did, name):
        return self.reads[name]

    def run_action(self, did, name, value=None):
        raise RuntimeError("设备忙")


def make_panel(service: PanelService):
    jobs = FakeJobs()
    panel = WorkbenchPanel(service, jobs)
    panel._current_did = "d1"
    prop = PropInfo("brightness", "亮度", "int", True, True, (1, 100, 1))
    section = Section(prop)
    panel._sections["brightness"] = section
    return panel, jobs, prop, section


def test_b6_write_failure_reads_back_real_value():
    service = PanelService()
    service.reads["brightness"] = 20
    service.fail_values = {80}
    panel, jobs, prop, section = make_panel(service)
    toasts: list[str] = []
    try:
        with patch("app.ui.toast.Toast.info",
                   lambda parent, text, duration_ms=4000: toasts.append(text)):
            panel._write(prop, "brightness", 80)
            jobs.drain()
            assert section.values == [20], f"写入失败后没有回到真实值：{section.values}"
            assert "brightness" not in panel._last_written
            assert "brightness" not in panel._cooldown
            assert panel._loading.isHidden(), "写入失败把面板换成了加载失败页"
            assert toasts and toasts[0].startswith("写入失败"), toasts

            # 失败回来之前又写了一次：乐观保护归新的写入，旧失败不能清掉它
            section.values.clear()
            panel._write(prop, "brightness", 80)
            panel._write(prop, "brightness", 60)
            jobs.drain()
            assert panel._last_written.get("brightness") == 60
            assert section.values == [], f"过期的读数把新写入的值弹回去了：{section.values}"

            # 动作失败只提示，不换成加载失败页
            toasts.clear()
            panel._run_action("toggle")
            jobs.drain()
            assert toasts and toasts[0].startswith("执行失败"), toasts
            assert panel._loading.isHidden()
    finally:
        panel.deleteLater()


def test_b6_load_failure_can_retry():
    service = PanelService()
    jobs = FakeJobs()
    panel = WorkbenchPanel(service, jobs)
    try:
        panel.show_device("d1", True, DEVICES[0])
        assert not panel._spinner.isHidden()
        jobs.drain()
        assert panel._spinner.isHidden(), "加载失败后还在转圈"
        assert not panel._refresh_btn.isHidden(), "加载失败后没有重试入口"
        assert "加载失败" in panel._load_hint.text()

        panel._refresh_btn.click()
        assert not panel._spinner.isHidden(), "重试时没有恢复转圈"
        assert panel._load_hint.text() == "正在获取设备信息…"
        jobs.drain()
        assert service.detail_calls == 2, f"刷新没有重新加载详情：{service.detail_calls}"
    finally:
        panel.deleteLater()


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        flush_deletes()
        print("ok", test.__name__)
    print(f"widgets p1: {len(tests)} passed")
