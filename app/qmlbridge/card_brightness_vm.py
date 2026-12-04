# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""Small, per-device brightness state for expanded room cards."""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, Property, Signal

from app.core.models import PropInfo

_NUMERIC_TYPES = {"int", "uint", "float"}
_EXCLUDED_BRIGHTNESS_NAMES = (
    "lowest", "minimum", "maximum", "default", "restore", "threshold",
    "color", "colour", "temperature", "mode",
)


def brightness_property(detail_props: list[PropInfo]) -> PropInfo | None:
    """Pick one unambiguous, real brightness control from device specs.

    No property names or ranges are inferred. The chosen property must be
    readable and writable, numeric, explicitly identified as brightness, and
    expose a finite, usable range. Multi-channel-only specs are left to the
    full details panel rather than picking an arbitrary channel.
    """
    candidates: list[PropInfo] = []
    for prop in detail_props:
        name = prop.name.lower().replace("_", "-")
        description = (prop.desc or "").lower()
        if (not prop.readable or not prop.writable or prop.type not in _NUMERIC_TYPES
                or not prop.range or len(prop.range) < 3):
            continue
        identity = f"{name} {description}"
        if "bright" not in identity and "亮度" not in identity:
            continue
        if any(word in name for word in _EXCLUDED_BRIGHTNESS_NAMES):
            continue
        try:
            minimum, maximum, step = (float(prop.range[index]) for index in range(3))
        except (TypeError, ValueError, OverflowError):
            continue
        if (not all(map(math.isfinite, (minimum, maximum, step)))
                or maximum <= minimum or step <= 0):
            continue
        if prop.type == "uint" and minimum < 0:
            continue
        candidates.append(prop)

    if not candidates:
        return None
    candidates.sort(key=lambda prop: (
        0 if prop.name.lower().replace("_", "-") in ("brightness", "bright") else 1,
        prop.name,
    ))
    # Multiple independent brightness controls are ambiguous at card level.
    best_rank = (0 if candidates[0].name.lower().replace("_", "-")
                 in ("brightness", "bright") else 1)
    best = [prop for prop in candidates
            if (0 if prop.name.lower().replace("_", "-")
                in ("brightness", "bright") else 1) == best_rank]
    return best[0] if len(best) == 1 else None


class CardBrightnessVM(QObject):
    """Observable state for a compact card slider bound to one device ID."""

    changed = Signal()

    def __init__(self, did: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.did = did
        self._prop: PropInfo | None = None
        self._value: float | None = None
        self._loading = True
        self._busy = False
        self._error = ""

    def _get_available(self) -> bool:
        return self._prop is not None

    available = Property(bool, _get_available, notify=changed)

    def _get_has_value(self) -> bool:
        return self._value is not None

    hasValue = Property(bool, _get_has_value, notify=changed)

    def _get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, _get_loading, notify=changed)

    def _get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, _get_busy, notify=changed)

    def _get_property_name(self) -> str:
        return self._prop.name if self._prop else ""

    propertyName = Property(str, _get_property_name, notify=changed)

    def _get_min(self) -> float:
        return float(self._prop.range[0]) if self._prop else 0.0

    minimum = Property(float, _get_min, notify=changed)

    def _get_max(self) -> float:
        return float(self._prop.range[1]) if self._prop else 100.0

    maximum = Property(float, _get_max, notify=changed)

    def _get_step(self) -> float:
        return float(self._prop.range[2]) if self._prop else 1.0

    step = Property(float, _get_step, notify=changed)

    def _get_value(self) -> float:
        if self._value is None:
            return self.minimum
        return self._value

    value = Property(float, _get_value, notify=changed)

    def _get_percentage(self) -> int:
        if self._prop is None or self._value is None:
            return 0
        span = self.maximum - self.minimum
        return round((self._value - self.minimum) * 100 / span) if span else 0

    percentage = Property(int, _get_percentage, notify=changed)

    def _get_error(self) -> str:
        return self._error

    error = Property(str, _get_error, notify=changed)

    @property
    def prop(self) -> PropInfo | None:
        return self._prop

    def set_property(self, prop: PropInfo) -> None:
        self._prop = prop
        self._loading = False
        self._error = ""
        self.changed.emit()

    def set_unavailable(self) -> None:
        self._prop = None
        self._value = None
        self._loading = False
        self.changed.emit()

    def set_failed(self, error: Exception | str) -> None:
        self._loading = False
        self._error = str(error)
        self.changed.emit()

    def set_value(self, value) -> bool:
        if self._prop is None or isinstance(value, bool):
            return False
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if (not math.isfinite(numeric)
                or numeric < self.minimum or numeric > self.maximum):
            return False
        self._value = numeric
        # 拿到了有效值，之前的读取失败提示不再成立
        self._error = ""
        self.changed.emit()
        return True

    def set_busy(self, busy: bool) -> None:
        if self._busy == busy:
            return
        self._busy = busy
        self.changed.emit()

    def normalize_write(self, value) -> float | int | None:
        if self._prop is None or isinstance(value, bool):
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(numeric):
            return None
        step = self.step
        ticks = round((numeric - self.minimum) / step)
        snapped = self.minimum + ticks * step
        if (snapped < self.minimum - 1e-7 or snapped > self.maximum + 1e-7
                or abs(numeric - snapped) > max(1e-6, step * 1e-4)):
            return None
        snapped = min(self.maximum, max(self.minimum, snapped))
        if self._prop.type in ("int", "uint"):
            if not snapped.is_integer():
                return None
            return int(snapped)
        return snapped
