"""Reported white-light preview, unavailable states and write rollback."""

from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication

from app.core.light_appearance import color_temperature_rgb, light_appearance
from app.core.models import DeviceDetail, PropInfo
from app.qmlbridge.detail_vm import DeviceDetailVM
from tests.fakes import FakeJobs

app = QCoreApplication([])
props = [PropInfo("on", "开关", "bool", True, True),
         PropInfo("brightness", "亮度", "uint", True, True, (1, 100, 1)),
         PropInfo("color-temperature", "色温", "uint", True, True, (2700, 6500, 1))]
values = {"on": True, "brightness": 80, "color-temperature": 2700}
warm = light_appearance(props, values)
cool = light_appearance(props, dict(values, **{"color-temperature": 6500}))
assert warm["color"] == color_temperature_rgb(2700)
assert warm["brightness"] == 0.8 and warm["kelvin"] == 2700
assert warm["color"] != cool["color"]
assert int(warm["color"][5:7], 16) < int(cool["color"][5:7], 16)
for invalid in (None, "", "2700", True, -1, 0, float("nan"), float("inf"), 999, 40001):
    assert color_temperature_rgb(invalid) is None
for invalid in (None, "", "2700", True, -1, float("nan"), float("inf"), 2000, 7000):
    assert not light_appearance(props, dict(values, **{"color-temperature": invalid}))
for power in (None, False, 0, 1, "true"):
    assert not light_appearance(props, dict(values, on=power))
assert not light_appearance(props, {})
assert not light_appearance(props[:2], values), "A missing color was invented"
assert not light_appearance([prop for prop in props if prop.name != "on"], values)
assert not light_appearance(props + [
    PropInfo("color", "颜色", "uint", True, True, (0, 16777215, 1))], values), "An RGB mode was guessed"
assert not light_appearance(props[:2] + [
    PropInfo("color-temperature-2", "通道一", "uint", True, True, (2700, 6500, 1)),
    PropInfo("color-temperature-3", "通道二", "uint", True, True, (2700, 6500, 1))], values)
readonly = [PropInfo(prop.name, prop.desc, prop.type, True, False, prop.range) for prop in props]
assert light_appearance(readonly, values) == warm, "Read-only telemetry was discarded"
assert light_appearance(props, dict(values, brightness=None))["brightness"] == 0.7


class Service:
    fail_read = False
    fail_write = False
    values = dict(values)

    def device_detail(self, did):
        return DeviceDetail(did, "Lightctl Light", "yeelink.light.lamp22", props, [])

    def read_props(self, did, names):
        if self.fail_read:
            raise OSError("测试读取失败")
        return dict(self.values)

    def write_prop(self, did, name, value):
        if self.fail_write:
            raise OSError("测试写入失败")
        self.values[name] = value


service, jobs = Service(), FakeJobs()
vm = DeviceDetailVM(service, jobs)
changes = []
vm.lightAppearanceChanged.connect(lambda: changes.append(dict(vm.lightAppearance)))
vm.open("lamp"); jobs.drain()
assert vm.name == "智能灯" and vm.lightAppearance == warm
vm.write("color-temperature", 6500)
assert changes[-1] == cool, "The accepted optimistic value did not update the preview"
jobs.drain()
service.fail_write = True
vm.write("color-temperature", 2700)
assert changes[-1] == warm
jobs.drain()
assert changes[-1] == cool and vm.lightAppearance == cool, "A failed write left a false preview"
service.fail_read = True
vm.refresh(); jobs.drain()
assert vm.error and not changes[-1] and not vm.lightAppearance
service.fail_read = False
vm.refresh(); jobs.drain()
assert not vm.error and changes[-1] == cool
vm.open("other")
assert not vm.lightAppearance, "The previous device's color leaked into a new session"
vm.close(); jobs.drain()
assert not vm.lightAppearance and not changes[-1]
print("LIGHT APPEARANCE PASS: actual color temperature, safe fallbacks, refresh and rollback")
