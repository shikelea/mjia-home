# SPDX-License-Identifier: GPL-3.0-or-later
"""核心层 P2 修复的回归测试（离线、隔离数据目录，不发任何网络请求）。

覆盖：
C5 到点规则排队跨过分钟边界后仍执行，超出宽限才算错过；排队中不报错过；
C6 更新检查的后台线程不碰 Qt 对象，检查器先销毁时迟到的结果被丢弃；
C7 规范化 locale 后同步已建立会话的 UA 与 Cookie，UA 的随机标识跨启动不变。
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
isolate()

import json
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import shiboken6
from PySide6.QtCore import QCoreApplication, QObject

app = QCoreApplication([])

from app.core import schedule_store
from app.core.commands import DeviceCommandCoordinator
from app.core.schedule_coordinator import ScheduleCoordinator
from app.core.service import MijiaService, _normalize_api_locale
from app.core.update_checker import ReleaseInfo, UpdateChecker
from tests.fakes import FakeJobs


class Service:
    def __init__(self):
        self.calls = []

    def set_power_state(self, did, on):
        self.calls.append((did, on))


def make_coordinator(moment):
    service, jobs = Service(), FakeJobs()
    coordinator = ScheduleCoordinator(jobs, lambda: service, lambda _did: True,
                                      DeviceCommandCoordinator(), clock=lambda: moment[0])
    rule = {"id": "r1", "did": "d1", "time": "07:00", "action": "on",
            "enabled": True, "last_fired": ""}
    schedule_store.save([rule])
    coordinator.reload()
    return coordinator, service, jobs


# ---------- C5：定时任务跨分钟执行 ----------

def test_c5_queued_rule_runs_after_minute_boundary():
    moment = [datetime(2026, 12, 1, 7, 0, 50)]
    coordinator, service, jobs = make_coordinator(moment)
    fired = []
    coordinator.submit(coordinator.rules()[0], fired.append, fired.append)
    # 控制队列里前一个请求读超时，轮到这条规则时已经是 07:01:20
    moment[0] = datetime(2026, 12, 1, 7, 1, 20)
    jobs.drain()
    assert service.calls == [("d1", True)], "排队跨过分钟边界的规则被丢弃了"
    assert fired == [None]
    assert coordinator.rules()[0]["last_fired"] == "2026-12-01"
    coordinator.shutdown()


def test_c5_beyond_grace_is_missed_not_executed():
    moment = [datetime(2026, 12, 1, 7, 0, 50)]
    coordinator, service, jobs = make_coordinator(moment)
    coordinator.submit(coordinator.rules()[0], lambda _e: None, lambda _e: None)
    moment[0] = datetime(2026, 12, 1, 7, 4)
    jobs.drain()
    assert not service.calls, "超过宽限期的规则仍然执行了"
    result = coordinator.tick()
    assert [rule["id"] for rule in result.missed] == ["r1"]
    coordinator.shutdown()


def test_c5_submit_passes_deadline_to_executor():
    moment = [datetime(2026, 12, 1, 7, 0, 50)]
    coordinator, _service, jobs = make_coordinator(moment)
    seen = {}
    real_submit = jobs.submit

    def submit(fn, on_success=None, on_error=None, priority=1, *, deadline=None):
        seen["deadline"] = deadline
        return real_submit(fn, on_success, on_error, priority, deadline=deadline)

    jobs.submit = submit
    before = time.monotonic()
    coordinator.submit(coordinator.rules()[0], lambda _e: None, lambda _e: None)
    deadline = seen.get("deadline")
    assert deadline is not None, "提交时没有给执行器截止时间"
    # 07:00:50 入队，宽限到 07:03:00，还剩约 130 秒
    assert 125 <= deadline - before <= 135, deadline - before
    coordinator.shutdown()


def test_c5_tick_does_not_report_pending_rule_as_missed():
    moment = [datetime(2026, 12, 1, 7, 0, 50)]
    coordinator, service, jobs = make_coordinator(moment)
    failed = []
    coordinator.submit(coordinator.rules()[0], lambda _e: None, failed.append)
    moment[0] = datetime(2026, 12, 1, 7, 1, 10)
    assert coordinator.tick().missed == [], "还在队列里的规则被报成错过"
    # 执行器按截止时间取消：回调收到 TimeoutError（静默），之后才报错过
    coordinator._handles["r1"].cancel()
    jobs.drain()
    assert not service.calls and not failed and not coordinator.pending
    assert [rule["id"] for rule in coordinator.tick().missed] == ["r1"]
    coordinator.shutdown()


# ---------- C6：更新检查不在裸线程里碰 Qt 对象 ----------

def wait_until(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def join_update_threads():
    for thread in threading.enumerate():
        if thread.name == "mihome-update-check":
            thread.join(timeout=3)


def test_c6_result_arrives_on_main_thread():
    info = ReleaseInfo(tag="v9.9.9", url="https://example.invalid", name="v9.9.9")
    checker = UpdateChecker(fetch=lambda: info)
    got = []
    checker.check_finished.connect(
        lambda result, error: got.append((result, error, threading.current_thread())))
    checker.check()
    assert wait_until(lambda: got), "检查结果没有送达"
    result, error, thread = got[0]
    assert result is info and error is None
    assert thread is threading.main_thread(), f"信号在 {thread.name} 线程里发出"
    assert not checker._poll.isActive(), "结果送达后轮询定时器没有停"

    def broken():
        raise OSError("断网")

    checker._fetch = broken
    got.clear()
    checker.check()
    assert wait_until(lambda: got)
    assert got[0][0] is None and isinstance(got[0][1], OSError)
    shiboken6.delete(checker)


def test_c6_destroyed_checker_drops_late_result():
    release = threading.Event()
    info = ReleaseInfo(tag="v9.9.9", url="https://example.invalid", name="v9.9.9")

    def slow_fetch():
        release.wait(3)
        return info

    owner = QObject()
    checker = UpdateChecker(owner, fetch=slow_fetch)
    got = []
    checker.check_finished.connect(lambda *args: got.append(args))
    checker.check()
    # 关于页关闭：检查器随父对象销毁，请求仍在途
    shiboken6.delete(owner)
    assert not shiboken6.isValid(checker)
    release.set()
    join_update_threads()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    assert got == [], "已销毁的检查器仍收到了结果"


# ---------- C7：locale 规范化同步到已建立的会话 ----------

HEX40, HEX32 = "A1" * 20, "B2" * 16


def legacy_ua(country):
    return (f"Android-15-11.0.701-Xiaomi-23046RP50C-OS2.0.212.0.VMYCNXM-{HEX40}-{country}-"
            f"{HEX32}-{'C3' * 16}-SmartHome-MI_APP_STORE-{HEX40}|{'D4' * 20}|0123456789abcdef-64")


def write_fake_auth(folder: Path, ua: str) -> Path:
    path = folder / "auth.json"
    path.write_text(json.dumps({
        "ua": ua, "ssecurity": "x", "userId": "1", "cUserId": "c1",
        "serviceToken": "t1", "deviceId": "dev0000000000000", "pass_o": "0123456789abcdef",
    }), encoding="utf-8")
    return path


def test_c7_session_headers_follow_normalized_locale():
    with tempfile.TemporaryDirectory(prefix="mihome-auth-") as folder:
        auth_path = write_fake_auth(Path(folder), legacy_ua("China"))
        # Windows 的显示名 locale：上游构造时已经把它拼进会话请求头
        with patch("mijiaAPI.apis.locale.getlocale",
                   return_value=("Chinese (Simplified)_China", "936")):
            service = MijiaService(auth_path=auth_path)
        api = service._api
        assert api.locale == "zh_CN"
        assert api.auth_data["ua"] == legacy_ua("CN"), api.auth_data["ua"]
        headers = api.session.headers
        assert headers["User-Agent"] == legacy_ua("CN"), "会话里的 UA 仍是旧值"
        cookie = headers["Cookie"]
        assert "countryCode=CN;" in cookie, cookie
        assert cookie.endswith("locale=zh_CN"), cookie
        assert "Chinese" not in cookie and "China" not in cookie, cookie
        assert "serviceToken=t1;" in cookie, "改写 Cookie 时丢了其它字段"
        assert api.service_login_url.endswith("_locale=zh_CN"), api.service_login_url
        # 认证文件本身没有被改写
        assert json.loads(auth_path.read_text(encoding="utf-8"))["ua"] == legacy_ua("China")


def test_c7_user_agent_stays_stable():
    with tempfile.TemporaryDirectory(prefix="mihome-auth-") as folder:
        auth_path = write_fake_auth(Path(folder), legacy_ua("CN"))
        with patch("mijiaAPI.apis.locale.getlocale", return_value=("zh_CN", "UTF-8")):
            first = MijiaService(auth_path=auth_path)._api.auth_data["ua"]
            second = MijiaService(auth_path=auth_path)._api.auth_data["ua"]
        assert first == second == legacy_ua("CN"), "每次启动都换了一个新 UA"

    # 未登录：缺 ua 时按规范化后的语言生成一个，之后再规范化不会重新随机
    with tempfile.TemporaryDirectory(prefix="mihome-auth-") as folder:
        with patch("mijiaAPI.apis.locale.getlocale",
                   return_value=("English_United States", "1252")):
            service = MijiaService(auth_path=Path(folder) / "auth.json")
        api = service._api
        assert api.locale == "en_US"
        generated = api.auth_data["ua"]
        assert "-US-" in generated, generated
        _normalize_api_locale(api)
        assert api.auth_data["ua"] == generated, "再次规范化重新随机了 UA"
        assert not hasattr(api, "session")

    # 认不出格式的 UA 原样保留
    class Api:
        locale = "Chinese (Simplified)_China"
        auth_data = {"ua": "custom-agent/1.0"}

    api = Api()
    _normalize_api_locale(api)
    assert api.auth_data["ua"] == "custom-agent/1.0"


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"core p2: {len(tests)} passed")
