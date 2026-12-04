# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""单台设备在 QML 里的视图模型。

镜像 QtWidgets 前端 DeviceCard + MainWindow 的开关语义，三条规则一条不少：
  1. 乐观更新：点开关先翻转再发请求，失败回滚；
  2. generation 防竞态：轮询在途时用户操作过，回来的旧结果必须丢弃；
  3. 离线设备不落开关记忆：云端返回的是最后一次在线时的缓存，不可信。
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Property, QObject, Signal, Slot

from app.core.models import DeviceInfo
from app.core.device_categories import is_light
from app.core.commands import DeviceCommandCoordinator

logger = logging.getLogger(__name__)


def _icon_url(model: str) -> str:
    """设备图标转为 QML 可加载的 file:// URL；无图标文件返回空串。

    图标文件由 service.icon_file 下载到 icon_store.icon_path，
    未下载时返回空串，QML 侧回落到占位图标。
    """
    from PySide6.QtCore import QUrl

    from app.core import icon_store

    path = icon_store.icon_path(model)
    if not path.is_file():
        return ""
    return QUrl.fromLocalFile(str(path)).toString()


class DeviceVM(QObject):
    """一台设备。AppVM 持有并管理生命周期，QML 只读绑定。"""

    # ---- QML 侧可监听的信号 ----
    powerChanged = Signal()
    nameChanged = Signal()
    onlineChanged = Signal()
    metricsChanged = Signal()
    iconChanged = Signal()
    busyChanged = Signal()
    roomChanged = Signal()
    homeChanged = Signal()
    brightnessVMChanged = Signal()

    def __init__(self, info: DeviceInfo, power: bool | None,
                 metrics: str = "", parent: QObject | None = None,
                 commands: DeviceCommandCoordinator | None = None) -> None:
        super().__init__(parent)
        self._info = info
        self._power = power
        self._metrics = metrics
        self._busy = False
        # 与 MainWindow._power_gen 同义：被本地操作改过的版本号
        self._commands = commands or DeviceCommandCoordinator()
        self._icon = _icon_url(info.model)
        self._brightness_vm = None

    # ---- 身份与展示 ----

    @property
    def info(self) -> DeviceInfo:
        return self._info

    def _get_did(self) -> str:
        return self._info.did

    did = Property(str, _get_did, constant=True)

    def _get_name(self) -> str:
        return self._info.name

    name = Property(str, _get_name, notify=nameChanged)

    def _get_model(self) -> str:
        return self._info.model

    model = Property(str, _get_model, notify=nameChanged)
    isLight = Property(bool, lambda self: is_light(self._info), notify=nameChanged)

    def _get_room(self) -> str:
        return self._info.room_name

    room = Property(str, _get_room, notify=roomChanged)
    roomKey = Property(str, lambda self: self._info.room_key, notify=roomChanged)

    def _get_home(self) -> str:
        return self._info.home_name

    home = Property(str, _get_home, notify=homeChanged)

    def _get_brightness_vm(self):
        return self._brightness_vm

    brightnessVM = Property("QVariant", _get_brightness_vm,
                            notify=brightnessVMChanged)

    def _get_online(self) -> bool:
        return self._info.online

    online = Property(bool, _get_online, notify=onlineChanged)

    def _get_icon(self) -> str:
        return self._icon

    icon = Property(str, _get_icon, notify=iconChanged)

    def _get_metrics(self) -> str:
        return self._metrics

    metrics = Property(str, _get_metrics, notify=metricsChanged)

    # ---- 开关状态 ----

    def _get_power(self) -> bool:
        """QML 侧只关心「亮/不亮」；None（无开关能力）与 False 同样显示为关。"""
        return bool(self._power)

    power = Property(bool, _get_power, notify=powerChanged)

    def _get_has_power(self) -> bool:
        """是否有开关能力。None 表示已确认没有，按钮不显示。"""
        return self._power is not None

    hasPower = Property(bool, _get_has_power, notify=powerChanged)

    def _get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, _get_busy, notify=busyChanged)

    @property
    def power_known(self) -> bool | None:
        """原始三态：True/False 已知，None 表示确认无开关能力。"""
        return self._power

    # ---- 由 AppVM 调用的更新入口 ----

    def set_power(self, state: bool | None) -> None:
        if state is None:
            # None 保留语义：确认无开关能力。不能写成 False，
            # 否则轮询会永远跳过它，设备重新上线也不会再探测。
            if self._power is None:
                return
            self._power = None
        else:
            if self._power == state and not self._busy:
                return
            self._power = state
        self.powerChanged.emit()

    def set_busy(self, busy: bool) -> None:
        if self._busy == busy:
            return
        self._busy = busy
        self.busyChanged.emit()

    def set_metrics(self, text: str) -> None:
        if self._metrics == text:
            return
        self._metrics = text
        self.metricsChanged.emit()

    def set_brightness_vm(self, value) -> None:
        if self._brightness_vm is value:
            return
        self._brightness_vm = value
        self.brightnessVMChanged.emit()

    def set_name(self, name: str) -> None:
        if self._info.name == name:
            return
        if not self._info.cloud_name:
            self._info.cloud_name = self._info.name
        self._info.name = name
        self.nameChanged.emit()

    @property
    def cloud_name(self) -> str:
        """云端原始名称：恢复默认时从这里取回。"""
        return self._info.cloud_name or self._info.name

    def set_online(self, online: bool) -> None:
        if self._info.online == online:
            return
        self._info.online = online
        self.onlineChanged.emit()

    def reload_icon(self) -> None:
        """图标下载完成后由 AppVM 调用，重新解析本地文件。"""
        url = _icon_url(self._info.model)
        if url != self._icon:
            self._icon = url
            self.iconChanged.emit()

    def bump_gen(self) -> None:
        """标记本地操作过，使在途轮询结果作废（见 MainWindow._bump_power_gen）。"""
        self._commands.advance(self._info.did)

    @property
    def gen(self) -> int:
        return self._commands.revision(self._info.did)

    def apply_info(self, info: DeviceInfo) -> None:
        """Diff before replacing the snapshot so QML observes real transitions."""
        old = self._info
        self._info = info
        if (old.name, old.model, old.cloud_name, old.spec_type) != (info.name, info.model, info.cloud_name, info.spec_type):
            self.nameChanged.emit()
        if old.online != info.online:
            self.onlineChanged.emit()
        if (old.room_name, old.room_key) != (info.room_name, info.room_key):
            self.roomChanged.emit()
        if (old.home_name, old.home_key) != (info.home_name, info.home_key):
            self.homeChanged.emit()
        if old.model != info.model:
            self.reload_icon()
