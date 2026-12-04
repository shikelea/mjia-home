"""Address selection and weather state shared by dashboard and 3D scene."""

from __future__ import annotations

import os
from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from app.core import settings_store
from app.core.jobs import PRIORITY_DATA, PRIORITY_IDLE
from app.core.weather import WeatherClient, location_record
from app.core.locations import search_china_locations


class WeatherController(QObject):
    changed = Signal()
    searchChanged = Signal()

    def __init__(self, jobs, parent=None, *, client=None):
        super().__init__(parent)
        self._jobs, self._client = jobs, client or WeatherClient()
        self._location = settings_store.get_weather_location()
        self._reading, self._results = {}, []
        self._busy, self._search_busy = False, False
        self._status = "请选择天气地区" if not self._location else "等待更新天气"
        self._search_status = "输入城市或区县名称，选择匹配地址"
        self._generation, self._search_generation = 0, 0
        self._stopped = False
        self._handle, self._search_handle = None, None
        self._timer = QTimer(self)
        self._timer.setInterval(15 * 60 * 1000)
        self._timer.timeout.connect(self.refresh)

    locationLabel = Property(str, lambda s: s._location.get("label", ""), notify=changed)
    temperature = Property(str, lambda s: s._reading.get("temperature", "--°C"), notify=changed)
    condition = Property(str, lambda s: s._reading.get("condition", ""), notify=changed)
    updated = Property(str, lambda s: s._reading.get("updated", ""), notify=changed)
    status = Property(str, lambda s: s._status, notify=changed)
    busy = Property(bool, lambda s: s._busy, notify=changed)
    results = Property("QVariantList", lambda s: [dict(v) for v in s._results], notify=searchChanged)
    searchBusy = Property(bool, lambda s: s._search_busy, notify=searchChanged)
    searchStatus = Property(str, lambda s: s._search_status, notify=searchChanged)

    def start(self):
        self._timer.start()
        self.refresh()

    @Slot()
    def refresh(self):
        if self._stopped or self._busy or not self._location:
            return
        if os.environ.get("MIHOME_OFFLINE") == "1":
            self._status = "离线模式，暂不获取天气"; self.changed.emit(); return
        self._busy = True
        self._status = "正在更新天气"
        generation, location = self._generation, dict(self._location)
        self.changed.emit()

        def done(reading):
            if self._stopped or generation != self._generation: return
            self._reading, self._busy = dict(reading), False
            self._status = ""; self.changed.emit()

        def failed(_error):
            if self._stopped or generation != self._generation: return
            self._busy = False
            self._status = "天气更新失败，显示上次数据" if self._reading else "天气暂不可用，点击可刷新或更换地区"
            self.changed.emit()

        self._handle = self._jobs.submit(lambda: self._client.current(location),
            on_success=done, on_error=failed, priority=PRIORITY_IDLE)

    @Slot(str)
    def search(self, query):
        if self._stopped: return
        self._search_generation += 1
        if self._search_handle: self._search_handle.cancel()
        self._results, self._search_busy = [], False
        query = query.strip()
        if not 2 <= len(query) <= 100:
            self._search_status = "请输入 2 至 100 个字符的城市或区县名称"
            self.searchChanged.emit(); return
        local = search_china_locations(query)
        if local:
            self._results = local
            self._search_status = f"本地匹配到 {len(local)} 个地区，请核对省市后选择"
            self.searchChanged.emit(); return
        if os.environ.get("MIHOME_OFFLINE") == "1":
            self._search_status = "离线模式，暂不能搜索地区"
            self.searchChanged.emit(); return
        self._search_busy = True; self._search_status = "正在搜索地区"
        generation = self._search_generation
        self.searchChanged.emit()

        def done(results):
            if self._stopped or generation != self._search_generation: return
            self._results, self._search_busy = results, False
            self._search_status = "选择地址后显示当地天气" if results else "未找到地区，请输入城市/区县名；也可在下方填写经纬度"
            self.searchChanged.emit()

        def failed(_error):
            if self._stopped or generation != self._search_generation: return
            self._search_busy = False; self._search_status = "地区搜索失败，请重试"
            self.searchChanged.emit()

        self._search_handle = self._jobs.submit(lambda: self._client.search(query),
            on_success=done, on_error=failed, priority=PRIORITY_DATA)

    @Slot(int, result=bool)
    def selectLocation(self, index):
        if index < 0 or index >= len(self._results): return False
        return self._select_location(self._results[index])

    @Slot(str, str, str, result=bool)
    def setCoordinates(self, label, latitude, longitude):
        try:
            value = location_record({"label": label.strip() or "自定义地区",
                "latitude": float(latitude), "longitude": float(longitude)})
        except (TypeError, ValueError):
            self._search_status = "请输入有效经纬度：纬度 −90～90，经度 −180～180"
            self.searchChanged.emit(); return False
        return self._select_location(value)

    def _select_location(self, value):
        try:
            location = location_record(value)
            settings_store.set_weather_location(location)
        except (ValueError, OSError):
            self._search_status = "地区保存失败，请重试"; self.searchChanged.emit(); return False
        self._generation += 1
        if self._handle: self._handle.cancel()
        self._location, self._reading, self._busy = location, {}, False
        self.changed.emit(); self.refresh()
        return True

    def shutdown(self):
        self._stopped = True
        self._timer.stop()
        self._generation += 1; self._search_generation += 1
        for handle in (self._handle, self._search_handle):
            if handle: handle.cancel()
