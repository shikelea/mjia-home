# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared, on-demand speaker presenter. No window, timer or private executor."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, Property, Signal, Slot
from shiboken6 import isValid

from app.core import settings_store
from app.core.commands import DeviceCommandCoordinator
from app.core.jobs import PRIORITY_CONTROL
from app.core.speaker_audio import (
    AudioCapabilities, audio_capabilities, mute_value, online_speakers,
    pick_audio_speaker, volume_range, volume_value,
)


@dataclass(eq=False, frozen=True)
class _Target:
    did: str
    identity: tuple


class SpeakerAudioController(QObject):
    stateChanged = Signal()
    speakersChanged = Signal()

    def __init__(self, service, jobs, parent=None, *, commands=None):
        super().__init__(parent)
        self._service, self._jobs = service, jobs
        self._commands = commands if commands is not None else DeviceCommandCoordinator()
        self._stopped = threading.Event()
        self.destroyed.connect(lambda _=None, stopped=self._stopped: stopped.set())
        self._targets: dict[str, _Target] = {}
        self._devices = []
        self._speakers = []
        self._target = None
        self._ready = False
        self._active = False
        self._session = 0
        self._generation = 0
        self._pending: dict[tuple, object] = {}
        self._loading = False
        self._caps = AudioCapabilities()
        self._volume = None
        self._muted = None
        self._error = ""

    speakers = Property("QVariantList", lambda self: self._speakers, notify=speakersChanged)
    selectedDid = Property(str, lambda self: self._target.did if self._target else "", notify=stateChanged)
    targetVersion = Property(int, lambda self: self._generation, notify=stateChanged)
    available = Property(bool, lambda self: bool(self._target), notify=stateChanged)
    loading = Property(bool, lambda self: self._loading, notify=stateChanged)
    error = Property(str, lambda self: self._error, notify=stateChanged)
    volume = Property("QVariant", lambda self: self._volume, notify=stateChanged)
    muted = Property("QVariant", lambda self: self._muted, notify=stateChanged)
    minimum = Property(float, lambda self: (volume_range(self._caps.volume) or (0, 100, 1))[0], notify=stateChanged)
    maximum = Property(float, lambda self: (volume_range(self._caps.volume) or (0, 100, 1))[1], notify=stateChanged)
    step = Property(float, lambda self: (volume_range(self._caps.volume) or (0, 100, 1))[2], notify=stateChanged)
    volumeText = Property(str, lambda self: "—" if self._volume is None else f"{self._volume:g}", notify=stateChanged)

    def _can(self, operation, supported):
        return bool(self._target and self._ready and not self._stopped.is_set() and supported
                    and (self._target, operation) not in self._pending)

    canVolume = Property(bool, lambda self: self._can("volume", self._volume is not None), notify=stateChanged)
    canMute = Property(bool, lambda self: self._can("mute", self._muted is not None), notify=stateChanged)
    canPrevious = Property(bool, lambda self: self._can("previous", self._caps.previous), notify=stateChanged)
    canNext = Property(bool, lambda self: self._can("next", self._caps.next), notify=stateChanged)
    volumeBusy = Property(bool, lambda self: (self._target, "volume") in self._pending, notify=stateChanged)
    muteBusy = Property(bool, lambda self: (self._target, "mute") in self._pending, notify=stateChanged)
    previousBusy = Property(bool, lambda self: (self._target, "previous") in self._pending, notify=stateChanged)
    nextBusy = Property(bool, lambda self: (self._target, "next") in self._pending, notify=stateChanged)

    def set_devices(self, devices, *, ready=True):
        if self._stopped.is_set():
            return
        if self._ready and not ready:
            self._session += 1
        self._ready = ready
        self._devices = list(devices) if ready else []
        online = online_speakers(self._devices)
        targets = {}
        for device in online:
            identity = (device.model, device.spec_type, device.home_id)
            old = self._targets.get(device.did)
            targets[device.did] = old if old and old.identity == identity else _Target(device.did, identity)
        self._targets = targets
        catalog = [{"did": d.did, "label": " · ".join(filter(None, (d.name, d.room_name or d.home_name)))}
                   for d in online]
        if catalog != self._speakers:
            self._speakers = catalog
            self.speakersChanged.emit()
        self._choose_target()

    def _choose_target(self):
        device = pick_audio_speaker(self._devices, settings_store.get_tray_audio_speaker_did(),
                                    settings_store.get_default_speaker_did())
        target = self._targets.get(device.did) if device else None
        if target is self._target:
            return
        self._generation += 1
        self._target = target
        self._loading = False
        self._caps = AudioCapabilities()
        self._volume = self._muted = None
        self._error = ""
        self.stateChanged.emit()
        self.refresh()

    @Slot(str, result=bool)
    def select_speaker(self, did):
        if self._stopped.is_set() or did not in self._targets:
            return False
        try:
            settings_store.set_tray_audio_speaker_did(did)
        except OSError as exc:
            self._error = f"保存音箱选择失败：{exc}"
            self.stateChanged.emit()
            return False
        old = self._target
        self._error = ""
        self._choose_target()
        if old is self._target:
            self.stateChanged.emit()
        return True

    @Slot(bool)
    def set_active(self, active):
        if self._stopped.is_set() or self._active == active:
            return
        self._active = active
        if active:
            # Another frontend/settings window may have changed the preference.
            old = self._target
            self._choose_target()
            if old is self._target:
                self.refresh()

    def _valid_target(self, target, session):
        # This guard also runs at the worker boundary, before any service call.
        return (not self._stopped.is_set() and session == self._session
                and self._targets.get(target.did) is target)

    def _current(self, target, session, generation):
        return (isValid(self) and self._valid_target(target, session)
                and target is self._target and generation == self._generation)

    @Slot()
    def refresh(self):
        if not self._active or not self._target or self._loading or self._stopped.is_set():
            return
        target, session, generation = self._target, self._session, self._generation
        self._loading = True
        self._error = ""
        self.stateChanged.emit()

        def read():
            if not self._valid_target(target, session):
                return None
            caps = audio_capabilities(self._service.device_detail(target.did))
            revisions = {name: self._commands.revision(target.did, name) for name in caps.readable}
            # A logout/removal during spec resolution must not start another I/O.
            if not self._valid_target(target, session):
                return None
            values, error = {}, ""
            try:
                if caps.readable:
                    values = self._service.read_props(target.did, caps.readable)
            except Exception as exc:
                error = f"读取音频状态失败：{exc}"
            return caps, values, revisions, error

        self._jobs.submit(read,
            on_success=lambda data: self._read_done(target, session, generation, data),
            on_error=lambda exc: self._read_failed(target, session, generation, exc))

    def _read_done(self, target, session, generation, data):
        if not self._current(target, session, generation) or data is None:
            return
        self._caps, values, revisions, self._error = data
        self._loading = False
        stale = False
        for operation, prop, convert, attr in (
                ("volume", self._caps.volume, lambda v: volume_value(v, self._caps.volume), "_volume"),
                ("mute", self._caps.mute, mute_value, "_muted")):
            if prop is None:
                setattr(self, attr, None)
            elif ((target, operation) in self._pending
                  or revisions[prop.name] != self._commands.revision(target.did, prop.name)):
                stale = True
            else:
                setattr(self, attr, convert(values.get(prop.name)))
        if not self._error:
            if not (self._caps.readable or self._caps.previous or self._caps.next):
                self._error = "这台音箱没有可用的音频控制"
            elif ((self._caps.volume and self._volume is None)
                  or (self._caps.mute and self._muted is None)) and not stale:
                self._error = "部分音频状态未读到，请重试"
        self.stateChanged.emit()
        if stale and not any(key[0] is target for key in self._pending):
            self.refresh()

    def _read_failed(self, target, session, generation, error):
        if self._current(target, session, generation):
            self._loading = False
            self._error = f"读取音箱规格失败：{error}"
            self.stateChanged.emit()

    @Slot(float)
    def set_volume(self, value):
        value = volume_value(value, self._caps.volume)
        if self.canVolume and value is not None and value != self._volume:
            self._command("volume", self._caps.volume.name, value)

    @Slot()
    def toggle_mute(self):
        if self.canMute:
            self._command("mute", self._caps.mute.name, not self._muted)

    @Slot(str)
    def transport(self, operation):
        action = {"previous": self._caps.previous, "next": self._caps.next}.get(operation)
        if action and self._can(operation, action):
            self._command(operation, action)

    def _command(self, operation, name, value=None):
        target, session, generation = self._target, self._session, self._generation
        previous = self._volume if operation == "volume" else self._muted
        key, token = (target, operation), object()
        self._pending[key] = token
        self._error = ""
        self._commands.advance(target.did, name)
        revision = self._commands.revision(target.did, name)
        if operation == "volume":
            self._volume = value
        elif operation == "mute":
            self._muted = value
        self.stateChanged.emit()

        def execute():
            if not self._valid_target(target, session):
                return False
            if operation in ("volume", "mute"):
                self._service.write_prop(target.did, name, value)
            else:
                self._service.run_action(target.did, name)
            return True

        def finish(executed=False, error=None):
            unchanged = revision == self._commands.revision(target.did, name)
            self._commands.advance(target.did, name)
            if self._pending.get(key) is token:
                del self._pending[key]
            if not isValid(self) or not self._valid_target(target, session) or target is not self._target:
                return
            if generation != self._generation or not unchanged:
                self.stateChanged.emit()
                self.refresh()
                return
            if error is not None:
                if operation == "volume":
                    self._volume = previous
                elif operation == "mute":
                    self._muted = previous
                label = {"volume": "设置音量", "mute": "切换静音", "previous": "上一首", "next": "下一首"}[operation]
                self._error = f"{label}失败：{error}"
            elif executed:
                if operation == "volume":
                    self._volume = value
                elif operation == "mute":
                    self._muted = value
            # Failed optimistic writes restore the last confirmed state without
            # letting an older read or another property's write undo it.
            self.stateChanged.emit()

        self._jobs.submit(execute, on_success=finish,
                          on_error=lambda exc: finish(error=exc), priority=PRIORITY_CONTROL)

    @Slot()
    def shutdown(self):
        if self._stopped.is_set():
            return
        self._stopped.set()
        self._session += 1
        self._generation += 1
        self._active = self._loading = self._ready = False
        self._targets = {}
        self._target = None
        self._pending.clear()
        self.stateChanged.emit()
