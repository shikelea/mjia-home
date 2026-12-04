# SPDX-License-Identifier: GPL-3.0-or-later
"""Widgets 前端 P2 修复的回归测试（离屏、离线、隔离数据目录）。

覆盖：
W7 状态明细面板按当前值翻转且在途时不排队；首选音箱离线不清偏好；
   挂件卡片打开详情不在卡片自己的事件里跑模态；托盘打开的详情接上回传；
3.1 刷新或关闭设置窗不弹回用户收起的挂件；托盘常驻时重要提示走系统通知；
3.2 挂件右键「刷新设备」重读全部在线设备；场景页区分加载中、失败、确认为空；
4 全局 QSS 不再用 ``* { font-size }`` 压平控件自己设置的字号。
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
isolate()

import types
from unittest.mock import patch

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

app = QApplication([])

from app.core import cache as _device_cache
_device_cache.save = lambda *a, **k: None

from app.core import board_store, name_override_store, settings_store, tray_store
from app.core.models import DeviceInfo, SceneInfo
from app.ui import main_window as main_window_mod
from app.ui.main_window import _SCENE_TAB, MainWindow
from app.ui.status_panel import StatusPanelDialog
from app.ui.widgets_board import _BoardCard
from tests.fakes import FakeJobs

_real_load_scenes = MainWindow._load_scenes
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
    win._apply_devices([DeviceInfo(d.did, d.name, d.model, d.home_name, d.room_name, d.online)
                        for d in DEVICES])
    app.processEvents()
    return win


def close_window(win: MainWindow) -> None:
    win._all_devices = []
    win._force_quit = True
    win.close()
    app.processEvents()


def flush_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class Box:
    """QMessageBox 桩：记录警告而不弹模态窗。"""
    warnings: list = []

    @staticmethod
    def warning(*args):
        Box.warnings.append(args[1:])


# ---------- W7：状态明细面板 ----------

def test_w7_status_panel_toggles_from_current_state():
    win = make_window()
    jobs = FakeJobs()
    win._jobs = jobs
    writes = []
    win._service.set_power_state = lambda did, on: writes.append((did, on))
    # 网格卡片只在窗口可见时构建；这里直接放一张进去，模拟主页上的同一台设备
    from app.ui.device_card import DeviceCard
    win._cards["d1"] = DeviceCard(win._all_devices[0])
    win._known_power["d1"] = False
    rows = [{"device": win._all_devices[0], "state": False}]
    dlg = StatusPanelDialog("开启的设备", "", [("", rows)], win)
    dlg.power_toggled.connect(win._on_status_power)
    win._status_panel = dlg
    try:
        with patch.object(main_window_mod, "QMessageBox", Box), \
                patch.object(main_window_mod.Toast, "info", lambda *a, **k: None):
            card = dlg._cards["d1"]
            card.power_clicked.emit("d1")
            assert card._power_btn.state() is True, "面板没有乐观翻转"
            assert card._busy, "在途期间面板按钮没有置忙"
            card.power_clicked.emit("d1")
            assert len(jobs.tasks) == 1, "在途时连点又排了一条开关命令"
            jobs.drain()
            assert writes == [("d1", True)], writes
            assert card._power_btn.state() is True and not card._busy

            # 第二次点击按面板当前值翻转；修复前用的是构造时捕获的 False
            card.power_clicked.emit("d1")
            assert card._power_btn.state() is False, "第二次点击显示的状态不对"
            jobs.drain()
            assert writes == [("d1", True), ("d1", False)], writes

            # 失败：面板回滚到点击前的值并解除忙碌
            def fail(did, on):
                raise RuntimeError("断网")
            win._service.set_power_state = fail
            card.power_clicked.emit("d1")
            assert card._power_btn.state() is True
            jobs.drain()
            assert card._power_btn.state() is False, "下发失败后面板没有回滚"
            assert not card._busy, "下发失败后面板按钮一直忙碌"

            # 主页上这台设备还在忙：面板不再排第二条命令，按钮回到已知值
            win._cards["d1"].set_busy(True)
            card.power_clicked.emit("d1")
            assert not jobs.tasks
            assert card._power_btn.state() is False and not card._busy
    finally:
        win._status_panel = None
        dlg.deleteLater()
        close_window(win)


# ---------- W7：首选音箱离线 ----------

def test_w7_offline_preferred_speaker_keeps_setting():
    settings_store.set_default_speaker_did("s1")
    win = make_window()
    try:
        jobs = FakeJobs()
        win._jobs = jobs
        win._voice_did = "s2"
        with patch.object(main_window_mod.Toast, "info", lambda *a, **k: None):
            win._on_voice_command("开灯")
        assert settings_store.get_default_speaker_did() == "s1", "主窗语音路径清掉了默认音箱"
        assert len(jobs.tasks) == 1, "指令没有提交"

        quick = win._tray._quick
        quick._jobs = FakeJobs()
        quick._pick_speaker = lambda: DeviceInfo("s2", "书房音箱", "xiaomi.wifispeaker.x", "家", "书房", True)
        quick._voice_edit.setText("关灯")
        quick._emit_voice()
        assert settings_store.get_default_speaker_did() == "s1", "托盘语音路径清掉了默认音箱"
        assert len(quick._jobs.tasks) == 1
    finally:
        settings_store.set_default_speaker_did("")
        close_window(win)


# ---------- W7：挂件卡片打开详情 ----------

def test_w7_board_card_opens_detail_after_its_event():
    win = make_window()
    try:
        board = win._board
        card = _BoardCard(board, win._all_devices[0], False)
        opened = []

        def open_detail(did):
            # 模拟详情里改名：挂件重建，这张卡片在详情期间被删除
            opened.append(did)
            if shiboken6.isValid(card):
                shiboken6.delete(card)

        # 主窗口自己的接线会打开真实的模态详情，这里换成桩
        board.open_device_requested.disconnect(win._on_open_device)
        board.open_device_requested.connect(open_detail)
        release = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(5, 5), QPointF(5, 5),
                              Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                              Qt.KeyboardModifier.NoModifier)
        # 修复前在这次调用里同步打开详情，回来后 super().mouseReleaseEvent 抛 RuntimeError
        card.mouseReleaseEvent(release)
        assert opened == [], "详情还在卡片自己的松手事件里打开"
        app.processEvents()
        assert opened == ["d1"], opened
        board.open_device_requested.disconnect(open_detail)
    finally:
        close_window(win)


# ---------- W7：托盘打开的详情 ----------

class FakePanel(QObject):
    metrics_updated = Signal(str, str)
    name_changed = Signal(str)
    metrics_config_changed = Signal(str)


class FakeDetailDialog:
    instances: list = []
    on_exec = None

    def __init__(self, service, jobs, device, parent, commands=None):
        self.device, self.parent, self.commands = device, parent, commands
        self.panel = FakePanel()
        FakeDetailDialog.instances.append(self)

    def load(self):
        pass

    def exec(self):
        if FakeDetailDialog.on_exec is not None:
            FakeDetailDialog.on_exec(self)
        return 0

    def deleteLater(self):
        pass


def test_w7_tray_detail_syncs_back():
    tray_store.save_content(["d2"], scenes=[], order=[{"type": "device", "id": "d2"}])
    win = make_window()
    jobs = FakeJobs()
    win._jobs = jobs
    win._known_power["d2"] = False
    win._service.power_state = lambda did: True
    pushed = []
    real_update = win._update_tray_devices
    win._update_tray_devices = lambda: (pushed.append(True), real_update())
    try:
        # 托盘只发起，不在行控件的点击事件里同步开模态
        calls = []
        real_open = win.open_device_detail
        win.open_device_detail = lambda did, parent=None: calls.append((did, parent))
        win._tray._on_open_device("d2")
        assert calls == [], "托盘在点击事件里同步打开了模态详情"
        app.processEvents()
        assert calls == [("d2", None)], calls
        win.open_device_detail = real_open

        def rename(dialog):
            name_override_store.set_name("d2", "主卧灯")
            dialog.panel.name_changed.emit("d2")

        FakeDetailDialog.on_exec = rename
        with patch.object(main_window_mod, "DeviceDetailDialog", FakeDetailDialog):
            win.open_device_detail("d2", None)
        dialog = FakeDetailDialog.instances[-1]
        assert dialog.parent is None, "托盘详情应独立于主窗口显隐"
        assert dialog.commands is win._commands
        device = next(d for d in win._all_devices if d.did == "d2")
        assert device.name == "主卧灯", "托盘详情里改名没有回传主窗口"
        assert pushed, "改名后托盘没有同步"

        # 关闭详情后回读开关：设备不在当前网格里也要读，并推给托盘和挂件
        assert "d2" not in win._cards
        jobs.drain()
        assert win._known_power["d2"] is True
        assert win._tray._quick._known_power.get("d2") is True, "回读结果没有推给托盘"
        assert win._board._known_power.get("d2") is True, "回读结果没有推给挂件"
    finally:
        FakeDetailDialog.on_exec = None
        name_override_store.set_name("d2", "")
        close_window(win)


# ---------- 3.1：刷新与关闭设置窗不弹回收起的挂件 ----------

def test_31_reapply_keeps_user_hidden_board():
    board_store.set_enabled(True)
    win = make_window()
    try:
        win._apply_board_enabled()
        app.processEvents()
        assert win._board.isVisible()
        win._board.hide_by_user()
        win._loading_devices = True
        with patch.object(main_window_mod.Toast, "info", lambda *a, **k: None):
            win._on_devices_loaded(list(win._all_devices))   # 手动刷新完成
        app.processEvents()
        assert not win._board.isVisible(), "手动刷新把用户收起的挂件弹了回来"
        board_store.set_enabled(False)
        win._apply_board_enabled()
        board_store.set_enabled(True)
        win._apply_board_enabled()                      # 开关刚被打开：显示
        app.processEvents()
        assert win._board.isVisible()
    finally:
        close_window(win)


# ---------- 3.1：托盘常驻时的提示 ----------

def test_31_hidden_window_routes_notices_to_tray():
    win = make_window()
    messages, toasts = [], []
    try:
        assert not win.isVisible()
        win._tray.show_message = lambda title, text, msecs=5000: messages.append(text) or True
        rule = {"id": "r1", "did": "d1", "action": "on", "time": "07:00"}
        with patch.object(main_window_mod.Toast, "info",
                          lambda parent, text, duration=0: toasts.append(text)):
            win._scheduler.submit = lambda r, ok, fail: fail(RuntimeError("超时"))
            win._run_schedule_rule(rule)
            assert messages and "定时执行失败" in messages[-1], messages
            win._scheduler.submit = lambda r, ok, fail: ok(None)
            win._run_schedule_rule(rule)
            assert len(messages) == 1, "成功也弹了系统通知"
            assert toasts and "已按定时打开" in toasts[-1]
        # 托盘图标不可见时 show_message 返回 False，调用方退回窗口内提示
        del win._tray.show_message
        win._tray._tray.hide()
        assert win._tray.show_message("米家", "x") is False
    finally:
        close_window(win)


# ---------- 3.2：挂件右键「刷新设备」 ----------

def test_32_board_refresh_rereads_all_online():
    win = make_window()
    board = win._board
    jobs = FakeJobs()
    board._jobs = jobs
    requested = []
    board._service = types.SimpleNamespace(
        power_states=lambda dids: requested.append(list(dids)) or {d: True for d in dids})
    toasts = []
    try:
        board._devices = list(win._all_devices)
        board._known_power = {"d1": False, "d2": False, "d3": False}
        win._known_power.update({"d1": False, "d2": False})
        with patch("app.ui.toast.Toast.info", lambda parent, text, duration=0: toasts.append(text)):
            board.refresh_power(["d1", "d2", "d3"], force=True)
            jobs.drain()
        assert requested == [["d1", "d2"]], f"状态已知的设备没有被刷新，或离线设备被拉了进来：{requested}"
        assert board._known_power["d1"] is True
        assert win._known_power["d1"] is True and win._known_power["d2"] is True, \
            "刷新结果没有回传主窗口"
        assert toasts and "已刷新 2 台" in toasts[-1], toasts
        # 默认路径仍只补未知设备
        requested.clear()
        board.refresh_power(["d1", "d2"])
        assert requested == [] and not jobs.tasks
    finally:
        close_window(win)


# ---------- 3.2：场景页的加载中、失败、为空 ----------

def empty_state_text(win) -> tuple[str, bool]:
    box = win._scene_empty_state()
    try:
        hint = box.findChild(QLabel, "sceneEmptyHint")
        retry = box.findChild(QPushButton, "sceneRetryButton")
        return hint.text(), retry is not None
    finally:
        box.deleteLater()


def test_32_scene_states_are_distinct():
    win = make_window()
    jobs = FakeJobs()
    win._jobs = jobs
    win._load_scenes = types.MethodType(_real_load_scenes, win)
    try:
        win._current_room = _SCENE_TAB
        win._scenes = None
        assert empty_state_text(win) == ("正在加载场景…", False)

        with patch.object(main_window_mod.Toast, "info", lambda *a, **k: None):
            win._on_scenes_failed(RuntimeError("网络不可达"))
        text, has_retry = empty_state_text(win)
        assert "加载失败" in text and has_retry, (text, has_retry)

        # 重试：回到加载中，加载结果为空才说「暂无场景」
        win._service.scene_list = lambda home_id=None: []
        win._load_scenes()
        assert empty_state_text(win) == ("正在加载场景…", False)
        jobs.drain()
        assert win._scenes == []
        text, has_retry = empty_state_text(win)
        assert text.startswith("暂无场景") and not has_retry

        # 有缓存时失败不改成失败态：照旧显示已有场景（这里只验证状态字段）
        win._scenes = [SceneInfo("s1", "回家", "h1", "家")]
        with patch.object(main_window_mod.Toast, "info", lambda *a, **k: None):
            win._on_scenes_failed(RuntimeError("超时"))
        assert win._scenes and win._scenes[0].scene_id == "s1"
    finally:
        close_window(win)


# ---------- 4：全局 QSS 不再压平 setFont 的字号 ----------

def test_4_global_qss_keeps_explicit_font_sizes():
    from app.ui.device_card import DeviceCard
    from app.ui.si_theme import base_font, build_qss

    app.setStyleSheet(build_qss())
    card = DeviceCard(DEVICES[0])
    try:
        card.show()
        app.processEvents()
        assert card._name_label.font().pointSize() == 15,             f"卡片名的 15pt 被全局样式表压平：{card._name_label.font().pointSize()}"
        assert card._sub_label.font().pointSize() == 11
        # 没有显式字号的控件仍是 10pt：默认字号改由应用字体提供
        assert base_font().pointSize() == 10
        star_rule = build_qss().split("}", 1)[0]
        assert "font-size" not in star_rule, star_rule
    finally:
        card.deleteLater()
        app.setStyleSheet("")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        flush_deletes()
        print("ok", test.__name__)
    print(f"widgets p2: {len(tests)} passed")
