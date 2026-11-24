# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""QML 前端的应用级视图模型：登录、设备列表、轮询、开关控制。

镜像 MainWindow 的状态机，但只保留「数据与业务规则」，不含任何 widget：
  start() → login_status → 缓存命中则直接渲染，否则 list_devices
  3s 定时轮询开关状态（带 generation 防竞态）
  5min 定时拉温湿度读数
  图标增量下载（走 web_jobs，不占控制队列）

QML 侧通过 context property "App" 访问。
"""

from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from app.core import cache as device_cache
from app.core import icon_store, name_override_store, schedule_store, settings_store
from app.core.jobs import PRIORITY_CONTROL, PRIORITY_IDLE, JobExecutor
from app.core.models import DeviceInfo, SceneInfo
from app.core.scheduler import Scheduler
from app.core.service import MijiaService
from app.qmlbridge.detail_vm import DeviceDetailVM
from app.qmlbridge.device_vm import DeviceVM

logger = logging.getLogger(__name__)

_POLL_INTERVAL_MS = 3_000
_METRICS_INTERVAL_MS = 5 * 60 * 1000

# 登录态
STATE_CHECKING = "checking"
STATE_LOGGED_OUT = "logged_out"
STATE_LOADING = "loading"
STATE_READY = "ready"
STATE_ERROR = "error"


class AppVM(QObject):
    """整个 QML 前端的根视图模型。"""

    # ---- 状态 ----
    loginStateChanged = Signal()
    statusChanged = Signal()
    devicesChanged = Signal()
    roomsChanged = Signal()
    currentRoomChanged = Signal()
    busyChanged = Signal()
    toastRequested = Signal(str, str)  # (message, kind: info|warn|error)
    loginRequired = Signal()
    detailOpened = Signal(str)
    detailClosed = Signal()
    renameRequested = Signal(str)
    scenesChanged = Signal()

    def _get_scenes(self) -> list:
        return [{"scene_id": s.scene_id, "name": s.name, "home_name": s.home_name}
                for s in self._scenes]

    scenes = Property("QVariantList", _get_scenes, notify=scenesChanged)

    @Slot(str, result=bool)
    def scene_running(self, scene_id: str) -> bool:
        return scene_id in self._running_scenes

    @Slot()
    def load_scenes(self) -> None:
        """拉取手动场景列表；失败保留旧缓存（与 main_window._load_scenes 一致）。"""
        if self._loading_scenes:
            return
        self._loading_scenes = True
        self._jobs.submit(
            self._service.scene_list,
            on_success=self._on_scenes_loaded,
            on_error=self._on_scenes_failed,
        )

    def _on_scenes_loaded(self, scenes: list[SceneInfo]) -> None:
        self._loading_scenes = False
        self._scenes = scenes
        self.scenesChanged.emit()

    def _on_scenes_failed(self, error: Exception) -> None:
        self._loading_scenes = False
        logger.warning("拉取场景列表失败: %s", error)

    @Slot(str)
    def run_scene(self, scene_id: str) -> None:
        scene = next((s for s in self._scenes if s.scene_id == scene_id), None)
        if scene is None or scene_id in self._running_scenes:
            return
        self._running_scenes.add(scene_id)
        self.scenesChanged.emit()

        def _done(_r) -> None:
            self._running_scenes.discard(scene_id)
            self.scenesChanged.emit()
            self.toastRequested.emit(f"已执行「{scene.name}」", "info")

        def _fail(e: Exception) -> None:
            self._running_scenes.discard(scene_id)
            self.scenesChanged.emit()
            self.toastRequested.emit(f"执行「{scene.name}」失败：{e}", "error")

        self._jobs.submit(
            lambda: self._service.run_scene(scene),
            on_success=_done,
            on_error=_fail,
            priority=PRIORITY_CONTROL,
        )

    def __init__(self, service: MijiaService | None = None,
                 jobs: JobExecutor | None = None,
                 web_jobs: JobExecutor | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._service = service or MijiaService()
        self._jobs = jobs or JobExecutor(self)
        self._web_jobs = web_jobs or JobExecutor(self)

        self._state = STATE_CHECKING
        self._status = ""
        self._devices: list[DeviceVM] = []
        self._by_did: dict[str, DeviceVM] = {}
        self._rooms: list[str] = []
        self._current_room = ""
        self._metrics: dict[str, str] = {}
        # 手动场景（右侧按钮列）：did 不适用，直接存 SceneInfo
        self._scenes: list[SceneInfo] = []
        self._loading_scenes = False
        self._running_scenes: set[str] = set()
        # 定时开关规则：Scheduler 只做判定，执行与落盘在这里（镜像 main_window）
        self._scheduler = Scheduler(schedule_store.load())
        self._schedule_pending: set[str] = set()
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(10_000)
        self._schedule_timer.timeout.connect(self._on_schedule_tick)
        self._poll_in_flight = False
        self._loading_devices = False
        # 已探测过开关能力的 did：避免对「确认无开关」的设备反复发请求
        self._probed: set[str] = set()
        # 设备详情面板的 VM（共用同一个 jobs 队列）
        self._detail = DeviceDetailVM(self._service, self._jobs, self)
        # ThemeController 由 qml_app 注入（主题切换编排者）；None 时
        # set_theme_mode 只写设置不应用（测试场景）
        self._theme_controller = None

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        self._metrics_timer = QTimer(self)
        self._metrics_timer.setInterval(_METRICS_INTERVAL_MS)
        self._metrics_timer.timeout.connect(self._refresh_metrics)

    # ---- QML 可绑定属性 ----

    def _get_state(self) -> str:
        return self._state

    loginState = Property(str, _get_state, notify=loginStateChanged)

    def _get_logged_in(self) -> bool:
        return self._state not in (STATE_CHECKING, STATE_LOGGED_OUT)

    loggedIn = Property(bool, _get_logged_in, notify=loginStateChanged)

    def _get_status(self) -> str:
        return self._status

    status = Property(str, _get_status, notify=statusChanged)

    def _get_devices(self) -> list:
        return self._devices

    devices = Property("QVariantList", _get_devices, notify=devicesChanged)

    def _get_visible_devices(self) -> list:
        """当前房间 + 设置过滤 + 排序后的设备列表；GridView 直接绑这个。

        镜像 MainWindow._visible_devices / _ordered_devices：
          - 房间筛选（空 = 全部）
          - 「隐藏离线设备」「隐藏无功能设备」两个设置项
          - 在线优先为第一级；手动拖拽顺序只调同组内先后，设备掉线自动沉底
        """
        hide_offline = settings_store.get_hide_offline_devices()
        hide_no_func = settings_store.get_hide_no_func_devices()
        out = []
        for vm in self._devices:
            if self._current_room and vm.room != self._current_room:
                continue
            if hide_offline and not vm.online:
                continue
            if hide_no_func and not self._device_has_functions(vm):
                continue
            out.append(vm)
        saved = settings_store.get_device_order()
        rank = {did: i for i, did in enumerate(saved)}
        unknown = len(rank)
        return sorted(
            out,
            key=lambda vm: (0 if vm.online else 1, rank.get(vm.did, unknown), vm.name),
        )

    visibleDevices = Property("QVariantList", _get_visible_devices,
                              notify=devicesChanged)

    def _device_has_functions(self, vm: DeviceVM) -> bool:
        """None（spec 未拉取）视为有——等首轮轮询证实后再隐藏。"""
        state = self._service.spec_has_published_functions(vm.info.spec_type)
        return state is not False

    def _get_rooms(self) -> list:
        return self._rooms

    rooms = Property("QStringList", _get_rooms, notify=roomsChanged)

    def _get_current_room(self) -> str:
        return self._current_room

    currentRoom = Property(str, _get_current_room, notify=currentRoomChanged)

    def _get_device_count(self) -> int:
        return len(self._devices)

    deviceCount = Property(int, _get_device_count, notify=devicesChanged)

    def _get_on_count(self) -> int:
        return sum(1 for d in self._devices if d.power_known is True)

    onCount = Property(int, _get_on_count, notify=devicesChanged)

    # ---- 生命周期 ----

    @Slot()
    def start(self) -> None:
        """入口：校验登录态。未登录时发 loginRequired，由 QML 弹扫码窗。"""
        self._set_state(STATE_CHECKING, "正在检查登录状态…")
        self._jobs.submit(
            self._service.login_status,
            on_success=self._after_login_check,
            on_error=lambda exc: (
                logger.warning("登录状态检查失败: %s", exc),
                self._after_login_check(False),
            ),
        )

    def _after_login_check(self, logged_in: bool) -> None:
        if logged_in:
            self._startup_load()
            return
        self._set_state(STATE_LOGGED_OUT, "未登录")
        # 不能在 JobExecutor 回调栈上直接开模态窗（见 MainWindow._after_login_check）
        QTimer.singleShot(0, self, self.loginRequired.emit)

    def _startup_load(self) -> None:
        self._poll_timer.start()
        self._metrics_timer.start()
        cached = device_cache.load()
        if cached is None:
            self.load_devices()
            return
        devices, known_power, metrics = cached
        self._metrics.update(metrics)
        self._apply_devices(devices, known_power)
        self._set_state(STATE_READY, "已从本地缓存加载")

    @Slot()
    def load_devices(self) -> None:
        if self._loading_devices:
            return
        self._loading_devices = True
        self._set_state(STATE_LOADING, "正在获取设备列表…")
        self._jobs.submit(
            self._service.list_devices,
            on_success=self._on_devices_loaded,
            on_error=self._on_load_error,
        )

    def _on_devices_loaded(self, devices: list[DeviceInfo]) -> None:
        self._loading_devices = False
        self._apply_devices(devices, {})
        device_cache.save(devices, self._known_power_snapshot(), self._metrics)
        self._set_state(STATE_READY, "")
        self.toastRequested.emit(f"已同步 {len(devices)} 台设备", "info")

    def _on_load_error(self, error: Exception) -> None:
        self._loading_devices = False
        if self._devices:
            # 已有缓存渲染，拉取失败不清空界面
            self._set_state(STATE_READY, "")
            self.toastRequested.emit(f"刷新失败：{error}", "warn")
            return
        self._set_state(STATE_ERROR, str(error))

    def _apply_devices(self, devices: list[DeviceInfo],
                       known_power: dict[str, bool | None]) -> None:
        """把 DeviceInfo 列表落到 VM 列表；尽量复用已有 VM 避免 QML 重建。"""
        existing = self._by_did
        new_list: list[DeviceVM] = []
        seen: set[str] = set()
        for info in devices:
            seen.add(info.did)
            vm = existing.get(info.did)
            if vm is None:
                vm = DeviceVM(info, known_power.get(info.did),
                              self._metrics.get(info.did, ""), self)
            else:
                vm._info = info
                if info.did in known_power:
                    vm.set_power(known_power[info.did])
                vm.set_online(info.online)
                vm.nameChanged.emit()
                vm.roomChanged.emit()
                vm.homeChanged.emit()
            new_list.append(vm)
        # 被移除的设备：解除父子关系，让 QML 释放
        for did, vm in existing.items():
            if did not in seen:
                vm.setParent(None)
        self._devices = new_list
        self._by_did = {vm.did: vm for vm in new_list}
        self._rebuild_rooms()
        self.devicesChanged.emit()
        self._refresh_power_states(force=False)
        self._refresh_metrics()
        self._load_card_icons()
        self.load_scenes()

    def _rebuild_rooms(self) -> None:
        rooms = sorted({vm.room for vm in self._devices if vm.room},
                       key=lambda r: (r == "未知", r))
        self._rooms = rooms
        # 空串 = 「全部」，永远合法；只有当用户选的房间消失时才退回全部
        if self._current_room and self._current_room not in rooms:
            self._current_room = ""
        self.roomsChanged.emit()
        self.currentRoomChanged.emit()

    # ---- 定时开关规则 ----

    def _on_schedule_tick(self) -> None:
        """每 10s 判定一次：执行到点规则 + 播报今天错过的（不补执行）。"""
        result = self._scheduler.tick()
        for rule in result.missed:
            logger.info("定时任务已错过（不补执行）: %s %s",
                        self._device_name(rule["did"]), rule["time"])
        if result.missed:
            names = "、".join(self._device_name(r["did"]) for r in result.missed[:3])
            more = "" if len(result.missed) <= 3 else f" 等 {len(result.missed)} 条"
            self.toastRequested.emit(
                f"今天已错过定时：{names}{more}（错过的时刻不补执行）", "warn")
        for rule in result.due:
            self._run_schedule_rule(rule)

    def _device_name(self, did: str) -> str:
        vm = self._by_did.get(did)
        return vm.name if vm is not None else did[-6:]

    def _run_schedule_rule(self, rule: dict) -> None:
        rule_id = str(rule.get("id", ""))
        if rule_id in self._schedule_pending:
            return
        did = rule["did"]
        vm = self._by_did.get(did)
        if self._devices and vm is None:
            # 设备已移除：规则保留但不执行，不 mark_fired
            logger.info("定时规则指向的设备已不存在，跳过: %s", did)
            return
        self._schedule_pending.add(rule_id)
        turn_on = rule["action"] == "on"
        name = self._device_name(did)
        today = datetime.now().strftime("%Y-%m-%d")

        def _on_success(_r=None, rid=rule_id, d=did, on=turn_on,
                        rname=name, at=rule["time"]):
            self._schedule_pending.discard(rid)
            schedule_store.mark_fired(rid, today)
            self._scheduler.mark_fired(rid)
            target = self._by_did.get(d)
            if target is not None:
                target.set_power(on)
                self.devicesChanged.emit()
            self.toastRequested.emit(
                f"已按定时{'打开' if on else '关闭'}「{rname}」（{at}）", "info")

        def _on_error(error, rid=rule_id, rname=name, at=rule["time"]):
            self._schedule_pending.discard(rid)
            logger.warning("定时任务执行失败 %s %s: %s", rname, at, error)
            self.toastRequested.emit(
                f"定时执行失败「{rname}」（{at}）：{error}", "error")

        self._jobs.submit(
            lambda d=did, on=turn_on: self._service.set_power_state(d, on),
            on_success=_on_success,
            on_error=_on_error,
            priority=PRIORITY_CONTROL,
        )

    # ---- 定时规则 CRUD ----
    # QML 的 Repeater 绑定 Slot 调用只会求值一次、不响应变更
    # （列表永远空白就是这么来的），所以列表走 Property + Signal。

    schedulesChanged = Signal()

    def _get_schedules(self) -> list:
        out = []
        for r in schedule_store.load():
            vm = self._by_did.get(r["did"])
            out.append({
                "id": r["id"], "did": r["did"],
                "device": self._device_name(r["did"]),
                "time": r["time"], "action": r["action"],
                "enabled": r["enabled"],
                "deviceMissing": bool(self._devices) and vm is None,
            })
        return out

    schedules = Property("QVariantList", _get_schedules, notify=schedulesChanged)

    def _notify_schedules(self) -> None:
        self._scheduler.set_rules(schedule_store.load())
        self.schedulesChanged.emit()

    @Slot(str, str, str, result=bool)
    def add_schedule(self, did: str, time: str, action: str) -> bool:
        rule = schedule_store.add(did, time, action)
        if rule is None:
            return False
        self._notify_schedules()
        return True

    @Slot(str)
    def remove_schedule(self, rule_id: str) -> None:
        schedule_store.remove(rule_id)
        self._notify_schedules()

    @Slot(str, bool)
    def set_schedule_enabled(self, rule_id: str, enabled: bool) -> None:
        schedule_store.set_enabled(rule_id, enabled)
        self._notify_schedules()

    @Slot(str, result=str)
    def normalize_time(self, value: str) -> str:
        """时刻校验 + 规范化为 HH:MM；非法返回空串（QML 侧据此置红）。"""
        norm = schedule_store.normalize_time(value)
        return norm or ""

    # ---- 设置（低频读写，直接调 store，不走任务队列）----

    settingsChanged = Signal()

    def _get_theme_mode(self) -> str:
        return settings_store.get_theme_mode()

    themeMode = Property(str, _get_theme_mode, notify=settingsChanged)

    def _get_hide_offline(self) -> bool:
        return settings_store.get_hide_offline_devices()

    hideOffline = Property(bool, _get_hide_offline, notify=settingsChanged)

    def _get_hide_no_func(self) -> bool:
        return settings_store.get_hide_no_func_devices()

    hideNoFunc = Property(bool, _get_hide_no_func, notify=settingsChanged)

    def _get_minimize_to_tray(self) -> bool:
        return settings_store.get_minimize_to_tray()

    minimizeToTray = Property(bool, _get_minimize_to_tray, notify=settingsChanged)

    def _get_start_minimized(self) -> bool:
        return settings_store.get_start_minimized()

    startMinimized = Property(bool, _get_start_minimized, notify=settingsChanged)

    def _get_check_update(self) -> bool:
        return settings_store.get_check_update_enabled()

    checkUpdate = Property(bool, _get_check_update, notify=settingsChanged)

    def _get_voice_fab(self) -> bool:
        return settings_store.get_voice_fab_enabled()

    voiceFab = Property(bool, _get_voice_fab, notify=settingsChanged)

    def set_theme_controller(self, controller) -> None:
        """由 qml_app 注入 ThemeController（主题切换的编排者）。"""
        self._theme_controller = controller

    @Slot(str)
    def set_theme_mode(self, mode: str) -> None:
        """切主题模式：写设置 → ThemeController 应用 → ThemeBridge 广播。"""
        if self._theme_controller is not None:
            self._theme_controller.set_mode(mode)
        else:
            settings_store.set_theme_mode(mode)
        self.settingsChanged.emit()

    @Slot(str)
    def set_accent(self, color: str) -> None:
        """换主题色（#rrggbb；空串 = 默认米家绿）。"""
        if self._theme_controller is not None:
            self._theme_controller.set_mode(settings_store.get_theme_mode(), color)
        else:
            settings_store.set_theme_accent(color)
        self.settingsChanged.emit()

    @Slot(bool)
    def set_hide_offline(self, value: bool) -> None:
        settings_store.set_hide_offline_devices(value)
        self.settingsChanged.emit()
        # 过滤规则变了，网格立即重算
        self.devicesChanged.emit()

    @Slot(bool)
    def set_hide_no_func(self, value: bool) -> None:
        settings_store.set_hide_no_func_devices(value)
        self.settingsChanged.emit()
        self.devicesChanged.emit()

    @Slot(bool)
    def set_minimize_to_tray(self, value: bool) -> None:
        settings_store.set_minimize_to_tray(value)

    @Slot(bool)
    def set_start_minimized(self, value: bool) -> None:
        settings_store.set_start_minimized(value)

    @Slot(bool)
    def set_check_update(self, value: bool) -> None:
        settings_store.set_check_update_enabled(value)

    @Slot(bool)
    def set_voice_fab(self, value: bool) -> None:
        settings_store.set_voice_fab_enabled(value)

    # ---- 房间筛选 ----

    @Slot(str)
    def select_room(self, room: str) -> None:
        if room == self._current_room:
            return
        self._current_room = room
        self.currentRoomChanged.emit()
        # 切房间 = 可见列表变，GridView 的 model 绑定要重算
        self.devicesChanged.emit()

    @Slot(str, result=str)
    def normalize_time(self, value: str) -> str:
        """时刻校验 + 规范化为 HH:MM；非法返回空串（QML 侧据此置红）。"""
        norm = schedule_store.normalize_time(value)
        return norm or ""

    @Slot(str, result="QVariant")
    def device(self, did: str) -> DeviceVM | None:
        return self._by_did.get(did)

    @property
    def detail_vm(self) -> DeviceDetailVM:
        """详情 VM 实例。由 qml_app 作为 context property "Detail" 注入，
        不走 Property：PySide6 对 QObject 类型 Property 的转换不稳定。"""
        return self._detail

    @Slot(str)
    def open_device(self, did: str) -> None:
        """打开设备详情面板（QML 侧的抽屉由此控制显示）。"""
        self._detail.open(did)
        self.detailOpened.emit(did)

    # ---- 改名（镜像 main_window._on_device_name_changed 的数据流）----

    @Slot(str, result="QVariant")
    def rename_info(self, did: str) -> dict:
        """给改名对话框的初始数据：当前名 / 云端名。"""
        vm = self._by_did.get(did)
        if vm is None:
            return {}
        from app.core import name_override_store

        custom = name_override_store.get(did)
        return {
            "did": did,
            "current": vm.name,
            "cloud": vm.cloud_name,
            "custom": custom or "",
        }

    @Slot(str, str)
    def rename_device(self, did: str, name: str) -> None:
        """保存自定义名称；空串 = 恢复云端默认。只写本地，不回写云端。"""
        from app.core import name_override_store

        vm = self._by_did.get(did)
        if vm is None:
            return
        name_override_store.set_name(did, name)
        clean = name.strip()
        vm.set_name(clean if clean else vm.cloud_name)
        self.devicesChanged.emit()
        self.toastRequested.emit(
            "已恢复默认名称" if not clean else f"已重命名为「{clean}」", "info")

    # ---- 开关控制（镜像 MainWindow._on_power_clicked）----

    @Slot(str)
    def toggle_power(self, did: str) -> None:
        vm = self._by_did.get(did)
        if vm is None or vm.busy:
            return
        current = vm.power_known
        if current is None:
            # 状态未知：让服务端读一次再写
            vm.bump_gen()
            vm.set_busy(True)
            self._jobs.submit(
                lambda: self._service.toggle_power(did),
                on_success=lambda s, v=vm, d=did: self._on_power_done(v, d, s),
                on_error=lambda e, v=vm, d=did: self._on_power_failed(v, e, d, None),
                priority=PRIORITY_CONTROL,
            )
            return
        target = not current
        # 乐观 UI：先翻转再发请求
        vm.bump_gen()
        vm.set_power(target)
        vm.set_busy(True)
        self.devicesChanged.emit()
        self._jobs.submit(
            lambda: (self._service.set_power_state(did, target), target)[1],
            on_success=lambda s, v=vm, d=did: self._on_power_done(v, d, s),
            on_error=lambda e, v=vm, d=did, prev=current:
                self._on_power_failed(v, e, d, prev),
            priority=PRIORITY_CONTROL,
        )

    def _on_power_done(self, vm: DeviceVM, did: str, new_state: bool) -> None:
        vm.bump_gen()
        vm.set_busy(False)
        vm.set_power(new_state)
        self.devicesChanged.emit()
        self.toastRequested.emit(
            f"已{'打开' if new_state else '关闭'}「{vm.name}」", "info")

    def _on_power_failed(self, vm: DeviceVM, error: Exception,
                         did: str, revert_to: bool | None) -> None:
        if revert_to is not None:
            vm.bump_gen()
            vm.set_power(revert_to)
        vm.set_busy(False)
        self.devicesChanged.emit()
        self.toastRequested.emit(f"操作失败：{error}", "error")
        logger.warning("开关操作失败 did=%s: %s", did, error)

    # ---- 轮询 ----

    def _on_poll_tick(self) -> None:
        if self._poll_in_flight or not self._devices:
            return
        self._refresh_power_states(force=True)

    def _refresh_power_states(self, force: bool) -> None:
        dids = [vm.did for vm in self._devices if vm.online]
        if force:
            # 轮询只针对已确认有开关能力的设备，避免无效请求
            dids = [d for d in dids if self._by_did[d].power_known is not None]
        else:
            dids = [d for d in dids if self._by_did[d].power_known is None
                    and d not in self._probed]
        if not dids:
            return
        self._probed.update(dids)
        self._poll_in_flight = True
        snapshot = {d: self._by_did[d].gen for d in dids}
        self._jobs.submit(
            lambda: self._service.power_states(dids),
            on_success=lambda states, snap=snapshot: self._apply_power_states(states, snap),
            on_error=self._on_poll_error,
        )

    def _apply_power_states(self, states: dict[str, bool | None],
                            snapshot: dict[str, int]) -> None:
        self._poll_in_flight = False
        for did, state in states.items():
            vm = self._by_did.get(did)
            if vm is None:
                continue
            # 请求发出后被本地操作过：这条结果已过期，丢弃
            if snapshot.get(did, 0) != vm.gen:
                continue
            vm.set_power(state)
        self.devicesChanged.emit()

    def _on_poll_error(self, error: Exception) -> None:
        self._poll_in_flight = False
        logger.warning("轮询设备开关状态失败: %s", error)

    def _known_power_snapshot(self) -> dict[str, bool | None]:
        return {vm.did: vm.power_known for vm in self._devices}

    # ---- 温湿度 ----

    def _refresh_metrics(self) -> None:
        selections = settings_store.get_metrics_selection()
        dids = [vm.did for vm in self._devices
                if vm.power_known is None or vm.did in selections]
        if not dids:
            return
        climate: dict[str, dict[str, float]] = {}
        candidates = [vm.did for vm in self._devices]
        self._jobs.submit(
            lambda: self._service.read_metrics(dids, selections, climate, candidates),
            on_success=self._apply_metrics,
            on_error=lambda exc: logger.warning("拉取卡片读数失败: %s", exc),
        )

    def _apply_metrics(self, metrics: dict[str, str | None]) -> None:
        dirty = False
        for did, text in metrics.items():
            vm = self._by_did.get(did)
            if vm is None:
                continue
            if text:
                if self._metrics.get(did) != text:
                    dirty = True
                self._metrics[did] = text
            elif did in self._metrics:
                self._metrics.pop(did, None)
                dirty = True
            vm.set_metrics(text or "")
        if dirty and self._devices:
            device_cache.save(
                [vm.info for vm in self._devices],
                self._known_power_snapshot(), self._metrics)

    # ---- 图标 ----

    def _load_card_icons(self) -> None:
        models = sorted({vm.model for vm in self._devices if vm.model})
        models = [m for m in models if not icon_store.icon_path(m).is_file()]
        if not models:
            return
        self._jobs.submit(
            lambda m=models: self._service.icon_urls(m),
            on_success=self._on_icons_ready,
            priority=PRIORITY_IDLE,
        )

    def _on_icons_ready(self, urls: dict[str, str | None]) -> None:
        for model, url in urls.items():
            if not url or icon_store.icon_path(model).is_file():
                continue
            # 图片下载走 web_jobs：单张最慢 15s，不能占控制队列
            self._web_jobs.submit(
                lambda m=model, u=url: self._service.icon_file(m, u),
                on_success=lambda p, m=model: self._on_icon_downloaded(m, p),
                priority=PRIORITY_IDLE,
            )

    def _on_icon_downloaded(self, model: str, path) -> None:
        if not path:
            return
        for vm in self._devices:
            if vm.model == model:
                vm.reload_icon()

    # ---- 内部 ----

    def _set_state(self, state: str, status: str) -> None:
        self._state = state
        self._status = status
        self.loginStateChanged.emit()
        self.statusChanged.emit()

    def shutdown(self) -> None:
        self._poll_timer.stop()
        self._metrics_timer.stop()
        if self._devices:
            device_cache.save(
                [vm.info for vm in self._devices],
                self._known_power_snapshot(), self._metrics)
        self._jobs.shutdown()
        self._web_jobs.shutdown()
