"""Small, offline Chinese region index; global lookups stay in WeatherClient."""

from __future__ import annotations

from functools import lru_cache
import json
import logging
import re

from app import resource_path


def _normalize(value: str) -> str:
    value = re.sub(r"[\s·,，/]+", "", value).removeprefix("中国")
    return re.sub(r"特别行政区|壮族自治区|回族自治区|维吾尔自治区|自治区|自治州|自治县|地区|省|市|县|区", "", value)


@lru_cache(maxsize=1)
def _locations() -> tuple:
    try:
        data = json.loads(resource_path("app/data/china_locations.json").read_text(encoding="utf-8"))
        return tuple((label, lat, lon, _normalize(label), _normalize(label.split(" · ")[-1]))
                     for label, lat, lon in data["locations"])
    except (OSError, ValueError, KeyError, TypeError):
        logging.getLogger(__name__).warning("内置中文地区索引不可用，回退在线地名搜索")
        return ()


def search_china_locations(query: str, *, limit: int = 40) -> list[dict]:
    needle = _normalize(query)
    if not needle or not re.search(r"[\u3400-\u9fff]", needle):
        return []
    tokens = [_normalize(token) for token in re.split(r"[\s·,，/]+", query.strip())]
    tokens = [token for token in tokens if token]
    matches = []
    for label, lat, lon, full, name in _locations():
        if needle in full or (len(tokens) > 1 and all(t in full for t in tokens)):
            matches.append((0 if needle == name else 1 if full.endswith(needle) else 2,
                            len(full), label, lat, lon))
    return [{"label": label, "latitude": lat, "longitude": lon}
            for _, _, label, lat, lon in sorted(matches)[:limit]]
