"""Pure normalization for the content schema shared by tray and board stores."""

SCENE_KEYS = ("scene_id", "name", "home_id", "home_name")


def device_ids(dids):
    return list(dict.fromkeys(str(did) for did in dids))


def scene_snapshots(scenes):
    result, seen = [], set()
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        sid = str(scene.get("scene_id") or "")
        if sid and sid not in seen:
            seen.add(sid)
            result.append({key: str(scene.get(key) or "") for key in SCENE_KEYS})
    return result


def ordered_items(order):
    result, seen = [], set()
    for item in order:
        if not isinstance(item, dict):
            continue
        key = str(item.get("type") or ""), str(item.get("id") or "")
        if key[0] in ("device", "scene") and key[1] and key not in seen:
            seen.add(key)
            result.append({"type": key[0], "id": key[1]})
    return result
