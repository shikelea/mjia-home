# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""设备详情面板的视图模型：属性列表 + 当前值 + 写入/动作。

镜像 app.ui.prop_widgets 的分派规则（build_prop_section）：
  bool + writable        → 开关行
  writable + value_list  → 枚举网格
  writable + range       → 滑块
  writable + string      → 文本输入
  writable 其他           → 状态胶囊（只读展示，避免暴露无意义数字输入）
  不可写                 → 只读 / 状态胶囊

QML 侧用 PropVM.kind 直接选控件，不在 QML 里重复判断。
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Property, QObject, Signal, Slot

from app.core.jobs import PRIORITY_CONTROL, JobExecutor
from app.core.models import ActionInfo, DeviceDetail, PropInfo
from app.core.service import MijiaService, format_metric
from app.core.climate_history import ClimateHistory, climate_value
from app.core.device_categories import is_light
from app.core.device_panels import light_roles
from app.core.light_appearance import light_appearance
from app.qmlbridge.climate_history_vm import ClimateHistoryVM

logger = logging.getLogger(__name__)

# 与 prop_widgets._PROP_UNITS 对齐的常用单位
_PROP_UNITS = {
    "temperature": "°C", "relative-humidity": "%", "humidity": "%", "battery-level": "%",
    "brightness": "", "illuminance": "lx", "pm2.5": "μg/m³", "co2": "ppm",
    "power-consumption": "W", "voltage": "V", "electric-current": "A",
}

# 常见属性的中文短名（面板里用，比 spec 的 desc 短）
_PROP_LABELS = {
    "on": "电源", "mode": "模式", "brightness": "亮度", "color-temperature": "色温",
    "ct": "色温", "fan-speed": "风速", "speed": "风速", "temperature": "温度",
    "relative-humidity": "湿度", "humidity": "湿度", "target-temperature": "目标温度",
    "volume": "音量", "mute": "静音", "switch": "开关", "power": "电源",
}


def _label(prop: PropInfo) -> str:
    """属性短名：优先内置短名表，其次 spec_zh 兜底表，最后退回 desc。"""
    from app.core.spec_zh import prop_desc_zh

    short = _PROP_LABELS.get(prop.name)
    if short:
        return short
    zh = prop_desc_zh(prop.name, prop.desc)
    # desc 常是「英文 / 中文-备注」长串：有中文兜底名就用它
    # desc 本身可能是 "lowest-brightness / 最低亮度千分比-0恢复默认"，
    # 取「/」前的英文短名没有意义，直接取「/」后的中文部分更可读
    if " / " in (zh or ""):
        tail = zh.split(" / ", 1)[1]
        if tail:
            return tail
    return zh or prop.desc or prop.name


def _unit(prop: PropInfo) -> str:
    return _PROP_UNITS.get(prop.name, "")


def _format(value, prop: PropInfo) -> str:
    if value is None or value == "":
        return "—"
    if value is True:
        return "开启"
    if value is False:
        return "关闭"
    if prop.value_list:
        for item in prop.value_list:
            if item.get("value") == value:
                return str(item.get("desc_zh_cn") or item.get("description") or value)
    if prop.type in ("int", "uint", "float"):
        u = _unit(prop)
        if u:
            return f"{value}{u}"
    return str(value)


def _kind_of(prop: PropInfo) -> str:
    """控件类型，QML 的 Loader 按它选组件。"""
    if prop.type == "bool" and prop.writable:
        return "switch"
    if prop.writable and prop.value_list:
        return "enum"
    if prop.writable and prop.range and prop.type in ("int", "uint", "float"):
        return "slider"
    if prop.writable and prop.type == "string":
        return "text"
    if prop.writable:
        return "pill"
    if not prop.readable or prop.value_list:
        return "readonly"
    return "pill"


def _decimals_of(step: float) -> int:
    text = f"{step:g}"
    return len(text.split(".")[1]) if "." in text else 0


def _is_primary_slider(prop: PropInfo) -> bool:
    """亮度/色温这类高频调节滑块，布局时排在最前（镜像 prop_widgets）。"""
    name = prop.name.lower()
    return (
        prop.writable and bool(prop.range)
        and prop.type in ("int", "uint", "float")
        and ("bright" in name or "color" in name
             or name.endswith("-ct") or name == "ct"
             or "temperature" in name)
    )


class PropVM(QObject):
    """单个属性的视图状态。"""

    valueChanged = Signal()
    busyChanged = Signal()

    def __init__(self, prop: PropInfo, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._prop = prop
        self._value = None
        self._busy = False
        self._loaded = False

    @property
    def prop(self) -> PropInfo:
        return self._prop

    def _get_name(self) -> str:
        return self._prop.name

    name = Property(str, _get_name, notify=valueChanged)

    def _get_label(self) -> str:
        return _label(self._prop)

    label = Property(str, _get_label, notify=valueChanged)

    def _get_desc(self) -> str:
        return self._prop.desc or self._prop.name

    desc = Property(str, _get_desc, notify=valueChanged)

    def _get_kind(self) -> str:
        return _kind_of(self._prop)

    kind = Property(str, _get_kind, notify=valueChanged)

    def _get_value(self):
        return self._value

    value = Property("QVariant", _get_value, notify=valueChanged)

    def _get_display(self) -> str:
        return _format(self._value, self._prop)

    display = Property(str, _get_display, notify=valueChanged)

    def _get_writable(self) -> bool:
        return self._prop.writable

    writable = Property(bool, _get_writable, notify=valueChanged)

    def _get_readable(self) -> bool:
        return self._prop.readable

    readable = Property(bool, _get_readable, notify=valueChanged)

    def _get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, _get_busy, notify=busyChanged)

    def _get_loaded(self) -> bool:
        return self._loaded

    loaded = Property(bool, _get_loaded, notify=valueChanged)

    # 滑块参数
    def _get_min(self) -> float:
        return float(self._prop.range[0]) if self._prop.range else 0.0

    min = Property(float, _get_min, notify=valueChanged)

    def _get_max(self) -> float:
        return float(self._prop.range[1]) if self._prop.range else 100.0

    max = Property(float, _get_max, notify=valueChanged)

    def _get_step(self) -> float:
        return float(self._prop.range[2]) if self._prop.range else 1.0

    step = Property(float, _get_step, notify=valueChanged)

    def _get_decimals(self) -> int:
        return _decimals_of(self.step) if self._prop.range else 0

    decimals = Property(int, _get_decimals, notify=valueChanged)

    def _get_unit(self) -> str:
        return _unit(self._prop)

    unit = Property(str, _get_unit, notify=valueChanged)

    # 枚举选项
    def _get_options(self) -> list:
        out = []
        for item in self._prop.value_list or []:
            out.append({
                "value": item.get("value"),
                "label": str(item.get("desc_zh_cn") or item.get("description") or item.get("value")),
            })
        return out

    options = Property("QVariantList", _get_options, notify=valueChanged)

    def _get_is_primary(self) -> bool:
        return _is_primary_slider(self._prop)

    isPrimary = Property(bool, _get_is_primary, notify=valueChanged)

    # ---- 更新入口 ----

    def set_value(self, value) -> None:
        self._loaded = True
        if self._value == value:
            self.valueChanged.emit()   # loaded 可能刚变
            return
        self._value = value
        self.valueChanged.emit()

    def set_busy(self, busy: bool) -> None:
        if self._busy == busy:
            return
        self._busy = busy
        self.busyChanged.emit()


class DeviceDetailVM(QObject):
    """设备详情面板：prop 列表 + 读/写/动作。"""

    propsChanged = Signal()
    actionBusyChanged = Signal()
    loadingChanged = Signal()
    errorChanged = Signal()
    climateChanged = Signal()
    lightAppearanceChanged = Signal()
    toastRequested = Signal(str, str)
    # 详情里读到或写入成功的属性值 (did, {name: value})；卡片亮度等副本据此同步
    valuesObserved = Signal(str, object)

    def __init__(self, service: MijiaService, jobs: JobExecutor,
                 parent: QObject | None = None, commands=None) -> None:
        super().__init__(parent)
        self._service = service
        self._jobs = jobs
        from app.core.commands import DeviceCommandCoordinator
        self._commands = commands or DeviceCommandCoordinator()
        self._did = ""
        self._name = ""
        self._model = ""
        self._detail: DeviceDetail | None = None
        self._props: list[PropVM] = []
        self._actions: list[ActionInfo] = []
        # Shared by the main and detached detail surfaces so they cannot
        # enqueue the same physical action twice.
        self._pending_actions: set[tuple[str, str]] = set()
        self._loading = False
        self._error = ""
        self._request_generation = 0
        self._history = ClimateHistory()
        self._cloud_history = ClimateHistoryVM(service, jobs, self)
        self._refreshing = False

    def _get_did(self) -> str:
        return self._did

    did = Property(str, _get_did, notify=propsChanged)

    def _get_name(self) -> str:
        return self._name

    name = Property(str, _get_name, notify=propsChanged)

    def _get_model(self) -> str:
        return self._model

    model = Property(str, _get_model, notify=propsChanged)

    def _get_props(self) -> list:
        return self._props

    props = Property("QVariantList", _get_props, notify=propsChanged)

    def _get_actions(self) -> list:
        from app.core.spec_zh import action_desc_zh
        return [{"name": a.name, "desc": action_desc_zh(a.name, a.desc).split(" / ")[-1]}
                for a in self._actions]

    actions = Property("QVariantList", _get_actions, notify=propsChanged)

    def _get_pending_actions(self) -> list[str]:
        return [name for pending_did, name in self._pending_actions
                if pending_did == self._did]

    pendingActions = Property("QVariantList", _get_pending_actions,
                              notify=actionBusyChanged)

    isLight = Property(bool, lambda self: self._detail is not None and is_light(self._detail),
                       notify=propsChanged)

    def _get_light_controls(self):
        roles = light_roles([vm.prop for vm in self._props]) if self.isLight else {}
        return {role: next(vm for vm in self._props if vm.name == name)
                for role, name in roles.items()}

    lightControls = Property("QVariantMap", _get_light_controls, notify=propsChanged)

    def _get_light_appearance(self):
        if not self.isLight or self._error:
            return {}
        return light_appearance([vm.prop for vm in self._props],
                                {vm.name: vm.value for vm in self._props if vm.loaded})

    lightAppearance = Property("QVariantMap", _get_light_appearance, notify=lightAppearanceChanged)

    def _get_advanced_props(self):
        main = set(light_roles([vm.prop for vm in self._props]).values()) if self.isLight else set()
        return [vm for vm in self._props if vm.name not in main]

    advancedProps = Property("QVariantList", _get_advanced_props, notify=propsChanged)
    history = Property(QObject, lambda self: self._cloud_history, constant=True)

    def _get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, _get_loading, notify=loadingChanged)

    def _get_error(self) -> str:
        return self._error

    error = Property(str, _get_error, notify=errorChanged)

    isClimate = Property(bool, lambda self: (
        any(p.name == "temperature" and p.readable and not p.writable for p in self._props)
        and any(p.name in ("humidity", "relative-humidity") and p.readable and not p.writable
                for p in self._props)
        and not any(p.writable and p.name in ("on", "power", "switch", "target-temperature")
                    for p in self._props)), notify=propsChanged)

    def _get_climate(self) -> dict:
        result = {}
        for prop in self._props:
            if prop.loaded:
                value = climate_value(prop.name, prop.value)
                if value is not None:
                    result["humidity" if prop.name == "relative-humidity" else prop.name] = value
        return result

    climate = Property("QVariantMap", _get_climate, notify=climateChanged)
    climateHistory = Property("QVariantList", lambda self: self._history.samples(self._did),
                              notify=climateChanged)
    refreshing = Property(bool, lambda self: self._refreshing, notify=climateChanged)

    def observe_climate(self, did: str, values: dict) -> None:
        changed = self._history.observe(did, values)
        if did == self._did:
            for prop in self._props:
                key = prop.name
                if key in ("humidity", "relative-humidity") and key not in values:
                    key = "humidity" if key == "relative-humidity" else "relative-humidity"
                if key in values and not prop.writable:
                    prop.set_value(values[key])
            if changed:
                self.climateChanged.emit()

    def clear_history(self) -> None:
        self._history.clear()
        self._cloud_history.close()
        self.climateChanged.emit()

    # ---- 生命周期 ----

    @Slot(str)
    def open(self, did: str) -> None:
        self._cloud_history.close()
        self._request_generation += 1
        generation = self._request_generation
        self._did = did
        self._name = ""
        self._model = ""
        self._detail = None
        self._actions = []
        self._refreshing = False
        self._error = ""
        self._loading = True
        self._set_props([])
        self.actionBusyChanged.emit()
        self.loadingChanged.emit()
        self.errorChanged.emit()
        self.climateChanged.emit()
        self._jobs.submit(
            lambda: self._service.device_detail(did),
            on_success=lambda detail, g=generation, d=did:
                self._on_loaded(detail, g, d),
            on_error=lambda error, g=generation, d=did:
                self._on_failed(error, g, d),
        )

    def _is_current_request(self, generation: int, did: str) -> bool:
        return generation == self._request_generation and did == self._did

    def _on_loaded(self, detail: DeviceDetail, generation: int, did: str) -> None:
        if not self._is_current_request(generation, did):
            return
        self._detail = detail
        from app.core import name_override_store, name_store
        from app.core.device_names import localized_name
        self._name = name_override_store.get(did) or localized_name(
            detail.name, detail.model, name_store.load().get(detail.model, ""))
        self._model = detail.model
        self._actions = detail.actions
        props = [PropVM(p, self) for p in detail.props]
        # 主滑块（亮度/色温）排最前
        props.sort(key=lambda p: (0 if p.isPrimary else 1))
        self._set_props(props)
        self._loading = False
        self.loadingChanged.emit()
        # 读全部可读属性的当前值
        self.refresh()
        if self.isClimate:
            self._cloud_history.open(did)

    @Slot()
    def refresh(self) -> None:
        if self._refreshing or not self._did or self._detail is None:
            return
        did, generation = self._did, self._request_generation
        names = [p.name for p in self._detail.props if p.readable]
        if names:
            self._refreshing = True
            self.climateChanged.emit()
            revisions = {n: self._commands.revision(did, n) for n in names}
            self._jobs.submit(
                lambda d=did, n=names: self._service.read_props(d, n),
                on_success=lambda values, g=generation, d=did, rev=revisions:
                    self._on_values(values, g, d, rev),
                on_error=lambda exc, g=generation, d=did:
                    self._on_values_failed(exc, g, d),
            )

    def _on_values(self, values: dict, generation: int, did: str,
                   revisions: dict | None = None) -> None:
        if not self._is_current_request(generation, did):
            return
        self._refreshing = False
        self._error = ""
        self.errorChanged.emit()
        applied = {}
        for vm in self._props:
            if (vm.name in values and not vm.busy
                    and (revisions is None or revisions.get(vm.name, 0)
                         == self._commands.revision(did, vm.name))):
                vm.set_value(values[vm.name])
                applied[vm.name] = values[vm.name]
        if applied:
            self.valuesObserved.emit(did, applied)
        self._history.observe(did, values)
        self.climateChanged.emit()
        self.lightAppearanceChanged.emit()

    def _on_values_failed(self, error: Exception, generation: int, did: str) -> None:
        if self._is_current_request(generation, did):
            self._refreshing = False
            self._error = "读取当前数据失败，请稍后刷新"
            self.errorChanged.emit()
            self.climateChanged.emit()
            self.lightAppearanceChanged.emit()
            logger.warning("读取设备属性失败 %s: %s", did, error)

    def _on_failed(self, error: Exception, generation: int, did: str) -> None:
        if not self._is_current_request(generation, did):
            return
        self._loading = False
        self._error = str(error)
        self.loadingChanged.emit()
        self.errorChanged.emit()

    def _set_props(self, props: list[PropVM]) -> None:
        for old in self._props:
            old.valueChanged.disconnect(self.lightAppearanceChanged.emit)
            old.setParent(None)
        self._props = props
        for prop in props:
            prop.valueChanged.connect(self.lightAppearanceChanged.emit)
        self.propsChanged.emit()
        self.lightAppearanceChanged.emit()

    @Slot()
    def close(self) -> None:
        self._cloud_history.close()
        self._request_generation += 1
        was_loading = self._loading
        self._did = ""
        self._name = ""
        self._model = ""
        self._actions = []
        self._loading = False
        self._error = ""
        self._refreshing = False
        self._set_props([])
        self._detail = None
        self.propsChanged.emit()
        self.actionBusyChanged.emit()
        if was_loading:
            self.loadingChanged.emit()
        self.errorChanged.emit()
        self.climateChanged.emit()

    # ---- 写入 ----

    @Slot(str, "QVariant")
    def write(self, name: str, value) -> None:
        if not self._did:
            return
        vm = next((p for p in self._props if p.name == name), None)
        if vm is None or vm.busy:
            return
        did = self._did
        generation = self._request_generation
        prev = vm.value
        self._commands.advance(did, name)
        vm.set_busy(True)
        # 乐观更新
        vm.set_value(value)
        self._jobs.submit(
            lambda d=did: self._service.write_prop(d, name, value),
            on_success=lambda _r, v=vm, d=did, g=generation:
                self._on_written(v, d, g),
            on_error=lambda error, v=vm, p=prev, d=did, g=generation:
                self._on_write_failed(v, error, p, d, g),
            priority=PRIORITY_CONTROL,
        )

    def _on_written(self, vm: PropVM, _did: str, _generation: int) -> None:
        self._commands.advance(_did, vm.name)
        vm.set_busy(False)
        self.valuesObserved.emit(_did, {vm.name: vm.value})

    def _on_write_failed(self, vm: PropVM, error: Exception, prev,
                         did: str, generation: int) -> None:
        self._commands.advance(did, vm.name)
        vm.set_busy(False)
        vm.set_value(prev)
        if self._is_current_request(generation, did):
            self.toastRequested.emit(f"设置失败：{error}", "error")
        logger.warning("写入属性失败 %s: %s", vm.name, error)

    @Slot(str)
    def run_action(self, name: str) -> None:
        if not self._did or not name or self._detail is None:
            return
        did = self._did
        if not any(action.name == name for action in self._actions):
            return
        # Reject offline actions at the presenter boundary too, so callers
        # that bypass a disabled QML button cannot enqueue an invalid command.
        owner = self.parent()
        lookup = getattr(owner, "device", None)
        if callable(lookup):
            device = lookup(did)
            if device is None or not device.online:
                return
        key = (did, name)
        if key in self._pending_actions:
            return
        generation = self._request_generation
        self._pending_actions.add(key)
        self.actionBusyChanged.emit()
        try:
            self._jobs.submit(
                lambda d=did: self._service.run_action(d, name),
                on_success=lambda _r, n=name, d=did, g=generation:
                    self._on_action_finished(n, d, g),
                on_error=lambda error, n=name, d=did, g=generation:
                    self._on_action_failed(n, error, d, g),
                priority=PRIORITY_CONTROL,
            )
        except Exception as error:
            self._release_action(name, did)
            if self._is_current_request(generation, did):
                self.toastRequested.emit(f"执行失败：{error}", "error")
            logger.warning("提交动作失败 %s: %s", name, error)

    def _on_action_finished(self, name: str, did: str, generation: int) -> None:
        self._release_action(name, did)
        if self._is_current_request(generation, did):
            self.toastRequested.emit(f"已执行「{name}」", "info")

    def _on_action_failed(self, name: str, error: Exception,
                          did: str, generation: int) -> None:
        self._release_action(name, did)
        if self._is_current_request(generation, did):
            self.toastRequested.emit(f"执行失败：{error}", "error")
        logger.warning("执行设备动作失败 %s: %s", name, error)

    def _release_action(self, name: str, did: str) -> None:
        key = (did, name)
        if key not in self._pending_actions:
            return
        self._pending_actions.remove(key)
        self.actionBusyChanged.emit()
