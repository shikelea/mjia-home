# SPDX-License-Identifier: GPL-3.0-or-later
"""Own the optional QML board without creating another application service."""

from __future__ import annotations

import logging

from PySide6.QtCore import QMetaObject, QObject, Property, Signal, Slot
from PySide6.QtGui import QWindow
from PySide6.QtQml import QQmlEngine

from app.core import board_store

logger = logging.getLogger(__name__)


class BoardController(QObject):
    """Expose the persistent board switch and reuse its window for this session.

    The application supplies its existing engine and AppVM. Disabling hides both
    windows for later reuse; shutdown releases the session without changing
    the saved startup preference.
    """

    changed = Signal()

    def __init__(self, engine: QQmlEngine, vm: QObject,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._engine = engine
        self._vm = vm
        self._enabled = board_store.get_enabled()
        self._window: QWindow | None = None
        self._stopped = False

    enabled = Property(bool, lambda self: self._enabled, notify=changed)

    @property
    def window(self) -> QWindow | None:
        """The current board, or None before it has been enabled successfully."""
        return self._window

    @Slot()
    def restore(self) -> None:
        """Show the board on startup only when the saved switch is enabled."""
        if self._enabled:
            self.set_enabled(True)

    @Slot()
    def open_manager(self) -> None:
        """Open the existing board's manager without creating another service."""
        if not self._stopped and self._enabled:
            window = self._ensure_window()
            if window is not None:
                window.show()
                QMetaObject.invokeMethod(window, "openManager")

    @Slot(bool)
    def set_enabled(self, enabled: bool) -> None:
        if self._stopped:
            return
        enabled = bool(enabled)
        if not self._persist_enabled(enabled):
            return
        if enabled:
            try:
                window = self._ensure_window()
                if window is None:
                    raise RuntimeError("QML 挂件窗口创建失败")
                window.show()
            except Exception:
                logger.exception("启用桌面挂件失败，已回滚为关闭")
                self._persist_enabled(False)
                self._hide_window()
                self._set_enabled(False)
                return
        else:
            self._hide_window()
        self._set_enabled(enabled)

    def _persist_enabled(self, enabled: bool) -> bool:
        # Confirm the durable value before publishing UI state; failed or
        # inconsistent writes must leave the previous state visible.
        try:
            if board_store.get_enabled() != enabled:
                board_store.set_enabled(enabled)
            if board_store.get_enabled() != enabled:
                raise OSError("挂件总开关未能写入配置")
        except Exception:
            logger.exception("保存桌面挂件开关失败（enabled=%s）", enabled)
            return False
        return True

    def _ensure_window(self) -> QWindow | None:
        if self._window is None:
            from app.qml_board import create_board_window

            self._window = create_board_window(self._engine, self._vm)
            if self._window is not None:
                self._window.visibleChanged.connect(self._on_window_visibility_changed)
                self._window.destroyed.connect(self._on_window_destroyed)
        return self._window

    def _set_enabled(self, enabled: bool) -> None:
        if self._enabled != enabled:
            self._enabled = enabled
            self.changed.emit()

    @Slot(bool)
    def _on_window_visibility_changed(self, visible: bool) -> None:
        if not visible:
            self._hide_manager()

    @Slot()
    def _on_window_destroyed(self) -> None:
        self._window = None

    def _hide_manager(self) -> None:
        if self._window is not None:
            manager = self._window.property("managerWindow")
            if manager is not None:
                manager.hide()

    def _hide_window(self) -> None:
        self._hide_manager()
        if self._window is not None:
            self._window.hide()

    @Slot()
    def shutdown(self) -> None:
        """Release session windows, preserving the saved startup preference."""
        if self._stopped:
            return
        self._stopped = True
        window, self._window = self._window, None
        if window is not None:
            from app.qml_board import dispose_board_window

            dispose_board_window(window)
