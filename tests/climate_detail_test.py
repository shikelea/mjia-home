"""Real sensor observations, default-name localization and detail request isolation."""

from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication
from app.core.climate_history import ClimateHistory, climate_value
from app.core.device_names import localized_name, resolve_names
from app.core import name_override_store, name_store
from app.core.models import DeviceInfo, DeviceDetail, PropInfo
from app.qmlbridge.detail_vm import DeviceDetailVM
from tests.fakes import FakeJobs

app = QCoreApplication([])
assert localized_name("Xiaomi Smart Temperature and Humidity Monitor 3") == "米家智能温湿度计3"
assert localized_name("Mi Temperature and Humidity Monitor 2") == "米家智能温湿度计2"
assert localized_name("Office Sensor") == "Office Sensor"
assert localized_name("我的温湿度计") == "我的温湿度计"
for english, chinese in (("Lightctl Light", "智能灯"), ("ftd light nomain", "智能灯"),
                         ("Air Conditioner IR Controller", "空调红外遥控器"),
                         ("Remote Control", "遥控器"), ("Scale", "体重秤"),
                         ("Speaker", "智能音箱"), ("TV Box", "电视盒子"),
                         ("Xiaomi Smart Plug", "智能插座")):
    assert localized_name(english) == chinese
assert localized_name("Lightctl Light", "yeelink.light.lamp22", "米家智能吸顶灯") == "米家智能吸顶灯"
assert localized_name("yeelink.light.lamp22", "yeelink.light.lamp22") == "智能灯"
assert localized_name("Reading corner", "yeelink.light.lamp22", "米家智能吸顶灯") == "Reading corner"
name_override_store.set_name("sensor", "My own sensor")
info = DeviceInfo("sensor", "Xiaomi Smart Temperature and Humidity Monitor 3", "test.sensor.v1", "家", "房间", True)
assert resolve_names([info])[0].name == "My own sensor"
name_override_store.set_name("sensor", "")
assert resolve_names([info])[0].name == "米家智能温湿度计3"
name_store.save({info.model: "米家智能温湿度计3代"})
assert resolve_names([info])[0].name == "米家智能温湿度计3代"
for invalid in (None, "", True, float("nan"), float("inf"), "bad"):
    assert climate_value("temperature", invalid) is None
assert climate_value("temperature", 208) == 20.8
assert climate_value("relative-humidity", 510) == 51
assert climate_value("humidity", 1001) is None
assert climate_value("temperature", 0) == 0
history = ClimateHistory(maximum_devices=2, maximum_samples=2)
assert not history.observe("empty", {"temperature": None}, now=100)
for moment in (100, 102, 104):
    history.observe("a", {"temperature": 208}, now=moment)
assert len(history.samples("a")) == 2
history.observe("a", {"humidity": 51}, now=104.1)
assert history.samples("a")[-1]["temperature"] == 20.8
assert history.samples("a")[-1]["humidity"] == 51
samples = history.samples("a"); samples[0]["temperature"] = 99
assert history.samples("a")[0]["temperature"] == 20.8
history.observe("b", {"humidity": 44}); history.observe("c", {"humidity": 55})
assert history.samples("a") == []


class Service:
    values = {"temperature": 20.8, "relative-humidity": 51, "battery-level": 70}

    def device_detail(self, did):
        return DeviceDetail(did, info.name, info.model, [
            PropInfo("temperature", "Temperature", "float", True, False),
            PropInfo("relative-humidity", "Relative humidity", "float", True, False),
            PropInfo("battery-level", "Battery", "int", True, False)], [])

    def read_props(self, did, names):
        return dict(self.values)


service, jobs = Service(), FakeJobs()
vm = DeviceDetailVM(service, jobs)
vm.open("sensor"); jobs.drain()
assert vm.isClimate and vm.name == "米家智能温湿度计3代"
assert vm.climate == {"temperature": 20.8, "humidity": 51, "battery-level": 70}
assert vm.climateHistory[0]["temperature"] == 20.8
service.values = {"temperature": None, "relative-humidity": None}
vm.refresh(); vm.refresh()
assert len(jobs.tasks) == 1, "Refresh queued overlapping device reads"
jobs.drain()
assert "temperature" not in vm.climate and "humidity" not in vm.climate
vm.open("other"); vm.close(); jobs.drain()
assert not vm.did and not vm.climate and not vm.climateHistory
vm.open("sensor"); jobs.drain()
vm.observe_climate("sensor", {"temperature": 0, "humidity": 0})
assert vm.climate["temperature"] == 0 and vm.climate["humidity"] == 0
vm.clear_history()
assert vm.climateHistory == []
vm.close()
name_override_store.set_name("sensor", "My own sensor")
vm.open("sensor"); jobs.drain()
assert vm.name == "My own sensor", "Detail titles lost the user's local rename"
vm.close()
print("CLIMATE DETAIL PASS: localized defaults, real bounded samples, nulls and request isolation")
