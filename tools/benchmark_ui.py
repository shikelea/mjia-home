"""Measure the production QML window with isolated, synthetic account data."""

import argparse
import cProfile
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import pstats
import statistics
import sys
import time


def memory_mib():
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "peak_working", "working", "peak_paged", "paged", "peak_nonpaged",
                "nonpaged", "pagefile", "peak_pagefile", "private")]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"working_mib": round(counters.working / 1024**2, 1),
            "private_mib": round(counters.private / 1024**2, 1)}


def run(report_path, *, seconds=4, device_count=100, rule_count=20):
    if (os.environ.get("MIHOME_OFFLINE") != "1" or not os.environ.get("MIHOME_DATA_DIR")
            or not os.environ.get("MIHOME_AUTH_PATH")):
        raise RuntimeError("UI benchmark requires isolated offline data/auth directories")
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
    os.environ["QSG_RENDER_LOOP"] = "basic"
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtGui import QFont
    from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
    from PySide6.QtQuick import QQuickItem, QQuickWindow, QSGRendererInterface
    from PySide6.QtWidgets import QApplication

    from app import resource_path
    from app.core import orchestration_store, settings_store
    from app.core.models import DeviceInfo, SceneInfo
    from app.qmlbridge.app_vm import AppVM, STATE_READY
    from app.qmlbridge.asset_catalog import AssetCatalog
    from app.qmlbridge.board_controller import BoardController
    from app.qmlbridge.device_vm import DeviceVM
    from app.qmlbridge.floor_plan_controller import FloorPlanController
    from app.qmlbridge.orchestration_controller import OrchestrationController
    from app.qmlbridge.scene_geometry import register_scene_types
    from app.qmlbridge.theme import ThemeBridge

    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    application = QApplication([])
    application.setFont(QFont("Microsoft YaHei UI", 9))
    application.setQuitOnLastWindowClosed(False)
    settings_store.set_minimize_to_tray(False)
    vm = AppVM(service=object())
    vm._current_home = "home:benchmark"
    vm._homes = [{"key": vm._current_home, "homeId": "benchmark", "name": "性能测试家庭"}]
    vm._devices = [DeviceVM(DeviceInfo(str(index), f"测试设备 {index}", "test.light",
        "性能测试家庭", "测试房间", True, home_id="benchmark", room_id="room"),
        bool(index % 2), parent=vm, commands=vm._commands) for index in range(device_count)]
    vm._by_did = {device.did: device for device in vm._devices}
    vm._scenes = [SceneInfo("scene", "测试场景", "benchmark", "性能测试家庭")]
    vm._set_state(STATE_READY, "")
    orchestration_store.save([{
        "id": f"rule-{index}", "enabled": True, "process_name": f"benchmark-{index}.exe",
        "action_type": "scene", "home_id": "benchmark", "scene_id": "scene",
    } for index in range(rule_count)])
    automation = OrchestrationController(vm, vm)
    register_scene_types()
    engine = QQmlApplicationEngine()
    theme = ThemeBridge()
    board = BoardController(engine, vm, engine)
    floor = FloorPlanController(parent=engine)
    assets = AssetCatalog(engine)
    for name, value in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                        ("Automation", automation), ("BoardController", board),
                        ("FloorPlanStore", floor), ("SceneAssets", assets)):
        engine.rootContext().setContextProperty(name, value)
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    engine.load(QUrl.fromLocalFile(str(resource_path("app/qml/app/main.qml"))))
    if not engine.rootObjects():
        raise RuntimeError("\n".join(warnings))
    window = engine.rootObjects()[0]
    frames = [0]
    deliveries = [0]
    window.frameSwapped.connect(lambda: frames.__setitem__(0, frames[0] + 1))
    for jobs in (vm._jobs, vm._web_jobs):
        jobs._timer.timeout.connect(lambda: deliveries.__setitem__(0, deliveries[0] + 1))

    def wait(duration):
        loop = QEventLoop()
        QTimer.singleShot(round(duration * 1000), loop.quit)
        loop.exec()

    results = []

    def sample(name, page=None, *, hidden=False, scene_quality=None):
        if page is not None:
            window.setProperty("currentPage", page)
        window.setVisible(not hidden)
        wait(2)
        if scene_quality is not None:
            vm.set_scene_quality(scene_quality)
            wait(2)
        frame_start, delivery_start = frames[0], deliveries[0]
        start, cpu_start = time.perf_counter(), time.process_time()
        profile = cProfile.Profile()
        profile.enable()
        wait(seconds)
        profile.disable()
        elapsed, cpu = time.perf_counter() - start, time.process_time() - cpu_start
        stats = pstats.Stats(profile)
        hotspots = sorted(((key, value) for key, value in stats.stats.items()
                           if "/app/" in key[0].replace("\\", "/")),
                          key=lambda item: item[1][2], reverse=True)[:8]
        results.append({"scenario": name, "seconds": round(elapsed, 2),
                        "cpu_core_percent": round(cpu / elapsed * 100, 2),
                        "cpu_total_percent": round(cpu / elapsed / (os.cpu_count() or 1) * 100, 2),
                        "frames": frames[0] - frame_start,
                        "result_timer_callbacks": deliveries[0] - delivery_start,
                        **memory_mib(), "python_hotspots": [
                            {"file": Path(key[0]).name, "function": key[2],
                             "calls": value[1], "self_ms": round(value[2] * 1000, 2)}
                            for key, value in hotspots]})
        print(json.dumps(results[-1], ensure_ascii=False), flush=True)

    try:
        sample("home", "home")
        sample("automation", "automation")
        page = window.findChild(QQuickItem, "automationPage")
        expression = QQmlExpression(engine.contextForObject(page), page, "")
        moves = []
        for index in range(80):
            expression.setExpression(f"moveNode('rule-0-trigger', {64 + index % 40 * 3}, 64)")
            started = time.perf_counter()
            expression.evaluate()
            application.processEvents()
            moves.append((time.perf_counter() - started) * 1000)
            wait(.016)
        results.append({"scenario": "automation_drag", "samples": len(moves),
                        "median_ms": round(statistics.median(moves), 2),
                        "p95_ms": round(sorted(moves)[int(len(moves) * .95)], 2),
                        "max_ms": round(max(moves), 2)})
        sample("3d_medium", "3d", scene_quality="medium")
        sample("3d_low", scene_quality="low")
        sample("home_after_3d", "home")
        sample("tray_hidden", hidden=True)
        report = {"frozen": bool(getattr(sys, "frozen", False)), "devices": device_count,
                  "rules": rule_count, "logical_cpus": os.cpu_count(),
                  "measurements": results, "qml_warnings": warnings}
        Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        automation.shutdown()
        board.shutdown()
        vm.shutdown()
        window.close()
        engine.deleteLater()
        application.processEvents()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=4)
    args = parser.parse_args()
    from tools.verify_executable import smoke_environment
    args.report = args.report.resolve()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    os.environ.update(smoke_environment(os.environ, args.report.with_suffix("")))
    return run(args.report, seconds=args.seconds)


if __name__ == "__main__":
    raise SystemExit(main())
