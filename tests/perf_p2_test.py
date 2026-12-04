# SPDX-License-Identifier: GPL-3.0-or-later
"""性能 P2 修复的回归测试（离线、隔离数据目录；云端请求全部由假 _request 应答）。

覆盖：
- 打开设备详情按设备索引组装 mijiaDevice，不再重拉设备列表，也不再每次控制后 sleep 0.5 秒；
- 上游查家庭所属 uid 时复用家庭列表，不再每页、每个家庭、每次执行场景各拉一次；
- prepare_specs 不占会话锁，不在资源线程上补设备索引；带缓存启动时用缓存预填索引；
- 规格已在内存时开关轮询和读数不再排资源队列；
- 所有窗口隐藏时开关轮询降到 30 秒一次；
- QML 创建三维几何体时网格只构建一次；
- 户型保存后条数不变时三维场景保留原有对象，没改动的家具、墙、地面不重建；
- 算一次可见设备只读一次设置；没有辅助技术连接时不做 800 毫秒一次的无障碍补扫。
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
isolate()

import copy
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtQml import QQmlComponent, QQmlEngine

# 和其他场景测试一样在建 QGuiApplication 之前导入 QtQuick3D。在测试函数里
# 晚导入时（前面的用例已建过 QML 引擎和窗口），进程在 Windows 上以堆损坏崩溃
from app.qmlbridge import scene_geometry

app = QGuiApplication([])

from mijiaAPI import GetDeviceInfoError
from app.core.models import DeviceInfo, SceneInfo
from app.core import power_poll
from app.core.power_poll import submit_metrics, submit_power_poll
from app.core.room_bindings import account_scope, make_catalog
from app.core.service import MijiaService, ServiceError
from app.qmlbridge.app_vm import AppVM
from tests.fakes import FakeJobs

SPEC = "urn:miot-spec-v2:device:light:0000A001:test-lamp:1"
HOMES_URI = "/v2/homeroom/gethome_merged"
DEVICES_URI = "/home/home_device_list"
SHARED_URI = "/v2/home/device_list_page"
SCENES_URI = "/appgateway/miot/appsceneservice/AppSceneService/GetSimpleSceneList"
RUN_SCENE_URI = "/appgateway/miot/appsceneservice/AppSceneService/NewRunScene"
SET_URI = "/miotspec/prop/set"
ACTION_URI = "/miotspec/action"
HOMES = [
    {"id": "1001", "uid": 101, "name": "家",
     "roomlist": [{"id": "r1", "name": "客厅", "dids": ["d1", "d2"]}]},
    {"id": "1002", "uid": 202, "name": "老家", "roomlist": []},
]


class Cloud:
    """假的上游 _request：按 URI 应答并记下每次请求。"""

    def __init__(self):
        self.calls = []

    def __call__(self, uri, data, refresh_token=True):
        self.calls.append((uri, data))
        if uri == HOMES_URI:
            return {"homelist": copy.deepcopy(HOMES)}
        if uri == DEVICES_URI:
            devices = [] if data["home_id"] != 1001 else [
                {"did": "d1", "name": "台灯", "model": "test.light.lamp", "spec_type": SPEC,
                 "isOnline": True},
                {"did": "d2", "name": "新灯", "model": "test.light.new",
                 "spec_type": SPEC + "-new", "isOnline": True},
            ]
            return {"device_info": devices, "has_more": False}
        if uri == SHARED_URI:
            return {"list": [{"did": "s1", "name": "共享灯", "model": "test.light.lamp",
                              "spec_type": SPEC, "isOnline": True, "owner": True}]}
        if uri == SCENES_URI:
            scenes = [{"scene_id": "sc1", "name": "回家"}] if data["home_id"] == "1001" else []
            return {"manual_scene_info_list": scenes}
        if uri == RUN_SCENE_URI:
            return True
        if uri == SET_URI:
            return [{**param, "code": 0} for param in data["params"]]
        if uri == ACTION_URI:
            return {**data["params"], "code": 0}
        raise AssertionError(f"意外的云端请求: {uri}")

    def uris(self):
        return [uri for uri, _data in self.calls]

    def count(self, uri):
        return self.uris().count(uri)


def make_service():
    service = MijiaService()
    cloud = Cloud()
    service._api._request = cloud
    return service, cloud


def write_spec(service):
    """把规格写进上游文件缓存，get_device_info 直接读文件、不联网。"""
    spec = {
        "version": 2, "name": "测试台灯", "spec_type": SPEC,
        "properties": [{"name": "on", "description": "Switch Status", "type": "bool",
                        "rw": "rw", "range": None, "value-list": None,
                        "method": {"siid": 2, "piid": 1}}],
        "actions": [{"name": "toggle", "description": "Toggle",
                     "method": {"siid": 2, "aiid": 1}}],
    }
    cache_dir = Path(service._api.auth_data_path).parent
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / f"{SPEC.replace(':', '_')}.json").write_text(
        json.dumps(spec, ensure_ascii=False), encoding="utf-8")


def cached_device(did="d1", name="改过名的台灯", spec_type=SPEC):
    return DeviceInfo(did, name, "test.light.lamp", "家", "客厅", True,
                      spec_type=spec_type, cloud_name="台灯", home_id="1001", room_id="r1")


def test_device_object_built_from_index_without_sleep():
    service, cloud = make_service()
    write_spec(service)
    service.list_devices()
    cloud.calls.clear()

    detail = service.device_detail("d1")
    assert [prop.name for prop in detail.props] == ["on"] and detail.name == "台灯"
    assert not cloud.calls, f"打开设备详情又拉了一遍设备列表: {cloud.uris()}"
    shared = service.device_detail("s1")
    assert shared.name == "共享灯" and not cloud.calls, cloud.uris()

    device = service._get_device("d1")
    assert device.sleep_time == 0, "上游每次控制后仍要在服务锁内 sleep"
    started = time.monotonic()
    service.write_prop("d1", "on", True)
    service.run_action("s1", "toggle")
    elapsed = time.monotonic() - started
    assert cloud.uris() == [SET_URI, ACTION_URI], cloud.uris()
    assert elapsed < 0.4, f"两次控制用了 {elapsed:.2f} 秒"
    # 详情和开关轮询共用一份内存规格
    assert service._spec_cache[SPEC]["properties"][0]["name"] == "on"


def test_device_spec_errors_keep_their_reason():
    service, _cloud = make_service()
    service.list_devices()
    with patch("app.core.service.get_device_info", side_effect=GetDeviceInfoError(SPEC)):
        try:
            service.device_detail("d2")
        except ServiceError as exc:
            assert "无公开的功能规格" in str(exc), exc
        else:
            raise AssertionError("没有公开规格的设备应当报错")
    with patch("app.core.service.get_device_info",
               side_effect=requests.ConnectionError("offline")):
        try:
            service.device_detail("d2")
        except ServiceError as exc:
            assert str(exc).startswith("加载设备信息失败"), exc
        else:
            raise AssertionError("断网时应当报加载失败")
    service._device_index["bare"] = ("test.watch", "", "手表")
    try:
        service.device_detail("bare")
    except ServiceError as exc:
        assert "无公开的功能规格" in str(exc), exc
    else:
        raise AssertionError("没有 spec_type 的设备应当报错")


def test_home_owner_lookups_reuse_the_homes_list():
    service, cloud = make_service()
    service.list_devices()
    # list_devices 自己一次 + 上游 get_devices_list 一次；以前每个家庭每页还各多一次
    assert cloud.count(HOMES_URI) == 2, cloud.uris()
    assert [data["home_owner"] for uri, data in cloud.calls if uri == DEVICES_URI] == [101, 202]

    cloud.calls.clear()
    scenes = service.scene_list()
    assert cloud.count(HOMES_URI) == 1, cloud.uris()
    assert [data["owner_uid"] for uri, data in cloud.calls if uri == SCENES_URI] == [101, 202]

    cloud.calls.clear()
    service.run_scene(scenes[0])
    assert cloud.uris() == [RUN_SCENE_URI], cloud.uris()
    assert cloud.calls[0][1]["owner_uid"] == 101

    # 不认识的家庭：和上游一样重拉一次家庭列表，仍找不到才报错
    cloud.calls.clear()
    try:
        service.run_scene(SceneInfo("x", "不存在", "9999"))
    except ServiceError as exc:
        assert "9999" in str(exc), exc
    else:
        raise AssertionError("未知家庭的场景应当执行失败")
    assert cloud.uris() == [HOMES_URI], cloud.uris()


def test_prepare_specs_never_waits_for_the_session_lock():
    service, cloud = make_service()
    write_spec(service)
    holding, release = threading.Event(), threading.Event()

    def hold():
        with service._lock:
            holding.set()
            release.wait(5)

    holder = threading.Thread(target=hold)
    holder.start()
    assert holding.wait(1)
    worker = threading.Thread(target=service.prepare_specs, args=(["d1", "unknown"],))
    try:
        worker.start()
        worker.join(1.0)
        assert not worker.is_alive(), "prepare_specs 在资源线程上等会话锁"
        assert not cloud.calls, f"资源线程补设备索引拉了设备列表: {cloud.uris()}"

        service.seed_device_index([cached_device()])
        assert service._device_index["d1"] == ("test.light.lamp", SPEC, "台灯")
        service.prepare_specs(["d1"])
        assert service._spec_cache[SPEC]["properties"][0]["name"] == "on"
        assert not cloud.calls
    finally:
        release.set()
        holder.join(5)
        worker.join(5)

    # 实时索引优先，缓存不覆盖
    service.list_devices()
    service.seed_device_index([DeviceInfo("d1", "旧名字", "old.model", "家", "客厅", True,
                                          spec_type="urn:old")])
    assert service._device_index["d1"] == ("test.light.lamp", SPEC, "台灯")


def test_power_poll_skips_resource_queue_when_specs_are_ready():
    service, _cloud = make_service()
    write_spec(service)
    service.seed_device_index([cached_device(),
                               cached_device("watch", "手表", spec_type="")])
    jobs, resources = FakeJobs(), FakeJobs()

    def poll(dids):
        submit_power_poll(jobs, service, dids, lambda _states: None, lambda _error: None,
                          preparation_jobs=resources)

    poll(["d1"])
    assert len(resources.tasks) == 1 and not jobs.tasks, "规格未就绪时应先预取"
    resources.drain()
    assert len(jobs.tasks) == 1
    jobs.tasks.clear()

    assert service.specs_ready(["d1", "watch"])
    poll(["d1", "watch"])
    assert not resources.tasks and len(jobs.tasks) == 1, "规格已在内存里还在排资源队列"
    jobs.tasks.clear()
    submit_metrics(jobs, resources, service, ["d1"], {}, [], lambda _r: None, lambda _e: None)
    assert not resources.tasks and len(jobs.tasks) == 1, "读数也不该再排资源队列"
    jobs.tasks.clear()

    assert not service.specs_ready(["unknown"])
    service.seed_device_index([cached_device("d3", "新灯", spec_type=SPEC + "-missing")])
    assert not service.specs_ready(["d3"])
    # 处在 30 秒重试退避里的规格这一轮不会去拉，不必排队
    service._spec_retry_after[SPEC + "-missing"] = time.monotonic() + 30
    assert service.specs_ready(["d3"])

    # 没有 specs_ready 的服务替身保持原来的预取路径
    legacy = SimpleNamespace(prepare_specs=lambda _ids: None, power_states=lambda ids: {})
    submit_power_poll(jobs, legacy, ["d1"], lambda _s: None, lambda _e: None,
                      preparation_jobs=resources)
    assert len(resources.tasks) == 1 and not jobs.tasks


def test_hidden_gate_allows_one_poll_per_30_seconds():
    window = QWindow()
    assert not power_poll.any_window_shown()
    window.show()
    app.processEvents()
    assert power_poll.any_window_shown()
    window.hide()
    app.processEvents()
    assert not power_poll.any_window_shown()
    window.deleteLater()

    clock, shown = [0.0], [False]
    gate = power_poll.HiddenPollGate(shown=lambda: shown[0], clock=lambda: clock[0])
    passed = []
    for second in range(0, 31, 3):
        clock[0] = float(second)
        if gate.due():
            passed.append(second)
    assert passed == [0, 30], passed
    shown[0] = True
    for second in (31, 34):
        clock[0] = float(second)
        assert gate.due(), second


class _VmService:
    def device_snapshot(self):
        homes = [{"id": "1001", "name": "家", "roomlist": [{"id": "r1", "name": "客厅"}]}]
        return [cached_device()], make_catalog(account_scope("perf-p2"), homes)

    def spec_has_published_functions(self, _spec):
        return True

    def power_states(self, dids):
        return {did: True for did in dids}


def test_qml_polling_pauses_while_every_window_is_hidden():
    jobs = FakeJobs()
    vm = AppVM(service=_VmService(), jobs=jobs, web_jobs=FakeJobs())
    for name in ("_refresh_consumables", "_refresh_metrics", "_load_card_icons", "load_scenes"):
        setattr(vm, name, lambda *args, **kwargs: None)
    vm.load_devices()
    jobs.drain()
    polls = []
    vm._refresh_power_states = lambda force: polls.append(force)

    # No window is shown: one poll, then none until 30 s have passed.
    for _ in range(5):
        vm._on_poll_tick()
    assert len(polls) == 1, f"窗口全隐藏时仍每 3 秒轮询: {len(polls)} 次"
    window = QWindow()
    window.show()
    app.processEvents()
    vm._on_poll_tick()
    vm._on_poll_tick()
    assert len(polls) == 3, f"窗口显示后没有恢复每 3 秒轮询: {len(polls)} 次"
    window.hide()
    app.processEvents()
    vm._on_poll_tick()
    assert len(polls) == 3
    window.deleteLater()
    vm.shutdown()


def test_widgets_polling_uses_the_same_gate():
    from app.ui.main_window import MainWindow
    clock, polls = [0.0], []
    fake = SimpleNamespace(
        _poll_in_flight=False, _all_devices=[cached_device()],
        _poll_gate=power_poll.HiddenPollGate(shown=lambda: False, clock=lambda: clock[0]),
        _refresh_power_states=lambda force: polls.append(clock[0]))
    for second in (0, 3, 6, 30):
        clock[0] = float(second)
        MainWindow._on_poll_tick(fake)
    assert polls == [0.0, 30.0], polls
    source = Path(__file__).resolve().parents[1] / "app/ui/main_window.py"
    assert "self._poll_gate = HiddenPollGate()" in source.read_text(encoding="utf-8")


def test_scene_geometry_builds_once_per_qml_creation():
    scene_geometry.register_scene_types()
    builds = []
    original = scene_geometry._MeshGeometry._replace_mesh

    def counting(self, vertices, indices):
        builds.append(type(self).__name__)
        return original(self, vertices, indices)

    engine = QQmlEngine()
    with patch.object(scene_geometry._MeshGeometry, "_replace_mesh", counting):
        component = QQmlComponent(engine)
        component.setData(b"""import QtQuick
import QtQuick3D
import MiHome.Scene
Node {
    Model { geometry: RoundedBoxGeometry { dimensions: Qt.vector4d(0.8, 0.4, 0.5, 0.05) } }
    Model { geometry: RoundedBoxGeometry { dimensions: Qt.vector4d(1, 1, 1, 0.03) } }
}""", QUrl())
        root = component.create()
        assert root is not None, component.errorString()
        box, cube = root.findChildren(scene_geometry.RoundedBoxGeometry)
        assert builds == ["RoundedBoxGeometry"] * 2, f"QML 创建时网格被重复构建: {builds}"
        low, high = box.boundsMin(), box.boundsMax()
        assert (round(high.x() - low.x()), round(high.y() - low.y()),
                round(high.z() - low.z())) == (80, 40, 50), (low, high)
        # 尺寸恰好等于默认值时也要建出网格
        assert round(cube.boundsMax().x() - cube.boundsMin().x()) == 100

        # 创建完成后的改动照常立即生效
        builds.clear()
        box.setProperty("width", 1.2)
        assert builds == ["RoundedBoxGeometry"], builds
        assert round(box.boundsMax().x() - box.boundsMin().x()) == 120
        root.deleteLater()

        # 家具组件：每个圆角部件只构建一次
        builds.clear()
        path = Path(__file__).resolve().parents[1] / "app/qml/prototype/Furniture.qml"
        furniture = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
        assert furniture.isReady(), furniture.errorString()
        sofa = furniture.createWithInitialProperties({"type": "sofa", "w": 2.2, "d": 0.86,
                                                      "h": 0.78})
        assert sofa is not None, furniture.errorString()
        app.processEvents()
        parts = sofa.findChildren(scene_geometry.RoundedBoxGeometry)
        assert parts and len(builds) == len(parts), \
            f"{len(parts)} 个圆角部件构建了 {len(builds)} 次网格"
        sofa.deleteLater()
    engine.deleteLater()
    app.processEvents()


def test_floor_plan_edit_keeps_unchanged_scene_objects():
    import shiboken6
    from PySide6.QtCore import QCoreApplication, QEvent, QObject
    from PySide6.QtQml import QQmlExpression

    scene_geometry.register_scene_types()
    engine = QQmlEngine()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
    path = Path(__file__).resolve().parents[1] / "app/qml/prototype/FloorPlan3D.qml"
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
    assert component.isReady(), component.errorString()
    scene = component.createWithInitialProperties({"width": 1400, "height": 920})
    assert scene is not None, component.errorString()

    def settle():
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()

    def evaluate(target, source):
        expression = QQmlExpression(QQmlEngine.contextForObject(target), target, source)
        value, _ = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return value

    def delegates(prefix):
        return [obj for obj in scene.findChildren(QObject)
                if obj.metaObject().className().startswith(prefix)]

    def poses(pieces):
        return [(evaluate(obj, "parent.position.x"), evaluate(obj, "parent.eulerRotation.y"))
                for obj in pieces]

    settle()
    plan = json.loads(evaluate(scene, "JSON.stringify(floorPlan)"))
    furniture, walls = delegates("AssetFurniture"), delegates("GlassWall")
    assert len(furniture) == len(plan["furniture"]) > 2 and len(walls) == len(plan["walls"]) > 0
    before = poses(furniture)
    colors = [obj.property("color").name() for obj in walls]

    # 一次保存里挪一件、转一件、改一面墙和一个房间的颜色
    edited = copy.deepcopy(plan)
    edited["furniture"][0]["cx"] += 0.01
    edited["furniture"][1]["rot"] = (edited["furniture"][1].get("rot") or 0) + 15
    edited["walls"][0]["color"] = "#ff0000"
    edited["floor"]["regions"][0]["color"] = "#123456"
    builds = []
    original = scene_geometry._MeshGeometry._replace_mesh

    def counting(self, vertices, indices):
        builds.append(type(self).__name__)
        return original(self, vertices, indices)

    try:
        with patch.object(scene_geometry._MeshGeometry, "_replace_mesh", counting):
            scene.setProperty("floorPlan", edited)
            settle()
        assert all(shiboken6.isValid(obj) for obj in furniture), "改一件家具，整组家具被销毁重建"
        assert all(shiboken6.isValid(obj) for obj in walls), "改一面墙的颜色，所有墙被销毁重建"
        assert not builds, f"没改动的家具和地面重建了 {len(builds)} 次网格"
        after = poses(furniture)
        moved = [round(b[0] - a[0], 3) for a, b in zip(before, after) if b[0] != a[0]]
        turned = [round(b[1] - a[1], 3) for a, b in zip(before, after) if b[1] != a[1]]
        assert moved == [1.0] and turned == [15.0], (moved, turned)
        recolored = [obj.property("color").name() for obj in walls]
        assert sorted(set(recolored) - set(colors)) == ["#ff0000"], recolored

        # 删一件家具时条数变化，这一组照常重建，场景里少一件
        smaller = copy.deepcopy(edited)
        smaller["furniture"].pop(2)
        scene.setProperty("floorPlan", smaller)
        settle()
        assert len(delegates("AssetFurniture")) == len(plan["furniture"]) - 1
        assert not warnings, warnings
    finally:
        scene.deleteLater()
        engine.deleteLater()
        settle()


def test_visible_devices_reads_settings_once():
    from app.core import settings_store

    class Service(_VmService):
        def device_snapshot(self):
            devices, catalog = super().device_snapshot()
            devices.append(DeviceInfo("d5", "吊灯", "test.light.lamp", "家", "客厅", True,
                                      home_id="1001", room_id="r1"))
            devices.append(DeviceInfo("d4", "离线灯", "test.light.lamp", "家", "客厅", False,
                                      home_id="1001", room_id="r1"))
            return devices, catalog

    jobs = FakeJobs()
    vm = AppVM(service=Service(), jobs=jobs, web_jobs=FakeJobs())
    for name in ("_refresh_consumables", "_refresh_metrics", "_load_card_icons", "load_scenes",
                 "_refresh_power_states"):
        setattr(vm, name, lambda *args, **kwargs: None)
    vm.load_devices()
    jobs.drain()
    settings_store.set_hide_offline_devices(True)
    settings_store.set_device_order(["d5", "d1"])
    reads = []
    original = settings_store._read_raw

    def counting():
        reads.append(1)
        return original()

    try:
        with patch.object(settings_store, "_read_raw", counting):
            visible = [device.did for device in vm._get_visible_devices()]
        assert visible == ["d5", "d1"], visible
        assert len(reads) == 1, f"算一次可见设备读了 {len(reads)} 次设置"
    finally:
        settings_store.set_hide_offline_devices(False)
        settings_store.set_device_order([])
        vm.shutdown()


def test_a11y_periodic_scan_waits_for_assistive_technology():
    import inspect

    from app.ui import a11y

    scans = []
    fake = SimpleNamespace(scan=lambda: scans.append(1))
    with patch.object(a11y.QAccessible, "isActive", lambda: False):
        a11y.AccessibilityBridge._periodic_scan(fake)
    assert not scans, "没有辅助技术连接时仍每 800 毫秒遍历全部控件"
    with patch.object(a11y.QAccessible, "isActive", lambda: True):
        a11y.AccessibilityBridge._periodic_scan(fake)
    assert scans == [1]
    source = inspect.getsource(a11y.AccessibilityBridge.__init__)
    assert "self._timer.timeout.connect(self._periodic_scan)" in source


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"perf p2: {len(tests)} passed")
