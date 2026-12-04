"""Stable scope identifiers and unambiguous human-readable labels."""

from collections import Counter


def scope_labels(devices, *, rooms=True):
    labels = {}
    for device in devices:
        key = device.room_key if rooms else device.home_key
        label = device.room_name if rooms else device.home_name
        labels[key] = label
    duplicate = {label for label, count in Counter(labels.values()).items() if count > 1}
    for device in devices:
        key = device.room_key if rooms else device.home_key
        original = device.room_name if rooms else device.home_name
        if original in duplicate:
            labels[key] = (f"{device.home_name} · {device.room_name}" if rooms
                           else f"{device.home_name}（{device.home_id or device.home_key}）")
    # Two different homes can themselves have the same display name.
    counts = Counter(labels.values())
    for key, label in list(labels.items()):
        if counts[label] > 1:
            labels[key] = f"{label}（{key}）"
    return labels
