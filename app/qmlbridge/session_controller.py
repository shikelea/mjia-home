# SPDX-License-Identifier: GPL-3.0-or-later
"""QML desktop session: native tray, main-window reachability and guarded exit.

Only the application/window lifecycle lives here. Device state, services and
draft validation remain in their existing owners. The native tray uses a small
QMenu, so the QML entry creates QApplication while retaining QtQuick Controls.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QMetaObject, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QWindow
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from app.core import settings_store
from app.core.single_instance import activate_window
from app.tray_icon import make_tray_icon

logger = logging.getLogger(__name__)


class SessionController(QObject):
    """Keep one tray across main-window replacements, without owning a VM."""

    quickRequested = Signal(bool)

    def __init__(self, application: QApplication, parent: QObject | None = None,
                 *, force_visible: bool = False, tray_factory=None) -> None:
        super().__init__(parent)
        self._application = application
        self._window: QWindow | None = None
        self._force_visible = force_visible
        self._startup_animation_pending = True
        self._stopped = False
        self._quitting = False
        self._quick_visible = False
        self._quick_should_show = False
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.timeout.connect(self._finish_single_click)
        self._tray = (tray_factory or QSystemTrayIcon)(self)
        self._tray.setToolTip("米家 · mjia-home")
        self._tray.activated.connect(self._on_activated)
        self._menu = QMenu()
        # QMenu has no QWidget parent; still release it if its engine/session
        # is destroyed without an orderly application quit.
        self.destroyed.connect(self._menu.deleteLater)
        for name, label, callback in (
                ("showQuick", "快捷控制", self.show_quick),
                ("showMain", "显示主窗口", self.activate_main),
                ("showSettings", "设置", self.show_settings),
                ("showSchedules", "定时任务", self.show_schedules)):
            action = QAction(label, self._menu)
            action.setObjectName(name)
            action.triggered.connect(callback)
            self._menu.addAction(action)
        self._menu.addSeparator()
        action = QAction("退出", self._menu)
        action.setObjectName("quitSession")
        action.triggered.connect(self.request_quit)
        self._menu.addAction(action)
        self._tray.setContextMenu(self._menu)
        self._availability_timer = QTimer(self)
        self._availability_timer.setInterval(2_000)
        self._availability_timer.timeout.connect(self._sync_availability)
        self._scheme_connection = application.styleHints().colorSchemeChanged.connect(
            self._refresh_icon)
        self._quit_connection = application.aboutToQuit.connect(self.shutdown)
        application.setQuitOnLastWindowClosed(False)
        self.sync_settings()

    @Slot()
    def _refresh_icon(self) -> None:
        if not self._stopped:
            self._tray.setIcon(make_tray_icon(
                self._application.styleHints().colorScheme()))

    @Slot()
    def sync_settings(self) -> None:
        if self._stopped:
            return
        self._refresh_icon()
        if settings_store.get_minimize_to_tray():
            self._availability_timer.start()
        else:
            self._availability_timer.stop()
        self._sync_availability()

    @Slot()
    def _sync_availability(self) -> None:
        if self._stopped or self._quitting:
            return
        enabled = (settings_store.get_minimize_to_tray()
                   and self._tray.isSystemTrayAvailable()
                   and not self._tray.icon().isNull())
        if enabled:
            if not self._tray.isVisible():
                self._tray.show()
        else:
            self._click_timer.stop()
            self.quickRequested.emit(False)
            # Restore the only usable entry before removing an existing tray.
            if self._window is not None and not self._window.isVisible():
                self.activate_main()
            self._tray.hide()

    @Slot(result=int)
    def initial_visibility(self) -> int:
        """Read once by each new QML main window, including hot replacements."""
        if self._stopped:
            return QWindow.Visibility.Hidden.value
        if self._window is not None:
            return self._window.visibility().value
        hidden = (not self._force_visible and settings_store.get_start_minimized()
                  and self._tray.isVisible())
        return (QWindow.Visibility.Hidden if hidden else QWindow.Visibility.Windowed).value

    @Slot(result=bool)
    def take_startup_animation(self) -> bool:
        """Play at first display only, never again on a hot window replacement."""
        pending, self._startup_animation_pending = self._startup_animation_pending, False
        return pending

    @Slot(QObject)
    def attach_window(self, window: QObject) -> None:
        if self._stopped:
            return
        if not isinstance(window, QWindow):
            raise TypeError("主窗口必须为 QWindow")
        if self._window is not None:
            self._window.destroyed.disconnect(self._on_window_destroyed)
        self._window = window
        window.destroyed.connect(self._on_window_destroyed)
        self._sync_availability()

    @Slot()
    def _on_window_destroyed(self) -> None:
        self._window = None

    @Slot()
    def activate_main(self) -> None:
        if not self._stopped and not self._quitting and self._window is not None:
            self._click_timer.stop()
            self.quickRequested.emit(False)
            activate_window(self._window)

    @Slot(str, str, result=bool)
    def notify(self, title: str, message: str) -> bool:
        """主窗口看不见时把重要提示交给系统通知；托盘不可用时返回 False。"""
        if self._stopped or self._quitting or not self._tray.isVisible():
            return False
        try:
            if not QSystemTrayIcon.supportsMessages():
                return False
            self._tray.showMessage(title, message,
                                   QSystemTrayIcon.MessageIcon.Information, 5000)
        except (AttributeError, RuntimeError, TypeError):
            return False
        return True

    @Slot(bool)
    def set_quick_visible(self, visible: bool) -> None:
        self._quick_visible = visible

    @Slot()
    def show_quick(self) -> None:
        self._click_timer.stop()
        if not self._stopped and not self._quitting and self._tray.isVisible():
            self.quickRequested.emit(True)

    def tray_geometry(self):
        return self._tray.geometry()

    @Slot()
    def _finish_single_click(self) -> None:
        if not self._stopped and not self._quitting and self._tray.isVisible():
            self.quickRequested.emit(self._quick_should_show)

    @Slot(result=bool)
    def hide_on_close(self) -> bool:
        if self._stopped or self._quitting or self._window is None:
            return False
        self._sync_availability()
        if not self._tray.isVisible():
            return False
        self._window.hide()
        return True

    def _invoke_window(self, method: str) -> None:
        if self._stopped or self._quitting or self._window is None:
            return
        if not QMetaObject.invokeMethod(self._window, method):
            logger.error("主窗口缺少入口: %s", method)

    @Slot()
    def show_settings(self) -> None:
        self.activate_main()
        self._invoke_window("showSettings")

    @Slot()
    def show_schedules(self) -> None:
        self.activate_main()
        self._invoke_window("showSchedules")

    @Slot()
    def request_quit(self) -> None:
        # QML owns save/discard/cancel. Do not set a sticky force-quit flag: a
        # canceled request must leave subsequent native close-to-tray working.
        self._click_timer.stop()
        self.quickRequested.emit(False)
        self._invoke_window("requestSessionQuit")

    @Slot()
    def finish_quit(self) -> None:
        if not self._stopped and not self._quitting:
            self._quitting = True
            self._application.quit()

    def _on_activated(self, reason) -> None:
        if self._stopped or self._quitting:
            return
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.activate_main()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._quick_should_show = not self._quick_visible
            self._click_timer.start(self._application.doubleClickInterval())
        elif reason == QSystemTrayIcon.ActivationReason.Context:
            self._click_timer.stop()
            self.quickRequested.emit(False)

    @Slot()
    def shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._click_timer.stop()
        self.quickRequested.emit(False)
        self._availability_timer.stop()
        QObject.disconnect(self._scheme_connection)
        QObject.disconnect(self._quit_connection)
        if self._window is not None:
            self._window.destroyed.disconnect(self._on_window_destroyed)
            self._window.hide()
            self._window = None
        self._tray.hide()
        self._tray.setContextMenu(None)
        self._menu.close()
        self._menu.deleteLater()
        self._tray.deleteLater()
