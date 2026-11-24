# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""QML 前端与 Python 后端之间的桥接层。

与 QtWidgets 前端（app.ui）并列的第二套前端，共用 app.core 的全部后端：
MijiaService、JobExecutor、settings_store、device_cache、icon_store。
本包只做「把后端的数据与能力翻译成 QML 能绑定的 QObject/Property」，
不碰网络、不碰存储，所有业务规则仍在 app.core。

约定：
- VM 一律是 QObject，对外只暴露 Property + Signal，不暴露方法以外的内部状态；
- 所有耗时调用经 JobExecutor 提交，回调回主线程后再改 Property；
- 与 QtWidgets 前端**共享同一份调色板**（app.ui.si_theme.PALETTES），
  不另立一套颜色，两套前端切换主题后观感一致。
"""

from app.qmlbridge.theme import ThemeBridge
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.app_vm import AppVM

__all__ = ["ThemeBridge", "DeviceVM", "AppVM"]
