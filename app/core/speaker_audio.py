# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure speaker selection and spec policy shared by both tray frontends."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.core.models import DeviceDetail, DeviceInfo, PropInfo, is_speaker


def unique_speakers(devices: list[DeviceInfo]) -> list[DeviceInfo]:
    # An ambiguous ID must never become a command target.
    counts: dict[str, int] = {}
    for device in devices:
        counts[device.did] = counts.get(device.did, 0) + 1
    return [d for d in devices if d.did and counts[d.did] == 1 and is_speaker(d)]


def online_speakers(devices: list[DeviceInfo]) -> list[DeviceInfo]:
    return [device for device in unique_speakers(devices) if device.online]


def pick_audio_speaker(devices: list[DeviceInfo], preferred: str, voice_default: str) -> DeviceInfo | None:
    speakers = online_speakers(devices)
    for identifier in (preferred, voice_default):
        match = next((d for d in speakers if d.did == identifier), None)
        if match is not None:
            return match
    return next(iter(speakers), None)


def volume_range(prop: PropInfo | None) -> tuple[float, float, float] | None:
    if prop is None or prop.type not in ("int", "uint", "float") or prop.value_list:
        return None
    values = prop.range
    if not values or len(values) != 3:
        return None
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or not math.isfinite(value) for value in values):
        return None
    low, high, step = map(float, values)
    if low >= high or step <= 0 or step > high - low:
        return None
    if prop.type != "float" and any(not value.is_integer() for value in (low, high, step)):
        return None
    return low, high, step


def volume_value(value, prop: PropInfo | None):
    limits = volume_range(prop)
    if limits is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or not limits[0] <= value <= limits[1]:
        return None
    low, high, step = (Decimal(str(v)) for v in limits)
    ticks = ((Decimal(str(value)) - low) / step).to_integral_value(rounding=ROUND_HALF_UP)
    ticks = min(ticks, (high - low) // step)
    result = low + ticks * step
    return float(result) if prop.type == "float" else int(result)


def mute_value(value) -> bool | None:
    return bool(value) if isinstance(value, (bool, int)) and value in (0, 1) else None


@dataclass(frozen=True)
class AudioCapabilities:
    volume: PropInfo | None = None
    mute: PropInfo | None = None
    previous: str = ""
    next: str = ""

    @property
    def readable(self) -> list[str]:
        return [prop.name for prop in (self.volume, self.mute) if prop is not None]


def audio_capabilities(detail: DeviceDetail) -> AudioCapabilities:
    # Only advertised, readable/writable properties are safe to toggle. In
    # particular, mute-4 is the microphone on existing supported speakers.
    props = [p for p in detail.props if p.readable and p.writable]
    volume = next((p for p in props if p.name == "volume" and volume_range(p)), None)
    mute = next((p for name in ("mute-2", "mute") for p in props
                 if p.name == name and p.type == "bool"), None)
    if mute is None:
        mute = next((p for p in props if p.name.startswith("mute-")
                     and p.name != "mute-4" and p.type == "bool"), None)
    actions = {action.name for action in detail.actions}
    return AudioCapabilities(volume, mute, "previous" if "previous" in actions else "",
                             "next" if "next" in actions else "")
