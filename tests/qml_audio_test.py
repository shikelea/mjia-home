# SPDX-License-Identifier: GPL-3.0-or-later
"""Real tray QML, pointer/keyboard audio, failures and native visual checks."""

import os
from pathlib import Path
from unittest.mock import patch

NATIVE = os.environ.get("MIHOME_TRAY_NATIVE") == "1"
if NATIVE:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core import settings_store, tray_store
from app.core.models import ActionInfo, DeviceDetail, DeviceInfo, PropInfo
from app.qmlbridge.app_vm import AppVM, STATE_LOGGED_OUT, STATE_READY
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.theme import ThemeBridge
from app.qmlbridge.tray_panel_controller import TrayPanelController
from app.ui.theme_service import apply_theme
from tests.fakes import FakeJobs

ROOT = Path(__file__).resolve().parents[1]
if NATIVE:
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
app = QApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
apply_theme("dark")
warnings = []


class Service:
    def __init__(self):
        self.writes, self.actions, self.reads = [], [], []
        self.fail = False
        self.values = {"s1": {"volume": 42, "mute-2": False},
                       "s2": {"volume": 18, "mute-2": True}}

    def device_detail(self, did):
        return DeviceDetail(did, "音箱", "test.wifispeaker", [
            PropInfo("mute-4", "麦克风", "bool", True, True),
            PropInfo("mute-2", "静音", "bool", True, True),
            PropInfo("volume", "音量", "uint", True, True, (0, 60, 2))],
            [ActionInfo("previous", "上一首"), ActionInfo("next", "下一首")])

    def read_props(self, did, names):
        self.reads.append((did, tuple(names)))
        return {name: self.values[did].get(name) for name in names}

    def write_prop(self, did, name, value):
        self.writes.append((did, name, value))
        if self.fail:
            raise RuntimeError("设备拒绝设置")
        self.values[did][name] = value

    def run_action(self, did, name):
        self.actions.append((did, name))


def drain():
    for _ in range(4):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def find(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find(child, name)
        if found is not None:
            return found
    return None


def point(item, fraction=0.5):
    pos = item.mapToScene(QPointF(item.width() * fraction, item.height() / 2))
    return QPoint(round(pos.x()), round(pos.y()))


def click(name):
    item = find(window.contentItem(), name)
    assert item is not None and item.isVisible() and item.isEnabled(), name
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point(item))
    drain()
    return item


def capture(name):
    if NATIVE:
        panel.set_visible(True)
        QTest.qWait(160)
        path = ROOT / ".shots" / name
        path.parent.mkdir(exist_ok=True)
        assert window.grabWindow().save(str(path))


settings_store.set_default_speaker_did("s1")
settings_store.set_tray_audio_speaker_did("")
settings_store.set_tray_columns(2)
tray_store.save_content(["s1", "s2"], scenes=[], order=[])
service, jobs, web_jobs = Service(), FakeJobs(), FakeJobs()
vm = AppVM(service=service, jobs=jobs, web_jobs=web_jobs)
devices = [DeviceInfo("s1", "客厅的小爱音箱 Pro", "test.wifispeaker", "我的家", "客厅", True),
           DeviceInfo("s2", "卧室触屏音箱", "test.wifispeaker", "我的家", "卧室", True),
           DeviceInfo("offline", "离线音箱", "test.wifispeaker", "我的家", "书房", False)]
vm._devices = [DeviceVM(info, None, parent=vm, commands=vm._commands) for info in devices]
vm._by_did = {device.did: device for device in vm._devices}
vm._current_home = devices[0].home_key
vm._homes = [{"key": devices[0].home_key, "homeId": "", "name": "我的家"}]
vm._set_state(STATE_READY, "")
audio = vm.audio_controller
assert not jobs.tasks and not audio.loading
engine, theme = QQmlApplicationEngine(), ThemeBridge()
engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
engine.rootContext().setContextProperty("App", vm)
engine.rootContext().setContextProperty("Theme", theme)
panel = TrayPanelController(engine, vm)
panel.set_visible(True)
window = panel.window
assert window is not None
jobs.drain()
drain()
combo = find(window.contentItem(), "trayAudioSpeaker")
assert combo.property("count") == 2 and combo.property("currentIndex") == 0
slider = find(window.contentItem(), "trayAudioVolume")
assert slider.isEnabled() and slider.property("value") == 42
assert slider.property("to") == 60 and slider.property("stepSize") == 2
capture("tray-audio-dark-native.png")

# Real buttons keep actions and mute semantics distinct, and block duplicates.
mute = click("trayAudioMute")
assert audio.muted is True and audio.muteBusy and not audio.canMute
jobs.drain()
assert service.writes[-1] == ("s1", "mute-2", True)
assert mute.property("text") == "取消静音"
click("trayAudioPrevious")
jobs.drain()
assert service.actions == [("s1", "previous")]

# Arrow keys commit exactly once; a drag only commits on release.
slider.forceActiveFocus()
QTest.keyClick(window, Qt.Key.Key_Right)
assert len(jobs.tasks) == 1 and audio.volume == 44
assert slider.hasActiveFocus()
QTest.keyClick(window, Qt.Key.Key_Right)
assert slider.property("value") == 44 and len(jobs.tasks) == 1
jobs.drain()
assert service.writes[-1] == ("s1", "volume", 44)
before = len(service.writes)
QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point(slider, 0.73))
QTest.mouseMove(window, point(slider, 0.8))
drain()
assert len(service.writes) == before and not jobs.tasks
QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point(slider, 0.8))
assert len(jobs.tasks) == 1
jobs.drain()
assert len(service.writes) == before + 1
assert 44 <= service.writes[-1][2] <= 60 and service.writes[-1][2] % 2 == 0

# Use the actual ComboBox popup and keyboard selection.
click("trayAudioSpeaker")
QTest.keyClick(window, Qt.Key.Key_End)
QTest.keyClick(window, Qt.Key.Key_Return)
drain()
assert audio.selectedDid == "s2" and settings_store.get_default_speaker_did() == "s1"
jobs.drain()
drain()
assert slider.property("value") == 18 and combo.property("currentIndex") == 1
with patch.object(settings_store, "set_tray_audio_speaker_did", side_effect=OSError("只读")):
    click("trayAudioSpeaker")
    QTest.keyClick(window, Qt.Key.Key_Home)
    QTest.keyClick(window, Qt.Key.Key_Return)
    drain()
assert audio.selectedDid == "s2" and combo.property("currentIndex") == 1
assert "保存音箱选择失败" in find(window.contentItem(), "trayAudioStatus").property("text")

service.fail = True
slider.forceActiveFocus()
QTest.keyClick(window, Qt.Key.Key_Right)
jobs.drain()
drain()
assert slider.property("value") == 18 and "设置音量失败" in audio.error
assert "设备拒绝设置" in find(window.contentItem(), "trayAudioStatus").property("text")
capture("tray-audio-error-native.png")
service.fail = False
audio.refresh()
jobs.drain()
panel.set_columns(1)
drain()
capture("tray-audio-single-native.png")
apply_theme("light")
theme.refresh()
drain()
capture("tray-audio-light-native.png")

# Audio shares the bounded viewport, including a short work area.
window.heightChanged.disconnect(panel._position_window)
window.setProperty("maxPanelHeight", 240)
drain()
grid = find(window.contentItem(), "trayGrid")
assert window.height() == 240 and grid.height() > 0
assert grid.property("contentHeight") > grid.height()
grid.setProperty("contentY", 164)
drain()
assert grid.property("contentY") > 0
window.setProperty("maxPanelHeight", 680)
grid.setProperty("contentY", 0)
drain()
window.heightChanged.connect(panel._position_window)

# Switching the target while a pointer gesture is live cannot write the new one.
before = len(service.writes)
QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point(slider, 0.6))
audio.select_speaker("s1")
jobs.drain()
drain()
QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point(slider, 0.7))
jobs.drain()
assert len(service.writes) == before

panel.hide()
before = len(service.reads)
vm.devicesChanged.emit()
drain()
assert not jobs.tasks and len(service.reads) == before
panel.set_visible(True)
assert audio.loading
jobs.drain()
vm._set_state(STATE_LOGGED_OUT, "")
drain()
assert not audio.available and not slider.isEnabled()
vm._set_state(STATE_READY, "")
jobs.drain()
engine.deleteLater()
drain()
# Direct engine disposal must deactivate audio even if AppVM outlives it.
before = len(service.reads)
audio.select_speaker("s2")
assert not jobs.tasks and len(service.reads) == before
vm.shutdown()
vm.deleteLater()
theme.deleteLater()
drain()
assert not warnings, warnings
print("QML AUDIO PASS: shared controller, actual keys/pointer/selector, rollback, small viewport and lifecycle")
