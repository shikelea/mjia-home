# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""桌面挂件的 QML 窗口承载。

复用主前端的 AppVM（同一份 DeviceVM / 同一条轮询），挂件窗口只是
数据的另一个视图：不重复建 Service、不重复轮询，开关操作直接走
AppVM.toggle_power（乐观更新与防竞态由 DeviceVM 保证）。

由 qml_app.run 在 board 启用时创建；窗口位置沿用 board_store 的 geom 记录。
"""

from __future__ import annotations

import logging
import math

from PySide6.QtCore import (
    QCoreApplication, QObject, Property, QTimer, QUrl, Signal, Slot,
)
from PySide6.QtGui import QWindow
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine

from app import resource_path
from app.core import board_store
from app.qmlbridge.persistence import save_action

logger = logging.getLogger(__name__)

BOARD_QML = resource_path("app/qml/board/BoardWindow.qml")


def create_board_window(engine: QQmlEngine, vm: QObject) -> QWindow | None:
    """创建挂件窗口；board 未启用或 QML 加载失败返回 None。"""
    if not board_store.get_enabled():
        return None
    if not BOARD_QML.is_file():
        logger.warning("挂件 QML 不存在: %s", BOARD_QML)
        return None

    runtime = _BoardRuntime(engine)
    try:
        window = runtime.create(vm)
    except Exception:
        runtime.dispose()
        raise
    if window is None:
        runtime.dispose()
    return window


def dispose_board_window(window: QWindow) -> None:
    """Flush and release a board session; closing/hiding still permits reuse."""
    runtime = getattr(window, "_mihome_board_runtime", None)
    if runtime is not None:
        runtime.dispose()


class _BoardRuntime(QObject):
    """Own one board and remove all keepalive references when it is disposed.

    The engine owns this QObject, which owns the component and root window.
    The per-window context belongs to the window so QML objects are destroyed
    before their context. Engine deletion also releases an independent board.
    """

    def __init__(self, engine: QQmlEngine) -> None:
        super().__init__(engine)
        self._engine = engine
        self._window: QWindow | None = None
        self._settings: _BoardSettings | None = None
        self._quit_connection = None
        self._disposed = False

    def create(self, vm: QObject) -> QWindow | None:
        ctx = QQmlContext(self._engine.rootContext(), self)
        settings = _BoardSettings(ctx)
        self._settings = settings
        settings.saveFailed.connect(lambda message: vm.toastRequested.emit(message, "error"))
        ctx.setContextProperty("Board", settings)
        component = QQmlComponent(self._engine, QUrl.fromLocalFile(str(BOARD_QML)), self)
        if component.isError():
            for err in component.errors():
                logger.error("挂件 QML 错误: %s", err.toString())
            return None

        window = component.createWithInitialProperties({}, ctx)
        if window is None:
            logger.error("挂件窗口创建失败")
            return None
        self._window = window
        QQmlEngine.setObjectOwnership(window, QQmlEngine.ObjectOwnership.CppOwnership)
        # Use QObject ownership, not QWindow.setParent (which embeds a window).
        QObject.setParent(window, self)
        ctx.setParent(window)
        window._mihome_board_settings = settings
        window._mihome_board_runtime = self
        window.destroyed.connect(self._on_window_destroyed)
        application = QCoreApplication.instance()
        if application is not None:
            self._quit_connection = application.aboutToQuit.connect(self.dispose)
        runtimes = getattr(self._engine, "_mihome_board_runtimes", None)
        if runtimes is None:
            runtimes = []
            self._engine._mihome_board_runtimes = runtimes
        runtimes.append(self)
        logger.info("[board] 桌面挂件已创建")
        return window

    @Slot()
    def _on_window_destroyed(self) -> None:
        self._window = None
        self.dispose()

    @Slot()
    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        if self._quit_connection is not None:
            QObject.disconnect(self._quit_connection)
            self._quit_connection = None
        try:
            if self._window is not None:
                manager = self._window.property("managerWindow")
                if manager is not None:
                    manager.close()
                # Hiding flushes the actual QML geometry before the final save.
                self._window.hide()
            if self._settings is not None:
                self._settings.flush_geometry()
        finally:
            self._window = None
            runtimes = getattr(self._engine, "_mihome_board_runtimes", [])
            if self in runtimes:
                runtimes.remove(self)
            self.deleteLater()


class _BoardSettings(QObject):
    """QML 挂件的持久化设置出口。"""

    changed = Signal()
    opacityChanged = Signal()
    columnsChanged = Signal()
    topmostChanged = Signal()
    collapsedChanged = Signal()
    lockedChanged = Signal()
    backgroundChanged = Signal()
    backgroundOpacityChanged = Signal()
    devicesChanged = Signal()
    saveFailed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._initial_geometry = list(board_store.get_geometry() or ())
        self._last_saved_geometry = tuple(self._initial_geometry) or None
        self._opacity = board_store.get_opacity()
        self._opacity_dirty = False
        self._background_opacity = board_store.get_background_opacity()
        self._background_opacity_dirty = False
        self._preference_timer = QTimer(self)
        self._preference_timer.setSingleShot(True)
        self._preference_timer.setInterval(250)
        self._preference_timer.timeout.connect(self.flush_preferences)
        self._pending_geometry: tuple[int, int, int, int] | None = None
        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.setInterval(250)
        self._geometry_timer.timeout.connect(self._save_geometry)

    opacity = Property(float, lambda self: self._opacity, notify=opacityChanged)
    backgroundOpacity = Property(float, lambda self: self._background_opacity,
                                 notify=backgroundOpacityChanged)
    columns = Property(int, lambda self: board_store.get_columns(), notify=columnsChanged)
    topmost = Property(bool, lambda self: board_store.get_topmost(), notify=topmostChanged)
    collapsed = Property(bool, lambda self: board_store.get_collapsed(), notify=collapsedChanged)
    locked = Property(bool, lambda self: board_store.get_locked(), notify=lockedChanged)
    background = Property(str, lambda self: board_store.get_bg() or "", notify=backgroundChanged)
    deviceDids = Property(
        "QVariantList", lambda self: board_store.load_devices(), notify=devicesChanged)
    geometry = Property(
        "QVariantList",
        lambda self: self._initial_geometry,
        constant=True,
    )

    @Slot(int)
    @save_action("columnsChanged", "changed", error_signal="saveFailed")
    def set_columns(self, value: int) -> None:
        previous = board_store.get_columns()
        board_store.set_columns(value)
        if board_store.get_columns() != previous:
            self.columnsChanged.emit()
            self.changed.emit()

    @Slot(float)
    def set_opacity(self, value: float) -> None:
        value = round(max(0.30, min(1.0, float(value))), 2)
        if value == self._opacity:
            return
        self._opacity = value
        self._opacity_dirty = True
        self._preference_timer.start()
        self.opacityChanged.emit()
        self.changed.emit()

    @Slot()
    def flush_preferences(self) -> None:
        self._preference_timer.stop()
        for field, getter, setter, signal in (
            ("opacity", board_store.get_opacity, board_store.set_opacity, self.opacityChanged),
            ("background_opacity", board_store.get_background_opacity,
             board_store.set_background_opacity, self.backgroundOpacityChanged),
        ):
            if not getattr(self, f"_{field}_dirty"):
                continue
            try:
                setter(getattr(self, f"_{field}"))
            except OSError as exc:
                setattr(self, f"_{field}", getter())
                signal.emit()
                self.saveFailed.emit(str(exc))
            finally:
                setattr(self, f"_{field}_dirty", False)

    @Slot(float)
    def set_background_opacity(self, value: float) -> None:
        if not math.isfinite(value):
            return
        value = round(max(0.0, min(1.0, float(value))), 2)
        if value == self._background_opacity:
            return
        self._background_opacity = value
        self._background_opacity_dirty = True
        self._preference_timer.start()
        self.backgroundOpacityChanged.emit()

    @Slot(str)
    @save_action("backgroundChanged", "changed", error_signal="saveFailed")
    def set_background(self, value: str) -> None:
        color = value.strip() if isinstance(value, str) else ""
        color = color.lower() or None
        previous = board_store.get_bg()
        if color == previous:
            return
        board_store.set_bg(color)
        if board_store.get_bg() != previous:
            self.backgroundChanged.emit()
            self.changed.emit()

    @Slot("QVariantList")
    @save_action("devicesChanged", "changed", error_signal="saveFailed")
    def set_devices(self, dids: list) -> None:
        selected: list[str] = []
        seen: set[str] = set()
        for did in dids:
            if not isinstance(did, str) or not did or did in seen:
                continue
            seen.add(did)
            selected.append(did)
        previous = board_store.load_devices()
        if selected == previous:
            return

        selected_set = set(selected)
        order = [
            item for item in board_store.load_order()
            if item["type"] != "device" or item["id"] in selected_set
        ]
        ordered_devices = {
            item["id"] for item in order if item["type"] == "device"
        }
        order.extend(
            {"type": "device", "id": did}
            for did in selected if did not in ordered_devices
        )
        board_store.save_content(selected, order=order)
        self.devicesChanged.emit()
        self.changed.emit()

    @Slot(bool)
    @save_action("collapsedChanged", "changed", error_signal="saveFailed")
    def set_collapsed(self, value: bool) -> None:
        value = bool(value)
        if board_store.get_collapsed() != value:
            board_store.set_collapsed(value)
            self.collapsedChanged.emit()
            self.changed.emit()

    @Slot(bool)
    @save_action("lockedChanged", "changed", error_signal="saveFailed")
    def set_locked(self, value: bool) -> None:
        value = bool(value)
        if board_store.get_locked() != value:
            board_store.set_locked(value)
            self.lockedChanged.emit()
            self.changed.emit()

    @Slot(bool)
    @save_action("topmostChanged", "changed", error_signal="saveFailed")
    def set_topmost(self, value: bool) -> None:
        value = bool(value)
        if board_store.get_topmost() != value:
            board_store.set_topmost(value)
            self.topmostChanged.emit()
            self.changed.emit()

    @Slot(int, int, int, int)
    def schedule_geometry_save(self, x: int, y: int, width: int, height: int) -> None:
        """Debounce position, width and expanded height before writing the config."""
        geometry = (int(x), int(y), int(width), int(height))
        if geometry == self._pending_geometry:
            return
        self._pending_geometry = geometry
        self._geometry_timer.start()

    @Slot()
    def flush_geometry(self) -> None:
        self.flush_preferences()
        self._geometry_timer.stop()
        self._save_geometry()

    def _save_geometry(self) -> None:
        geometry = self._pending_geometry
        if geometry is None:
            return
        if geometry == self._last_saved_geometry:
            self._pending_geometry = None
            return
        x, y, width, height = geometry
        if width > 0 and height > 0:
            try:
                board_store.set_geometry(x, y, width, height)
            except OSError as exc:
                self.saveFailed.emit(str(exc))
            else:
                self._last_saved_geometry = geometry
                self._pending_geometry = None
