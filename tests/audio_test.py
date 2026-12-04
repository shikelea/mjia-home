# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline shared audio policy, ordering, lifecycle and Widgets view contracts."""

import os
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from app.audio_controller import SpeakerAudioController
from app.core import settings_store
from app.core.commands import DeviceCommandCoordinator
from app.core.models import ActionInfo, DeviceDetail, DeviceInfo, PropInfo
from app.core.speaker_audio import audio_capabilities, online_speakers, volume_value
from app.ui.theme_service import apply_theme
from app.ui.tray.audio_bar import _TrayAudioBar
from tests.fakes import FakeJobs

app = QApplication([])
apply_theme("dark")
DEVICES = [DeviceInfo("s1", "小爱音箱 Pro", "xiaomi.wifispeaker.lx06", "家", "卧室", True),
           DeviceInfo("s2", "小爱触屏音箱", "xiaomi.wifispeaker.lx06", "家", "客厅", True),
           DeviceInfo("off", "离线音箱", "xiaomi.wifispeaker.lx06", "家", "书房", False)]
VOLUME = PropInfo("volume", "音量", "uint", True, True, (0, 60, 2))
MUTE = PropInfo("mute-2", "输出静音", "bool", True, True)
MIC = PropInfo("mute-4", "麦克风静音", "bool", True, True)


class Service:
    def __init__(self):
        self.props = [MUTE, MIC, VOLUME]
        self.actions = [ActionInfo("previous", "上一首"), ActionInfo("next", "下一首")]
        self.values = {"s1": {"volume": 42, "mute-2": False}, "s2": {"volume": 24, "mute-2": True}}
        self.reads, self.writes, self.runs = [], [], []
        self.fail_write = self.fail_read = self.fail_detail = False

    def device_detail(self, did):
        self.reads.append((did, "spec"))
        if self.fail_detail:
            raise RuntimeError("规格不可用")
        return DeviceDetail(did, "音箱", "test.wifispeaker", self.props, self.actions)

    def read_props(self, did, names):
        self.reads.append((did, tuple(names)))
        if self.fail_read:
            raise RuntimeError("离线")
        return {n: self.values.get(did, {}).get(n) for n in names}

    def write_prop(self, did, name, value):
        self.writes.append((did, name, value))
        if self.fail_write:
            raise RuntimeError("拒绝设置")
        self.values[did][name] = value

    def run_action(self, did, name):
        self.runs.append((did, name))
        if self.fail_write:
            raise RuntimeError("动作失败")


def fixture():
    settings_store.set_default_speaker_did("")
    settings_store.set_tray_audio_speaker_did("")
    service, jobs, commands = Service(), FakeJobs(), DeviceCommandCoordinator()
    audio = SpeakerAudioController(service, jobs, commands=commands)
    audio.set_devices(DEVICES)
    return SimpleNamespace(**locals())


def dispose(f):
    f.audio.shutdown()
    f.audio.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def check_policy_and_preference():
    f = fixture()
    assert len(f.audio.speakers) == 2 and f.audio.selectedDid == "s1"
    assert not f.jobs.tasks, "Hidden audio must not fetch specs or start polling"
    assert not online_speakers([DEVICES[0], DEVICES[0]])
    settings_store.set_default_speaker_did("s2")
    f.audio.set_active(True)
    f.jobs.drain()
    assert f.audio.selectedDid == "s2" and f.audio.muted is True
    assert f.audio.select_speaker("s1")
    f.jobs.drain()
    assert settings_store.get_default_speaker_did() == "s2"
    assert settings_store.get_tray_audio_speaker_did() == "s1"
    f.audio.set_devices([replace(DEVICES[0], online=False), DEVICES[1]])
    f.jobs.drain()
    assert f.audio.selectedDid == "s2" and settings_store.get_tray_audio_speaker_did() == "s1"
    f.audio.set_devices(DEVICES)
    f.jobs.drain()
    assert f.audio.selectedDid == "s1"
    with patch.object(settings_store, "set_tray_audio_speaker_did", side_effect=OSError("只读")):
        assert not f.audio.select_speaker("s2")
    assert f.audio.selectedDid == "s1" and "保存音箱选择失败" in f.audio.error
    assert f.audio.select_speaker("s1") and not f.audio.error
    assert not f.audio.select_speaker("off") and not f.audio.select_speaker("missing")
    before = len(f.service.reads)
    f.audio.set_devices(DEVICES)
    f.audio.set_active(True)
    assert not f.jobs.tasks and len(f.service.reads) == before
    f.audio.set_active(False)
    f.audio.set_active(True)
    f.audio.refresh()
    assert len(f.jobs.tasks) == 1, "Reopen/refresh must coalesce reads"
    f.jobs.drain()
    dispose(f)


def check_capabilities_and_failures():
    f = fixture()
    caps = audio_capabilities(f.service.device_detail("s1"))
    assert caps.mute is MUTE and caps.volume is VOLUME
    assert audio_capabilities(replace(f.service.device_detail("s1"), props=[MIC])).mute is None
    for limits in ((0, 0, 1), (0, 100, 0), (0, float("inf"), 1), (False, 100, 1), (0, 10, 0.5)):
        detail = DeviceDetail("s1", "", "", [replace(VOLUME, range=limits)], [])
        assert audio_capabilities(detail).volume is None
    fractional = replace(VOLUME, type="float", range=(0.2, 1.1, 0.2))
    assert volume_value(0.7, fractional) == 0.8
    assert volume_value(1.1, fractional) == 1.0
    for value in (True, float("nan"), float("inf"), -1, 61, "42"):
        assert volume_value(value, VOLUME) is None
    f.service.fail_detail = True
    f.audio.set_active(True)
    f.jobs.drain()
    assert not f.audio.loading and not f.audio.canVolume and "规格" in f.audio.error
    f.service.fail_detail = False
    f.service.fail_read = True
    f.audio.refresh()
    f.jobs.drain()
    assert f.audio.canPrevious and not f.audio.canMute and not f.audio.canVolume
    assert "读取音频状态失败" in f.audio.error
    f.service.fail_read = False
    f.audio.refresh()
    f.jobs.drain()
    assert f.audio.canVolume and f.audio.canMute and f.audio.volume == 42
    f.service.fail_write = True
    f.audio.set_volume(48)
    assert not f.audio.canVolume and f.audio.volume == 48
    f.audio.set_volume(50)
    assert len(f.jobs.tasks) == 1
    f.jobs.drain()
    assert f.audio.volume == 42 and f.audio.canVolume and "设置音量失败" in f.audio.error
    f.audio.toggle_mute()
    assert f.audio.muted is True
    f.jobs.drain()
    assert f.audio.muted is False and "切换静音失败" in f.audio.error
    f.audio.transport("next")
    f.audio.transport("next")
    assert not f.audio.canNext and len(f.jobs.tasks) == 1
    f.jobs.drain()
    assert f.audio.canNext and "下一首失败" in f.audio.error
    f.service.actions, f.service.props = [], [MIC]
    f.audio.refresh()
    f.jobs.drain()
    assert "没有可用" in f.audio.error
    f.audio.transport("previous")
    f.audio.toggle_mute()
    f.audio.set_volume(30)
    assert not f.jobs.tasks
    dispose(f)


def check_ordering_and_targets():
    f = fixture()
    f.audio.set_active(True)
    f.jobs.drain()
    f.audio.refresh()
    read, ok, _ = f.jobs.tasks.pop()
    old_data = read()
    f.audio.set_volume(48)
    f.audio.toggle_mute()
    f.jobs.drain()
    ok(old_data)
    assert f.audio.volume == 48 and f.audio.muted is True, (f.audio.volume, f.audio.muted, f.audio.error)
    f.jobs.drain()
    assert f.audio.volume == 48 and f.audio.muted is True
    f.audio.set_volume(50)
    assert f.audio.select_speaker("s2")
    f.audio.refresh()
    f.jobs.drain()
    assert f.service.writes[-1] == ("s1", "volume", 50)
    assert f.audio.volume == 24 and f.audio.muted is True
    # Older completions cannot clear a newly selected target's busy state.
    f.audio.set_volume(26)
    old_write = f.jobs.tasks.pop(0)
    f.audio.select_speaker("s1")
    f.jobs.drain()
    f.audio.set_volume(52)
    old_write[1](old_write[0]())
    assert not f.audio.canVolume and f.audio.volume == 52
    f.jobs.drain()
    assert f.audio.canVolume and f.audio.volume == 52
    # A property write in another presenter invalidates only that property.
    f.audio.refresh()
    read, ok, _ = f.jobs.tasks.pop()
    data = read()
    f.commands.advance("s1", "volume")
    f.service.values["s1"]["volume"] = 56
    ok(data)
    f.jobs.drain()
    assert f.audio.volume == 56 and f.audio.muted is True
    # Returning to a target with a pending command keeps it busy until completion.
    f.audio.set_volume(58)
    f.audio.select_speaker("s2")
    f.audio.select_speaker("s1")
    assert not f.audio.canVolume
    f.jobs.drain()
    assert f.audio.volume == 58 and f.audio.canVolume
    dispose(f)


def check_session_and_shutdown():
    f = fixture()
    f.audio.set_active(True)
    f.jobs.drain()
    f.audio.set_volume(44)
    f.audio.transport("next")
    f.audio.refresh()
    old_tasks, f.jobs.tasks = f.jobs.tasks, []
    before = len(f.service.reads)
    f.audio.set_devices(DEVICES, ready=False)
    f.audio.set_devices(DEVICES, ready=True)
    f.jobs.drain()
    for run, ok, _ in old_tasks:
        ok(run())
    assert not f.service.writes and not f.service.runs
    assert len(f.service.reads) == before + 2, "Only the new session may read"
    f.audio.set_volume(46)
    f.audio.set_devices([DEVICES[1]])
    f.jobs.drain()
    assert not f.service.writes, "Removed targets cannot start queued commands"
    f.audio.set_volume(30)
    f.audio.shutdown()
    f.audio.shutdown()
    f.jobs.drain()
    assert not f.service.writes and not f.audio.available
    dispose(f)
    # Destroying a presenter without explicit shutdown also fences workers.
    f = fixture()
    f.audio.set_active(True)
    f.audio.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(f.audio)
    f.jobs.drain()
    assert not f.service.reads


def check_widgets_view():
    f = fixture()
    bar = _TrayAudioBar(f.service, f.jobs, commands=f.commands)
    changed = []
    bar.speaker_changed.connect(changed.append)
    bar.set_devices(DEVICES)
    app.processEvents()
    f.jobs.drain()
    assert bar.isVisible() and bar._speaker_combo.count() == 2
    assert bar._slider.minimum() == 0 and bar._slider.maximum() == 60
    assert bar._slider.singleStep() == 2 and bar._slider.value() == 42
    assert bar._vol_label.text() == "42" and bar._btn_play.toolTip() == "静音"
    bar._speaker_combo.setCurrentIndex(1)
    f.jobs.drain()
    assert changed == ["s2"] and bar._btn_play.toolTip() == "取消静音"
    bar._slider.setValue(28)
    bar._on_slider_commit()
    f.jobs.drain()
    assert f.service.writes == [("s2", "volume", 28)]
    # A drag/key preview from A must not commit against B after a target change.
    bar._slider.setValue(30)
    bar.controller.select_speaker("s1")
    f.jobs.drain()
    bar._on_slider_commit()
    assert len(f.service.writes) == 1 and not f.jobs.tasks
    bar.set_devices([])
    assert bar.isHidden()
    bar.deleteLater()
    dispose(f)


for check in (check_policy_and_preference, check_capabilities_and_failures,
              check_ordering_and_targets, check_session_and_shutdown, check_widgets_view):
    check()
    print(check.__name__, "PASS", flush=True)
print("AUDIO REGRESSION ALL PASS")
