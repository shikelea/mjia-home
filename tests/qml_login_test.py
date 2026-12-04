# SPDX-License-Identifier: GPL-3.0-or-later
"""QML login bridge regression tests (offscreen, no account or network)."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine

app = QGuiApplication([])

from app.core import settings_store
from app.qmlbridge.app_vm import (
    AppVM,
    STATE_ERROR,
    STATE_LOADING,
    STATE_LOGGED_OUT,
)
from app.qmlbridge.theme import ThemeBridge


class FakeJobs:
    def __init__(self):
        self.tasks = []

    def submit(self, fn, on_success=None, on_error=None, priority=1):
        self.tasks.append((fn, on_success, on_error, priority))

    def shutdown(self, wait=0):
        pass


class FakeService:
    def qr_login_begin(self):
        return {"loginUrl": "https://example.invalid/qr?token=short-lived"}

    def qr_login_wait(self, _data):
        return None

    def list_devices(self):
        return []

    def scene_list(self):
        return []


jobs = FakeJobs()
vm = AppVM(service=FakeService(), jobs=jobs, web_jobs=FakeJobs())

# Error is not an authenticated/ready state; the QML error overlay must remain visible.
vm._set_state(STATE_ERROR, "设备列表加载失败")
assert vm.loggedIn is False

# Every QML-bound preference setter emits its shared NOTIFY signal.
setting_writers = (
    "set_minimize_to_tray",
    "set_start_minimized",
    "set_check_update_enabled",
    "set_voice_fab_enabled",
)
original_writers = {name: getattr(settings_store, name) for name in setting_writers}
for name in setting_writers:
    setattr(settings_store, name, lambda _value: None)
notifications = []
vm.settingsChanged.connect(lambda: notifications.append(True))
vm.set_minimize_to_tray(True)
vm.set_start_minimized(True)
vm.set_check_update(True)
vm.set_voice_fab(True)
for name, writer in original_writers.items():
    setattr(settings_store, name, writer)
assert len(notifications) == 4, f"设置变更信号数量不符: {len(notifications)}"

# The login request and QR wait are both submitted asynchronously through JobExecutor.
vm._set_state(STATE_LOGGED_OUT, "未登录")
required = []
vm.loginRequired.connect(lambda: required.append(True))
vm._after_login_check(False)
app.processEvents()
assert required == [True], "未登录时未发出 loginRequired"

vm.begin_login()
assert vm.loginBusy is True
assert vm.loginStatus == "正在获取登录二维码…"
assert len(jobs.tasks) == 1
begin_fn, begin_success, _begin_error, _priority = jobs.tasks.pop(0)
login_data = begin_fn()
begin_success(login_data)

qr_path = Path(QUrl(vm.loginQrUrl).toLocalFile())
assert vm.loginQrUrl.startswith("file:")
assert qr_path.is_file(), "QML 二维码临时图片没有生成"
assert vm.loginStatus == "请使用米家 APP 扫描二维码"
assert len(jobs.tasks) == 1, "扫码等待任务未提交到后台队列"
wait_fn, wait_success, _wait_error, _priority = jobs.tasks.pop(0)
wait_fn()
wait_success(None)
assert vm.loginState == STATE_LOADING
# 首次加载还没有设备：显示全屏加载层，不能进入首页显示「还没有设备」
assert vm.loggedIn is False
assert vm.loginQrUrl == ""
assert not qr_path.exists(), "登录成功后没有清理二维码临时文件"
load_fn, load_success, _load_error, _priority = jobs.tasks.pop(0)
load_success(load_fn())
assert vm.loginState == "ready"
scene_fn, scene_success, _scene_error, _priority = jobs.tasks.pop(0)
scene_success(scene_fn())

# A failed/expired scan must remove the stale token image before offering retry.
vm._set_state(STATE_LOGGED_OUT, "未登录")
vm.begin_login()
begin_fn, begin_success, _begin_error, _priority = jobs.tasks.pop(0)
begin_success(begin_fn())
stale_qr_path = Path(QUrl(vm.loginQrUrl).toLocalFile())
wait_fn, _wait_success, wait_error, _priority = jobs.tasks.pop(0)
wait_error(RuntimeError("二维码已过期"))
assert vm.loginQrUrl == ""
assert not stale_qr_path.exists(), "扫码失败后没有清理临时二维码"
assert vm.loginBusy is False

# A response arriving after a timeout belongs to an invalidated login attempt.
vm.begin_login()
begin_fn, begin_success, _begin_error, _priority = jobs.tasks.pop(0)
vm._on_login_qr_timeout()
begin_success({"loginUrl": "https://example.invalid/stale"})
assert vm.loginBusy is False
assert vm.loginQrUrl == ""
assert jobs.tasks == [], "超时前的二维码回调仍提交了扫码等待任务"

# The QML login surface can be instantiated with the same context objects as the app.
vm._set_state(STATE_LOGGED_OUT, "未登录")
engine = QQmlEngine()
engine.rootContext().setContextProperty("App", vm)
engine.rootContext().setContextProperty("Theme", ThemeBridge())
qml_path = Path("app/qml/app/components/LoginDialog.qml").resolve()
component = QQmlComponent(engine, QUrl.fromLocalFile(str(qml_path)))
assert component.isReady(), [error.toString() for error in component.errors()]
dialog = component.create()
assert dialog is not None, [error.toString() for error in component.errors()]
dialog.setProperty("width", 1280)
dialog.setProperty("height", 720)
print("QML login bridge, settings signals, stale callbacks and component load OK")

dialog.deleteLater()
vm.shutdown()
app.processEvents()
