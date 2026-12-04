"""Device categories use published type/model identifiers, never a user's nickname."""

import re

_LIGHT_TYPES = {"light", "lamp", "ceiling-light", "desk-lamp", "night-light", "ambient-light", "light-strip"}
_LIGHT_MODELS = {"light", "lamp", "ceiling", "lightstrip", "strip", "lamps"}


def is_light(info) -> bool:
    match = re.search(r":device:([^:]+):", info.spec_type or "")
    if match:
        return match.group(1) in _LIGHT_TYPES
    parts = (info.model or "").lower().split(".")
    return len(parts) >= 2 and parts[1] in _LIGHT_MODELS
