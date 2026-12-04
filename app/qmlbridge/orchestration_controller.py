# SPDX-License-Identifier: GPL-3.0-or-later
"""Process-triggered local automations for the QML interface."""

from __future__ import annotations

import copy
import math
import threading

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from app.core import orchestration_canvas, orchestration_store
from app.core.process_monitor import normalize_process_name
from app.core.jobs import JobExecutor, PRIORITY_CONTROL, PRIORITY_IDLE
from app.core.models import PropInfo
from app.core.process_monitor import process_counts, scan_running_processes
from app.qmlbridge.detail_vm import _label, _unit


class _RuleNoLongerActive(Exception):
    pass


def property_option(prop: PropInfo) -> dict | None:
    """Return only writable, safely editable MIoT properties."""
    if not prop.writable:
        return None
    if prop.type == "bool":
        return {"name": prop.name, "label": _label(prop), "type": "bool", "unit": ""}
    if prop.value_list:
        values = []
        for item in prop.value_list:
            value = item.get("value")
            if isinstance(value, (bool, int, float, str)):
                values.append({"value": value,
                               "label": str(item.get("desc_zh_cn")
                                            or item.get("description") or value)})
        if values:
            return {"name": prop.name, "label": _label(prop), "type": "enum",
                    "unit": _unit(prop), "options": values}
    if prop.type in ("int", "uint", "float") and prop.range:
        try:
            minimum, maximum, step = (float(value) for value in prop.range)
        except (TypeError, ValueError):
            return None
        if (not all(math.isfinite(value) for value in (minimum, maximum, step))
                or minimum > maximum or step <= 0):
            return None
        return {"name": prop.name, "label": _label(prop), "type": "number",
                "unit": _unit(prop), "min": minimum, "max": maximum,
                "step": step, "integer": prop.type in ("int", "uint")}
    return None


def validate_property_value(option: dict, value) -> object | None:
    """Validate and type a property value against the current MIoT spec."""
    kind = option.get("type")
    if kind == "bool":
        return value if isinstance(value, bool) else None
    if kind == "enum":
        for item in option.get("options", []):
            allowed = item.get("value")
            if type(allowed) is type(value) and allowed == value:
                return value
        return None
    if kind != "number" or isinstance(value, bool):
        return None
    try:
        number = float(value)
        minimum = float(option["min"])
        maximum = float(option["max"])
        step = float(option["step"])
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(number) or not minimum <= number <= maximum or step <= 0:
        return None
    steps = (number - minimum) / step
    if not math.isclose(steps, round(steps), rel_tol=1e-7, abs_tol=1e-7):
        return None
    if option.get("integer"):
        if not number.is_integer():
            return None
        return int(number)
    return number


class OrchestrationController(QObject):
    canvasChanged = Signal()
    rulesChanged = Signal()
    processesChanged = Signal()
    propertiesChanged = Signal()
    statusChanged = Signal()
    messageChanged = Signal()

    def __init__(self, vm, parent=None, *, process_scanner=None, scan_jobs=None,
                 poll_interval_ms: int = 2000, auto_start: bool = True) -> None:
        super().__init__(parent)
        self._vm = vm
        self._service = vm._service
        self._jobs = vm._jobs
        self._commands = vm._commands
        self._scanner = process_scanner or scan_running_processes
        self._scan_jobs = scan_jobs or JobExecutor(self)
        self._auto_start = auto_start
        self._editor_visible = False
        self._scan_in_flight = False
        self._has_process_baseline = False
        self._rules = orchestration_store.load()
        self._processes: list[dict] = []
        self._process_keys: set[str] = set()
        self._scan_error = ""
        self._message = ""
        self._message_is_error = False
        self._stopped = False
        self._session_token = 0
        self._guard = threading.RLock()
        self._pending: dict[str, tuple[str, object, dict]] = {}
        self._property_cache: dict[str, list[dict]] = {}
        self._property_loads: dict[str, int] = {}
        self._properties: list[dict] = []
        self._properties_did = ""
        self._properties_loaded = False
        self._properties_loading = False
        self._properties_error = ""
        self._property_request = 0
        self._timer = QTimer(self)
        self._timer.setInterval(max(500, int(poll_interval_ms)))
        self._timer.timeout.connect(self._poll_processes)
        self._vm.loginStateChanged.connect(self._on_session_changed)
        self._vm.devicesChanged.connect(self._on_devices_changed)
        self._vm.scenesChanged.connect(self._on_scenes_changed)
        self._sync_monitoring()

    @Slot(bool)
    def set_editor_visible(self, visible: bool) -> None:
        if self._editor_visible == visible:
            return
        self._editor_visible = visible
        if visible:
            self.processesChanged.emit()
        self._sync_monitoring()

    def _sync_monitoring(self) -> None:
        needed = not self._stopped and (self._editor_visible or (
            self._vm.loggedIn and any(rule["enabled"] for rule in self._rules)))
        if not needed:
            self._timer.stop()
            self._has_process_baseline = False
        elif self._auto_start and not self._timer.isActive():
            self._timer.start()
            self._read_processes(detect=False)
        self.statusChanged.emit()

    def _set_message(self, text: str, *, error: bool = False) -> None:
        if self._message != text or self._message_is_error != error:
            self._message = text
            self._message_is_error = error
            self.messageChanged.emit()

    def _notify_catalogs(self) -> None:
        self.rulesChanged.emit()

    def _on_devices_changed(self) -> None:
        self._refresh_pending_rules()
        self.rulesChanged.emit()

    def _on_scenes_changed(self) -> None:
        self._refresh_pending_rules()
        self.rulesChanged.emit()

    def _on_session_changed(self) -> None:
        with self._guard:
            self._session_token += 1
        self._has_process_baseline = False
        self._sync_monitoring()
        if not self._vm.loggedIn:
            for _revision, handle, context in self._pending.values():
                handle.cancel()
                if context.get("action_type") == "property":
                    self._release_property_context(context, success=False)
            self._pending.clear()
        self.rulesChanged.emit()
        if not self._vm.loggedIn:
            self._property_request += 1
            self._property_cache.clear()
            self._property_loads.clear()
            self._properties = []
            self._properties_did = ""
            self._properties_loaded = False
            self._properties_loading = False
            self._properties_error = "请先登录米家账号后加载设备属性。"
            self.propertiesChanged.emit()
        elif self._properties_did:
            self.load_device_properties(self._properties_did)

    def _get_rules(self) -> list:
        scenes = {(scene.scene_id, scene.home_id): scene for scene in self._vm._scenes}
        homes = {home["homeId"] for home in self._vm._homes}
        result = []
        for rule in self._rules:
            item = dict(rule)
            if rule["action_type"] == "scene":
                scene = scenes.get((rule["scene_id"], rule["home_id"]))
                item["available"] = bool(scene and rule["home_id"] in homes)
                item["action_summary"] = "运行「{}」".format(
                    scene.name if scene else rule["scene_name"])
            else:
                device = self._vm.device(rule["did"])
                item["available"] = bool(device and device.online)
                item["action_summary"] = "{} · {} → {}{}".format(
                    device.name if device else rule["device_name"],
                    rule["property_label"], rule["value_label"],
                    rule["property_unit"])
            result.append(item)
        return result

    @staticmethod
    def _display_value(value) -> str:
        if isinstance(value, bool):
            return "开启" if value else "关闭"
        return str(value)

    rules = Property("QVariantList", _get_rules, notify=rulesChanged)
    canvas = Property("QVariantMap", lambda self: orchestration_store.load_canvas(), notify=canvasChanged)
    processes = Property("QVariantList", lambda self: list(self._processes),
                         notify=processesChanged)
    properties = Property("QVariantList", lambda self: list(self._properties),
                           notify=propertiesChanged)
    propertiesDid = Property(str, lambda self: self._properties_did,
                              notify=propertiesChanged)
    propertiesLoading = Property(bool, lambda self: self._properties_loading,
                                 notify=propertiesChanged)
    propertiesError = Property(str, lambda self: self._properties_error,
                               notify=propertiesChanged)
    message = Property(str, lambda self: self._message, notify=messageChanged)
    messageIsError = Property(bool, lambda self: self._message_is_error,
                              notify=messageChanged)
    scanStatus = Property(str, lambda self: self._scan_error or (
        "每 2 秒扫描一次本机进程" if self._timer.isActive() else "按需扫描本机进程"),
                          notify=statusChanged)
    monitoring = Property(bool, lambda self: self._timer.isActive()
                          and any(rule["enabled"] for rule in self._rules),
                          notify=statusChanged)
    activeRuleCount = Property(int, lambda self: sum(rule["enabled"]
                                                      for rule in self._rules),
                               notify=rulesChanged)

    def _read_processes(self, *, detect: bool) -> None:
        if self._stopped or self._scan_in_flight:
            return
        self._scan_in_flight = True
        session = self._session_token

        def success(current):
            self._scan_in_flight = False
            if self._stopped:
                return
            if session != self._session_token:
                if self._timer.isActive():
                    self._read_processes(detect=False)
                return
            self._accept_processes(current, detect=detect)

        def failure(exc):
            self._scan_in_flight = False
            if self._stopped or session != self._session_token:
                return
            self._scan_error = f"进程扫描失败：{exc}"
            self.statusChanged.emit()

        self._scan_jobs.submit(lambda: process_counts(self._scanner()),
                               on_success=success, on_error=failure)

    def _accept_processes(self, current: list[dict], *, detect: bool) -> None:
        current_keys = {item["key"] for item in current}
        started = current_keys - self._process_keys if detect and self._has_process_baseline else set()
        had_error = bool(self._scan_error)
        self._scan_error = ""
        if current != self._processes:
            self._processes = current
            if self._editor_visible:
                self.processesChanged.emit()
        self._process_keys = current_keys
        self._has_process_baseline = True
        if had_error:
            self.statusChanged.emit()
        for key in sorted(started):
            for rule in self._rules:
                if rule["enabled"] and rule["process_name"] == key:
                    self._fire_rule(rule)

    @Slot()
    def scan_processes(self) -> None:
        """Refresh the picker and detect any new process since the last scan."""
        self._read_processes(detect=True)

    @Slot()
    def _poll_processes(self) -> None:
        if not self._stopped:
            self._read_processes(detect=True)

    @Slot(str)
    def load_device_properties(self, did: str) -> None:
        did = str(did or "")
        device = self._vm.device(did) if did else None
        if not self._vm.loggedIn or device is None or not device.online:
            self._property_request += 1
            self._properties = []
            self._properties_did = did
            self._properties_loaded = False
            self._properties_loading = False
            self._properties_error = "请先登录并选择一台设备。"
            self.propertiesChanged.emit()
            return
        if did in self._property_cache:
            self._properties = list(self._property_cache[did])
            self._properties_did = did
            self._properties_loaded = True
            self._properties_loading = False
            self._properties_error = "" if self._properties else "这台设备没有可编排的可写属性。"
            self.propertiesChanged.emit()
            return

        self._property_request += 1
        request = self._property_request
        self._properties = []
        self._properties_did = did
        self._properties_loaded = False
        self._properties_loading = True
        self._properties_error = ""
        self.propertiesChanged.emit()
        if did in self._property_loads:
            return
        self._property_loads[did] = request
        session = self._session_token

        def success(detail) -> None:
            if (self._stopped or session != self._session_token
                    or self._property_loads.get(did) != request):
                return
            self._property_loads.pop(did, None)
            options = [option for prop in detail.props if (option := property_option(prop))]
            self._property_cache[did] = options
            if did == self._properties_did:
                self._properties = list(options)
                self._properties_loaded = True
                self._properties_loading = False
                self._properties_error = "" if options else "这台设备没有可编排的可写属性。"
            self.propertiesChanged.emit()

        def failure(error: Exception) -> None:
            if self._property_loads.get(did) != request or session != self._session_token:
                return
            self._property_loads.pop(did, None)
            if did == self._properties_did:
                self._properties_loading = False
                self._properties_error = f"读取设备能力失败：{error}"
            self.propertiesChanged.emit()

        self._jobs.submit(lambda: self._service.device_detail(did),
                          on_success=success, on_error=failure,
                          priority=PRIORITY_IDLE)

    @Slot("QVariantMap", result=bool)
    def add_rule(self, values: dict) -> bool:
        if self._stopped or not self._vm.loggedIn:
            self._set_message("请先登录米家账号后创建编排。")
            return False
        if not isinstance(values, dict):
            self._set_message("编排内容无效，请重新填写。", error=True)
            return False
        rule = self._build_rule(values)
        if rule is None:
            return False
        try:
            orchestration_store.add(rule)
        except (OSError, ValueError) as exc:
            self._set_message(f"保存编排失败：{exc}", error=True)
            return False
        self._reload_rules()
        self._set_message("编排已保存。")
        self._vm.toastRequested.emit("编排已保存", "info")
        return True

    def _build_rule(self, values: dict) -> dict | None:
        process_name = normalize_process_name(values.get("process_name"))
        if not process_name:
            self._set_message("请在应用启动组件中选择或输入进程名称。", error=True)
            return None
        process_label = str(values.get("process_label") or process_name)
        rule = {"process_name": process_name, "process_label": process_label,
                "enabled": True, "action_type": values.get("action_type")}

        if rule["action_type"] == "scene":
            scene_id = str(values.get("scene_id") or "")
            home_id = str(values.get("home_id") or "")
            matches = [scene for scene in self._vm._scenes
                       if scene.scene_id == scene_id and scene.home_id == home_id]
            if len(matches) != 1 or home_id not in {home["homeId"] for home in self._vm._homes}:
                self._set_message("请选择当前账号中可用的场景。", error=True)
                return None
            rule.update(scene_id=scene_id, home_id=home_id, scene_name=matches[0].name)
        elif rule["action_type"] == "property":
            did = str(values.get("did") or "")
            prop_name = str(values.get("property") or "")
            device = self._vm.device(did)
            if device is None:
                self._set_message("所选设备已不可用，请刷新设备列表。", error=True)
                return None
            if did not in self._property_cache:
                self._set_message("设备属性尚未加载完成。", error=True)
                return None
            option = next((item for item in self._property_cache[did] if item["name"] == prop_name), None)
            value = validate_property_value(option or {}, values.get("value"))
            if option is None or value is None:
                self._set_message("属性值不符合设备当前规格。", error=True)
                return None
            value_label = self._display_value(value)
            if option["type"] == "enum":
                value_label = next(item["label"] for item in option["options"]
                                   if type(item["value"]) is type(value)
                                   and item["value"] == value)
            rule.update(did=did, device_name=device.name, property=prop_name,
                        property_label=option["label"], property_unit=option["unit"],
                        value_label=value_label, value=value)
        else:
            self._set_message("请选择要执行的场景或设备属性。", error=True)
            return None
        return rule

    @Slot(str, result="QVariantList")
    def device_property_options(self, did: str) -> list:
        return copy.deepcopy(self._property_cache.get(did, []))

    @Slot("QVariantMap", result=bool)
    def save_canvas(self, canvas: dict) -> bool:
        if self._stopped or not self._vm.loggedIn:
            self._set_message("请先登录米家账号后保存编排。", error=True)
            return False
        try:
            document = orchestration_canvas.normalize(canvas)
            nodes = {node["id"]: node for node in document["nodes"]}
            previous = {rule["id"]: rule for rule in self._rules}
            rules = []
            for edge in document["edges"]:
                source, target = nodes[edge["source"]], nodes[edge["target"]]
                values = dict(source["config"], **target["config"], action_type=target["kind"])
                values["process_name"] = normalize_process_name(values.get("process_name"))
                old = previous.get(edge["id"])
                keys = ("process_name", "action_type", "scene_id", "home_id") if target["kind"] == "scene" else (
                    "process_name", "action_type", "did", "property", "value")
                # Moving or disabling an existing node also works while its
                # device is offline or its old scene is absent from the catalog.
                if old and all(type(values.get(key)) is type(old.get(key))
                               and values.get(key) == old.get(key) for key in keys):
                    rule = dict(old)
                else:
                    rule = self._build_rule(values)
                    if rule is None:
                        return False
                rule.update(id=edge["id"], enabled=edge["enabled"])
                rules.append(rule)
            orchestration_store.save(rules, canvas=document)
        except (OSError, ValueError) as exc:
            self._set_message(f"保存画布失败：{exc}", error=True)
            return False
        self._reload_rules()
        self._set_message(f"画布已保存，{sum(rule['enabled'] for rule in rules)} 条连接已启用。")
        return True

    @Slot(str, bool, result=bool)
    def set_rule_enabled(self, rule_id: str, enabled: bool) -> bool:
        try:
            changed = orchestration_store.set_enabled(rule_id, enabled)
        except OSError as exc:
            self._set_message(f"保存编排状态失败：{exc}", error=True)
            return False
        if changed:
            self._reload_rules()
        return changed

    @Slot(str, result=bool)
    def remove_rule(self, rule_id: str) -> bool:
        try:
            removed = orchestration_store.remove(rule_id)
        except OSError as exc:
            self._set_message(f"删除编排失败：{exc}", error=True)
            return False
        if removed:
            self._reload_rules()
            self._set_message("编排已删除。")
        return removed

    def _reload_rules(self) -> None:
        self._rules = orchestration_store.load()
        self._refresh_pending_rules()
        self._sync_monitoring()
        self.rulesChanged.emit()
        self.statusChanged.emit()
        self.canvasChanged.emit()

    def _rule_targets_available(self, rule: dict) -> bool:
        if rule["action_type"] == "scene":
            homes = {home["homeId"] for home in self._vm._homes}
            return (rule["home_id"] in homes
                    and sum(scene.scene_id == rule["scene_id"]
                            and scene.home_id == rule["home_id"]
                            for scene in self._vm._scenes) == 1)
        device = self._vm.device(rule["did"])
        return device is not None and device.online

    def _refresh_pending_rules(self) -> None:
        active = {rule["id"]: rule for rule in self._rules}
        for rule_id, (revision, handle, context) in list(self._pending.items()):
            current = active.get(rule_id)
            if (current is None or not current["enabled"]
                    or current["revision"] != revision
                    or not self._rule_targets_available(context)):
                handle.cancel()

    def _rule_is_current(self, rule: dict, session: int) -> bool:
        with self._guard:
            if self._stopped or session != self._session_token:
                return False
        try:
            current = next((item for item in orchestration_store.load()
                            if item["id"] == rule["id"]), None)
        except OSError:
            return False
        return (self._vm.loggedIn and current is not None and current["enabled"]
                and current["revision"] == rule["revision"]
                and self._rule_targets_available(rule))

    def _finish_scene_rule(self, rule: dict, session: int,
                           executed: bool, error) -> None:
        pending = self._pending.get(rule["id"])
        if pending is None or pending[0] != rule["revision"]:
            return
        self._pending.pop(rule["id"], None)
        if isinstance(error, _RuleNoLongerActive):
            return
        if error is not None:
            if self._rule_is_current(rule, session):
                self._vm.toastRequested.emit(f"编排执行失败：{error}", "error")
                self._set_message(f"编排执行失败：{error}", error=True)
            return
        if executed and self._vm.loggedIn and session == self._session_token:
            self._vm.toastRequested.emit(
                f"应用启动触发：{rule['process_label']} · {self._action_label(rule)}", "info")

    def _release_property_context(self, context: dict, *, success: bool) -> bool:
        rule = context
        device = context["device"]
        if self._vm.device(rule["did"]) is not device:
            return False
        owns_command = (self._commands.revision(rule["did"], rule["property"])
                        == context["write_revision"])
        if context["is_power"]:
            device.bump_gen()
            if owns_command:
                if success:
                    device.set_power(bool(rule["value"]))
                elif context["previous_power"] is not None:
                    device.set_power(context["previous_power"])
            device.set_busy(False)
            self._vm.powerSummaryChanged.emit()
        prop_vm = context["prop_vm"]
        if prop_vm:
            prop_vm.set_busy(False)
            if owns_command:
                prop_vm.set_value(rule["value"] if success else context["previous_prop"])
        if success and owns_command:
            self._vm.detail_vm.valuesObserved.emit(
                rule["did"], {rule["property"]: rule["value"]})
        return owns_command

    def _fire_rule(self, rule: dict) -> None:
        if (not self._vm.loggedIn or rule["id"] in self._pending
                or not self._rule_targets_available(rule)):
            return
        session = self._session_token
        revision = rule["revision"]
        rule_id = rule["id"]

        if rule["action_type"] == "scene":
            if self._vm.scene_running_for_home(rule["scene_id"], rule["home_id"]):
                return
            handle = self._vm._queue_scene_for_home(
                rule["scene_id"], rule["home_id"],
                should_run=lambda: self._rule_is_current(rule, session),
                on_finished=lambda executed, error: self._finish_scene_rule(
                    rule, session, executed, error),
                notify=False)
            if handle is not None:
                self._pending[rule_id] = (revision, handle, copy.deepcopy(rule))
            return

        context = copy.deepcopy(rule)
        context["write_revision"] = None
        device = self._vm.device(rule["did"])
        owns_power_write = any(context.get("did") == rule["did"] and context.get("is_power")
                               for _revision, _handle, context in self._pending.values())
        if device is None or not device.online or (device.busy and not owns_power_write):
            return
        prop_vm = (next((item for item in self._vm.detail_vm._props
                         if item.name == rule["property"]), None)
                   if self._vm.detail_vm.did == rule["did"] else None)
        if prop_vm and prop_vm.busy:
            return
        previous_prop = prop_vm.value if prop_vm and prop_vm.loaded else None
        previous_power = device.power_known
        is_power = rule["property"] in ("on", "power", "switch") \
            and isinstance(rule["value"], bool)
        if is_power:
            device.bump_gen()
            if device.hasPower:
                device.set_power(rule["value"])
            device.set_busy(True)
            self._vm.powerSummaryChanged.emit()
        if prop_vm:
            prop_vm.set_busy(True)
            prop_vm.set_value(rule["value"])
        self._commands.advance(rule["did"], rule["property"])
        context.update(device=device, prop_vm=prop_vm,
                       previous_power=previous_power,
                       previous_prop=previous_prop, is_power=is_power,
                       write_revision=self._commands.revision(
                           rule["did"], rule["property"]))

        def execute():
            if not self._rule_is_current(rule, session):
                raise _RuleNoLongerActive()

            detail = self._service.device_detail(rule["did"])
            if detail is None or detail.did != rule["did"]:
                raise RuntimeError("无法读取所选设备的当前能力")
            prop = next((item for item in detail.props
                         if item.name == rule["property"]), None)
            option = property_option(prop) if prop else None
            value = validate_property_value(option or {}, rule["value"])
            if option is None or value is None:
                raise RuntimeError("设备属性已变化，请重新编辑编排")
            if (not self._rule_is_current(rule, session)
                    or self._commands.revision(rule["did"], rule["property"])
                    != context["write_revision"]):
                raise _RuleNoLongerActive()
            try:
                self._service.write_prop(rule["did"], rule["property"], value)
            finally:
                self._commands.advance(rule["did"], rule["property"])
                context["write_revision"] = self._commands.revision(
                    rule["did"], rule["property"])
            return True

        def finish(error=None):
            pending = self._pending.get(rule_id)
            if pending is None or pending[0] != revision:
                return
            self._pending.pop(rule_id, None)
            self._release_property_context(context, success=error is None)
            if isinstance(error, _RuleNoLongerActive):
                return
            if error is None:
                self._vm.toastRequested.emit(
                    f"应用启动触发：{rule['process_label']} · {self._action_label(rule)}", "info")
            else:
                self._vm.toastRequested.emit(f"编排执行失败：{error}", "error")
                self._set_message(f"编排执行失败：{error}", error=True)

        def success(_result):
            finish()

        def failure(error):
            if not self._rule_is_current(rule, session):
                error = _RuleNoLongerActive()
            finish(error)

        handle = self._jobs.submit(execute, on_success=success, on_error=failure,
                                   priority=PRIORITY_CONTROL)
        self._pending[rule_id] = (revision, handle, context)

    @staticmethod
    def _action_label(rule: dict) -> str:
        if rule["action_type"] == "scene":
            return f"运行「{rule['scene_name']}」"
        value = "开启" if rule["value"] is True else "关闭" if rule["value"] is False \
            else str(rule["value"])
        return (f"{rule['device_name']} · {rule['property_label']} → {value}"
                f"{rule['property_unit']}")

    @Slot()
    def shutdown(self) -> None:
        with self._guard:
            if self._stopped:
                return
            self._stopped = True
            self._session_token += 1
        self._timer.stop()
        self._scan_jobs.shutdown()
        self._property_request += 1
        for _revision, handle, _context in self._pending.values():
            handle.cancel()
        self._pending.clear()
