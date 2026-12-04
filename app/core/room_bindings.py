# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit, account-scoped room identities. No Qt, storage or service access."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from urllib.parse import quote


def account_scope(user_id: object) -> str:
    """Persist a stable namespace, never a credential or the raw account ID."""
    if isinstance(user_id, bool) or not isinstance(user_id, (str, int)):
        return ""
    value = str(user_id).strip()
    return hashlib.sha256(("mihome-room:" + value).encode()).hexdigest() if value else ""


def validate_binding(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != {"account", "homeId", "roomId"}:
        raise ValueError("roomBinding must contain account, homeId and roomId")
    account = value["account"]
    if not isinstance(account, str) or not re.fullmatch(r"[0-9a-f]{64}", account):
        raise ValueError("roomBinding.account must be an account scope")
    for field in ("homeId", "roomId"):
        item = value[field]
        if (not isinstance(item, str) or not item.strip() or len(item) > 128
                or item != item.strip()):
            raise ValueError(f"roomBinding.{field} must be a stable non-empty ID")
    return dict(value)


def make_catalog(account: str, homes: list[dict]) -> dict:
    """Use a live home list, including empty rooms; never infer from names."""
    rooms: dict[str, dict] = {}
    families: dict[str, dict] = {}
    if not account:
        return {"account": "", "rooms": []}
    for home in homes:
        home_id = str(home.get("id") or home.get("home_id") or "").strip()
        if not home_id:
            continue
        key = "home:" + quote(home_id, safe="")
        families[key] = {"key": key, "homeId": home_id,
                         "name": str(home.get("name") or "未命名家庭")}
        for room in home.get("roomlist", []) or []:
            room_id = str(room.get("id") or room.get("room_id") or "").strip()
            if not room_id:
                continue
            key = "home:" + quote(home_id, safe="") + "/room:" + quote(room_id, safe="")
            rooms[key] = {
                "key": key, "homeId": home_id, "roomId": room_id,
                "name": str(room.get("name") or "未命名房间"),
                "label": f"{home.get('name') or '未命名家庭'} · {room.get('name') or '未命名房间'}",
            }
    counts = Counter(room["label"] for room in rooms.values())
    for room in rooms.values():
        if counts[room["label"]] > 1:
            room["label"] += f"（{room['homeId']} / {room['roomId']}）"
    return {"account": account, "rooms": sorted(rooms.values(), key=lambda room: room["label"]),
            "homes": list(families.values())}


def resolve_binding(value: object, catalog: dict) -> dict | None:
    """Fail closed on a different account, a removed room or invalid metadata."""
    try:
        binding = validate_binding(value)
    except ValueError:
        return None
    if binding["account"] != catalog.get("account"):
        return None
    return next((room for room in catalog.get("rooms", [])
                 if room["homeId"] == binding["homeId"]
                 and room["roomId"] == binding["roomId"]), None)


def binding_label(value: object, catalog: dict) -> str:
    if not value:
        return "尚未绑定米家房间"
    room = resolve_binding(value, catalog)
    if room is not None:
        return room["label"]
    if not catalog.get("account"):
        return "绑定暂不可用，请同步设备"
    if isinstance(value, dict) and value.get("account") != catalog["account"]:
        return "绑定属于其他账号，请重新选择"
    return "目标房间已不可用，请重新选择"
