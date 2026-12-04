# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Xiao Ai text commands through the real QML home, settings and tray."""

import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate

DATA = Path(isolate())

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QAccessible, QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest

from app.core import settings_store
from app.core.floor_plan_store import FloorPlanStore
from app.core.models import DeviceDetail, DeviceInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM, STATE_LOGGED_OUT
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.theme import ThemeBridge
from app.qmlbridge.tray_panel_controller import TrayPanelController
from tests.fakes import FakeJobs

ROOT = Path(__file__).resolve().parents[1]
HOME = "home:main"
SECOND_HOME = "home:second"
ACTION = "execute-text-directive"
app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))
app.setQuitOnLastWindowClosed(False)
register_scene_types()


class Service:
    def __init__(self):
        model = "xiaomi.wifispeaker.lx06"
        self.devices = [
            DeviceInfo("living", "客厅音箱", model, "我的家", "客厅", True, home_id="main"),
            DeviceInfo("bedroom", "卧室音箱", model, "我的家", "卧室", True, home_id="main"),
            DeviceInfo("study", "书房音箱", model, "另一处家", "书房", True, home_id="second"),
        ]
        self.commands = []
        self.fail = False

    def device_snapshot(self):
        homes = [{"id": "main", "name": "我的家"}, {"id": "second", "name": "另一处家"}]
        return [replace(device) for device in self.devices], make_catalog(account_scope("test"), homes)

    def device_detail(self, did):
        return DeviceDetail(did, "音箱", "xiaomi.wifispeaker.lx06", [], [])

    def run_action(self, did, name, params):
        if self.fail:
            raise OSError("模拟音箱拒绝指令")
        self.commands.append((did, name, params))


def find(root, name):
    if root.objectName() == name:
        return root
    for child in root.childItems():
        found = find(child, name)
        if found is not None:
            return found
    return None


def control(window, name):
    item = find(window.contentItem(), name)
    assert item is not None, name
    return item


def click(window, item):
    assert item.isVisible() and item.isEnabled(), item.objectName()
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    app.processEvents()


def choose(window, combo, key):
    click(window, combo)
    QTest.keyClick(window, key)
    QTest.keyClick(window, Qt.Key.Key_Return)
    app.processEvents()


def check_voice():
    settings_store.set_default_speaker_did("bedroom")
    settings_store.set_tray_audio_speaker_did("living")
    service, jobs = Service(), FakeJobs(pump_events=True)
    vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
    for method in ("_refresh_consumables", "_refresh_power_states", "_refresh_metrics",
                   "_load_card_icons", "load_scenes"):
        setattr(vm, method, lambda *args, **kwargs: None)
    vm.load_devices()
    jobs.drain()
    voice = vm.voiceCommands
    assert vm.loggedIn and voice.available and voice.preferredDid == "bedroom"

    engine, theme = QQmlApplicationEngine(), ThemeBridge()
    warnings, notices = [], []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    vm.toastRequested.connect(lambda message, kind: notices.append((message, kind)))
    board = BoardController(engine, vm, engine)
    plan = FloorPlanController(parent=engine, store=FloorPlanStore(DATA / "plan.json"))
    for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                        ("BoardController", board), ("SceneAssets", AssetCatalog(engine)),
                        ("FloorPlanStore", plan)):
        engine.rootContext().setContextProperty(name, value)
    tray = TrayPanelController(engine, vm)
    try:
        engine.setInitialProperties({"showFloorPlan": False, "width": 960, "height": 630})
        engine.load(QUrl.fromLocalFile(str(ROOT / "app/qml/app/main.qml")))
        assert engine.rootObjects(), warnings
        main = engine.rootObjects()[0]
        QTest.qWaitForWindowExposed(main)
        fab = control(main, "voiceFabBall")
        composer = main.findChild(QObject, "voiceFabComposer")
        assert fab.isVisible() and composer is not None
        click(main, fab)
        assert composer.property("visible")
        click(main, fab)
        assert not composer.property("visible")

        # Opening and closing the composer via the keyboard returns focus to the button.
        fab.forceActiveFocus()
        QTest.keyClick(main, Qt.Key.Key_Space)
        app.processEvents()
        editor = control(main, "voiceCommandField")
        assert editor.hasActiveFocus()
        assert QAccessible.queryAccessibleInterface(editor).text(QAccessible.Text.Name) == "小爱文字指令"
        editor.setProperty("text", "撤销这条草稿")
        QTest.keyClick(main, Qt.Key.Key_Escape)
        app.processEvents()
        assert not composer.property("visible") and fab.hasActiveFocus() and not jobs.tasks

        QTest.keyClick(main, Qt.Key.Key_Return)
        app.processEvents()
        editor = control(main, "voiceCommandField")
        assert editor.hasActiveFocus() and not editor.property("text")
        assert "卧室音箱" in control(main, "voiceCommandTarget").property("text")
        editor.setProperty("text", "  打开卧室灯  ")
        QTest.keyClick(main, Qt.Key.Key_Return)
        app.processEvents()
        assert voice.busy and len(jobs.tasks) == 1 and not composer.property("visible")

        # Both entry points share the one pending command, and the tray reports results.
        tray.set_visible(True)
        window = tray.window
        assert window is not None, warnings
        tray_input = control(window, "voiceCommandField")
        tray_input.setProperty("text", "关掉客厅灯")
        assert not control(window, "voiceCommandSend").isEnabled()
        assert not voice.submit_command("重复指令")
        jobs.drain()
        assert not voice.busy and service.commands == [("bedroom", ACTION, ["打开卧室灯"])]
        assert "卧室音箱" in control(window, "trayMessage").property("text")
        assert vm.speakerAudio.selectedDid == "living"

        service.devices[1].online = False
        vm.load_devices()
        jobs.drain()
        assert voice.fallback and voice.preferredDid == settings_store.get_default_speaker_did() == "bedroom"
        assert "客厅音箱" in control(window, "voiceCommandTarget").property("text")
        click(window, control(window, "voiceCommandSend"))
        jobs.drain()
        assert service.commands[-1] == ("living", ACTION, ["关掉客厅灯"])
        assert "默认音箱暂不可用" in control(window, "trayMessage").property("text")

        service.fail = True
        tray_input.setProperty("text", "模拟发送失败")
        click(window, control(window, "voiceCommandSend"))
        jobs.drain()
        assert not voice.busy and "模拟音箱拒绝指令" in tray.message
        service.fail = False
        tray.hide()
        main.requestActivate()
        app.processEvents()

        # Save and rollback through the actual settings ComboBox and button toggle.
        click(main, control(main, "homeSettingsButton"))
        QTest.qWait(220)
        combo = control(main, "voiceDefaultSpeaker")
        assert combo.property("currentValue") == "bedroom" and "离线" in combo.property("displayText")
        with patch.object(settings_store, "set_default_speaker_did", side_effect=OSError("磁盘只读")):
            choose(main, combo, Qt.Key.Key_Home)
        assert combo.property("currentValue") == "bedroom" and "磁盘只读" in notices[-1][0]
        choose(main, combo, Qt.Key.Key_Home)
        assert combo.property("currentValue") == settings_store.get_default_speaker_did() == ""
        assert settings_store.get_tray_audio_speaker_did() == "living"
        toggle = control(main, "voiceFabToggle")
        toggle.forceActiveFocus()
        QTest.keyClick(main, Qt.Key.Key_Space)
        assert not settings_store.get_voice_fab_enabled()
        QTest.keyClick(main, Qt.Key.Key_Escape)
        QTest.qWait(220)
        assert not fab.isVisible()
        tray.set_visible(True)
        assert control(window, "voiceCommandField").isVisible()
        tray.hide()
        vm.set_voice_fab(True)

        # Selecting a saved offline speaker takes effect when it returns.
        assert voice.select_speaker("bedroom") and voice.fallback
        service.devices[1].online = True
        vm.load_devices()
        jobs.drain()
        assert not voice.fallback and "卧室音箱" in voice.speakerLabel

        # A target that disappears while queued is never replaced by another speaker.
        before = service.commands[:]
        assert voice.submit_command("旧家庭的指令")
        assert vm.select_home(SECOND_HOME) and voice.fallback and "书房音箱" in voice.speakerLabel
        assert not voice.submit_command("仍有指令在队列中")
        jobs.drain()
        assert service.commands == before and not voice.busy
        assert vm.select_home(HOME) and "卧室音箱" in voice.speakerLabel
        assert voice.submit_command("退出前的指令")
        vm._set_state(STATE_LOGGED_OUT, "")
        jobs.drain()
        assert service.commands == before and not voice.available and not fab.isVisible()
    finally:
        tray.shutdown()
        board.shutdown()
        vm.shutdown()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not warnings, warnings


if __name__ == "__main__":
    check_voice()
    print("QML VOICE PASS: home keyboard, tray feedback, settings rollback, fallback and stale targets")
