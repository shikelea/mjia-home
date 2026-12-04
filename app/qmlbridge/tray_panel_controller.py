# SPDX-License-Identifier: GPL-3.0-or-later
"""A saved tray selection over the application's existing observable models.

The controller owns one lazy QML window and its context. It has no service,
executor, polling, device-state cache, or independent command implementation.
"""

from __future__ import annotations

import copy
import logging

from PySide6.QtCore import QObject, Property, QRect, QSize, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QWindow
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
from shiboken6 import isValid

from app import resource_path
from app.core import settings_store, tray_store

logger = logging.getLogger(__name__)
TRAY_QML = resource_path("app/qml/tray/TrayWindow.qml")


def popup_geometry(size: QSize, area: QRect, anchor: QRect) -> QRect:
    """Keep logical Qt coordinates inside a work area, including negative origins."""
    margin = min(8, max(0, (min(area.width(), area.height()) - 1) // 2))
    bounds = area.adjusted(margin, margin, -margin, -margin)
    width = min(max(1, size.width()), bounds.width())
    height = min(max(1, size.height()), bounds.height())
    x = anchor.right() - width + 1 if anchor.isValid() else bounds.right() - width + 1
    y = anchor.top() - height - margin if anchor.isValid() else bounds.bottom() - height + 1
    x = max(bounds.left(), min(x, bounds.right() - width + 1))
    y = max(bounds.top(), min(y, bounds.bottom() - height + 1))
    return QRect(x, y, width, height)


class TrayPanelController(QObject):
    itemsChanged = Signal()
    catalogChanged = Signal()
    columnsChanged = Signal()
    accessChanged = Signal()
    messageChanged = Signal()
    visibilityChanged = Signal(bool)
    mainRequested = Signal()

    def __init__(self, engine: QQmlEngine, vm: QObject, *, anchor=None) -> None:
        super().__init__(engine)
        self._engine = engine
        self._vm = vm
        self._anchor = anchor or QRect
        self._content = tray_store.load_content()
        self._columns = settings_store.get_tray_columns()
        self._message = ""
        self._stopped = False
        self._window = None
        self._runtime = None
        self._positioning = False
        self._fingerprint = None
        self._connections = [
            vm.devicesChanged.connect(self._sync_catalog),
            vm.scenesChanged.connect(self._sync_catalog),
            vm.loginStateChanged.connect(self._on_login_state),
            vm.toastRequested.connect(self._on_toast),
        ]
        self.visibilityChanged.connect(vm.audio_controller.set_active)
        # Engine disposal may disconnect the window's visible/destroyed slots
        # before they can report hiding. Do not leave the shared audio active.
        self.destroyed.connect(lambda _=None, audio=vm.audio_controller:
                               audio.set_active(False) if isValid(audio) else None)
        self._sync_catalog()

    @property
    def window(self):
        return self._window

    columns = Property(int, lambda self: self._columns, notify=columnsChanged)
    ready = Property(bool, lambda self: not self._stopped and self._vm.loginState == "ready",
                     notify=accessChanged)
    message = Property(str, lambda self: self._message, notify=messageChanged)

    def _scenes_by_id(self):
        unique, duplicates = {}, set()
        for scene in self._vm.scenes:
            identifier = scene["scene_id"]
            if identifier in unique:
                duplicates.add(identifier)
            unique[identifier] = scene
        return {key: scene for key, scene in unique.items() if key not in duplicates}

    def _entry(self, kind, identifier, saved=None, *, scenes=None):
        if kind == "device":
            return {"type": kind, "id": identifier, "device": self._vm.device(identifier)}
        current = (self._scenes_by_id() if scenes is None else scenes).get(identifier)
        available = bool(current and (saved is None or (
            saved.get("home_id") and saved["home_id"] == current["home_id"])))
        source = (current if available else saved or current) or {}
        return {"type": kind, "id": identifier, "device": None,
                "title": source.get("name") or "不可用场景",
                "subtitle": source.get("home_name") or "场景",
                "available": available}

    def _get_items(self):
        scenes = {scene["scene_id"]: scene for scene in self._content["scenes"]}
        current = self._scenes_by_id()
        return [self._entry(item["type"], item["id"], scenes.get(item["id"]), scenes=current)
                for item in self._content["order"]]

    items = Property("QVariantList", _get_items, notify=itemsChanged)

    def _get_catalog(self):
        devices = [self._entry("device", device.did) for device in self._vm.devices]
        current = self._scenes_by_id()
        scenes = [self._entry("scene", identifier, scenes=current) for identifier in current]
        return devices + scenes

    catalog = Property("QVariantList", _get_catalog, notify=catalogChanged)

    @Slot()
    def _sync_catalog(self):
        if self._stopped:
            return
        # Power/busy/metrics have their own DeviceVM notifications. Do not reset
        # delegates or keyboard focus on each poll or optimistic power update.
        fingerprint = (tuple(id(device) for device in self._vm.devices),
                       tuple((s["scene_id"], s["name"], s["home_id"], s["home_name"])
                             for s in self._vm.scenes))
        if fingerprint != self._fingerprint:
            self._fingerprint = fingerprint
            self.itemsChanged.emit()
            self.catalogChanged.emit()

    @Slot()
    def _on_login_state(self):
        self.accessChanged.emit()

    def _set_message(self, message):
        if self._message != message:
            self._message = message
            self.messageChanged.emit()

    @Slot(str, str)
    def _on_toast(self, message, _kind):
        if not self._stopped and self._window is not None and self._window.isVisible():
            self._set_message(message)

    @Slot(str, str, result=bool)
    def selected(self, kind, identifier):
        return any(item == {"type": kind, "id": identifier}
                   for item in self._content["order"])

    def _save(self, content):
        try:
            tray_store.save_content(content["devices"], scenes=content["scenes"],
                                    order=content["order"])
        except OSError as exc:
            self._set_message(f"保存托盘项目失败：{exc}")
            return False
        self._content = content
        self._set_message("")
        self.itemsChanged.emit()
        return True

    @Slot(str, str, bool, result=bool)
    def set_selected(self, kind, identifier, selected):
        if self._stopped or kind not in ("device", "scene"):
            return False
        if self.selected(kind, identifier) == selected:
            return True
        content = copy.deepcopy(self._content)
        key = {"type": kind, "id": identifier}
        if selected:
            if not self.ready:
                return False
            if kind == "device":
                if self._vm.device(identifier) is None:
                    return False
                content["devices"].append(identifier)
            else:
                scene = self._scenes_by_id().get(identifier)
                if scene is None or not scene["home_id"]:
                    return False
                content["scenes"].append(dict(scene))
            content["order"].append(key)
        else:
            content["order"] = [item for item in content["order"] if item != key]
            if kind == "device":
                content["devices"].remove(identifier)
            else:
                content["scenes"] = [s for s in content["scenes"] if s["scene_id"] != identifier]
        return self._save(content)

    @Slot(str, str, int, result=bool)
    def move_item(self, kind, identifier, delta):
        if self._stopped or delta not in (-1, 1):
            return False
        content = copy.deepcopy(self._content)
        key = {"type": kind, "id": identifier}
        if key not in content["order"]:
            return False
        index = content["order"].index(key)
        target = index + delta
        if not 0 <= target < len(content["order"]):
            return False
        content["order"][index], content["order"][target] = (
            content["order"][target], content["order"][index])
        return self._save(content)

    @Slot(str, str, str, str, bool, result=bool)
    def reorder_item(self, kind, identifier, target_kind, target_identifier, after):
        if self._stopped or kind not in ("device", "scene") \
                or target_kind not in ("device", "scene") \
                or not identifier or not target_identifier:
            return False
        content = copy.deepcopy(self._content)
        key = {"type": kind, "id": identifier}
        target = {"type": target_kind, "id": target_identifier}
        if key not in content["order"]:
            return False
        if key == target:
            return True

        content["order"].remove(key)
        try:
            target_index = content["order"].index(target)
        except ValueError:
            # Dropping over an unselected catalog entry appends the shortcut.
            if target_kind == "device" and self._vm.device(target_identifier) is None:
                return False
            if target_kind == "scene" and target_identifier not in self._scenes_by_id():
                return False
            target_index = len(content["order"])
        else:
            target_index += int(after)
        content["order"].insert(target_index, key)
        return self._save(content)

    @Slot(int, result=bool)
    def set_columns(self, columns):
        if self._stopped or columns not in (1, 2):
            return False
        try:
            settings_store.set_tray_columns(columns)
        except OSError as exc:
            self._set_message(f"保存托盘列数失败：{exc}")
            return False
        self._columns = columns
        self.columnsChanged.emit()
        return True

    @Slot(str)
    def toggle_device(self, identifier):
        device = self._vm.device(identifier)
        if self.ready and device is not None and device.online and device.hasPower and not device.busy:
            self._vm.toggle_power(identifier)

    @Slot(str)
    def open_device(self, identifier):
        if not self.ready:
            return
        device = self._vm.device(identifier)
        if device is None:
            self._set_message("设备已不可用，请在管理中移除后重新添加")
            return
        # Saved shortcuts can outlive the main window's current home. Move
        # through the normal selection path, retaining AppVM's scope guard.
        if not self._vm.select_home(device.info.home_key):
            self._set_message("设备所属家庭暂不可用，请先刷新设备")
            return
        self.show_main()
        self._vm.open_device(identifier)

    @Slot(str)
    def run_scene(self, identifier):
        if not self.ready:
            return
        saved = next((s for s in self._content["scenes"] if s["scene_id"] == identifier), None)
        if saved is None or not self._entry("scene", identifier, saved)["available"]:
            self._set_message("场景已不可用，请在管理中移除后重新添加")
            return
        self._vm.run_scene(identifier)

    def _ensure_window(self):
        if self._window is not None:
            return True
        runtime = QObject(self)
        context = QQmlContext(self._engine.rootContext(), runtime)
        context.setContextProperty("TrayPanel", self)
        component = QQmlComponent(self._engine, QUrl.fromLocalFile(str(TRAY_QML)), runtime)
        window = None
        try:
            window = component.createWithInitialProperties({}, context) if component.isReady() else None
            if not isinstance(window, QWindow):
                raise RuntimeError("; ".join(error.toString() for error in component.errors())
                                   or "QML 未创建有效快捷窗口")
        except Exception:
            if window is not None:
                window.deleteLater()
            runtime.deleteLater()
            logger.exception("创建托盘快捷窗口失败")
            self._set_message("快捷窗口加载失败，请从主窗口操作")
            self.mainRequested.emit()
            return False
        QQmlEngine.setObjectOwnership(window, QQmlEngine.ObjectOwnership.CppOwnership)
        QObject.setParent(window, runtime)
        context.setParent(window)
        self._runtime, self._window = runtime, window
        window.destroyed.connect(self._on_window_destroyed)
        window.visibleChanged.connect(self.visibilityChanged)
        window.widthChanged.connect(self._position_window)
        window.heightChanged.connect(self._position_window)
        return True

    @Slot()
    def _on_window_destroyed(self):
        self._window = None
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            runtime.deleteLater()
        self.visibilityChanged.emit(False)

    @Slot()
    def _position_window(self):
        window = self._window
        if window is None or self._positioning:
            return
        self._positioning = True
        try:
            anchor = self._anchor()
            screen = (QGuiApplication.screenAt(anchor.center() if anchor.isValid() else QCursor.pos())
                      or QGuiApplication.primaryScreen())
            if screen is not None:
                area = screen.availableGeometry()
                window.setScreen(screen)
                window.setProperty("maxPanelWidth", max(1, area.width() - 16))
                window.setProperty("maxPanelHeight", max(1, area.height() - 16))
                geometry = popup_geometry(window.size(), area, anchor)
                window.setPosition(geometry.topLeft())
        finally:
            self._positioning = False

    @Slot(bool)
    def set_visible(self, visible):
        if not visible:
            self.hide()
            return
        if self._stopped:
            return
        content = tray_store.load_content()
        if content != self._content:
            self._content = content
            self.itemsChanged.emit()
        columns = settings_store.get_tray_columns()
        if columns != self._columns:
            self._columns = columns
            self.columnsChanged.emit()
        if self._ensure_window():
            self._set_message("")
            self._position_window()
            self._window.show()
            self._window.raise_()
            self._window.requestActivate()

    @Slot()
    def hide(self):
        if self._window is not None:
            self._window.hide()

    @Slot()
    def show_main(self):
        if not self._stopped:
            self.hide()
            self.mainRequested.emit()

    @Slot()
    def shutdown(self):
        if self._stopped:
            return
        self._stopped = True
        self.accessChanged.emit()
        for connection in self._connections:
            QObject.disconnect(connection)
        self._connections.clear()
        self.hide()
        window, self._window = self._window, None
        if window is not None:
            window.destroyed.disconnect(self._on_window_destroyed)
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            runtime.deleteLater()
        self.visibilityChanged.emit(False)
