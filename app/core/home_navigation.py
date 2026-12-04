"""Local navigation preferences; cloud room identities and membership stay authoritative."""

from __future__ import annotations

import copy
import re
from uuid import uuid4

from app.core import settings_store


class HomeNavigation:
    def __init__(self):
        self.account = ""
        self.home = ""
        self.labels: dict[str, str] = {}
        self.rooms: list[str] = []
        self.preference: dict = {}

    @property
    def editable(self) -> bool:
        return bool(re.fullmatch(r"[0-9a-f]{64}", self.account) and self.home.startswith("home:"))

    def refresh(self, account: str, home: str, labels: dict[str, str]) -> None:
        self.account, self.home = account, home
        raw = settings_store.get_home_navigation(account, home) if self.editable else {}
        local = raw.get("local", {})
        local = {key: name for key, name in local.items()
                 if isinstance(key, str) and key.startswith(home + "/local:")
                 and isinstance(name, str) and 0 < len(name.strip()) <= 30} if isinstance(local, dict) else {}
        self.labels = dict(labels, **local)
        aliases = raw.get("aliases", {})
        aliases = {key: name for key, name in aliases.items() if key in labels
                   and isinstance(name, str) and 0 < len(name.strip()) <= 30} if isinstance(aliases, dict) else {}
        self.labels.update(aliases)
        order = raw.get("order", [])
        hidden = raw.get("hidden", [])
        order = list(dict.fromkeys(key for key in order if isinstance(key, str) and key in self.labels)) if isinstance(order, list) else []
        hidden = list(dict.fromkeys(key for key in hidden if isinstance(key, str) and key in self.labels)) if isinstance(hidden, list) else []
        self.rooms = order + sorted((key for key in self.labels if key not in order), key=self.labels.get)
        self.preference = {"order": self.rooms[:], "hidden": hidden, "local": local, "aliases": aliases}

    def save(self, preference: dict) -> None:
        if not self.editable:
            raise ValueError("请先同步家庭信息后编辑导航")
        settings_store.set_home_navigation(self.account, self.home, preference)

    def reorder(self, order: list, hidden: list) -> None:
        if (not all(isinstance(key, str) for key in order + hidden)
                or len(order) != len(set(order)) or set(order) != set(self.rooms)
                or not set(hidden) <= set(self.rooms)):
            raise ValueError("房间列表已变化，请重新打开导航编辑")
        preference = copy.deepcopy(self.preference)
        preference.update(order=order, hidden=list(dict.fromkeys(hidden)))
        self.save(preference)

    def named(self, name: str, key: str = "") -> str:
        name = name.strip()
        if not name or len(name) > 30:
            raise ValueError("请输入 1～30 个字符的房间名称")
        if key and key not in self.labels:
            raise ValueError("房间已不存在，请重新打开导航编辑")
        if any(label == name and room != key for room, label in self.labels.items()):
            raise ValueError("当前家庭已有同名房间")
        preference = copy.deepcopy(self.preference)
        if not key:
            key = self.home + "/local:" + uuid4().hex
            preference["local"][key] = name
            preference["order"].append(key)
        elif key in preference["local"]:
            preference["local"][key] = name
        else:
            preference["aliases"][key] = name
        self.save(preference)
        return key
