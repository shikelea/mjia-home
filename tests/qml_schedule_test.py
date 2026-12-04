# SPDX-License-Identifier: GPL-3.0-or-later
"""QML schedule integration: login starts scans, callbacks persist, quit stops."""

import os
from datetime import datetime
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

isolate()

from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

app = QGuiApplication([])

from app.core import cache, schedule_store
from app.core.models import DeviceInfo
from app.qmlbridge.app_vm import AppVM, STATE_LOADING, STATE_LOGGED_OUT, STATE_READY


from tests.fakes import FakeJobs


class FakeService:
    def __init__(self):
        self.calls = []
        self.fail = False

    def scene_list(self):
        return []

    def set_power_state(self, did, state):
        self.calls.append((did, state))
        if self.fail:
            raise RuntimeError("模拟设备拒绝")


moment = datetime.now()


class Clock:
    @staticmethod
    def now():
        return moment


def rule(rule_id, *, did="d1", action="on", enabled=True):
    return {
        "id": rule_id,
        "did": did,
        "time": moment.strftime("%H:%M"),
        "action": action,
        "enabled": enabled,
        "last_fired": "",
    }


def wait_for_task(jobs):
    for _ in range(100):
        QTest.qWait(10)
        if jobs.tasks:
            return
    raise AssertionError("登录后的 QML 定时扫描没有提交任务")


cache.save([DeviceInfo("d1", "测试灯", "", "家", "客厅", True)], {"d1": False}, {})
schedule_store.save([
    rule("due"), rule("disabled", enabled=False), rule("removed", did="d404"),
])
jobs = FakeJobs()
service = FakeService()
vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
vm._schedule_timer.setInterval(10)
vm._set_state(STATE_LOGGED_OUT, "未登录")
assert not vm._schedule_timer.isActive(), "未登录时不应扫描定时任务"

with patch("app.core.scheduler.datetime", Clock):
    vm._after_login_check(True)
    assert vm.loginState == STATE_READY, "缓存加载未进入就绪状态"
    jobs.drain()  # Startup scene metadata; no real network jobs.

    # Exercise the actual QTimer connection, including pending/daily deduplication.
    wait_for_task(jobs)
    QTest.qWait(35)
    assert len(jobs.tasks) == 1, "在途任务重复提交，或停用/已移除设备仍执行"
    jobs.drain()
    assert service.calls == [("d1", True)], service.calls
    assert vm.device("d1").power_known is True, "定时成功后未更新 QML 设备状态"
    today = moment.strftime("%Y-%m-%d")
    persisted = {item["id"]: item for item in schedule_store.load()}
    assert persisted["due"]["last_fired"] == today
    assert persisted["disabled"]["last_fired"] == ""
    assert persisted["removed"]["last_fired"] == ""
    QTest.qWait(35)
    assert jobs.tasks == [], "已成功执行的规则在同一天重复触发"

    # Failure clears the in-flight guard without persisting success; retry works.
    schedule_store.save([rule("retry", action="off")])
    vm._notify_schedules()
    service.fail = True
    wait_for_task(jobs)
    jobs.drain()
    vm._schedule_timer.stop()
    assert vm._schedule_pending == set(), "定时失败后在途标记未清除"
    assert schedule_store.load()[0]["last_fired"] == ""
    assert vm.device("d1").power_known is True, "失败的定时修改了设备状态"
    service.fail = False
    vm._schedule_timer.start()
    wait_for_task(jobs)
    jobs.drain()
    assert vm.device("d1").power_known is False
    assert schedule_store.load()[0]["last_fired"] == today

    # Loading/error surfaces must not dispatch using an unverified device list.
    schedule_store.save([rule("later")])
    vm._notify_schedules()
    vm._set_state(STATE_LOADING, "加载中")
    QTest.qWait(35)
    assert jobs.tasks == [], "设备列表未就绪时仍执行了定时任务"
    vm._set_state(STATE_READY, "")
    wait_for_task(jobs)
    jobs.drain()

    schedule_store.save([rule("after-quit", action="off")])
    vm._notify_schedules()
    vm.shutdown()
    QTest.qWait(35)
    assert jobs.tasks == [], "shutdown 后定时器仍提交任务"

print("QML SCHEDULE PASS: timer startup, daily deduplication, retry and shutdown")
