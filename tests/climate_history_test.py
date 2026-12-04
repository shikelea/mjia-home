"""SDS protocol, native units, legacy BLE, pagination and query cancellation."""

from tests._isolate import isolate
isolate()

from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication

from app.core.climate_cloud import MAX_PAGES, PAGE_SIZE, decode_records, history_sources, merge_samples
from app.core.service import MijiaService, ServiceError
from app.qmlbridge.climate_history_vm import ClimateHistoryVM
from tests.fakes import FakeJobs

app = QCoreApplication([])

assert decode_records([{"time": 5, "value": "[70]"}], "temperature", "miot", 1, 10) == [
    {"time": 5000, "temperature": 70}], "Native MIoT temperatures must not be divided by ten"
assert decode_records([{"time": 5, "value": "[null]"}, {"time": True, "value": "[0]"},
                       {"time": 5, "value": "[NaN]"}, {"time": 5, "value": "[false]"},
                       {"time": 11, "value": "[25]"}], "temperature", "miot", 1, 10) == []
assert decode_records([{"time": 5, "value": "[0]"}], "humidity", "miot", 1, 10)[0]["humidity"] == 0
assert decode_records([{"time": 5, "value": '["f4ff"]'}], "temperature", "ble", 1, 10)[0]["temperature"] == -1.2
assert decode_records([{"time": 5, "value": "d000"}], "temperature", "ble", 1, 10)[0]["temperature"] == 20.8
for metric, expected in (("temperature", 20.8), ("humidity", 51)):
    assert decode_records([{"time": 5, "value": '["d000fe01"]'}], metric, "ble-combined", 1, 10)[0][metric] == expected
assert decode_records([{"time": 5, "value": '["bad"]'}], "humidity", "ble", 1, 10) == []
assert history_sources("blt.test", "humidity", {"siid": 3, "piid": 1002}) == [
    ("prop", "3.1002", "miot"), ("event", "4102", "ble"), ("event", "4109", "ble-combined")]
assert merge_samples([{"time": 2000, "temperature": 20}], [{"time": 1000, "humidity": 50},
                       {"time": 2000, "humidity": 51}]) == [
    {"time": 1000, "humidity": 50}, {"time": 2000, "temperature": 20, "humidity": 51}]


class API:
    def __init__(self):
        self.calls = []
        self.records = []

    def _request(self, path, data):
        self.calls.append((path, data))
        return self.records


api = API()
service = MijiaService.__new__(MijiaService)
service._api = api
device = SimpleNamespace(did="blt.fake", prop_list={
    "temperature": SimpleNamespace(method={"siid": 3, "piid": 1001}),
    "relative-humidity": SimpleNamespace(method={"siid": 3, "piid": 1002})})
service._get_device = lambda did: device
api.records = [{"time": 3000-index, "value": "[21.5]"} for index in range(PAGE_SIZE)]
page = service.climate_history_page("blt.fake", "temperature", 1000, 4000)
assert len(page["samples"]) == PAGE_SIZE and page["nextEnd"] == 2500
assert api.calls[-1] == ("/user/get_user_device_data", {
    "did": "blt.fake", "type": "prop", "key": "3.1001", "time_start": 1000,
    "time_end": 4000, "limit": PAGE_SIZE, "group": "raw"})
api.records = []
assert service.climate_history_page("blt.fake", "humidity", 1000, 4000)["nextSource"] == 1
service.climate_history_page("blt.fake", "humidity", 1000, 4000, 1)
assert api.calls[-1][1]["key"] == "4102" and api.calls[-1][1]["type"] == "event"
api.records = {"unexpected": []}
try:
    service.climate_history_page("blt.fake", "humidity", 1000, 4000)
    raise AssertionError("Malformed history was reported as a successful empty result")
except ServiceError:
    pass


class HistoryService:
    def __init__(self):
        self.calls = []
        self.fail_temperature = False
        self.paginate = False

    def climate_history_page(self, did, metric, start, end, source):
        self.calls.append((did, metric, start, end, source))
        if self.fail_temperature and metric == "temperature":
            raise OSError("offline")
        return {"samples": [{"time": (end-60)*1000, metric: 20 if metric == "temperature" else 50}],
                "nextEnd": end-120 if self.paginate else None}


fake, jobs = HistoryService(), FakeJobs()
vm = ClimateHistoryVM(fake, jobs)
vm.open("first")
assert vm.loading and vm.samples == []
old_fn, old_success, old_error = jobs.tasks.pop(0)
old_page = old_fn()
vm.select_days(7)
old_success(old_page)
assert vm.samples == [], "An obsolete range leaked its data into the new range"
jobs.drain()
assert not vm.loading and not vm.error and len(vm.samples) == 1
assert fake.calls[-1][3] - fake.calls[-1][2] == 7 * 86400
vm.reload()
_, late_success, _ = jobs.tasks.pop(0)
vm.close()
late_success(old_page)
assert not vm.samples and not vm.loading
fake.fail_temperature = True
vm.open("second"); jobs.drain()
assert "温度" in vm.error and "humidity" in vm.samples[0] and "temperature" not in vm.samples[0]
fake.fail_temperature = False
fake.paginate = True
fake.calls.clear()
vm.reload(); jobs.drain()
assert vm.truncated and not vm.loading and not vm.error
assert len(fake.calls) == 2 * MAX_PAGES, "History pagination exceeded its budget"
assert all(fake.calls[index+1][3] < fake.calls[index][3] for index in range(MAX_PAGES-1))
vm.reload(); vm.close(); jobs.drain()
assert not vm.samples and not vm.loading
print("CLIMATE HISTORY PASS: real SDS/BLE records, native units, bounded pages and stale-query isolation")
