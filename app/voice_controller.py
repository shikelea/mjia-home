# SPDX-License-Identifier: GPL-3.0-or-later
"""On-demand natural-language commands for an online Xiaomi speaker."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, Property, Signal, Slot

from app.core import settings_store
from app.core.jobs import PRIORITY_CONTROL
from app.core.models import DeviceInfo
from app.core.speaker_audio import unique_speakers


@dataclass(frozen=True)
class _Target:
    did: str
    model: str
    spec_type: str
    home_key: str


def _speaker_label(speaker: DeviceInfo) -> str:
    return " · ".join(filter(None, (speaker.name, speaker.room_name)))


class VoiceCommandController(QObject):
    """Send text through the existing device queue using the current home's speakers."""

    stateChanged = Signal()
    choicesChanged = Signal()
    toastRequested = Signal(str, str)

    def __init__(self, service, jobs, parent=None):
        super().__init__(parent)
        self._service = service
        self._jobs = jobs
        self._stopped = threading.Event()
        self.destroyed.connect(lambda _=None, stopped=self._stopped: stopped.set())
        self._ready = False
        self._speakers: list[DeviceInfo] = []
        self._choices: list[dict[str, str]] = []
        self._preferred = settings_store.get_default_speaker_did()
        self._target: _Target | None = None
        self._speaker_label = ""
        self._fallback = False
        self._pending: object | None = None
        self._update_selection(self._preferred)

    available = Property(bool, lambda self: self._target is not None, notify=stateChanged)
    busy = Property(bool, lambda self: self._pending is not None, notify=stateChanged)
    speakerLabel = Property(str, lambda self: self._speaker_label, notify=stateChanged)
    fallback = Property(bool, lambda self: self._fallback, notify=stateChanged)
    choices = Property("QVariantList", lambda self: self._choices, notify=choicesChanged)
    preferredDid = Property(str, lambda self: self._preferred, notify=choicesChanged)

    def set_devices(self, devices: list[DeviceInfo], *, home: str, ready: bool) -> None:
        if self._stopped.is_set():
            return
        self._ready = ready
        self._speakers = ([device for device in unique_speakers(devices)
                           if device.home_key == home] if ready else [])
        self._update_selection(settings_store.get_default_speaker_did())

    def _update_selection(self, preferred: str) -> None:
        online = [speaker for speaker in self._speakers if speaker.online]
        selected = next((speaker for speaker in online if speaker.did == preferred),
                        online[0] if online else None)
        target = (_Target(selected.did, selected.model, selected.spec_type, selected.home_key)
                  if selected is not None else None)
        label = _speaker_label(selected) if selected is not None else ""
        fallback = bool(selected and preferred and selected.did != preferred)
        state_changed = (target, label, fallback) != (
            self._target, self._speaker_label, self._fallback)
        if target != self._target:
            self._target = target
        self._speaker_label, self._fallback = label, fallback

        choices = [{"did": "", "label": "自动（当前家庭）"}]
        choices.extend({"did": speaker.did, "label": _speaker_label(speaker)
                        + ("（离线）" if not speaker.online else "")}
                       for speaker in self._speakers)
        if preferred and all(choice["did"] != preferred for choice in choices):
            choices.append({"did": preferred, "label": "已保存音箱（暂不可用）"})
        if (choices, preferred) != (self._choices, self._preferred):
            self._choices, self._preferred = choices, preferred
            self.choicesChanged.emit()
        if state_changed:
            self.stateChanged.emit()

    @Slot(str, result=bool)
    def select_speaker(self, did: str) -> bool:
        if self._stopped.is_set() or not self._ready:
            return False
        if did == self._preferred:
            return True
        if did and all(speaker.did != did for speaker in self._speakers):
            self.choicesChanged.emit()
            return False
        try:
            settings_store.set_default_speaker_did(did)
        except OSError as error:
            self.toastRequested.emit(f"保存默认音箱失败：{error}", "error")
            self.choicesChanged.emit()
            return False
        self._update_selection(did)
        return True

    @Slot(str, result=bool)
    def submit_command(self, text: str) -> bool:
        text = text.strip()
        target = self._target
        if not text or target is None or self._pending is not None or self._stopped.is_set():
            return False
        label = self._speaker_label
        fallback_note = "（默认音箱暂不可用）" if self._fallback else ""
        pending = object()
        self._pending = pending
        self.stateChanged.emit()

        def execute() -> bool:
            # Unchanged selections keep the same object through catalog refreshes.
            # Logout, a different home or target, and shutdown invalidate that object.
            if self._stopped.is_set() or self._target is not target:
                return False
            self._service.run_action(target.did, "execute-text-directive", [text])
            return True

        def finish(executed: bool = False, error: Exception | None = None) -> None:
            if self._stopped.is_set() or self._pending is not pending:
                return
            self._pending = None
            self.stateChanged.emit()
            if self._stopped.is_set() or self._target is not target:
                return
            if error is not None:
                self.toastRequested.emit(f"小爱指令发送失败：{error}", "error")
            elif executed:
                self.toastRequested.emit(f"指令已发送给「{label}」{fallback_note}", "info")

        try:
            handle = self._jobs.submit(
                execute, on_success=finish,
                on_error=lambda error: finish(error=error),
                priority=PRIORITY_CONTROL)
            if handle.cancelled:
                finish(error=RuntimeError("控制队列已停止"))
                return False
        except Exception as error:
            finish(error=error)
            return False
        return True

    @Slot()
    def shutdown(self) -> None:
        if self._stopped.is_set():
            return
        self._stopped.set()
        self._ready = False
        self._speakers = []
        was_busy = self._pending is not None
        self._pending = None
        had_target = self._target is not None
        self._update_selection(self._preferred)
        if was_busy and not had_target:
            self.stateChanged.emit()
