# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""把 si_theme 的调色板翻译成 QML 单例。

QML 侧用法：
    import App.Theme 1.0 as Theme
    Rectangle { color: Theme.palette.card }
    Rectangle { color: Theme.glassFill }

**不复制调色板**：所有颜色从 app.ui.si_theme.PALETTES 现取，
主题切换时由 ThemeController 调 refresh() 并发 changed 信号，
QML 的全部绑定自动重算。

注册方式见 app.qml_app.run：
    qmlRegisterSingletonInstance("App.Theme", 1, 0, "Theme", bridge)
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Property, QObject, Signal

from app.ui import si_theme

logger = logging.getLogger(__name__)


def _to_qml_key(name: str) -> str:
    """TEXT_PRIMARY → textPrimary，符合 QML 命名习惯。"""
    head, *rest = name.lower().split("_")
    return head + "".join(part.capitalize() for part in rest)


class ThemeBridge(QObject):
    """以 QML 单例 `Theme` 暴露当前调色板与玻璃拟态常量。"""

    changed = Signal()

    # 玻璃拟态常量：参考图里浮层的统一观感，不随主题变化
    GLASS_FILL = "#1fffffff"
    GLASS_FILL_HOVER = "#33ffffff"
    GLASS_BORDER = "#38ffffff"
    GLASS_TEXT = "#ffffff"
    GLASS_TEXT_DIM = "#a6ffffff"
    RADIUS = 14
    RADIUS_SM = 8
    SPACING = 14

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._palette: dict[str, str] = {}
        self._is_dark = True
        self.refresh()

    # ---- 调色板 ----

    def _get_is_dark(self) -> bool:
        return self._is_dark

    isDark = Property(bool, _get_is_dark, notify=changed)

    def _get_accent(self) -> str:
        return si_theme._accent_hex  # noqa: SLF001 - 本模块即调色板的 QML 出口

    accent = Property(str, _get_accent, notify=changed)

    def _get_palette(self) -> dict:
        return self._palette

    # 整个调色板作为一个 map 暴露，QML 侧用 Theme.palette.card 取值。
    # 不逐键生成 50 个 Property：那会让主题切换时要手动发 50 个信号。
    palette = Property("QVariantMap", _get_palette, notify=changed)

    # ---- 玻璃拟态常量 ----
    # 只用于「压在 3D 蓝色背景上的浮层」：那种背景永远是中深蓝，
    # 所以白字半透底在两套主题下都成立。
    glassFill = Property(str, lambda self: self.GLASS_FILL, notify=changed)
    glassFillHover = Property(str, lambda self: self.GLASS_FILL_HOVER, notify=changed)
    glassBorder = Property(str, lambda self: self.GLASS_BORDER, notify=changed)
    glassText = Property(str, lambda self: self.GLASS_TEXT, notify=changed)
    glassTextDim = Property(str, lambda self: self.GLASS_TEXT_DIM, notify=changed)
    radius = Property(int, lambda self: self.RADIUS, notify=changed)
    radiusSm = Property(int, lambda self: self.RADIUS_SM, notify=changed)
    spacing = Property(int, lambda self: self.SPACING, notify=changed)

    # ---- 实体面板（抽屉 / 对话框）----
    # 用主题的 surface / textPrimary，两套主题各自正确。
    # 与玻璃色的区别是硬性约定：不要拿 glassText 画在 panelBg 上。
    panelBg = Property(str, lambda self: self._panel_bg(), notify=changed)
    panelCard = Property(str, lambda self: self._panel_card(), notify=changed)
    panelText = Property(str, lambda self: self._panel_text(), notify=changed)
    panelTextDim = Property(str, lambda self: self._panel_text_dim(), notify=changed)
    panelBorder = Property(str, lambda self: self._panel_border(), notify=changed)

    def _panel_bg(self) -> str:
        return self._palette.get("windowBg", "#1e1f24")

    def _panel_card(self) -> str:
        return self._palette.get("surface", "#2e2f36")

    def _panel_text(self) -> str:
        return self._palette.get("textPrimary", "#e8e8ea")

    def _panel_text_dim(self) -> str:
        return self._palette.get("textSecondary", "#8a8b93")

    def _panel_border(self) -> str:
        return self._palette.get("line", "#35363f")

    # ---- 由 ThemeController 调用 ----

    def refresh(self) -> None:
        """重新读取 si_theme 的当前调色板并广播变更。"""
        raw = si_theme.palette()
        self._palette = {_to_qml_key(k): v for k, v in raw.items()}
        # 驼峰版本 + 原名版本都放进去，QML 侧两种写法都能用
        for k, v in raw.items():
            self._palette[k] = v
        was_dark = self._is_dark
        self._is_dark = si_theme.is_dark()
        self.changed.emit()
        if was_dark != self._is_dark:
            logger.debug("QML 主题已切换为 %s", "dark" if self._is_dark else "light")
