"""Account/home-scoped device card preferences, independent of Qt and geometry."""

import copy
import re

from app.core import settings_store

CARD_SIZES = ("normal", "wide", "tall", "large")
_MAX_DEVICES = 5000


class HomeCards:
    def __init__(self):
        self.account = ""
        self.home = ""
        self.devices = []
        self.preference = {"order": [], "sizes": {}}

    @property
    def scope(self):
        if re.fullmatch(r"[0-9a-f]{64}", self.account) and self.home.startswith("home:"):
            return self.account + "|" + self.home
        return ""

    def refresh(self, account, home, devices):
        self.account, self.home = account, home
        self.devices = list(dict.fromkeys(devices))
        raw = settings_store.get_home_cards(account, home) if self.scope else {}
        order, sizes = raw.get("order", []), raw.get("sizes", {})
        order = list(dict.fromkeys(did for did in order if isinstance(did, str) and did))[:_MAX_DEVICES] if isinstance(order, list) else []
        sizes = {did: size for did, size in sizes.items()
                 if isinstance(did, str) and did and isinstance(size, str) and size in CARD_SIZES} if isinstance(sizes, dict) else {}
        self.preference = {"order": order, "sizes": dict(list(sizes.items())[:_MAX_DEVICES])}

    def ordered(self, devices):
        rank = {did: index for index, did in enumerate(self.preference["order"])}
        return sorted(devices, key=lambda did: rank.get(did, len(rank)))

    def _save(self, preference):
        if not self.scope:
            raise ValueError("请先同步家庭信息后调整卡片")
        if preference == self.preference:
            return
        settings_store.set_home_cards(self.account, self.home, preference)
        self.preference = preference

    def reorder(self, order, visible):
        if (not all(isinstance(did, str) for did in order)
                or len(order) != len(set(order)) or set(order) != set(visible)
                or not set(visible) <= set(self.devices) or len(self.devices) > _MAX_DEVICES):
            raise ValueError("设备列表已变化，请重新拖动卡片")
        # Replace only the visible slots; other rooms/hidden cards retain order.
        whole = self.ordered(self.devices)
        visible = set(visible)
        replacements = iter(order)
        preference = copy.deepcopy(self.preference)
        preference["order"] = [next(replacements) if did in visible else did for did in whole]
        self._save(preference)

    def resize(self, did, size):
        if did not in self.devices or size not in CARD_SIZES:
            raise ValueError("设备或卡片大小已不可用，请重新长按卡片")
        preference = copy.deepcopy(self.preference)
        if size == "normal":
            preference["sizes"].pop(did, None)
        else:
            if did not in preference["sizes"] and len(preference["sizes"]) >= _MAX_DEVICES:
                raise ValueError("已保存的卡片数量过多")
            preference["sizes"][did] = size
        self._save(preference)
