"""Approximate a tunable-white light from its reported MIoT properties.

This is a screen preview, not a measurement of the emitted spectrum. Color
conversion is deliberately separate from device commands and QML styling.
"""

import math

from app.core.device_panels import light_roles


def color_temperature_rgb(kelvin):
    """Return an approximate sRGB hex color for 1000–40000 K, else None."""
    if (isinstance(kelvin, bool) or not isinstance(kelvin, (int, float))
            or not math.isfinite(kelvin) or not 1000 <= kelvin <= 40000):
        return None
    temperature = kelvin / 100
    # Piecewise black-body approximation; clamp each display channel to sRGB.
    red = 255 if temperature <= 66 else 329.698727446 * (temperature - 60) ** -0.1332047592
    green = (99.4708025861 * math.log(temperature) - 161.1195681661 if temperature <= 66
             else 288.1221695283 * (temperature - 60) ** -0.0755148492)
    blue = (255 if temperature >= 66 else 0 if temperature <= 19
            else 138.5177312231 * math.log(temperature - 10) - 305.0447927307)
    return "#" + "".join(f"{round(max(0, min(255, channel))):02x}" for channel in (red, green, blue))


def _number(value, prop):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not prop.range
            or not prop.range[0] <= value <= prop.range[1]):
        return None
    return value


def light_appearance(props, values):
    """Use actual power/temperature reads; ambiguous RGB modes remain neutral."""
    roles = light_roles(props, writable=False)
    power = values.get(roles.get("power"))
    if power is not True:
        return {}
    # A tunable-white reading on an RGB light may be a stale inactive value.
    # Until its color-mode contract is known, do not claim it is the active color.
    if any(prop.readable and prop.name.lower().replace("_", "-").split("-")[0]
           in ("color", "rgb", "hue", "saturation")
           and not prop.name.lower().replace("_", "-").startswith("color-temperature")
           for prop in props):
        return {}
    by_name = {prop.name: prop for prop in props}
    temperature = by_name.get(roles.get("colorTemperature"))
    if temperature is None:
        return {}
    kelvin = _number(values.get(temperature.name), temperature)
    color = color_temperature_rgb(kelvin)
    if color is None:
        return {}
    brightness = by_name.get(roles.get("brightness"))
    level = _number(values.get(brightness.name), brightness) if brightness else None
    return {"color": color, "kelvin": kelvin,
            "brightness": level / brightness.range[1] if level is not None else 0.7}
