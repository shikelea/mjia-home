"""Bounded, in-memory observations. Never synthesize a cloud history."""

from collections import OrderedDict
import math
import time


def climate_value(name, value):
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    if name == "temperature":
        return value / 10 if abs(value) > 60 else value
    if name in ("humidity", "relative-humidity"):
        value = value / 10 if value > 100 else value
        return value if 0 <= value <= 100 else None
    if name == "battery-level":
        return value if 0 <= value <= 100 else None
    return None


class ClimateHistory:
    def __init__(self, maximum_devices=128, maximum_samples=288):
        self._devices = OrderedDict()
        self.maximum_devices = maximum_devices
        self.maximum_samples = maximum_samples

    def observe(self, did, values, now=None):
        sample = {}
        for name, key in (("temperature", "temperature"), ("relative-humidity", "humidity")):
            value = climate_value(name, values.get(name, values.get(key)))
            if value is not None:
                sample[key] = value
        if not sample:
            return False
        sample["time"] = (time.time() if now is None else now) * 1000
        history = self._devices.setdefault(did, [])
        self._devices.move_to_end(did)
        if history and sample["time"] < history[-1]["time"]:
            return False
        if history and sample["time"] - history[-1]["time"] < 1000:
            # Coalesce duplicate card/detail responses in the same second.
            history[-1].update(sample)
        else:
            history.append(sample)
        del history[:-self.maximum_samples]
        while len(self._devices) > self.maximum_devices:
            self._devices.popitem(last=False)
        return True

    def samples(self, did):
        return [dict(sample) for sample in self._devices.get(did, [])]

    def clear(self):
        self._devices.clear()
