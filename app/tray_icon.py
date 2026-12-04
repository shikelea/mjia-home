# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared QtGui tray icons, independent of either frontend's window/service."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap

from app.core import settings_store


def _brand_mark(color: str) -> QIcon:
    """The supplied Mi Home mark as a sharp, monochrome native tray vector."""
    tinted = QPixmap(256, 256)
    tinted.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tinted)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(256 / 240, 256 / 240)
    painter.translate(-80, -80)
    top = QPainterPath()
    top.moveTo(109, 100)
    for x, y in ((149, 100), (199, 121), (247, 100), (291, 100), (291, 151),
                 (255, 165), (255, 139), (199, 161), (145, 140), (145, 207), (110, 221)):
        top.lineTo(x, y)
    top.closeSubpath()
    bottom = QPainterPath()
    bottom.moveTo(291, 172)
    bottom.lineTo(291, 208)
    bottom.cubicTo(291, 259, 250, 300, 199, 300)
    bottom.cubicTo(162, 300, 128, 276, 115, 240)
    bottom.lineTo(149, 227)
    bottom.cubicTo(157, 247, 177, 261, 199, 261)
    bottom.cubicTo(230, 261, 255, 237, 255, 208)
    bottom.lineTo(255, 186)
    bottom.closeSubpath()
    painter.fillPath(top, QColor(color))
    painter.fillPath(bottom, QColor(color))
    painter.end()
    icon = QIcon(tinted)
    for size in (16, 32, 48):
        icon.addPixmap(tinted.scaled(
            size, size, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))
    return icon


def make_tray_icon(scheme, choice: str | None = None) -> QIcon:
    """Honor the shared system/fixed/custom color setting at native icon sizes."""
    is_light = scheme == "light" if isinstance(scheme, str) else scheme == Qt.ColorScheme.Light
    if choice is None:
        choice = settings_store.get_tray_icon_color()
    if choice == "system":
        return _brand_mark("#242a31" if is_light else "#ffffff")
    color = choice if choice.startswith("#") else settings_store.TRAY_ICON_COLORS.get(choice, "#ffffff")
    return _brand_mark(color)
