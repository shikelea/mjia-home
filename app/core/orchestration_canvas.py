"""Persisted geometry and connections for the process automation canvas."""

import copy
import math


def _valid_value(value) -> bool:
    if isinstance(value, str):
        return len(value) <= 256
    if isinstance(value, int):
        return abs(value) <= 1e9
    if isinstance(value, float):
        return math.isfinite(value) and abs(value) <= 1e9
    return False


def from_rules(rules: list[dict]) -> dict:
    """Turn existing rules into editable node pairs without changing execution."""
    nodes, edges = [], []
    for index, rule in enumerate(rules):
        trigger_id, action_id = rule["id"] + "-trigger", rule["id"] + "-action"
        x, y = 64 + (index % 4) * 760, 64 + (index // 4) * 470
        nodes.append({"id": trigger_id, "kind": "process", "x": x, "y": y,
                      "config": {"process_name": rule["process_name"],
                                 "process_label": rule["process_label"]}})
        keys = ("scene_id", "home_id") if rule["action_type"] == "scene" else ("did", "property", "value")
        nodes.append({"id": action_id, "kind": rule["action_type"],
                      "x": x + 380, "y": y, "config": {key: rule[key] for key in keys}})
        edges.append({"id": rule["id"], "source": trigger_id, "target": action_id,
                      "enabled": rule["enabled"]})
    return {"nodes": nodes, "edges": edges}


def normalize(canvas: object) -> dict:
    if not isinstance(canvas, dict):
        raise ValueError("画布内容无效")
    nodes, edges = canvas.get("nodes"), canvas.get("edges")
    if (not isinstance(nodes, list) or not isinstance(edges, list)
            or len(nodes) > 1000 or len(edges) > 500):
        raise ValueError("画布组件或连线数量无效")
    cleaned_nodes, cleaned_edges, by_id, pairs, edge_ids = [], [], {}, set(), set()
    fields = {"process": ("process_name", "process_label"),
              "scene": ("scene_id", "home_id"), "property": ("did", "property", "value")}
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("组件内容无效")
        identifier, kind = node.get("id"), node.get("kind")
        if (not isinstance(identifier, str) or not 0 < len(identifier) <= 100
                or identifier in by_id or not isinstance(kind, str) or kind not in fields
                or not isinstance(node.get("config"), dict)):
            raise ValueError("组件标识或类型无效")
        position = []
        for axis in ("x", "y"):
            number = node.get(axis)
            if (isinstance(number, bool) or not isinstance(number, (int, float))
                    or not 0 <= number <= 100000 or not math.isfinite(number)):
                raise ValueError("组件位置无效")
            position.append(round(number, 2))
        config = {}
        for key in fields[kind]:
            value = node["config"].get(key)
            if value is None:
                continue
            if key != "value":
                if not isinstance(value, str) or len(value) > 512:
                    raise ValueError("组件选项无效")
            elif not _valid_value(value):
                raise ValueError("设备目标值无效")
            config[key] = value
        cleaned = {"id": identifier, "kind": kind, "x": position[0], "y": position[1], "config": config}
        by_id[identifier] = cleaned
        cleaned_nodes.append(cleaned)
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError("连线内容无效")
        identifier, source, target = edge.get("id"), edge.get("source"), edge.get("target")
        if (not isinstance(identifier, str) or not 0 < len(identifier) <= 80
                or identifier in edge_ids or not isinstance(source, str) or not isinstance(target, str)
                or source not in by_id or target not in by_id
                or by_id[source]["kind"] != "process" or by_id[target]["kind"] == "process"
                or (source, target) in pairs):
            raise ValueError("请从应用启动组件连接到执行动作，且勿重复连接")
        edge_ids.add(identifier)
        pairs.add((source, target))
        cleaned_edges.append({"id": identifier, "source": source, "target": target,
                              "enabled": bool(edge.get("enabled", True))})
    return copy.deepcopy({"nodes": cleaned_nodes, "edges": cleaned_edges})
