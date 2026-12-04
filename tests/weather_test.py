"""Offline weather parsing, address persistence and stale-response contracts."""

import os
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication
from app.core import settings_store
from app.core.weather import WeatherClient, location_record, weather_label
from app.core.locations import search_china_locations
from app.qmlbridge.weather_controller import WeatherController
from tests.fakes import FakeJobs

app = QCoreApplication([])
location_a = {"label": "测试甲市", "latitude": 30.0, "longitude": 120.0}
location_b = {"label": "测试乙市", "latitude": 31.0, "longitude": 121.0}


class Client:
    def __init__(self): self.calls = []
    def search(self, query):
        self.calls.append(("search", query))
        return [dict(location_a), dict(location_b)]
    def current(self, location):
        self.calls.append(("weather", location["label"]))
        return {"temperature": "18°C", "condition": "多云", "updated": "2026-11-29 12:00"}


client = WeatherClient()
for query, expected in (("海淀区", "北京市"), ("四川 成都 武侯区", "武侯"),
                         ("上海浦东新区", "浦东"), ("深圳南山", "南山")):
    hits = search_china_locations(query)
    assert hits and expected in hits[0]["label"], (query, hits)
    assert all(-90 <= hit["latitude"] <= 90 and -180 <= hit["longitude"] <= 180 for hit in hits)
assert not search_china_locations("Nonexistent Test Town")
assert len(search_china_locations("朝阳")) > 1, "Same-name districts require full province/city choices"
with patch.object(client, "_get", side_effect=AssertionError("local search must not use the network")):
    assert client.search("海淀区")
with patch.object(client, "_get", return_value={"current": {
        "temperature_2m": 18.2, "weather_code": 2, "time": "2026-11-29T12:00"}}) as get:
    result = client.current(location_a)
    assert result["temperature"] == "18°C" and result["condition"] == "多云"
    assert get.call_args.args[1]["latitude"] == 30
    assert get.call_args.args[1]["current"] == "temperature_2m,weather_code"
for temperature in (True, float("inf"), None, "18"):
    with patch.object(client, "_get", return_value={"current": {
            "temperature_2m": temperature, "weather_code": 0, "time": "2026-11-29T12:00"}}):
        try: client.current(location_a)
        except ValueError: pass
        else: raise AssertionError("Malformed temperature accepted")
assert weather_label(99) == "雷雨" and weather_label(9999) == "天气未知"
for value in ({}, {**location_a, "latitude": True}, {**location_a, "longitude": 181}):
    try: location_record(value)
    except ValueError: pass
    else: raise AssertionError("Malformed location accepted")

jobs, fake = FakeJobs(), Client()
controller = WeatherController(jobs, client=fake)
controller.start()
assert not controller.locationLabel and not jobs.tasks and not fake.calls
controller.search("地区")
assert "离线" in controller.searchStatus and not jobs.tasks

# The queue and every HTTP request are fake; enable only the controller's
# online branch while keeping all disk paths isolated and real I/O forbidden.
with patch("requests.sessions.Session.request", side_effect=AssertionError("real network forbidden")), \
        patch.dict(os.environ, {"MIHOME_OFFLINE": "0"}):
    controller.search("Old test town")
    old_search = jobs.tasks.pop(0)
    controller.search("New test town")
    jobs.drain()
    assert len(controller.results) == 2
    old_search[1]([{"label": "过期结果"}])
    assert controller.results[0] == location_a
    assert controller.selectLocation(0)
    first_weather = jobs.tasks.pop(0)
    assert controller.selectLocation(1)
    assert controller.temperature == "--°C", "Old city weather leaked into the new city"
    first_weather[1]({"temperature": "99°C", "condition": "过期", "updated": "old"})
    jobs.drain()
    assert controller.locationLabel == location_b["label"]
    assert controller.temperature == "18°C"
    assert settings_store.get_weather_location() == location_b
    controller.refresh()
    controller.refresh()
    assert len(jobs.tasks) == 1, "Refresh queued duplicate in-flight requests"
    pending = jobs.tasks.pop(0)
    pending[2](ConnectionError("offline"))
    assert controller.temperature == "18°C" and "上次" in controller.status
    # Without old data the badge text used to promise "点击重试", but clicking
    # the badge opens the location dialog; the retry is its 刷新天气 button.
    blank_jobs = FakeJobs()
    blank = WeatherController(blank_jobs, client=Client())
    blank.refresh()
    blank_jobs.tasks.pop(0)[2](ConnectionError("offline"))
    assert "点击重试" not in blank.status and "刷新" in blank.status, blank.status
    blank.shutdown()
    with patch("app.core.settings_store.set_weather_location", side_effect=OSError("denied")):
        assert not controller.selectLocation(0)
        assert controller.locationLabel == location_b["label"]
    controller.search("Pending test town")
    pending_search = jobs.tasks.pop(0)
    controller.shutdown()
    pending_search[1]([])
    assert len(controller.results) == 0  # search clears results before dispatch
    assert not controller._timer.isActive()

other = WeatherController(FakeJobs(), client=Client())
assert other.locationLabel == location_b["label"]
other.search("海淀区")
assert other.results and "海淀" in other.results[0]["label"] and not other.searchBusy
assert "本地" in other.searchStatus
assert not other.setCoordinates("新位置", "nan", "116")
assert other.locationLabel == location_b["label"]
assert not other.setCoordinates("新位置", "30", "181")
assert other.setCoordinates("自定义县城", "30.123", "116.456")
assert other.locationLabel == "自定义县城" and "离线" in other.status
other.shutdown()
jobs.shutdown()
print("WEATHER PASS: parsing, offline defaults, city selection, persistence, stale responses and shutdown")
