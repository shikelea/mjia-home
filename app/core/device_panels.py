"""Select real everyday light capabilities; unknown settings stay secondary."""

import math
import re


def _base(name):
    return re.sub(r"(?:-\d+)+$", "", name.lower().replace("_", "-"))


def _slider(prop):
    if prop.type not in ("int", "uint", "float") or not prop.range or len(prop.range) < 3:
        return False
    try:
        low, high, step = map(float, prop.range[:3])
        return all(math.isfinite(value) for value in (low, high, step)) and low < high and step > 0
    except (TypeError, ValueError, OverflowError):
        return False


def light_roles(props, *, writable=True):
    """Select unambiguous channels, optionally including read-only appearance data."""
    candidates = {}
    for prop in props:
        if not prop.readable or (writable and not prop.writable):
            continue
        name = _base(prop.name)
        role = None
        if prop.name in ("on", "power", "switch") and prop.type == "bool":
            role = "power"
        elif name in ("brightness", "bright") and _slider(prop) and float(prop.range[0]) >= 0:
            role = "brightness"
        elif name in ("color-temperature", "ct") and _slider(prop) and float(prop.range[0]) >= 1000:
            role = "colorTemperature"
        elif name == "mode" and prop.value_list:
            role = "mode"
        if role:
            candidates.setdefault(role, []).append(prop.name)
    roles = {}
    canonical = {"power": ("on", "power", "switch"), "brightness": ("brightness", "bright"),
                 "colorTemperature": ("color-temperature", "ct"), "mode": ("mode",)}
    for role, names in candidates.items():
        preferred = next((name for name in canonical[role] if name in names), None)
        if preferred or len(names) == 1:
            roles[role] = preferred or names[0]
    return roles
