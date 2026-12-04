# SPDX-License-Identifier: GPL-3.0-or-later
"""Atomic local storage for process-triggered device automations."""

from __future__ import annotations

import math
import uuid

from app.core import _json_store
from app.core.process_monitor import normalize_process_name
from app.core import orchestration_canvas

_VERSION = 1
_FILENAME = "orchestrations.json"
_MAX_RULES = 500


def _empty() -> dict:
    return {"version": _VERSION, "rules": []}


def _value(value):
    if isinstance(value, bool) or isinstance(value, str):
        return value if len(str(value)) <= 256 else None
    if isinstance(value, int):
        return value if abs(value) <= 1_000_000_000 else None
    if isinstance(value, float):
        return value if math.isfinite(value) and abs(value) <= 1_000_000_000 else None
    return None


def normalize_rule(rule: object) -> dict | None:
    if not isinstance(rule, dict):
        return None
    process_name = normalize_process_name(rule.get("process_name"))
    action_type = rule.get("action_type")
    identifier = rule.get("id")
    if not isinstance(identifier, str) or not identifier:
        identifier = uuid.uuid4().hex[:12]
    if len(identifier) > 80 or not process_name:
        return None

    normalized = {
        "id": identifier,
        "process_name": process_name,
        "action_type": action_type,
        "enabled": bool(rule.get("enabled", True)),
        "process_label": str(rule.get("process_label") or process_name)[:260],
        "revision": str(rule.get("revision") or ""),
    }
    if action_type == "scene":
        scene_id = str(rule.get("scene_id") or "")
        home_id = str(rule.get("home_id") or "")
        if not scene_id or not home_id:
            return None
        normalized.update(scene_id=scene_id[:256], home_id=home_id[:256],
                          scene_name=str(rule.get("scene_name") or "场景")[:120])
        return normalized

    if action_type != "property":
        return None
    did = str(rule.get("did") or "")
    prop = str(rule.get("property") or "")
    value = _value(rule.get("value"))
    if not did or not prop or value is None:
        return None
    normalized.update(did=did[:256], property=prop[:128], value=value,
                      device_name=str(rule.get("device_name") or "设备")[:120],
                      property_label=str(rule.get("property_label") or prop)[:120],
                      property_unit=str(rule.get("property_unit") or "")[:32],
                      value_label=str(rule.get("value_label") or value)[:120])
    return normalized


def _read_raw() -> dict:
    path = _json_store.data_file(_FILENAME)
    raw = _json_store.read_json(path, _empty())
    if raw.get("version") != _VERSION:
        _json_store.quarantine(path, f"不认识的版本 {raw.get('version')!r}")
        return _empty()
    rules = raw.get("rules")
    if not isinstance(rules, list):
        _json_store.quarantine(path, "rules 不是列表")
        return _empty()
    raw["rules"] = [item for item in (normalize_rule(rule) for rule in rules) if item]
    return raw


def load() -> list[dict]:
    return [dict(rule) for rule in _read_raw()["rules"]]


def load_canvas() -> dict:
    raw = _read_raw()
    if "canvas" in raw:
        try:
            return orchestration_canvas.normalize(raw["canvas"])
        except ValueError:
            pass
    return orchestration_canvas.from_rules(raw["rules"])


@_json_store.synchronized(_FILENAME)
def save(rules: list[dict], *, canvas: dict | None = None) -> list[dict]:
    if not isinstance(rules, list) or len(rules) > _MAX_RULES:
        raise ValueError("自动化规则数量无效")
    raw = _read_raw()
    old = {rule["id"]: rule for rule in raw["rules"]}
    cleaned: list[dict] = []
    seen: set[str] = set()
    for item in rules:
        rule = normalize_rule(item)
        if rule is None:
            raise ValueError("自动化规则格式无效")
        if rule["id"] in seen:
            continue
        seen.add(rule["id"])
        previous = old.get(rule["id"])
        comparable = {key: value for key, value in rule.items() if key != "revision"}
        previous_comparable = ({key: value for key, value in previous.items()
                                if key != "revision"} if previous else None)
        rule["revision"] = (previous.get("revision") if previous_comparable == comparable
                            else uuid.uuid4().hex)
        cleaned.append(rule)
    document = {"version": _VERSION, "rules": cleaned}
    if canvas is None and "canvas" in raw:
        # Legacy enable/delete callers retain the canvas geometry. New rules
        # are imported as pairs next time if they have no matching canvas edge.
        candidate = load_canvas()
        by_id = {rule["id"]: rule for rule in cleaned}
        comparable_rule = lambda rule: {key: value for key, value in rule.items()
                                         if key not in ("enabled", "revision")}
        if (seen <= {edge["id"] for edge in candidate["edges"]}
                and all(identifier in old and comparable_rule(rule) == comparable_rule(old[identifier])
                        for identifier, rule in by_id.items())):
            candidate["edges"] = [dict(edge, enabled=by_id[edge["id"]]["enabled"])
                                  for edge in candidate["edges"] if edge["id"] in by_id]
            canvas = candidate
    if canvas is not None:
        document["canvas"] = orchestration_canvas.normalize(canvas)
        if {edge["id"] for edge in document["canvas"]["edges"]} != seen:
            raise ValueError("画布连线与执行规则不一致")
    _json_store.write_json(_json_store.data_file(_FILENAME), document)
    return [dict(rule) for rule in cleaned]


@_json_store.synchronized(_FILENAME)
def add(rule: dict) -> dict:
    rules = _read_raw()["rules"]
    normalized = normalize_rule(rule)
    if normalized is None:
        raise ValueError("自动化规则格式无效")
    normalized["id"] = uuid.uuid4().hex[:12]
    rules.append(normalized)
    return next(item for item in save(rules) if item["id"] == normalized["id"])


@_json_store.synchronized(_FILENAME)
def remove(rule_id: str) -> bool:
    rules = _read_raw()["rules"]
    kept = [rule for rule in rules if rule["id"] != rule_id]
    if len(kept) == len(rules):
        return False
    save(kept)
    return True


@_json_store.synchronized(_FILENAME)
def set_enabled(rule_id: str, enabled: bool) -> bool:
    rules = _read_raw()["rules"]
    hit = False
    for rule in rules:
        if rule["id"] == rule_id:
            rule["enabled"] = bool(enabled)
            hit = True
            break
    if hit:
        save(rules)
    return hit
