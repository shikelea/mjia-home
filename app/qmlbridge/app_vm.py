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

import copy
import logging
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot, Qt
from PySide6.QtGui import QImage, QPainter, QColor

from app.audio_controller import SpeakerAudioController
from app.voice_controller import VoiceCommandController
from app.core import cache as device_cache
from app.core import icon_store, name_override_store, schedule_store, settings_store
from app.core.jobs import PRIORITY_CONTROL, PRIORITY_IDLE, JobExecutor
from app.core.models import DeviceInfo, SceneInfo
from app.core.schedule_coordinator import ScheduleCoordinator
from app.core.commands import DeviceCommandCoordinator
from app.core.power_poll import (HiddenPollGate, PowerPollPolicy, submit_power_poll,
                                 submit_metrics)
from app.core.service import MijiaService
from app.core.room_bindings import binding_label, resolve_binding
from app.core.home_navigation import HomeNavigation
from app.core.home_cards import HomeCards
from app.qmlbridge.detail_vm import DeviceDetailVM
from app.qmlbridge.card_brightness_vm import CardBrightnessVM, brightness_property
from app.qmlbridge.device_vm import DeviceVM
from app.qmlbridge.persistence import save_action
from app.qmlbridge.weather_controller import WeatherController

logger = logging.getLogger(__name__)

# 卡片亮度读到后多久算过期：重新展开卡片时据此决定是否重读
CARD_BRIGHTNESS_STALE_S = 60.0

_POLL_INTERVAL_MS = 3_000
_METRICS_INTERVAL_MS = 5 * 60 * 1000
_LOGIN_QR_TIMEOUT_MS = 40_000

# 登录态
STATE_CHECKING = "checking"
STATE_LOGGED_OUT = "logged_out"
STATE_LOADING = "loading"
STATE_READY = "ready"
STATE_ERROR = "error"


class AppVM(QObject):
    """整个 QML 前端的根视图模型。"""

    @Property(str, constant=True)
    def appVersion(self) -> str:
        from app import __version__
        return __version__

    # ---- 状态 ----
    loginStateChanged = Signal()
    statusChanged = Signal()
    devicesChanged = Signal()
    # 只有开关状态变了：设备集合、顺序、过滤都没变。各卡片已经通过
    # DeviceVM.powerChanged 自行刷新；这里只给 onCount 这类汇总值用。
    # 曾在每次开关和每轮轮询都发 devicesChanged，QML 端整张网格、
    # 首页卡片与所有绑 App.devices 的汇总都要重算
    powerSummaryChanged = Signal()
    roomsChanged = Signal()
    currentRoomChanged = Signal()
    roomCatalogChanged = Signal()
    busyChanged = Signal()
    toastRequested = Signal(str, str)  # (message, kind: info|warn|error)
    loginRequired = Signal()
    loginQrUrlChanged = Signal()
    loginBusyChanged = Signal()
    loginStatusChanged = Signal()
    climateMeasurementsChanged = Signal()
    consumablesChanged = Signal()
    sceneStyleChanged = Signal()
    sceneQualityChanged = Signal()
    sceneProjectionChanged = Signal()
    detailOpened = Signal(str)
    detailOriginChanged = Signal()
    detailClosed = Signal()
    renameRequested = Signal(str)
    scenesChanged = Signal()
    devicesRefreshingChanged = Signal()
    homesChanged = Signal()
    currentHomeChanged = Signal()
    currentHomeNameChanged = Signal()
    homeCardsChanged = Signal()

    def _get_scenes(self) -> list:
        return [{"scene_id": s.scene_id, "name": s.name,
                 "home_id": s.home_id, "home_name": s.home_name}
                for s in self._scenes if self._scene_in_current_home(s)]

    def _scene_in_current_home(self, scene) -> bool:
        return any(home["key"] == self._current_home and home["homeId"] == scene.home_id
                   for home in self._homes)

    scenes = Property("QVariantList", _get_scenes, notify=scenesChanged)

    def _get_scenes_status(self) -> str:
        """场景列表的加载状态：没拿到过列表时区分「加载中」和「失败」。

        以前加载中、失败和确认没有场景都显示「暂无场景」，断网用户会被引去米家 APP 新建场景。
        拿到过一次列表后，刷新失败继续显示旧列表，状态仍是 ready。
        """
        if self._scenes_loaded:
            return "ready"
        return "error" if self._scenes_error and not self._loading_scenes else "loading"

    scenesStatus = Property(str, _get_scenes_status, notify=scenesChanged)
    scenesError = Property(str, lambda self: self._scenes_error, notify=scenesChanged)

    @Slot(str, result=bool)
    def scene_running(self, scene_id: str) -> bool:
        return any(running_id == scene_id
                   for running_id, _home_id in self._running_scenes)

    @Slot(str, str, result=bool)
    def scene_running_for_home(self, scene_id: str, home_id: str) -> bool:
        return (scene_id, home_id) in self._running_scenes

    @Slot()
    def load_scenes(self) -> None:
        """拉取手动场景列表；失败保留旧缓存（与 main_window._load_scenes 一致）。"""
        # 首次加载时 _apply_devices 在进入 READY 之前就会调用这里，所以按会话判断而不是 loggedIn
        if self._loading_scenes or not self._session_active():
            return
        self._loading_scenes = True
        if self._scenes_error:
            self._scenes_error = ""
            self.scenesChanged.emit()
        generation = self._scene_generation
        self._jobs.submit(
            self._service.scene_list,
            on_success=lambda scenes: self._on_scenes_loaded(scenes, generation),
            on_error=lambda error: self._on_scenes_failed(error, generation),
        )

    def _on_scenes_loaded(self, scenes: list[SceneInfo], generation: int) -> None:
        if generation != self._scene_generation:
            return
        self._loading_scenes = False
        self._scenes = scenes
        self._scenes_loaded = True
        self._scenes_error = ""
        self.scenesChanged.emit()

    def _on_scenes_failed(self, error: Exception, generation: int) -> None:
        if generation != self._scene_generation:
            return
        self._loading_scenes = False
        self._scenes_error = str(error) or type(error).__name__
        self.scenesChanged.emit()
        logger.warning("拉取场景列表失败: %s", error)

    @Slot(str)
    def run_scene(self, scene_id: str) -> None:
        home_id = next((home["homeId"] for home in self._homes
                        if home["key"] == self._current_home), "")
        self._run_scene(scene_id, home_id)

    @Slot(str, str, result=bool)
    def run_scene_for_home(self, scene_id: str, home_id: str) -> bool:
        """Run a scene for its saved home without changing the selected home."""
        return self._run_scene(scene_id, home_id)

    def _run_scene(self, scene_id: str, home_id: str) -> bool:
        return self._queue_scene_for_home(scene_id, home_id) is not None

    def _queue_scene_for_home(self, scene_id: str, home_id: str, *,
                              should_run=None, on_finished=None,
                              notify: bool = True):
        """Reserve and queue one validated scene request on the UI thread."""
        matches = [scene for scene in self._scenes
                   if scene.scene_id == scene_id and scene.home_id == home_id]
        home_available = any(home["homeId"] == home_id for home in self._homes)
        if (not self._session_active() or len(matches) != 1 or not home_available
                or (scene_id, home_id) in self._running_scenes):
            return None
        scene = matches[0]
        if not home_id or (home_id == next((home["homeId"] for home in self._homes
                                            if home["key"] == self._current_home), "")
                           and not self._scene_in_current_home(scene)):
            return None

        generation = self._scene_generation
        key = (scene_id, home_id)
        self._running_scenes.add(key)
        self.scenesChanged.emit()

        def _done(executed: bool) -> None:
            if generation != self._scene_generation:
                if on_finished:
                    on_finished(False, None)
                return
            self._running_scenes.discard(key)
            self.scenesChanged.emit()
            if executed and notify:
                self.toastRequested.emit(f"已执行「{scene.name}」", "info")
            if on_finished:
                on_finished(executed, None)

        def _fail(e: Exception) -> None:
            if generation != self._scene_generation:
                if on_finished:
                    on_finished(False, e)
                return
            self._running_scenes.discard(key)
            self.scenesChanged.emit()
            stale = should_run is not None and not should_run()
            if notify and not stale:
                self.toastRequested.emit(f"执行「{scene.name}」失败：{e}", "error")
            if on_finished:
                on_finished(False, e)

        def execute():
            if (generation != self._scene_generation
                    or (should_run is not None and not should_run())):
                return False
            self._service.run_scene(scene)
            return True

        return self._jobs.submit(
            execute,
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
        self._weather = WeatherController(self._web_jobs, self)

        self._state = STATE_CHECKING
        self._status = ""
        self._login_generation = 0
        self._login_qr_url = ""
        self._login_qr_path: Path | None = None
        self._login_busy = False
        self._login_status = ""
        self._login_qr_timeout = QTimer(self)
        self._login_qr_timeout.setSingleShot(True)
        self._login_qr_timeout.setInterval(_LOGIN_QR_TIMEOUT_MS)
        self._login_qr_timeout.timeout.connect(self._on_login_qr_timeout)
        self._devices: list[DeviceVM] = []
        self._by_did: dict[str, DeviceVM] = {}
        self._card_brightness: dict[str, CardBrightnessVM] = {}
        self._card_brightness_attempted: set[str] = set()
        # 卡片亮度最近一次读到值的时刻；重新展开时超过这个时长就再读一次
        self._card_brightness_read_at: dict[str, float] = {}
        self._rooms: list[str] = []
        self._current_room = ""
        self._announced_room = ""
        self._current_home = ""
        self._detail_origin = "main"
        self._homes: list[dict] = []
        self._room_catalog: dict = {"account": "", "rooms": []}
        self._navigation = HomeNavigation()
        self._home_cards = HomeCards()
        self._metrics: dict[str, str] = {}
        self._climate_measurements: dict[str, dict[str, float]] = {}
        self._consumables: list[dict] = []
        self._consumables_loaded = False
        self._consumables_error = ""
        self._consumables_updated = ""
        self._loading_consumables = False
        # 手动场景（右侧按钮列）：did 不适用，直接存 SceneInfo
        self._scenes: list[SceneInfo] = []
        self._loading_scenes = False
        # 本次登录周期是否拿到过场景列表；失败原因用于场景列的失败态和重试
        self._scenes_loaded = False
        self._scenes_error = ""
        self._scene_generation = 0
        self._running_scenes: set[tuple[str, str]] = set()
        # 定时开关规则：Scheduler 只做判定，执行与落盘在这里（镜像 main_window）
        self._commands = DeviceCommandCoordinator()
        self._scheduler = ScheduleCoordinator(
            self._jobs, lambda: self._service,
            lambda did: self._state == STATE_READY and did in self._by_did,
            self._commands, schedule_store.load())
        self._schedule_pending = self._scheduler.pending
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(10_000)
        self._schedule_timer.timeout.connect(self._on_schedule_tick)
        self._poll_in_flight = False
        self._loading_devices = False
        # 已有设备时的后台刷新：状态保持 READY，界面、托盘和编辑入口都不被拆掉
        self._devices_refreshing = False
        self._device_generation = 0
        # 已探测过开关能力的 did：避免对「确认无开关」的设备反复发请求
        self._poll_policy = PowerPollPolicy()
        self._poll_requested: list[str] = []
        # 设备详情面板的 VM（共用同一个 jobs 队列）
        self._detail = DeviceDetailVM(self._service, self._jobs, self, commands=self._commands)
        # 详情页的写入失败/动作结果走主窗口同一个 Toast；
        # 之前这个信号没有任何连接，失败时界面没有任何反馈
        self._detail.toastRequested.connect(self.toastRequested)
        self._detail.valuesObserved.connect(self._on_detail_values)
        self._audio = SpeakerAudioController(self._service, self._jobs, self, commands=self._commands)
        self._voice_commands = VoiceCommandController(self._service, self._jobs, self)
        self._voice_commands.toastRequested.connect(self.toastRequested)
        self.devicesChanged.connect(self._sync_speaker_devices)
        self.devicesChanged.connect(self.homeCardsChanged.emit)
        # 设备集合变化也会改变开机数量
        self.devicesChanged.connect(self.powerSummaryChanged.emit)
        self.loginStateChanged.connect(self._sync_speaker_devices)
        # ThemeController 由 qml_app 注入（主题切换编排者）；None 时
        # set_theme_mode 只写设置不应用（测试场景）
        self._theme_controller = None

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        # 所有窗口都藏进托盘时改为 30 秒读一次开关状态
        self._poll_gate = HiddenPollGate()
        self._metrics_timer = QTimer(self)
        self._metrics_timer.setInterval(_METRICS_INTERVAL_MS)
        self._metrics_timer.timeout.connect(self._refresh_metrics)
        self._metrics_timer.timeout.connect(self._refresh_consumables)

    # ---- QML 可绑定属性 ----

    speakerAudio = Property(QObject, lambda self: self._audio, constant=True)
    voiceCommands = Property(QObject, lambda self: self._voice_commands, constant=True)

    @property
    def audio_controller(self):
        return self._audio

    def _sync_speaker_devices(self):
        self._audio.set_devices([device.info for device in self._get_devices()], ready=self.loggedIn)
        self._voice_commands.set_devices([device.info for device in self._devices],
                                         home=self._current_home, ready=self.loggedIn)

    def _get_state(self) -> str:
        return self._state

    loginState = Property(str, _get_state, notify=loginStateChanged)

    def _get_logged_in(self) -> bool:
        # LOADING 只剩「还没有可显示的设备」这一种情况（已有设备时刷新保持 READY），
        # 这时显示全屏加载层，而不是首页的「还没有设备」
        return self._state == STATE_READY

    loggedIn = Property(bool, _get_logged_in, notify=loginStateChanged)
    devicesRefreshing = Property(bool, lambda self: self._devices_refreshing,
                                 notify=devicesRefreshingChanged)

    def _session_active(self) -> bool:
        """已登录且在拉取或已就绪：场景等后台任务按这个判断。"""
        return self._state in (STATE_LOADING, STATE_READY)

    def _set_devices_refreshing(self, value: bool) -> None:
        if self._devices_refreshing != value:
            self._devices_refreshing = value
            self.devicesRefreshingChanged.emit()

    def _get_status(self) -> str:
        return self._status

    status = Property(str, _get_status, notify=statusChanged)

    def _get_climate_measurements(self) -> dict:
        return self._climate_measurements

    climateMeasurements = Property(
        "QVariantMap", _get_climate_measurements,
        notify=climateMeasurementsChanged)

    def _get_consumables(self) -> list:
        return self._consumables

    consumables = Property("QVariantList", _get_consumables,
                           notify=consumablesChanged)

    def _get_consumables_loaded(self) -> bool:
        return self._consumables_loaded

    consumablesLoaded = Property(bool, _get_consumables_loaded,
                                 notify=consumablesChanged)

    consumablesError = Property(str, lambda self: self._consumables_error,
                                notify=consumablesChanged)
    consumablesLoading = Property(bool, lambda self: self._loading_consumables,
                                  notify=consumablesChanged)
    consumablesUpdated = Property(str, lambda self: self._consumables_updated,
                                  notify=consumablesChanged)

    def _get_scene_style(self) -> str:
        return settings_store.get_scene_style()

    sceneStyle = Property(str, _get_scene_style, notify=sceneStyleChanged)

    def _get_effective_scene_style(self) -> str:
        style = settings_store.get_scene_style()
        if style != "system":
            return style
        if self._theme_controller is not None:
            return "day" if self._theme_controller.system_scheme() == "light" else "night"
        return "day" if settings_store.get_theme_mode() == "light" else "night"

    effectiveSceneStyle = Property(
        str, _get_effective_scene_style, notify=sceneStyleChanged)

    def _get_scene_quality(self) -> str:
        return settings_store.get_scene_quality()

    sceneQuality = Property(str, _get_scene_quality, notify=sceneQualityChanged)

    def _get_scene_projection(self) -> str:
        return settings_store.get_scene_projection()

    sceneProjection = Property(
        str, _get_scene_projection, notify=sceneProjectionChanged)

    def _get_login_qr_url(self) -> str:
        return self._login_qr_url

    loginQrUrl = Property(str, _get_login_qr_url, notify=loginQrUrlChanged)

    def _get_login_busy(self) -> bool:
        return self._login_busy

    loginBusy = Property(bool, _get_login_busy, notify=loginBusyChanged)

    def _get_login_status(self) -> str:
        return self._login_status

    loginStatus = Property(str, _get_login_status, notify=loginStatusChanged)

    def _get_devices(self) -> list:
        return [vm for vm in self._devices if vm.info.home_key == self._current_home]

    devices = Property("QVariantList", _get_devices, notify=devicesChanged)

    def _get_all_devices(self) -> list:
        """全部家庭的设备。挂件和挂件管理窗跨家庭，不随主窗切换家庭而变。"""
        return list(self._devices)

    allDevices = Property("QVariantList", _get_all_devices, notify=devicesChanged)

    def _get_visible_devices(self) -> list:
        """当前房间 + 设置过滤 + 排序后的设备列表；GridView 直接绑这个。

        镜像 MainWindow._visible_devices / _ordered_devices：
          - 房间筛选（空 = 全部）
          - 「隐藏离线设备」「隐藏无功能设备」两个设置项
          - 在线优先为第一级；手动拖拽顺序只调同组内先后，设备掉线自动沉底
        """
        hide_offline, hide_no_func, saved = settings_store.get_device_list_view()
        out = []
        for vm in self._devices:
            if vm.info.home_key != self._current_home:
                continue
            if self._current_room and vm.info.room_key != self._current_room:
                continue
            if hide_offline and not vm.online:
                continue
            if hide_no_func and not self._device_has_functions(vm):
                continue
            out.append(vm)
        return self._ordered_devices(out, saved)

    def _ordered_devices(self, devices, saved=None):
        if saved is None:
            saved = settings_store.get_device_order()
        rank = {did: i for i, did in enumerate(saved)}
        unknown = len(rank)
        return sorted(
            devices,
            key=lambda vm: (0 if vm.online else 1, rank.get(vm.did, unknown), vm.name),
        )

    visibleDevices = Property("QVariantList", _get_visible_devices,
                              notify=devicesChanged)

    def _get_home_card_devices(self):
        visible = {vm.did: vm for vm in self._get_visible_devices()}
        return [visible[did] for did in self._home_cards.ordered(list(visible))]

    homeCardDevices = Property("QVariantList", _get_home_card_devices, notify=homeCardsChanged)
    homeCardSizes = Property("QVariantMap", lambda self: dict(self._home_cards.preference["sizes"]),
                             notify=homeCardsChanged)
    homeCardsEditable = Property(bool, lambda self: self.navigationEditable
        and any(home["key"] == self._current_home for home in self._room_catalog.get("homes", [])),
        notify=homeCardsChanged)
    homeCardScope = Property(str, lambda self: self._home_cards.scope if self.homeCardsEditable else "",
                            notify=homeCardsChanged)

    def _check_home_card_scope(self, scope):
        if not self.homeCardsEditable or not scope or scope != self.homeCardScope:
            raise ValueError("家庭信息已变化，请重新长按卡片")

    @Slot(str, "QStringList", result=bool)
    def reorder_home_cards(self, scope: str, order: list) -> bool:
        try:
            self._check_home_card_scope(scope)
            self._home_cards.reorder(order, [vm.did for vm in self._get_visible_devices()])
        except (ValueError, OSError) as exc:
            self.toastRequested.emit(str(exc), "error" if isinstance(exc, OSError) else "warn")
            return False
        self.homeCardsChanged.emit()
        return True

    @Slot(str, str, str, result=bool)
    def resize_home_card(self, scope: str, did: str, size: str) -> bool:
        try:
            self._check_home_card_scope(scope)
            if did not in {vm.did for vm in self._get_visible_devices()}:
                raise ValueError("设备列表已变化，请重新长按卡片")
            self._home_cards.resize(did, size)
        except (ValueError, OSError) as exc:
            self.toastRequested.emit(str(exc), "error" if isinstance(exc, OSError) else "warn")
            return False
        self.homeCardsChanged.emit()
        return True

    def _device_has_functions(self, vm: DeviceVM) -> bool:
        """None（spec 未拉取）视为有——等首轮轮询证实后再隐藏。"""
        state = self._service.spec_has_published_functions(vm.info.spec_type)
        return state is not False

    def _get_rooms(self) -> list:
        return self._rooms

    rooms = Property("QStringList", _get_rooms, notify=roomsChanged)

    navigationRooms = Property("QStringList", lambda self: [key for key in self._rooms
        if key not in self._navigation.preference.get("hidden", [])], notify=roomsChanged)
    navigationPreferences = Property("QVariantMap", lambda self: copy.deepcopy(self._navigation.preference),
                                     notify=roomsChanged)
    navigationEditable = Property(bool, lambda self: self._navigation.editable
        and self._navigation.account == self._room_catalog.get("account")
        and self._state == STATE_READY, notify=roomsChanged)

    @Slot("QStringList", "QStringList", result=bool)
    def save_navigation(self, order: list, hidden: list) -> bool:
        try:
            if not self.navigationEditable:
                raise ValueError("请先同步家庭信息后编辑导航")
            self._navigation.reorder(order, hidden)
        except (ValueError, OSError) as exc:
            self.toastRequested.emit(str(exc), "error" if isinstance(exc, OSError) else "warn")
            return False
        self._rebuild_rooms()
        if self._current_room in hidden:
            self.select_room("")
        return True

    @Slot(str, str, result=str)
    def name_navigation_room(self, name: str, key: str) -> str:
        try:
            if not self.navigationEditable:
                raise ValueError("请先同步家庭信息后编辑导航")
            key = self._navigation.named(name, key)
        except (ValueError, OSError) as exc:
            self.toastRequested.emit(str(exc), "error" if isinstance(exc, OSError) else "warn")
            return ""
        self._rebuild_rooms()
        return key

    def _get_current_room(self) -> str:
        return self._current_room

    currentRoom = Property(str, _get_current_room, notify=currentRoomChanged)

    homes = Property("QVariantList", lambda self: [dict(h) for h in self._homes], notify=homesChanged)
    currentHome = Property(str, lambda self: self._current_home, notify=currentHomeChanged)
    currentHomeName = Property(str, lambda self: next(
        (h["name"] for h in self._homes if h["key"] == self._current_home), "我的家"),
        notify=currentHomeNameChanged)

    @Slot(str, result=bool)
    def select_home(self, key: str) -> bool:
        if not any(h["key"] == key for h in self._homes):
            return False
        if key == self._current_home:
            return True
        self._current_home = key
        self._current_room = ""
        self._detail.close()
        self._rebuild_rooms()
        self.currentHomeChanged.emit()
        self.currentHomeNameChanged.emit()
        self.devicesChanged.emit()
        self.scenesChanged.emit()
        return True

    roomCatalog = Property("QVariantMap", lambda self: copy.deepcopy(self._room_catalog),
                           notify=roomCatalogChanged)

    @Slot(str, result="QVariantMap")
    def binding_for_room(self, key: str) -> dict:
        room = next((room for room in self._room_catalog["rooms"] if room["key"] == key), None)
        if room is None or self._state != STATE_READY:
            return {}
        return {"account": self._room_catalog["account"],
                "homeId": room["homeId"], "roomId": room["roomId"]}

    @Slot("QVariantMap", result=str)
    def binding_label(self, binding: dict) -> str:
        return binding_label(binding, self._room_catalog)

    @Slot("QVariantMap", result=bool)
    def select_plan_room(self, region: dict) -> bool:
        # Never infer account-scoped control targets from a display name.
        binding = region.get("roomBinding", {})
        if not binding:
            return False
        return self.select_bound_room(binding)

    weather = Property(QObject, lambda self: self._weather, constant=True)

    @Slot("QVariantMap", result=bool)
    def select_bound_room(self, binding: dict) -> bool:
        room = resolve_binding(binding, self._room_catalog)
        if room is None or self._state != STATE_READY:
            self.toastRequested.emit(self.binding_label(binding), "warn")
            return False
        if room["key"].split("/room:", 1)[0] != self._current_home:
            self.toastRequested.emit("该房间属于其他家庭，请先切换左上角的家庭", "warn")
            return False
        self.select_room(room["key"])
        return True

    def _get_device_count(self) -> int:
        return len(self._get_devices())

    deviceCount = Property(int, _get_device_count, notify=devicesChanged)

    def _get_on_count(self) -> int:
        return sum(1 for d in self._get_devices() if d.power_known is True)

    onCount = Property(int, _get_on_count, notify=powerSummaryChanged)

    # ---- 生命周期 ----

    @Slot()
    def start(self) -> None:
        """入口：校验登录态。未登录时发 loginRequired，由 QML 弹扫码窗。"""
        self._weather.start()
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

    @Slot()
    def begin_login(self) -> None:
        """Request a QR code and wait for the scan without blocking the GUI."""
        if self._state != STATE_LOGGED_OUT or self._login_busy:
            return
        self._login_generation += 1
        generation = self._login_generation
        self._clear_login_qr()
        self._set_login_status("正在获取登录二维码…")
        self._set_login_busy(True)
        self._login_qr_timeout.start()
        self._jobs.submit(
            self._service.qr_login_begin,
            on_success=lambda data, g=generation: self._on_login_qr_ready(data, g),
            on_error=lambda error, g=generation: self._on_login_failed(error, g),
            priority=PRIORITY_CONTROL,
        )

    def _on_login_qr_ready(self, data: dict | None, generation: int) -> None:
        if generation != self._login_generation or self._state != STATE_LOGGED_OUT:
            return
        self._login_qr_timeout.stop()
        if data is None:
            self._on_login_succeeded(generation)
            return
        login_url = str(data.get("loginUrl") or "")
        if not login_url:
            self._on_login_failed(ValueError("登录服务没有返回二维码地址"), generation)
            return
        try:
            qr_url = self._write_login_qr(login_url)
        except Exception as error:
            logger.exception("生成登录二维码失败")
            self._on_login_failed(error, generation)
            return
        self._login_qr_url = qr_url
        self.loginQrUrlChanged.emit()
        self._set_login_status("请使用米家 APP 扫描二维码")
        self._jobs.submit(
            lambda d=data: self._service.qr_login_wait(d),
            on_success=lambda _result, g=generation: self._on_login_succeeded(g),
            on_error=lambda error, g=generation: self._on_login_failed(error, g),
            priority=PRIORITY_CONTROL,
        )

    def _write_login_qr(self, login_url: str) -> str:
        """Render the short-lived login URL into a temporary QML image source."""
        import qrcode

        qr = qrcode.QRCode(border=4, box_size=6)
        qr.add_data(login_url)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        scale = 6
        image = QImage(len(matrix) * scale, len(matrix) * scale,
                       QImage.Format.Format_RGB32)
        image.fill(QColor("white"))
        painter = QPainter(image)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("black"))
        for y, row in enumerate(matrix):
            for x, filled in enumerate(row):
                if filled:
                    painter.drawRect(x * scale, y * scale, scale, scale)
        painter.end()

        fd, filename = tempfile.mkstemp(prefix="mihome-login-", suffix=".png")
        os.close(fd)
        path = Path(filename)
        if not image.save(str(path), "PNG"):
            path.unlink(missing_ok=True)
            raise OSError("无法保存登录二维码图片")
        self._remove_login_qr_file()
        self._login_qr_path = path
        return QUrl.fromLocalFile(str(path)).toString()

    def _on_login_qr_timeout(self) -> None:
        if self._state != STATE_LOGGED_OUT or not self._login_busy:
            return
        # Invalidate a slow QR response so it cannot replace the timeout state.
        self._login_generation += 1
        self._set_login_busy(False)
        self._clear_login_qr()
        self._set_login_status(
            f"获取二维码超时（已等 {_LOGIN_QR_TIMEOUT_MS // 1000} 秒），请检查网络后重试。")

    def _on_login_succeeded(self, generation: int) -> None:
        if generation != self._login_generation or self._state != STATE_LOGGED_OUT:
            return
        self._login_qr_timeout.stop()
        self._set_login_busy(False)
        self._clear_login_qr()
        self._set_login_status("登录成功，正在加载设备…")
        self._startup_load()

    def _on_login_failed(self, error: Exception, generation: int) -> None:
        if generation != self._login_generation or self._state != STATE_LOGGED_OUT:
            return
        self._login_qr_timeout.stop()
        self._set_login_busy(False)
        self._clear_login_qr()
        self._set_login_status(str(error) or "登录失败，请重试。")
        logger.warning("扫码登录失败: %s", error)

    def _set_login_busy(self, busy: bool) -> None:
        if self._login_busy == busy:
            return
        self._login_busy = busy
        self.loginBusyChanged.emit()

    def _set_login_status(self, status: str) -> None:
        if self._login_status == status:
            return
        self._login_status = status
        self.loginStatusChanged.emit()

    def _clear_login_qr(self) -> None:
        if self._login_qr_url:
            self._login_qr_url = ""
            self.loginQrUrlChanged.emit()
        self._remove_login_qr_file()

    def _remove_login_qr_file(self) -> None:
        path, self._login_qr_path = self._login_qr_path, None
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("无法删除临时登录二维码: %s", path)

    def _startup_load(self) -> None:
        self._poll_timer.start()
        self._metrics_timer.start()
        self._scheduler.set_rules(schedule_store.load())
        self._schedule_timer.start()
        self._refresh_consumables()
        cached = device_cache.load()
        if cached is None:
            self.load_devices()
            return
        devices, known_power, metrics = cached
        if hasattr(self._service, "seed_device_index"):
            # 第一轮开关轮询不必为补设备索引再拉一遍设备列表
            self._service.seed_device_index(devices)
        self._metrics.update(metrics)
        self._apply_devices(devices, known_power)
        self._set_state(STATE_READY, "已从本地缓存加载")
        self.load_scenes()
        # Bindings require a live, account-scoped catalog, never old cached names.
        # The cached view stays visible while the background snapshot refreshes.
        if hasattr(self._service, "device_snapshot"):
            self.load_devices()

    @Slot()
    def load_devices(self) -> None:
        if self._loading_devices:
            return
        self._loading_devices = True
        self._device_generation += 1
        generation = self._device_generation
        self._poll_policy.reset()
        if hasattr(self._service, "reset_capability_retries"):
            self._service.reset_capability_retries()
        self._refresh_consumables()
        if self._devices and self._state == STATE_READY:
            # 后台刷新：不再切回 LOADING。以前刷新期间托盘提示「请先登录」，
            # 首页网格的编辑入口和滚动位置被重置
            self._set_devices_refreshing(True)
        else:
            self._set_state(STATE_LOADING, "正在获取设备列表…")
        # 刷新期间不提供可用的绑定目录（room-bindings.md）；失败也不恢复旧目录
        if self._room_catalog != {"account": "", "rooms": []}:
            self._room_catalog = {"account": "", "rooms": []}
            self.roomCatalogChanged.emit()
            # 导航和卡片的「可编辑」随目录变化；房间列表本身等新快照到了再重建
            self.roomsChanged.emit()
            self.homeCardsChanged.emit()

        def load_snapshot():
            if hasattr(self._service, "device_snapshot"):
                return self._service.device_snapshot()
            return self._service.list_devices(), {"account": "", "rooms": []}

        def loaded(snapshot):
            if generation != self._device_generation:
                return
            devices, catalog = snapshot
            self._room_catalog = copy.deepcopy(catalog)
            self.roomCatalogChanged.emit()
            self._on_devices_loaded(devices)

        def failed(error):
            if generation == self._device_generation:
                self._on_load_error(error)

        self._jobs.submit(
            load_snapshot,
            on_success=loaded,
            on_error=failed,
        )

    def _on_devices_loaded(self, devices: list[DeviceInfo]) -> None:
        self._loading_devices = False
        self._apply_devices(devices, {})
        device_cache.save(devices, self._known_power_snapshot(), self._metrics)
        self._set_devices_refreshing(False)
        self._set_state(STATE_READY, "")
        self.toastRequested.emit(f"已同步 {len(devices)} 台设备", "info")

    def _refresh_consumables(self) -> None:
        if self._loading_consumables or not hasattr(self._service, "consumable_items"):
            return
        self._loading_consumables = True
        self._consumables_error = ""
        self.consumablesChanged.emit()

        def _loaded(items) -> None:
            self._loading_consumables = False
            self._consumables = list(items or [])
            self._consumables_loaded = True
            self._consumables_updated = datetime.now().isoformat(timespec="seconds")
            self.consumablesChanged.emit()

        def _failed(error: Exception) -> None:
            self._loading_consumables = False
            self._consumables_error = str(error)
            self.consumablesChanged.emit()
            logger.debug("读取耗材状态失败: %s", error)

        self._jobs.submit(
            self._service.consumable_items,
            on_success=_loaded,
            on_error=_failed,
            priority=PRIORITY_IDLE,
        )

    def _on_load_error(self, error: Exception) -> None:
        self._loading_devices = False
        self._set_devices_refreshing(False)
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
        from app.core.device_names import resolve_names
        for info in resolve_names(devices):
            seen.add(info.did)
            vm = existing.get(info.did)
            if vm is None:
                vm = DeviceVM(info, known_power.get(info.did),
                              self._metrics.get(info.did, ""), self, commands=self._commands)
            else:
                if not vm.online and info.online:
                    self._poll_policy.reset([info.did])
                vm.apply_info(info)
                if info.did in known_power:
                    vm.set_power(known_power[info.did])
            new_list.append(vm)
        # 被移除的设备：解除父子关系，让 QML 释放
        for did, vm in existing.items():
            if did not in seen:
                self._drop_card_brightness(did)
                vm.setParent(None)
        self._devices = new_list
        self._by_did = {vm.did: vm for vm in new_list}
        from app.core.device_scopes import scope_labels
        labels = scope_labels([vm.info for vm in new_list], rooms=False)
        homes = {h["key"]: dict(h) for h in self._room_catalog.get("homes", [])}
        for vm in new_list:
            homes.setdefault(vm.info.home_key, {"key": vm.info.home_key,
                "homeId": vm.info.home_id, "name": labels[vm.info.home_key]})
        previous_home_name = self.currentHomeName
        self._homes = list(homes.values())
        from collections import Counter
        duplicate_names = Counter(h["name"] for h in self._homes)
        for home in self._homes:
            if duplicate_names[home["name"]] > 1:
                home["name"] += f"（{home['homeId'] or home['key']}）"
        if self._current_home not in homes:
            self._current_home = next(iter(homes), "")
            self._current_room = ""
            self.currentHomeChanged.emit()
        self.homesChanged.emit()
        if self.currentHomeName != previous_home_name:
            self.currentHomeNameChanged.emit()
        self._rebuild_rooms()
        self.devicesChanged.emit()
        self._refresh_power_states(force=False)
        self._refresh_metrics()
        self._load_card_icons()
        self.load_scenes()

    def _rebuild_rooms(self) -> None:
        from app.core.device_scopes import scope_labels
        self._room_labels = scope_labels([vm.info for vm in self._get_devices()])
        self._room_labels.update({room["key"]: room.get("name", room["label"])
                                  for room in self._room_catalog["rooms"]
                                  if room["key"].split("/room:", 1)[0] == self._current_home})
        self._navigation.refresh(self._room_catalog.get("account", ""), self._current_home, self._room_labels)
        self._room_labels = self._navigation.labels
        self._rooms = self._navigation.rooms
        self._home_cards.refresh(self._room_catalog.get("account", ""), self._current_home,
                                 [vm.did for vm in self._ordered_devices(self._get_devices())])
        if self._current_room and self._current_room not in self._rooms:
            self._current_room = ""
        self.roomsChanged.emit()
        self._announce_current_room()
        self.homeCardsChanged.emit()

    def _announce_current_room(self) -> None:
        # 只在房间真的变了才通知：以前每次重建都发，后台刷新会把 3D 区域选择一并清掉
        if self._current_room != self._announced_room:
            self._announced_room = self._current_room
            self.currentRoomChanged.emit()

    @Slot(str, result=str)
    def room_label(self, key: str) -> str:
        return getattr(self, "_room_labels", {}).get(key, key) if key else "全屋"

    def _resolve_room(self, room: str) -> str | None:
        if not room or room in self._rooms:
            return room
        # Old callers may pass display text. Never guess when names collide.
        keys = {vm.info.room_key for vm in self._get_devices() if vm.room == room}
        return next(iter(keys)) if len(keys) == 1 else None

    # ---- 定时开关规则 ----

    def _on_schedule_tick(self) -> None:
        """每 10s 判定一次：执行到点规则 + 播报今天错过的（不补执行）。"""
        if self._state != STATE_READY:
            return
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
        did = rule["did"]
        name = self._device_name(did)
        turn_on = rule["action"] == "on"

        def success(persistence_error):
            target = self._by_did.get(did)
            if target is not None:
                target.set_power(turn_on)
                self.powerSummaryChanged.emit()
            self.schedulesChanged.emit()
            if persistence_error:
                self.toastRequested.emit(f"定时已执行，但执行记录保存失败：{persistence_error}", "error")
            else:
                self.toastRequested.emit(f"已按定时{'打开' if turn_on else '关闭'}「{name}」（{rule['time']}）", "info")

        def failure(error):
            logger.warning("定时任务执行失败 %s: %s", name, error)
            self.toastRequested.emit(f"定时执行失败「{name}」：{error}", "error")

        self._scheduler.submit(rule, success, failure)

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
        try:
            rule = schedule_store.add(did, time, action)
        except OSError as exc:
            self.toastRequested.emit(str(exc), "error")
            return False
        if rule is None:
            return False
        self._notify_schedules()
        return True

    @Slot(str)
    def remove_schedule(self, rule_id: str) -> None:
        try:
            schedule_store.remove(rule_id)
        except OSError as exc:
            self.toastRequested.emit(str(exc), "error")
            return
        self._notify_schedules()

    @Slot(str, bool)
    def set_schedule_enabled(self, rule_id: str, enabled: bool) -> None:
        try:
            schedule_store.set_enabled(rule_id, enabled)
        except OSError as exc:
            self.toastRequested.emit(str(exc), "error")
            self.schedulesChanged.emit()
            return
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
        controller.system_scheme_changed.connect(self._on_system_scheme_changed)

    def _on_system_scheme_changed(self, _scheme: str) -> None:
        if settings_store.get_scene_style() == "system":
            self.sceneStyleChanged.emit()

    @Slot(str)
    @save_action("sceneStyleChanged")
    def set_scene_style(self, style: str) -> None:
        settings_store.set_scene_style(style)
        self.sceneStyleChanged.emit()

    @Slot(str)
    @save_action("sceneQualityChanged")
    def set_scene_quality(self, quality: str) -> None:
        settings_store.set_scene_quality(quality)
        self.sceneQualityChanged.emit()

    @Slot(str)
    @save_action("sceneProjectionChanged")
    def set_scene_projection(self, projection: str) -> None:
        settings_store.set_scene_projection(projection)
        self.sceneProjectionChanged.emit()

    @Slot(str)
    @save_action("settingsChanged")
    def set_theme_mode(self, mode: str) -> None:
        """切主题模式：写设置 → ThemeController 应用 → ThemeBridge 广播。"""
        settings_store.set_theme_mode(mode)
        if self._theme_controller is not None:
            self._theme_controller.set_mode(mode)
        self.settingsChanged.emit()

    @Slot(str)
    @save_action("settingsChanged")
    def set_accent(self, color: str) -> None:
        """换主题色（#rrggbb；空串 = 默认米家绿）。"""
        settings_store.set_theme_accent(color)
        if self._theme_controller is not None:
            self._theme_controller.set_mode(settings_store.get_theme_mode(), color)
        self.settingsChanged.emit()

    @Slot(bool)
    @save_action("settingsChanged")
    def set_hide_offline(self, value: bool) -> None:
        settings_store.set_hide_offline_devices(value)
        self.settingsChanged.emit()
        # 过滤规则变了，网格立即重算
        self.devicesChanged.emit()

    @Slot(bool)
    @save_action("settingsChanged")
    def set_hide_no_func(self, value: bool) -> None:
        settings_store.set_hide_no_func_devices(value)
        self.settingsChanged.emit()
        self.devicesChanged.emit()

    @Slot(bool)
    @save_action("settingsChanged")
    def set_minimize_to_tray(self, value: bool) -> None:
        settings_store.set_minimize_to_tray(value)
        self.settingsChanged.emit()

    @Slot(bool)
    @save_action("settingsChanged")
    def set_start_minimized(self, value: bool) -> None:
        settings_store.set_start_minimized(value)
        self.settingsChanged.emit()

    @Slot(bool)
    @save_action("settingsChanged")
    def set_check_update(self, value: bool) -> None:
        settings_store.set_check_update_enabled(value)
        self.settingsChanged.emit()

    @Slot(bool)
    @save_action("settingsChanged")
    def set_voice_fab(self, value: bool) -> None:
        settings_store.set_voice_fab_enabled(value)
        self.settingsChanged.emit()

    # ---- 房间筛选 ----

    @Slot(str)
    def select_room(self, room: str) -> None:
        room = self._resolve_room(room)
        if room is None or room == self._current_room:
            return
        self._current_room = room
        self._announce_current_room()
        # 切房间 = 可见列表变，GridView 的 model 绑定要重算
        self.devicesChanged.emit()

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
        """Open the shared device modal; reject stale or foreign-home cards."""
        self.open_device_from(did, "main")

    @Slot(str, str)
    def open_device_from(self, did: str, origin: str) -> None:
        """按入口所在的窗口打开详情：分出的设备窗口里点的卡片在那边呈现，
        其余入口（首页、3D 面板、挂件、托盘）都在主窗口呈现。"""
        device = self._by_did.get(did)
        if device is None or device.info.home_key != self._current_home:
            return
        origin = origin if origin in ("main", "detached") else "main"
        if origin != self._detail_origin:
            self._detail_origin = origin
            self.detailOriginChanged.emit()
        self._detail.open(did)
        self.detailOpened.emit(did)

    detailOrigin = Property(str, lambda self: self._detail_origin, notify=detailOriginChanged)

    @Slot(str)
    def open_board_device(self, did: str) -> None:
        """挂件入口：挂件跨家庭显示，其它家庭的设备先切到它所属的家庭再打开，
        与托盘的做法一致，详情始终对应主窗口当前显示的家庭。"""
        device = self._by_did.get(did)
        if device is None or not self.select_home(device.info.home_key):
            return
        self.open_device(did)

    @Slot(str)
    def load_card_brightness(self, did: str) -> None:
        """Lazily read one expanded card's real brightness capability/value."""
        device = self._by_did.get(did)
        if device is None or not device.online:
            return
        existing = self._card_brightness.get(did)
        if did in self._card_brightness_attempted:
            if existing is None or existing.busy:
                return
            if not existing.error:
                # 已有值：只在它过期后重读一次值（亮度可能在别处被改过），
                # 不重拉整份规格
                if (existing.prop is not None and time.monotonic()
                        - self._card_brightness_read_at.get(did, 0.0) > CARD_BRIGHTNESS_STALE_S):
                    self._read_card_brightness_value(did, existing)
                return
            # A transient detail/read failure can be retried from the inline
            # status affordance without reloading every device on the page.
            self._drop_card_brightness(did)
        self._card_brightness_attempted.add(did)
        brightness_vm = CardBrightnessVM(did, device)
        self._card_brightness[did] = brightness_vm
        device.set_brightness_vm(brightness_vm)
        self._jobs.submit(
            lambda d=did: self._service.device_detail(d),
            on_success=lambda detail, d=did, state=brightness_vm:
                self._on_card_brightness_detail(d, state, detail),
            on_error=lambda error, d=did, state=brightness_vm:
                self._on_card_brightness_failed(d, state, error),
            priority=PRIORITY_IDLE,
        )

    @Slot(str)
    def refresh_card_brightness(self, did: str) -> None:
        """Re-read capability and value after a device reconnects."""
        if did in self._card_brightness:
            self._drop_card_brightness(did)
        self.load_card_brightness(did)

    def _on_card_brightness_detail(self, did: str, state: CardBrightnessVM,
                                   detail) -> None:
        if self._by_did.get(did) is None or self._card_brightness.get(did) is not state:
            return
        prop = brightness_property(detail.props)
        if prop is None:
            state.set_unavailable()
            return
        state.set_property(prop)
        self._read_card_brightness_value(did, state)

    def _read_card_brightness_value(self, did: str, state: CardBrightnessVM) -> None:
        name = state.propertyName
        revision = self._commands.revision(did, name)
        # 先记时刻：在途期间重复展开不会再排一次
        self._card_brightness_read_at[did] = time.monotonic()
        self._jobs.submit(
            lambda d=did, n=name: self._service.read_props(d, [n]),
            on_success=lambda values, d=did, vm=state, n=name, rev=revision:
                self._on_card_brightness_value(d, vm, n, values, rev),
            on_error=lambda error, d=did, vm=state:
                self._on_card_brightness_failed(d, vm, error),
            priority=PRIORITY_IDLE,
        )

    def _on_detail_values(self, did: str, values: dict) -> None:
        """详情里读到或写入成功的亮度同步给卡片，否则卡片会从旧值开始拖。"""
        state = self._card_brightness.get(did)
        if state is None or state.busy or state.prop is None:
            return
        value = values.get(state.propertyName)
        if value is not None and state.set_value(value):
            self._card_brightness_read_at[did] = time.monotonic()

    def _on_card_brightness_value(self, did: str, state: CardBrightnessVM,
                                  name: str, values: dict, revision: int | None = None) -> None:
        if self._by_did.get(did) is None or self._card_brightness.get(did) is not state:
            return
        if state.busy or (revision is not None and revision != self._commands.revision(did, name)):
            return
        value = values.get(name)
        if value is None:
            state.set_failed("暂时无法读取亮度")
        elif not state.set_value(value):
            state.set_failed("读取到的亮度值不在设备规格范围内")

    def _on_card_brightness_failed(self, did: str, state: CardBrightnessVM,
                                   error: Exception) -> None:
        if self._by_did.get(did) is None or self._card_brightness.get(did) is not state:
            return
        state.set_failed(error)

    def _drop_card_brightness(self, did: str) -> None:
        state = self._card_brightness.pop(did, None)
        self._card_brightness_attempted.discard(did)
        self._card_brightness_read_at.pop(did, None)
        device = self._by_did.get(did)
        if device is not None and device.brightnessVM is state:
            device.set_brightness_vm(None)
        if state is not None:
            state.deleteLater()

    @Slot(str, "QVariant")
    def set_card_brightness(self, did: str, value) -> None:
        device = self._by_did.get(did)
        state = self._card_brightness.get(did)
        if (device is None or state is None or not device.online or state.busy
                or not state.hasValue or state.prop is None):
            return
        normalized = state.normalize_write(value)
        if normalized is None:
            return
        previous = state.value
        self._commands.advance(did, state.propertyName)
        state.set_busy(True)
        state.set_value(normalized)
        self._jobs.submit(
            lambda d=did, name=state.propertyName, v=normalized:
                self._service.write_prop(d, name, v),
            on_success=lambda _result, vm=state: self._on_card_brightness_written(vm),
            on_error=lambda error, vm=state, old=previous:
                self._on_card_brightness_write_failed(vm, error, old),
            priority=PRIORITY_CONTROL,
        )

    def _on_card_brightness_written(self, state):
        self._commands.advance(state.did, state.propertyName)
        state.set_busy(False)

    def _on_card_brightness_write_failed(self, state: CardBrightnessVM,
                                        error: Exception, previous: float) -> None:
        self._commands.advance(state.did, state.propertyName)
        state.set_busy(False)
        state.set_value(previous)
        self.toastRequested.emit(f"亮度设置失败：{error}", "error")
        logger.warning("卡片亮度写入失败 did=%s: %s", state.did, error)

    # ---- 改名（镜像 main_window._on_device_name_changed 的数据流）----

    @Slot(str, result="QVariant")
    def rename_info(self, did: str) -> dict:
        """给改名对话框的初始数据：当前名 / 云端名。"""
        vm = self._by_did.get(did)
        if vm is None:
            return {}
        from app.core import name_override_store, name_store
        from app.core.device_names import localized_name
        custom = name_override_store.get(did)
        return {
            "did": did,
            "current": vm.name,
            "cloud": localized_name(vm.cloud_name, vm.model, name_store.load().get(vm.model, "")),
            "custom": custom or "",
        }

    @Slot(str, str)
    def rename_device(self, did: str, name: str) -> None:
        """保存自定义名称；空串 = 恢复云端默认。只写本地，不回写云端。"""
        from app.core import name_override_store

        vm = self._by_did.get(did)
        if vm is None:
            return
        try:
            name_override_store.set_name(did, name)
        except OSError as exc:
            self.toastRequested.emit(str(exc), "error")
            return
        clean = name.strip()
        from app.core import name_store
        from app.core.device_names import localized_name
        vm.set_name(clean if clean else localized_name(
            vm.cloud_name, vm.model, name_store.load().get(vm.model, "")))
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
        self.powerSummaryChanged.emit()
        self._jobs.submit(
            lambda: (self._service.set_power_state(did, target), target)[1],
            on_success=lambda s, v=vm, d=did: self._on_power_done(v, d, s),
            on_error=lambda e, v=vm, d=did, prev=current:
                self._on_power_failed(v, e, d, prev),
            priority=PRIORITY_CONTROL,
        )

    def _on_power_done(self, vm: DeviceVM, did: str, new_state: bool,
                       *, notify: bool = True) -> None:
        vm.bump_gen()
        vm.set_busy(False)
        vm.set_power(new_state)
        self.powerSummaryChanged.emit()
        if notify:
            self.toastRequested.emit(
                f"已{'打开' if new_state else '关闭'}「{vm.name}」", "info")

    def _on_power_failed(self, vm: DeviceVM, error: Exception,
                         did: str, revert_to: bool | None) -> None:
        if revert_to is not None:
            vm.bump_gen()
            vm.set_power(revert_to)
        vm.set_busy(False)
        self.powerSummaryChanged.emit()
        self.toastRequested.emit(f"操作失败：{error}", "error")
        logger.warning("开关操作失败 did=%s: %s", did, error)

    @Slot(str, result=int)
    def turn_off_room(self, room: str) -> int:
        """Turn off online, confirmed-on devices in one room (or the whole home)."""
        room = self._resolve_room(room)
        if room is None:
            self.toastRequested.emit("房间名称不唯一，请先选择具体家庭的房间", "warn")
            return 0
        targets = [
            vm for vm in self._get_devices()
            if (not room or vm.info.room_key == room)
            and vm.online and vm.power_known is True and not vm.busy
        ]
        for vm in targets:
            previous = vm.power_known
            did = vm.did
            vm.bump_gen()
            vm.set_power(False)
            vm.set_busy(True)
            self._jobs.submit(
                lambda d=did: (self._service.set_power_state(d, False), False)[1],
                on_success=lambda state, v=vm, d=did: self._on_power_done(
                    v, d, state, notify=False),
                on_error=lambda error, v=vm, d=did, old=previous:
                    self._on_power_failed(v, error, d, old),
                priority=PRIORITY_CONTROL,
            )
        if targets:
            self.toastRequested.emit(f"正在关闭 {len(targets)} 台设备", "info")
            self.powerSummaryChanged.emit()
        return len(targets)

    # ---- 轮询 ----

    def _on_poll_tick(self) -> None:
        if self._poll_in_flight or not self._devices:
            return
        if not self._poll_gate.due():
            return
        self._refresh_power_states(force=True)

    def _refresh_power_states(self, force: bool) -> None:
        if self._poll_in_flight:
            return
        candidates = [vm.did for vm in self._devices if vm.online and not vm.busy]
        dids = self._poll_policy.select(candidates)
        if not dids:
            return
        self._poll_requested = dids
        self._poll_in_flight = True
        snapshot = {d: self._by_did[d].gen for d in dids}
        # 轮询顺带拉取规格：「隐藏无功能设备」开着时，可见列表可能因此变化
        visible = ([vm.did for vm in self._get_visible_devices()]
                   if settings_store.get_hide_no_func_devices() else None)
        submit_power_poll(self._jobs, self._service, dids,
            lambda states, snap=snapshot, seen=visible:
                self._apply_power_states(states, snap, seen),
            self._on_poll_error, preparation_jobs=self._web_jobs)

    def _apply_power_states(self, states: dict[str, bool | None],
                            snapshot: dict[str, int],
                            visible_before: list[str] | None = None) -> None:
        self._poll_in_flight = False
        self._poll_policy.record(self._poll_requested, states)
        dirty = False
        for did, state in states.items():
            vm = self._by_did.get(did)
            if vm is None:
                continue
            # 请求发出后被本地操作过：这条结果已过期，丢弃
            if snapshot.get(did, 0) != vm.gen:
                continue
            if not vm.online:
                continue
            dirty = dirty or vm.power_known != state
            vm.set_power(state)
        if dirty:
            self.powerSummaryChanged.emit()
        if (visible_before is not None
                and [vm.did for vm in self._get_visible_devices()] != visible_before):
            self.devicesChanged.emit()

    def _on_poll_error(self, error: Exception) -> None:
        self._poll_in_flight = False
        self._poll_policy.record(self._poll_requested, {})
        logger.warning("轮询设备开关状态失败: %s", error)

    def _known_power_snapshot(self) -> dict[str, bool | None]:
        return {vm.did: vm.power_known for vm in self._devices}

    # ---- 温湿度 ----

    def _refresh_metrics(self) -> None:
        selections = settings_store.get_metrics_selection()
        online_devices = [vm for vm in self._devices if vm.online]
        dids = [vm.did for vm in online_devices
                if vm.power_known is None or vm.did in selections]
        candidates = [vm.did for vm in online_devices]
        if not dids and not candidates:
            return

        submit_metrics(self._jobs, self._web_jobs, self._service,
                       dids, selections, candidates, self._apply_metrics_result,
                       lambda exc: logger.warning("拉取卡片读数失败: %s", exc))

    def _apply_metrics_result(self, result: tuple[
            dict[str, str | None], dict[str, dict[str, float]]]) -> None:
        metrics, climate = result
        normalized_climate: dict[str, dict[str, float]] = {}
        for did, values in climate.items():
            reading: dict[str, float] = {}
            for name, value in values.items():
                try:
                    reading[name] = float(value)
                except (TypeError, ValueError):
                    continue
            if reading:
                normalized_climate[did] = reading
                self._detail.observe_climate(did, reading)
        # read_metrics returns one climate_out key per successfully queried did,
        # including an empty map for devices without climate sensors. Devices
        # whose batch failed are absent, so their previous reading is kept;
        # when every batch fails it raises and this handler is not reached.
        updated_climate = dict(self._climate_measurements)
        for did, values in climate.items():
            if did in normalized_climate:
                updated_climate[did] = normalized_climate[did]
            else:
                updated_climate.pop(did, None)
        if updated_climate != self._climate_measurements:
            self._climate_measurements = updated_climate
            self.climateMeasurementsChanged.emit()
        self._apply_metrics(metrics)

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
        for model in models:
            self._jobs.submit(
                lambda m=model: self._service.icon_urls([m]),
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
        if state == STATE_LOGGED_OUT:
            self._detail.close()
            self._detail.clear_history()
        if state not in (STATE_LOADING, STATE_READY):
            self._scene_generation += 1
            self._loading_scenes = False
            self._scenes = []
            self._scenes_loaded = False
            self._scenes_error = ""
            self._running_scenes.clear()
            self.scenesChanged.emit()
            self._device_generation += 1
            self._loading_devices = False
            self._set_devices_refreshing(False)
        if state not in (STATE_LOADING, STATE_READY) and self._room_catalog["account"]:
            self._room_catalog = {"account": "", "rooms": []}
            self.roomCatalogChanged.emit()
        self._state = state
        self._status = status
        self.homeCardsChanged.emit()
        self.roomsChanged.emit()  # Includes navigation edit availability during sync/login.
        self.loginStateChanged.emit()
        self.statusChanged.emit()

    def shutdown(self) -> None:
        self._weather.shutdown()
        self._audio.shutdown()
        self._voice_commands.shutdown()
        self._scene_generation += 1
        self._login_qr_timeout.stop()
        self._login_generation += 1
        self._remove_login_qr_file()
        self._poll_timer.stop()
        self._metrics_timer.stop()
        self._schedule_timer.stop()
        self._scheduler.shutdown()
        if self._devices:
            device_cache.save(
                [vm.info for vm in self._devices],
                self._known_power_snapshot(), self._metrics)
        self._jobs.shutdown()
        self._web_jobs.shutdown()
