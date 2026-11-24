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

logger = logging.getLogger(__name__)

# 与 prop_widgets._PROP_UNITS 对齐的常用单位
_PROP_UNITS = {
    "temperature": "°C", "relative-humidity": "%", "humidity": "%",
    "brightness": "", "illuminance": "lx", "pm2.5": "μg/m³", "co2": "ppm",
    "power-consumption": "W", "voltage": "V", "electric-current": "A",
}

# 常见属性的中文短名（面板里用，比 spec 的 desc 短）
_PROP_LABELS = {
    "on": "电源", "mode": "模式", "brightness": "亮度", "color-temperature": "色温",
    "ct": "色温", "fan-speed": "风速", "speed": "风速", "temperature": "温度",
    "relative-humidity": "湿度", "target-temperature": "目标温度",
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
    if zh and zh != prop.desc:
        return zh
    # desc 本身可能是 "lowest-brightness / 最低亮度千分比-0恢复默认"，
    # 取「/」前的英文短名没有意义，直接取「/」后的中文部分更可读
    if " / " in (prop.desc or ""):
        tail = (prop.desc or "").split(" / ", 1)[1]
        if tail:
            return tail
    return prop.desc or prop.name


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
    loadingChanged = Signal()
    errorChanged = Signal()
    toastRequested = Signal(str, str)

    def __init__(self, service: MijiaService, jobs: JobExecutor,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._jobs = jobs
        self._did = ""
        self._name = ""
        self._model = ""
        self._detail: DeviceDetail | None = None
        self._props: list[PropVM] = []
        self._actions: list[ActionInfo] = []
        self._loading = False
        self._error = ""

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
        return [{"name": a.name, "desc": a.desc} for a in self._actions]

    actions = Property("QVariantList", _get_actions, notify=propsChanged)

    def _get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, _get_loading, notify=loadingChanged)

    def _get_error(self) -> str:
        return self._error

    error = Property(str, _get_error, notify=errorChanged)

    # ---- 生命周期 ----

    @Slot(str)
    def open(self, did: str) -> None:
        self._did = did
        self._error = ""
        self._loading = True
        self._set_props([])
        self.loadingChanged.emit()
        self.errorChanged.emit()
        self._jobs.submit(
            lambda: self._service.device_detail(did),
            on_success=self._on_loaded,
            on_error=self._on_failed,
        )

    def _on_loaded(self, detail: DeviceDetail) -> None:
        self._detail = detail
        self._name = detail.name
        self._model = detail.model
        self._actions = detail.actions
        props = [PropVM(p, self) for p in detail.props]
        # 主滑块（亮度/色温）排最前
        props.sort(key=lambda p: (0 if p.isPrimary else 1))
        self._set_props(props)
        self._loading = False
        self.loadingChanged.emit()
        # 读全部可读属性的当前值
        names = [p.name for p in detail.props if p.readable]
        if names:
            self._jobs.submit(
                lambda: self._service.read_props(detail.did, names),
                on_success=self._on_values,
                on_error=lambda exc: logger.warning("读取属性值失败: %s", exc),
            )

    def _on_values(self, values: dict) -> None:
        for vm in self._props:
            if vm.name in values:
                vm.set_value(values[vm.name])

    def _on_failed(self, error: Exception) -> None:
        self._loading = False
        self._error = str(error)
        self.loadingChanged.emit()
        self.errorChanged.emit()

    def _set_props(self, props: list[PropVM]) -> None:
        for old in self._props:
            old.setParent(None)
        self._props = props
        self.propsChanged.emit()

    @Slot()
    def close(self) -> None:
        self._did = ""
        self._set_props([])
        self._detail = None
        self.propsChanged.emit()

    # ---- 写入 ----

    @Slot(str, "QVariant")
    def write(self, name: str, value) -> None:
        vm = next((p for p in self._props if p.name == name), None)
        if vm is None or vm.busy:
            return
        prev = vm.value
        vm.set_busy(True)
        # 乐观更新
        vm.set_value(value)
        self._jobs.submit(
            lambda: self._service.write_prop(self._did, name, value),
            on_success=lambda _r, v=vm: self._on_written(v),
            on_error=lambda e, v=vm, p=prev: self._on_write_failed(v, e, p),
            priority=PRIORITY_CONTROL,
        )

    def _on_written(self, vm: PropVM) -> None:
        vm.set_busy(False)

    def _on_write_failed(self, vm: PropVM, error: Exception, prev) -> None:
        vm.set_busy(False)
        vm.set_value(prev)
        self.toastRequested.emit(f"设置失败：{error}", "error")
        logger.warning("写入属性失败 %s: %s", vm.name, error)

    @Slot(str)
    def run_action(self, name: str) -> None:
        if not self._did:
            return
        self._jobs.submit(
            lambda: self._service.run_action(self._did, name),
            on_success=lambda _r, n=name: self.toastRequested.emit(f"已执行「{n}」", "info"),
            on_error=lambda e: self.toastRequested.emit(f"执行失败：{e}", "error"),
            priority=PRIORITY_CONTROL,
        )
