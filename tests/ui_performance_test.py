"""Regress idle wakeups, async process scans and QML-only startup imports."""

import os
import gc
import threading
import time
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate
isolate()

from PySide6.QtCore import QEventLoop, QThread, QTimer
from PySide6.QtWidgets import QApplication

from app.core import orchestration_store
from app.core.jobs import JobExecutor
from app.core.models import SceneInfo
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.orchestration_controller import OrchestrationController
from app.ui.theme_service import ThemeController, apply_theme
from tests.fakes import FakeJobs

application = QApplication([])


def wait(duration):
    loop = QEventLoop()
    QTimer.singleShot(round(duration * 1000), loop.quit)
    loop.exec()


def until(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        wait(.01)
    assert predicate(), "timed out waiting for a queued result"


def shutdown_controller(controller, vm):
    controller.shutdown()
    if isinstance(controller._scan_jobs, JobExecutor):
        controller._scan_jobs.shutdown(wait=1)
        assert not controller._scan_jobs._thread.is_alive()
    vm.shutdown()
    application.processEvents()


def check_executor_idle_and_concurrent_submissions():
    executor = JobExecutor()
    wakeups, seen = [], []
    executor._timer.timeout.connect(lambda: wakeups.append(True))
    wait(.12)
    assert not wakeups and not executor._timer.isActive()
    main_thread = QThread.currentThread()

    def receive(value):
        assert QThread.currentThread() == main_thread
        seen.append(value)

    for cycle in range(3):
        producer = threading.Thread(target=lambda: [executor.submit(
            lambda value=index: value, on_success=receive) for index in range(160)])
        producer.start()
        until(lambda: len(seen) == (cycle + 1) * 160)
        producer.join(1)
        until(lambda: not executor._timer.isActive())
        assert seen[cycle * 160:] == list(range(160))
        last_count = len(wakeups)
        wait(.08)
        assert len(wakeups) == last_count, "empty result queue still wakes the GUI"
    executor.shutdown(wait=1)
    assert executor.submit(lambda: None).cancelled


def check_process_scan_is_off_thread_and_coalesced():
    orchestration_store.save([])
    vm = AppVM(service=object(), jobs=FakeJobs(), web_jobs=FakeJobs())
    vm._set_state(STATE_READY, "")
    calls, scan_threads = [], []
    entered, release = threading.Event(), threading.Event()

    def scan():
        calls.append(True)
        scan_threads.append(threading.current_thread())
        entered.set()
        release.wait(2)
        return ["editor.exe"]

    controller = OrchestrationController(vm, process_scanner=scan)
    assert not calls and not controller._timer.isActive()
    controller.set_editor_visible(True)
    assert entered.wait(1)
    ticks = []
    heartbeat = QTimer()
    heartbeat.setInterval(10)
    heartbeat.timeout.connect(lambda: ticks.append(True))
    heartbeat.start()
    for _ in range(10):
        controller.scan_processes()
    wait(.08)
    assert len(ticks) >= 3 and len(calls) == 1
    assert scan_threads == [controller._scan_jobs._thread]
    release.set()
    until(lambda: not controller._scan_in_flight)
    assert controller.processes[0]["key"] == "editor.exe"
    controller.set_editor_visible(False)
    assert not controller._timer.isActive()
    heartbeat.stop()
    shutdown_controller(controller, vm)


def check_rules_continue_while_editor_hidden():
    orchestration_store.save([{"id": "rule", "enabled": True, "process_name": "editor.exe",
                               "action_type": "scene", "scene_id": "scene",
                               "home_id": "home", "scene_name": "test", "revision": "v1"}])

    class Service:
        def run_scene(self, scene):
            calls.append(scene.scene_id)

    calls, process_names = [], []
    jobs = FakeJobs()
    vm = AppVM(service=Service(), jobs=jobs, web_jobs=FakeJobs())
    vm._set_state(STATE_READY, "")
    vm._current_home = "home:home"
    vm._homes = [{"key": vm._current_home, "homeId": "home"}]
    vm._scenes = [SceneInfo("scene", "test", "home")]
    controller = OrchestrationController(vm, process_scanner=lambda: list(process_names),
                                         scan_jobs=FakeJobs())
    assert controller._timer.isActive()
    controller._scan_jobs.drain()
    controller.set_editor_visible(True)
    controller._scan_jobs.drain()
    controller.set_editor_visible(False)
    assert controller._timer.isActive()
    process_names.append("editor.exe")
    with patch.object(controller, "_fire_rule", side_effect=lambda rule: calls.append(rule["id"])):
        controller._poll_processes()
        controller._scan_jobs.drain()
        assert calls == ["rule"]
    controller._rules[0]["enabled"] = False
    controller._sync_monitoring()
    assert not controller._timer.isActive()
    process_names.clear()
    controller._read_processes(detect=False)
    controller._scan_jobs.drain()
    process_names.append("editor.exe")
    with patch.object(controller, "_fire_rule", side_effect=lambda rule: calls.append(rule["id"])):
        controller._read_processes(detect=True)
        controller._scan_jobs.drain()
        assert calls == ["rule"], "disabled rules should not respond to new processes"
    shutdown_controller(controller, vm)
    orchestration_store.save([])


def check_qml_theme_skips_widgets_only_dependency():
    import sys

    apply_theme("dark", use_siui=False)
    bridge = ThemeController(use_siui=False)
    bridge.set_mode("light")
    bridge.set_mode("dark")
    assert "app.siui" not in sys.modules


for name, check in (("executor", check_executor_idle_and_concurrent_submissions),
                    ("scanner", check_process_scan_is_off_thread_and_coalesced),
                    ("rules", check_rules_continue_while_editor_hidden),
                    ("theme", check_qml_theme_skips_widgets_only_dependency)):
    if os.environ.get("MIHOME_PERF_ONLY") not in (None, "", name):
        continue
    check()
    application.processEvents()
    gc.collect()
print("UI PERFORMANCE PASS: zero idle executor timers, responsive async process monitoring, rules persist without UI")
