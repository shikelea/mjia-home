# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""Versioned, validated local storage for editable floor plans."""

from __future__ import annotations

import json
import hashlib
import copy
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from app.core import _json_store
from app.core.room_bindings import validate_binding
from app.scene_assets import FURNITURE_ASSETS

_VERSION = 5
_FILENAME = "floor_plan.json"
# Canvas navigation is unbounded; this is only a serialization safety limit.
_MAX_DIMENSION = 1_000_000.0
MAX_FLOORS = 32
_MAX_WALLS = 512
_MAX_FURNITURE = 512
_MAX_REGIONS = 64
_MAX_POINTS = 256
_MAX_OPENINGS_PER_WALL = 16
_MAX_DEVICES = 512
_MAX_ENCODED_BYTES = 2_000_000
_MAX_LIBRARY_BYTES = 16_000_000
MAX_VIEWS = 16
_VIEW_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_UNSPECIFIED = object()
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_KIND = {"exterior", "interior", "solid"}
_GEOMETRY_EPSILON = 1e-9
_Point = tuple[float, float]


class FloorPlanError(ValueError):
    """A saved floor plan or attempted edit is malformed or unsafe to use."""


def _mapping(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise FloorPlanError(f"{label} must be an object")
    return value


def _array(value: Any, label: str, maximum: int) -> list:
    if not isinstance(value, list) or len(value) > maximum:
        raise FloorPlanError(f"{label} must be a list of at most {maximum} items")
    return value


def _number(value: Any, label: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FloorPlanError(f"{label} must be numeric")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise FloorPlanError(f"{label} must be between {minimum} and {maximum}")
    return number


def _text(value: Any, label: str, maximum_length: int = 96) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum_length:
        raise FloorPlanError(f"{label} must be non-empty text up to {maximum_length} characters")
    return value.strip()


def _color(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _COLOR.fullmatch(value):
        raise FloorPlanError(f"{label} must use #RRGGBB color")
    return value.lower()


def _ring(value: Any, label: str, width: float, depth: float) -> list[dict[str, float]]:
    entries = _array(value, label, _MAX_POINTS)
    points: list[tuple[float, float]] = []
    for index, entry in enumerate(entries):
        entry = _mapping(entry, f"{label}[{index}]")
        x = _number(entry.get("x"), f"{label}[{index}].x", 0.0, width)
        z = _number(entry.get("z"), f"{label}[{index}].z", 0.0, depth)
        point = (x, z)
        if not points or point != points[-1]:
            points.append(point)
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(points) < 3 or len(set(points)) != len(points):
        raise FloorPlanError(f"{label} must contain at least three unique vertices")

    area2 = sum(a[0] * b[1] - b[0] * a[1]
                for a, b in zip(points, points[1:] + points[:1]))
    if abs(area2) < 1e-8:
        raise FloorPlanError(f"{label} must have non-zero area")

    for first, a in enumerate(points):
        b = points[(first + 1) % len(points)]
        if math.dist(a, b) < 1e-6:
            raise FloorPlanError(f"{label} cannot contain zero-length edges")
        for second in range(first + 2, len(points)):
            if first == 0 and second == len(points) - 1:
                continue
            c, d = points[second], points[(second + 1) % len(points)]
            if _edges_intersect(a, b, c, d):
                raise FloorPlanError(f"{label} cannot cross itself")
    return [{"x": x, "z": z} for x, z in points]


def _cross(a: tuple[float, float], b: tuple[float, float],
           c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _edges_intersect(a: tuple[float, float], b: tuple[float, float],
                     c: tuple[float, float], d: tuple[float, float]) -> bool:
    epsilon = 1e-9
    crosses = (_cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b))
    if ((crosses[0] > epsilon > crosses[1] or crosses[1] > epsilon > crosses[0])
            and (crosses[2] > epsilon > crosses[3] or crosses[3] > epsilon > crosses[2])):
        return True

    def on_segment(start: tuple[float, float], end: tuple[float, float],
                   point: tuple[float, float], cross: float) -> bool:
        return (abs(cross) <= epsilon
                and min(start[0], end[0]) - epsilon <= point[0] <= max(start[0], end[0]) + epsilon
                and min(start[1], end[1]) - epsilon <= point[1] <= max(start[1], end[1]) + epsilon)

    return any((on_segment(a, b, c, crosses[0]), on_segment(a, b, d, crosses[1]),
                on_segment(c, d, a, crosses[2]), on_segment(c, d, b, crosses[3])))


def _point_location(point: _Point, polygon: list[_Point]) -> int:
    """Return -1 outside, 0 on the boundary, or 1 inside a simple ring."""
    x, z = point
    inside = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        if (abs(_cross(a, b, point)) <= _GEOMETRY_EPSILON
                and min(a[0], b[0]) - _GEOMETRY_EPSILON <= x <= max(a[0], b[0]) + _GEOMETRY_EPSILON
                and min(a[1], b[1]) - _GEOMETRY_EPSILON <= z <= max(a[1], b[1]) + _GEOMETRY_EPSILON):
            return 0
        if ((a[1] > z) != (b[1] > z)
                and x < a[0] + (z - a[1]) * (b[0] - a[0]) / (b[1] - a[1])):
            inside = not inside
    return 1 if inside else -1


def _segment_samples(a: _Point, b: _Point, polygon: list[_Point]):
    """Sample every open segment interval separated by ring intersections.

    Testing only vertices or one midpoint misses an edge that leaves a concave
    floor through a notch and re-enters it. Collinear overlaps also contribute
    their endpoints, so shared edges and tangencies remain boundary contacts.
    """
    dx, dz = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dz * dz
    cuts = [0.0, 1.0]
    for c, d in zip(polygon, polygon[1:] + polygon[:1]):
        ex, ez = d[0] - c[0], d[1] - c[1]
        denominator = dx * ez - dz * ex
        cx, cz = c[0] - a[0], c[1] - a[1]
        if abs(denominator) > _GEOMETRY_EPSILON:
            along = (cx * ez - cz * ex) / denominator
            across = (cx * dz - cz * dx) / denominator
            if (-_GEOMETRY_EPSILON <= along <= 1 + _GEOMETRY_EPSILON
                    and -_GEOMETRY_EPSILON <= across <= 1 + _GEOMETRY_EPSILON):
                cuts.append(max(0.0, min(1.0, along)))
        elif abs(cx * dz - cz * dx) <= _GEOMETRY_EPSILON:
            for point in (c, d):
                along = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / length2
                if -_GEOMETRY_EPSILON <= along <= 1 + _GEOMETRY_EPSILON:
                    cuts.append(max(0.0, min(1.0, along)))
    cuts.sort()
    for start, end in zip(cuts, cuts[1:]):
        if end - start > _GEOMETRY_EPSILON:
            middle = (start + end) / 2
            yield a[0] + middle * dx, a[1] + middle * dz


def _boundary_has_location(polygon: list[_Point], other: list[_Point],
                           location: int) -> bool:
    if any(_point_location(point, other) == location for point in polygon):
        return True
    return any(_point_location(point, other) == location
               for a, b in zip(polygon, polygon[1:] + polygon[:1])
               for point in _segment_samples(a, b, other))


def _interior_point(polygon: list[_Point]) -> _Point:
    """Find a strict interior point without assuming a convex ring or winding."""
    levels = sorted({point[1] for point in polygon})
    low, high = max(zip(levels, levels[1:]), key=lambda pair: pair[1] - pair[0])
    z = (low + high) / 2
    crossings = sorted(
        a[0] + (z - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
        for a, b in zip(polygon, polygon[1:] + polygon[:1])
        if (a[1] > z) != (b[1] > z)
    )
    left, right = max(zip(crossings[::2], crossings[1::2]),
                      key=lambda pair: pair[1] - pair[0])
    return (left + right) / 2, z


def _regions_overlap(first: list[_Point], second: list[_Point]) -> bool:
    # Positive-area intersection requires positive extent on both axes. This
    # also cheaply accepts the common case of adjacent rectangular rooms.
    if any(min(max(point[axis] for point in first), max(point[axis] for point in second))
           - max(min(point[axis] for point in first), min(point[axis] for point in second))
           <= _GEOMETRY_EPSILON for axis in (0, 1)):
        return False
    if (_boundary_has_location(first, second, 1)
            or _boundary_has_location(second, first, 1)):
        return True
    # Coincident rings can have no boundary point strictly inside either ring.
    return (_point_location(_interior_point(first), second) == 1
            or _point_location(_interior_point(second), first) == 1)


def _segment_leaves_polygon(start: _Point, end: _Point,
                            polygon: list[_Point]) -> bool:
    return (_point_location(start, polygon) < 0
            or _point_location(end, polygon) < 0
            or any(_point_location(point, polygon) < 0
                   for point in _segment_samples(start, end, polygon)))


def _segments_properly_intersect(a: _Point, b: _Point,
                                 c: _Point, d: _Point) -> bool:
    epsilon = _GEOMETRY_EPSILON
    first_c, first_d = _cross(a, b, c), _cross(a, b, d)
    second_a, second_b = _cross(c, d, a), _cross(c, d, b)
    return (((first_c < -epsilon and first_d > epsilon)
             or (first_c > epsilon and first_d < -epsilon))
            and ((second_a < -epsilon and second_b > epsilon)
                 or (second_a > epsilon and second_b < -epsilon)))


def _collinear_segments_overlap(a: _Point, b: _Point,
                                c: _Point, d: _Point) -> bool:
    if (abs(_cross(a, b, c)) > _GEOMETRY_EPSILON
            or abs(_cross(a, b, d)) > _GEOMETRY_EPSILON):
        return False
    axis = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1
    overlap = min(max(a[axis], b[axis]), max(c[axis], d[axis])) \
        - max(min(a[axis], b[axis]), min(c[axis], d[axis]))
    return overlap > _GEOMETRY_EPSILON


def _rotated_rectangle(item: dict) -> list[_Point]:
    center_x, center_z = item["cx"], item["cz"]
    half_width, half_depth = item["w"] / 2, item["d"] / 2
    angle = math.radians(item["rot"])
    cosine, sine = math.cos(angle), math.sin(angle)
    return [
        (center_x + cosine * x + sine * z,
         center_z - sine * x + cosine * z)
        for x, z in ((-half_width, -half_depth), (half_width, -half_depth),
                     (half_width, half_depth), (-half_width, half_depth))
    ]


def _bounds(points):
    return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points))


def _bounds_intersect(first, second, margin=0.0):
    # Preserve the exact predicate's cross-product tolerance even for the
    # shortest allowed (2 cm) wall segment. This is only a broad phase.
    pad = margin + _GEOMETRY_EPSILON / 0.02 + _GEOMETRY_EPSILON
    return not (first[2] + pad < second[0] or second[2] + pad < first[0]
                or first[3] + pad < second[1] or second[3] + pad < first[1])


class _BoundsIndex:
    """One-metre spatial bins only select candidates; exact predicates decide."""

    def __init__(self):
        self._cells = {}

    @staticmethod
    def _keys(extent, margin):
        pad = margin + _GEOMETRY_EPSILON / 0.02 + _GEOMETRY_EPSILON
        for x in range(math.floor(extent[0] - pad), math.floor(extent[2] + pad) + 1):
            for z in range(math.floor(extent[1] - pad), math.floor(extent[3] + pad) + 1):
                yield x, z

    def add(self, index, extent, margin=0.0):
        for key in self._keys(extent, margin):
            self._cells.setdefault(key, []).append(index)

    def candidates(self, extent):
        result = set()
        for key in self._keys(extent, 0):
            result.update(self._cells.get(key, ()))
        return sorted(result)


def _validate_wall_geometry(walls: list[dict], perimeter: list[_Point]) -> None:
    segments: list[tuple[_Point, _Point]] = []
    bounds = []
    spatial = _BoundsIndex()
    for index, wall in enumerate(walls):
        start = (wall["x1"], wall["z1"])
        end = (wall["x2"], wall["z2"])
        if perimeter and _segment_leaves_polygon(start, end, perimeter):
            raise FloorPlanError(f"walls[{index}] must stay inside floor.outline")
        extent = _bounds((start, end))
        for other_index in spatial.candidates(extent):
            other_start, other_end = segments[other_index]
            if not _bounds_intersect(extent, bounds[other_index]):
                continue
            if (_segments_properly_intersect(start, end, other_start, other_end)
                    or _collinear_segments_overlap(start, end,
                                                   other_start, other_end)):
                raise FloorPlanError(
                    f"walls[{index}] crosses or overlaps walls[{other_index}]")
        segments.append((start, end))
        bounds.append(extent)
        spatial.add(index, extent)


def _segment_crosses_rotated_rectangle(start: _Point, end: _Point,
                                       item: dict, margin: float) -> bool:
    angle = math.radians(item["rot"])
    cosine, sine = math.cos(angle), math.sin(angle)

    def local(point: _Point) -> _Point:
        dx, dz = point[0] - item["cx"], point[1] - item["cz"]
        return cosine * dx - sine * dz, sine * dx + cosine * dz

    first, last = local(start), local(end)
    dx, dz = last[0] - first[0], last[1] - first[1]
    half_width = item["w"] / 2 + margin
    half_depth = item["d"] / 2 + margin
    lower, upper = 0.0, 1.0
    for origin, delta, minimum, maximum in (
            (first[0], dx, -half_width, half_width),
            (first[1], dz, -half_depth, half_depth)):
        if abs(delta) <= _GEOMETRY_EPSILON:
            if origin < minimum - _GEOMETRY_EPSILON \
                    or origin > maximum + _GEOMETRY_EPSILON:
                return False
            continue
        first_crossing = (minimum - origin) / delta
        last_crossing = (maximum - origin) / delta
        lower = max(lower, min(first_crossing, last_crossing))
        upper = min(upper, max(first_crossing, last_crossing))
        if upper - lower <= _GEOMETRY_EPSILON:
            return False
    return upper - lower > _GEOMETRY_EPSILON


def _validate_furniture_geometry(items: list[dict], perimeter: list[_Point],
                                 walls: list[dict],
                                 default_wall_thickness: float) -> None:
    wall_extents = []
    spatial = _BoundsIndex()
    for wall_index, wall in enumerate(walls):
        start, end = (wall["x1"], wall["z1"]), (wall["x2"], wall["z2"])
        thickness = wall.get("thickness", default_wall_thickness)
        wall_extents.append((start, end, _bounds((start, end)), thickness / 2))
        spatial.add(wall_index, wall_extents[-1][2], thickness / 2 * math.sqrt(2))
    for index, item in enumerate(items):
        footprint = _rotated_rectangle(item)
        extent = _bounds(footprint)
        if (_boundary_has_location(footprint, perimeter, -1)
                or any(_point_location(vertex, footprint) == 1
                       for vertex in perimeter)):
            raise FloorPlanError(
                f"furniture[{index}] footprint must stay inside floor.outline")
        for wall_index in spatial.candidates(extent):
            start, end, wall_extent, margin = wall_extents[wall_index]
            # The exact predicate expands the rotated rectangle in both local
            # axes, so sqrt(2) is a conservative world-space expansion.
            if not _bounds_intersect(extent, wall_extent, margin * math.sqrt(2)):
                continue
            if _segment_crosses_rotated_rectangle(
                    start, end, item, margin):
                raise FloorPlanError(
                    f"furniture[{index}] intersects walls[{wall_index}]")


def _validate_region_geometry(floor: dict) -> None:
    perimeter = [(point["x"], point["z"]) for point in floor["outline"]]
    previous: list[list[_Point]] = []
    for index, region in enumerate(floor["regions"]):
        polygon = [(point["x"], point["z"]) for point in region["outline"]]
        if _boundary_has_location(polygon, perimeter, -1):
            raise FloorPlanError(f"floor.regions[{index}] must stay inside floor.outline")
        for other_index, other in enumerate(previous):
            if _regions_overlap(polygon, other):
                raise FloorPlanError(
                    f"floor.regions[{index}] overlaps floor.regions[{other_index}]")
        previous.append(polygon)


def _provided_identifier(source: dict, label: str, index: int) -> str | None:
    value = source.get("id")
    if value is None or value == "":
        return None
    return _text(value, f"{label}[{index}].id", 64)


def _reserve_identifiers(entries: list, label: str,
                         used: set[str]) -> list[str | None]:
    identifiers: list[str | None] = []
    for index, entry in enumerate(entries):
        source = _mapping(entry, f"{label}[{index}]")
        identifier = _provided_identifier(source, label, index)
        if identifier is not None:
            if identifier in used:
                raise FloorPlanError(f"duplicate plan item id: {identifier}")
            used.add(identifier)
        identifiers.append(identifier)
    return identifiers


def _generated_identifier(label: str, item: dict, used: set[str],
                          occurrences: dict[str, int]) -> str:
    signature = json.dumps(item, ensure_ascii=False, sort_keys=True,
                           allow_nan=False, separators=(",", ":"))
    digest = hashlib.sha256(signature.encode("utf-8")).hexdigest()[:16]
    base = f"{label}-{digest}"
    occurrence = occurrences.get(base, 0)
    occurrences[base] = occurrence + 1
    candidate = base if occurrence == 0 else f"{base}-{occurrence + 1}"
    suffix = occurrence + 2
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _assign_identifier(item: dict, identifier: str | None, label: str,
                       used: set[str], occurrences: dict[str, int]) -> dict:
    if identifier is None:
        identifier = _generated_identifier(label, item, used, occurrences)
    item["id"] = identifier
    return item


def validate_plan(value: Any, *, _single_floor: bool = False) -> dict:
    """Validate and return a detached plan using the renderer's metre schema."""
    source = _mapping(value, "plan")
    height = _number(source.get("wallHeight"), "wallHeight", 1.0, 6.0)
    thickness = _number(source.get("wallThickness"), "wallThickness", 0.01, 0.5)

    floor_source = _mapping(source.get("floor"), "floor")
    width = _number(floor_source.get("w"), "floor.w", 0.5, _MAX_DIMENSION)
    depth = _number(floor_source.get("d"), "floor.d", 0.5, _MAX_DIMENSION)
    floor = {
        "w": width,
        "d": depth,
        "color": _color(floor_source.get("color"), "floor.color"),
        "outline": ([] if floor_source.get("outline") == [] else
                    _ring(floor_source.get("outline"), "floor.outline", width, depth)),
        "regions": [],
    }
    if "wallLayout" in floor_source:
        floor["wallLayout"] = _boolean(floor_source["wallLayout"], "floor.wallLayout")
    regions_source = _array(floor_source.get("regions", []),
                            "floor.regions", _MAX_REGIONS)
    walls_source = _array(source.get("walls"), "walls", _MAX_WALLS)
    furniture_source = _array(source.get("furniture"), "furniture", _MAX_FURNITURE)
    devices_source = _array(source.get("devices", []), "devices", _MAX_DEVICES)
    if not floor["outline"] and any((regions_source,
                                      walls_source if not floor.get("wallLayout") else [],
                                      furniture_source, devices_source)):
        raise FloorPlanError("空白楼层不能包含房间、墙体、家具或设备")
    identifiers: set[str] = set()
    region_ids = _reserve_identifiers(regions_source, "floor.regions", identifiers)
    wall_ids = _reserve_identifiers(walls_source, "walls", identifiers)
    furniture_ids = _reserve_identifiers(furniture_source, "furniture", identifiers)
    device_ids = _reserve_identifiers(devices_source, "devices", identifiers)
    device_dids: set[str] = set()
    for index, entry in enumerate(devices_source):
        device = _mapping(entry, f"devices[{index}]")
        did = _text(device.get("did"), f"devices[{index}].did", 128)
        if did in device_dids:
            raise FloorPlanError(f"duplicate plan item id: {did}")
        device_dids.add(did)

    generated_occurrences: dict[str, int] = {}
    for index, entry in enumerate(regions_source):
        region = _mapping(entry, f"floor.regions[{index}]")
        saved_region = {
            "color": _color(region.get("color"), f"floor.regions[{index}].color"),
            "outline": _ring(region.get("outline"), f"floor.regions[{index}].outline",
                             width, depth),
        }
        if "name" in region:
            saved_region["name"] = _text(region["name"], "region.name")
        if "roomType" in region:
            saved_region["roomType"] = _text(region["roomType"], "region.roomType")
        _assign_identifier(saved_region, region_ids[index], "region",
                           identifiers, generated_occurrences)
        if "roomBinding" in region:
            try:
                saved_region["roomBinding"] = validate_binding(region["roomBinding"])
            except ValueError as error:
                raise FloorPlanError(f"floor.regions[{index}]: {error}") from error
        floor["regions"].append(saved_region)
    _validate_region_geometry(floor)

    walls = []
    for index, entry in enumerate(walls_source):
        wall = _mapping(entry, f"walls[{index}]")
        x1 = _number(wall.get("x1"), f"walls[{index}].x1", 0.0, width)
        z1 = _number(wall.get("z1"), f"walls[{index}].z1", 0.0, depth)
        x2 = _number(wall.get("x2"), f"walls[{index}].x2", 0.0, width)
        z2 = _number(wall.get("z2"), f"walls[{index}].z2", 0.0, depth)
        wall_length = math.hypot(x2 - x1, z2 - z1)
        if wall_length < 0.02:
            raise FloorPlanError(f"walls[{index}] must be at least 2 cm long")
        kind = wall.get("kind", "exterior")
        if not isinstance(kind, str) or kind not in _KIND:
            raise FloorPlanError(f"walls[{index}].kind must be exterior, interior, or solid")
        saved_wall = {
            "x1": x1,
            "z1": z1,
            "x2": x2,
            "z2": z2,
            "kind": kind,
            "openings": [],
        }
        if "color" in wall:
            saved_wall["color"] = _color(wall["color"], f"walls[{index}].color")
        for key in ("alpha", "edgeAlpha"):
            if key in wall:
                saved_wall[key] = _number(wall[key], f"walls[{index}].{key}", 0.0, 1.0)
        if "thickness" in wall:
            saved_wall["thickness"] = _number(wall["thickness"],
                                                f"walls[{index}].thickness", 0.01, 0.5)
        if "panels" in wall:
            saved_wall["panels"] = _bounded_integer(wall["panels"],
                                                     f"walls[{index}].panels", 0, 32)
        if "mullions" in wall:
            saved_wall["mullions"] = _bounded_integer(wall["mullions"],
                                                       f"walls[{index}].mullions", 0, 8)
        if "nearFade" in wall:
            saved_wall["nearFade"] = _boolean(wall["nearFade"], f"walls[{index}].nearFade")

        openings = _array(wall.get("openings", []),
                          f"walls[{index}].openings", _MAX_OPENINGS_PER_WALL)
        opening_intervals: list[tuple[float, float]] = []
        for opening_index, opening_value in enumerate(openings):
            opening = _mapping(opening_value, f"walls[{index}].openings[{opening_index}]")
            opening_type = opening.get("type")
            if not isinstance(opening_type, str) or opening_type not in ("window", "door"):
                raise FloorPlanError(f"walls[{index}].openings[{opening_index}].type is invalid")
            at = _number(opening.get("at"), "opening.at", 0.0, 1.0)
            opening_width = _number(opening.get("w"), "opening.w", 0.02, wall_length)
            opening_height = _number(opening.get("h"), "opening.h", 0.02, height)
            sill = _number(opening.get("sill", 0.0), "opening.sill", 0.0, height)
            if opening_type == "door" and sill > 0.0:
                raise FloorPlanError(
                    f"walls[{index}].openings[{opening_index}].sill must be zero for doors")
            center = at * wall_length
            if (center - opening_width / 2 < -_GEOMETRY_EPSILON
                    or center + opening_width / 2 > wall_length + _GEOMETRY_EPSILON):
                raise FloorPlanError(
                    f"walls[{index}].openings[{opening_index}] must fit within its wall")
            if sill + opening_height > height + 1e-9:
                raise FloorPlanError("opening must fit below wallHeight")
            interval = (center - opening_width / 2, center + opening_width / 2)
            if any(max(interval[0] - other[1], other[0] - interval[1], 0.0)
                   < 0.03 - _GEOMETRY_EPSILON for other in opening_intervals):
                raise FloorPlanError(
                    f"walls[{index}].openings[{opening_index}] is too close to another opening")
            opening_intervals.append(interval)
            saved_opening = {
                "type": opening_type,
                "at": at,
                "w": opening_width,
                "h": opening_height,
                "sill": sill,
            }
            if "frame" in opening:
                saved_opening["frame"] = _boolean(opening["frame"], "opening.frame")
            if "mullions" in opening:
                saved_opening["mullions"] = _bounded_integer(
                    opening["mullions"], "opening.mullions", 0, 8)
            if "hinge" in opening:
                saved_opening["hinge"] = _bounded_integer(
                    opening["hinge"], "opening.hinge", -1, 1)
            saved_wall["openings"].append(saved_opening)
        _assign_identifier(saved_wall, wall_ids[index], "wall",
                           identifiers, generated_occurrences)
        walls.append(saved_wall)
    perimeter = [(point["x"], point["z"]) for point in floor["outline"]]
    _validate_wall_geometry(walls, perimeter)

    furniture = []
    for index, entry in enumerate(furniture_source):
        item = _mapping(entry, f"furniture[{index}]")
        item_type = item.get("type")
        if not isinstance(item_type, str) or item_type not in FURNITURE_ASSETS:
            raise FloorPlanError(f"furniture[{index}].type is not in the asset catalog")
        saved_furniture = {
            "type": item_type,
            "cx": _number(item.get("cx"), f"furniture[{index}].cx", -1.0, width + 1.0),
            "cz": _number(item.get("cz"), f"furniture[{index}].cz", -1.0, depth + 1.0),
            "w": _number(item.get("w"), f"furniture[{index}].w", 0.05, 10.0),
            "d": _number(item.get("d"), f"furniture[{index}].d", 0.05, 10.0),
            "h": _number(item.get("h"), f"furniture[{index}].h", 0.05, 10.0),
            "rot": _number(item.get("rot", 0), f"furniture[{index}].rot", -36000, 36000),
            "color": _color(item.get("color"), f"furniture[{index}].color"),
        }
        if "placementOrigin" in item:
            origin = _mapping(item["placementOrigin"], "家具初始位置")
            saved_furniture["placementOrigin"] = {
                "cx": _number(origin.get("cx"), "origin.cx", -1.0, width + 1.0),
                "cz": _number(origin.get("cz"), "origin.cz", -1.0, depth + 1.0),
                "rot": _number(origin.get("rot", 0), "origin.rot", -36000, 36000),
            }
        _assign_identifier(saved_furniture, furniture_ids[index], "furniture",
                           identifiers, generated_occurrences)
        furniture.append(saved_furniture)
    _validate_furniture_geometry(furniture, perimeter, walls, thickness)
    if floor.get("wallLayout") and furniture:
        rooms = [[(p["x"], p["z"]) for p in r["outline"]] for r in floor["regions"]]
        for index, item in enumerate(furniture):
            footprint = _rotated_rectangle(item)
            if not any(not _boundary_has_location(footprint, room, -1)
                       and not any(_point_location(vertex, footprint) == 1 for vertex in room)
                       for room in rooms):
                raise FloorPlanError(f"家具 {index + 1} 必须位于已闭合的房间内")

    devices = []
    for index, entry in enumerate(devices_source):
        device = _mapping(entry, f"devices[{index}]")
        did = _text(device.get("did"), f"devices[{index}].did", 128)
        device_name = _text(device.get("name"), f"devices[{index}].name", 128)
        device_record = {"did": did, "name": device_name}
        for axis in ("x", "y", "z"):
            device_record[axis] = _number(device.get(axis), f"devices[{index}].{axis}",
                                          -_MAX_DIMENSION, _MAX_DIMENSION)
        _assign_identifier(device_record, device_ids[index], "device",
                           identifiers, generated_occurrences)
        devices.append(device_record)

    result = {"wallHeight": height, "wallThickness": thickness,
              "floor": floor, "walls": walls, "furniture": furniture}
    if "gridSpacing" in source:
        result["gridSpacing"] = _number(source["gridSpacing"], "gridSpacing", 0.05, 10.0)
    if "upperFloors" in source:
        if _single_floor:
            raise FloorPlanError("楼层数据不能嵌套楼层")
        levels = _array(source["upperFloors"], "upperFloors", MAX_FLOORS - 1)
        result["upperFloors"] = []
        used_ids = {"ground"}
        for level in levels:
            level = _mapping(level, "楼层")
            if set(level) != {"id", "name", "plan"}:
                raise FloorPlanError("楼层数据结构无效")
            identifier = _text(level["id"], "楼层 ID", 64)
            if not _VIEW_ID.fullmatch(identifier) or identifier in used_ids:
                raise FloorPlanError("楼层 ID 无效或重复")
            used_ids.add(identifier)
            result["upperFloors"].append({
                "id": identifier, "name": _text(level["name"], "楼层名称", 40),
                "plan": validate_plan(level["plan"], _single_floor=True),
            })
    if "devices" in source:
        result["devices"] = devices
    try:
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise FloorPlanError("plan cannot be serialized as JSON") from exc
    if len(encoded) > _MAX_ENCODED_BYTES:
        raise FloorPlanError("plan exceeds the 2 MB storage limit")
    return result


def _bounded_integer(value: Any, label: str, minimum: int, maximum: int) -> int:
    number = _number(value, label, minimum, maximum)
    if not number.is_integer():
        raise FloorPlanError(f"{label} must be an integer")
    return int(number)


def _boolean(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise FloorPlanError(f"{label} must be a boolean")
    return value


class FloorPlanStore:
    """Own the single atomic document containing named local floor plans.

    Versions 1/2/3 are read without rewriting. An explicit mutation upgrades
    to version 5 (also preserves wall-first drafts and derived room floors).
    """

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else _json_store.data_file(_FILENAME)
        self._plan_cache: dict[bytes, dict] = {}
        self._document_bytes: bytes | None = None
        self._document_library: dict | None = None

    def load(self) -> dict | None:
        """Compatibility API: return only the active saved plan, if any."""
        library = self.load_library()
        if library:
            return next((view["plan"] for view in library["views"]
                         if view["id"] == library["activeViewId"]), None)
        return None

    def load_library(self) -> dict | None:
        """Return detached validated views; never migrate data on a read."""
        with _json_store.transaction(self.path):
            return copy.deepcopy(self._load_library())

    def _load_library(self) -> dict | None:
        try:
            with self.path.open("rb") as stream:
                encoded = stream.read(_MAX_LIBRARY_BYTES + 1)
            if len(encoded) > _MAX_LIBRARY_BYTES:
                raise FloorPlanError("视图库文件超过 16 MB，原文件已保留")
        except FileNotFoundError:
            return None
        except FloorPlanError:
            raise
        except OSError as exc:
            raise FloorPlanError("户型文件无法读取，文件仍保持原样") from exc
        # Compare exact file content, not mtime/size: external replacements and
        # same-size edits must invalidate the cache and optimistic precondition.
        if encoded == self._document_bytes and self._document_library is not None:
            return self._copy_records(self._document_library)
        try:
            raw = json.loads(encoded)
        except (ValueError, RecursionError) as exc:
            raise FloorPlanError("户型 JSON 已损坏，原文件已保留") from exc
        if (not isinstance(raw, dict) or type(raw.get("version")) is not int
                or raw["version"] not in (1, 2, 3, 4, _VERSION)):
            raise FloorPlanError("户型文件版本无效，原文件已保留")
        if raw["version"] in (1, 2):
            if len(encoded) > _MAX_ENCODED_BYTES:
                raise FloorPlanError("户型文件超过 2 MB，原文件已保留")
            if set(raw) != {"version", "plan"}:
                raise FloorPlanError("户型文件结构无效，原文件已保留")
            checked = {"activeViewId": "default", "views": [
                {"id": "default", "name": "我的户型", "plan": self._checked_plan(raw["plan"])}]}
        else:
            if set(raw) != {"version", "activeViewId", "views"}:
                raise FloorPlanError("户型文件结构无效，原文件已保留")
            checked = self._checked_library({key: raw[key] for key in ("activeViewId", "views")})
        self._document_bytes, self._document_library = encoded, checked
        return self._copy_records(checked)

    def save(self, plan: Any, *, expected_library: Any = _UNSPECIFIED) -> dict:
        """Save the active plan while preserving every other named view."""
        with _json_store.transaction(self.path):
            checked = self._checked_plan(plan)
            library = self._load_library()
            self._check_expected(library, expected_library)
            if not library or not library["views"]:
                library = {"activeViewId": "default", "views": [
                    {"id": "default", "name": "我的户型", "plan": checked}]}
            else:
                for view in library["views"]:
                    if view["id"] == library["activeViewId"]:
                        view["plan"] = checked
            self._write_library(library)
        return copy.deepcopy(checked)

    def save_library(self, library: Any, *, expected_library: Any = _UNSPECIFIED) -> dict:
        """Commit plans, names and active selection together, or change nothing.

        The controller supplies its last disk snapshot to reject stale writes.
        This also prevents a second controller from resurrecting deleted views.
        """
        with _json_store.transaction(self.path):
            checked = self._checked_library(library)
            self._check_expected(self._load_library(), expected_library)
            self._write_library(checked)
            return copy.deepcopy(checked)

    def save_view_metadata(self, metadata: Any, *, expected_library: dict | None) -> dict:
        """Atomically select/rename/delete existing views without copying plans.

        Geometry comes only from the validated disk snapshot. No caller can
        smuggle changed geometry through this cheaper metadata-only contract.
        """
        with _json_store.transaction(self.path):
            checked = self._checked_metadata(metadata)
            current = self._load_library()
            self._check_expected(current, expected_library)
            plans = {view["id"]: view["plan"] for view in (current or {}).get("views", [])}
            if any(view["id"] not in plans for view in checked["views"]):
                raise FloorPlanError("视图不存在，请重新载入后再试")
            library = {"activeViewId": checked["activeViewId"], "views": [
                {**view, "plan": plans[view["id"]]} for view in checked["views"]]}
            self._write_library(library)
            return checked

    @staticmethod
    def _check_expected(current: dict | None, expected: Any) -> None:
        if expected is not _UNSPECIFIED and current != expected:
            raise FloorPlanError("户型文件已由其他操作修改，请重新载入后再试")

    def _checked_plan(self, plan: Any) -> dict:
        # Metadata changes must not re-run polygon/collision checks for all
        # views. Cache only by exact JSON content, never by mutable identity.
        try:
            encoded = json.dumps(plan, ensure_ascii=False, allow_nan=False,
                                 sort_keys=True, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, RecursionError, OverflowError) as exc:
            raise FloorPlanError("plan cannot be serialized as JSON") from exc
        if len(encoded) > _MAX_ENCODED_BYTES:
            raise FloorPlanError("plan exceeds the 2 MB storage limit")
        key = hashlib.sha256(encoded).digest()
        if key not in self._plan_cache:
            checked = validate_plan(plan)
            if len(self._plan_cache) >= MAX_VIEWS * 2:
                self._plan_cache.clear()
            self._plan_cache[key] = checked
            normalized = json.dumps(checked, ensure_ascii=False, allow_nan=False,
                                    sort_keys=True, separators=(",", ":")).encode("utf-8")
            self._plan_cache[hashlib.sha256(normalized).digest()] = checked
        # Cache-owned plans stay private and are never edited in place. Public
        # reads/commits detach once at the boundary, not once for every phase.
        return self._plan_cache[key]

    @staticmethod
    def _copy_records(library: dict) -> dict:
        return {"activeViewId": library["activeViewId"],
                "views": [dict(view) for view in library["views"]]}

    def _checked_library(self, library: Any) -> dict:
        checked = self._checked_metadata(library, with_plans=True)
        for view in checked["views"]:
            view["plan"] = self._checked_plan(view["plan"])
        return checked

    @staticmethod
    def _checked_metadata(library: Any, *, with_plans: bool = False) -> dict:
        source = _mapping(library, "views document")
        if set(source) != {"activeViewId", "views"}:
            raise FloorPlanError("视图库结构无效，原文件已保留")
        entries = _array(source["views"], "views", MAX_VIEWS)
        views, identifiers, names = [], set(), set()
        for entry in entries:
            entry = _mapping(entry, "view")
            if set(entry) != ({"id", "name", "plan"} if with_plans else {"id", "name"}):
                raise FloorPlanError("视图结构无效，原文件已保留")
            identifier = entry["id"]
            if (not isinstance(identifier, str) or not _VIEW_ID.fullmatch(identifier)
                    or identifier in identifiers):
                raise FloorPlanError("视图 ID 无效或重复")
            if isinstance(entry["name"], str) and any(
                    ord(char) < 32 or ord(char) == 127 for char in entry["name"]):
                raise FloorPlanError("视图名称不能包含控制字符")
            if (not isinstance(entry["name"], str) or not entry["name"].strip()
                    or len(entry["name"]) > 40):
                raise FloorPlanError("视图名称需为 1 至 40 个字符")
            name = entry["name"].strip()
            if name.casefold() in names:
                raise FloorPlanError("视图名称已存在，请使用其他名称")
            identifiers.add(identifier)
            names.add(name.casefold())
            view = {"id": identifier, "name": name}
            if with_plans:
                view["plan"] = entry["plan"]
            views.append(view)
        active = source["activeViewId"]
        if not isinstance(active, str) or (active not in identifiers if views else active != ""):
            raise FloorPlanError("当前视图不存在，原文件已保留")
        return {"activeViewId": active, "views": views}

    def _write_library(self, library: dict) -> None:
        document = {"version": _VERSION, **library}
        encoded = json.dumps(document, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")
        if len(encoded) > _MAX_LIBRARY_BYTES:
            raise FloorPlanError("视图库文件超过 16 MB")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent,
                                             prefix=f".{self.path.name}.",
                                             suffix=".tmp", delete=False) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(encoded)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self.path)
            temporary_path = None
            self._document_bytes = encoded
            self._document_library = self._copy_records(library)
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass
        # os.replace is the commit point. Don't turn a committed write into a
        # reported failure because a subsequent, unrelated read failed.
