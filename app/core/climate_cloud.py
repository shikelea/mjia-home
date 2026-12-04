"""Decode reported sensor history; keep protocol details out of presenters."""

import json
import math

PAGE_SIZE = 500
MAX_PAGES = 6


def history_sources(did, metric, method):
    sources = []
    if method.get("siid") is not None and method.get("piid") is not None:
        sources.append(("prop", f"{method['siid']}.{method['piid']}", "miot"))
    if str(did).startswith("blt."):
        # BLE object IDs are decimal in SDS queries. Values are little-endian
        # hex payloads, unlike MIoT properties which already use native units.
        sources.extend([("event", "4100" if metric == "temperature" else "4102", "ble"),
                        ("event", "4109", "ble-combined")])
    return sources


def _number(value):
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def record_time(record):
    if not isinstance(record, dict):
        return None
    value = _number(record.get("time"))
    if value is not None and value > 100_000_000_000:
        value /= 1000
    return value


def decode_records(records, metric, codec, start, end):
    """Only accept known scalar/hex formats; never turn missing data into zero."""
    samples = {}
    for record in records:
        moment = record_time(record)
        if moment is None or not start <= moment <= end:
            continue
        value = record.get("value")
        try:
            if isinstance(value, str) and (codec == "miot" or value.startswith(("[", '"'))):
                value = json.loads(value)
            if isinstance(value, list) and len(value) == 1:
                value = value[0]
            if codec != "miot":
                if not isinstance(value, str):
                    continue
                payload = bytes.fromhex(value)
                if len(payload) != (4 if codec == "ble-combined" else 2):
                    continue
                if codec == "ble-combined":
                    payload = payload[:2] if metric == "temperature" else payload[2:]
                value = int.from_bytes(payload, "little", signed=metric == "temperature") / 10
            value = _number(value)
        except (ValueError, TypeError, OverflowError):
            continue
        if value is None or not ((-50 <= value <= 100) if metric == "temperature" else (0 <= value <= 100)):
            continue
        samples[moment] = {"time": moment * 1000, metric: value}
    return [samples[key] for key in sorted(samples)]


def merge_samples(*groups):
    merged = {}
    for group in groups:
        for sample in group:
            merged.setdefault(sample["time"], {}).update(sample)
    return [merged[key] for key in sorted(merged)]
