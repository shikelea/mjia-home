"""Public weather resources. No account, device control or implicit location."""

from __future__ import annotations

import math
import os
from app.core.locations import search_china_locations


def location_record(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("请选择天气地区")
    name = value.get("label", "")
    lat, lon = value.get("latitude"), value.get("longitude")
    if (not isinstance(name, str) or not name.strip() or len(name) > 160
            or any(ord(c) < 32 for c in name)
            or isinstance(lat, bool) or isinstance(lon, bool)
            or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float))
            or not math.isfinite(lat) or not -90 <= lat <= 90
            or not math.isfinite(lon) or not -180 <= lon <= 180):
        raise ValueError("天气地区数据无效")
    return {"label": name.strip(), "latitude": float(lat), "longitude": float(lon)}


def weather_label(code: int) -> str:
    if code == 0: return "晴"
    if code in (1, 2): return "多云"
    if code == 3: return "阴"
    if code in (45, 48): return "雾"
    if code in (51, 53, 55): return "毛毛雨"
    if code in (56, 57, 66, 67): return "冻雨"
    if code in (61, 63, 65): return "雨"
    if code in (71, 73, 75, 77): return "雪"
    if code in (80, 81, 82): return "阵雨"
    if code in (85, 86): return "阵雪"
    if code in (95, 96, 97, 99): return "雷雨"
    return "天气未知"


class WeatherClient:
    """Bounded, synchronous I/O; run only on the existing public web queue."""

    @staticmethod
    def _get(url: str, params: dict) -> dict:
        if os.environ.get("MIHOME_OFFLINE") == "1":
            raise ConnectionError("离线模式，暂不获取天气")
        import requests
        with requests.get(url, params=params, timeout=(4, 8), stream=True) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_content(8192):
                data.extend(chunk)
                if len(data) > 1_000_000:
                    raise ValueError("天气服务响应过大")
        import json
        value = json.loads(data)
        if not isinstance(value, dict) or value.get("error"):
            raise ValueError("天气服务返回无效数据")
        return value

    def search(self, query: str) -> list[dict]:
        local = search_china_locations(query)
        if local:
            return local
        raw = self._get("https://geocoding-api.open-meteo.com/v1/search",
                        {"name": query, "count": 8, "language": "zh", "format": "json"})
        result = []
        for item in raw.get("results", [])[:8]:
            try:
                labels = list(dict.fromkeys(str(item[k]) for k in ("country", "admin1", "admin2", "name") if item.get(k)))
                result.append(location_record({"label": " · ".join(labels),
                    "latitude": item["latitude"], "longitude": item["longitude"]}))
            except (KeyError, TypeError, ValueError):
                continue
        return result

    def current(self, location: dict) -> dict:
        location = location_record(location)
        data = self._get("https://api.open-meteo.com/v1/forecast", {
            "latitude": location["latitude"], "longitude": location["longitude"],
            "current": "temperature_2m,weather_code", "timezone": "auto",
            "temperature_unit": "celsius", "forecast_days": 1})
        current = data.get("current", {})
        temperature = current.get("temperature_2m")
        code, timestamp = current.get("weather_code"), current.get("time")
        if (isinstance(temperature, bool) or not isinstance(temperature, (float, int))
                or not math.isfinite(temperature) or not -100 <= temperature <= 70
                or type(code) is not int or not isinstance(timestamp, str) or not timestamp):
            raise ValueError("天气数据不完整")
        return {"temperature": f"{temperature:.0f}°C", "condition": weather_label(code),
                "updated": timestamp[:16].replace("T", " ")}
