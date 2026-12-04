# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline geometry contracts for the stepped floor, furniture and wall cuts.

No View3D or account service is created: mesh vertices and QML wall partitions
can be checked without relying on a graphics driver or image comparisons.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtGui import QGuiApplication, QVector3D
from PySide6.QtQml import QQmlComponent, QQmlEngine

from app.qmlbridge.scene_geometry import floor_mesh, rounded_box_mesh, triangulate_outline

app = QGuiApplication([])
_EPSILON = 1e-7

# A 6x5 rectangle with a 2x3 entrance notch, hence 24 square metres. It has
# multiple reflex vertices, so a triangle fan would fill the missing entrance.
_FOOTPRINT = [(0, 0), (6, 0), (6, 5), (4, 5),
              (4, 2), (2, 2), (2, 5), (0, 5)]


def _outline(points):
    return [{"x": x, "z": z} for x, z in points]


def _signed_area(points):
    if not points:
        return 0.0
    return sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(points, points[1:] + points[:1])) / 2


def _clip_to_rectangle(polygon, left, right, back, front):
    """Independent half-plane clipping to measure triangle/notch intersections."""
    for axis, limit, sign in ((0, left, 1), (0, right, -1),
                              (1, back, 1), (1, front, -1)):
        clipped = []
        for previous, current in zip(polygon[-1:] + polygon[:-1], polygon):
            previous_inside = sign * (previous[axis] - limit) >= -_EPSILON
            current_inside = sign * (current[axis] - limit) >= -_EPSILON
            if previous_inside != current_inside:
                fraction = (limit - previous[axis]) / (current[axis] - previous[axis])
                clipped.append(tuple(previous[i] + fraction * (current[i] - previous[i])
                                     for i in range(2)))
            if current_inside:
                clipped.append(current)
        polygon = clipped
    return polygon


def _inside_footprint(x, z):
    return 0 < x < 6 and 0 < z < 5 and not (2 < x < 4 and 2 < z < 5)


def _unpack_mesh(vertices, indices):
    assert len(vertices) % 6 == 0, "Position/normal vertex stride changed"
    assert len(indices) % 3 == 0, "Incomplete mesh triangle"
    assert all(math.isfinite(value) for value in vertices), "Mesh contains NaN or infinity"
    unpacked = [(tuple(vertices[i:i + 3]), tuple(vertices[i + 3:i + 6]))
                for i in range(0, len(vertices), 6)]
    assert all(0 <= index < len(unpacked) for index in indices), "Index outside vertex buffer"
    for _position, normal in unpacked:
        assert math.isclose(sum(value * value for value in normal), 1.0,
                            abs_tol=1e-6), f"Non-unit surface normal: {normal}"
    return unpacked


def _face_normal(a, b, c):
    u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    return (u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0])


def check_concave_triangulation():
    variants = (_FOOTPRINT, list(reversed(_FOOTPRINT)),
                [_FOOTPRINT[0], *_FOOTPRINT, _FOOTPRINT[0]])
    for source in variants:
        points, triangles = triangulate_outline(_outline(source))
        assert len(points) == 8 and len(triangles) == 6, "Concave footprint lost vertices"
        triangle_area = 0.0
        for triangle in triangles:
            assert len(set(triangle)) == 3
            assert all(0 <= index < len(points) for index in triangle)
            polygon = [points[index] for index in triangle]
            area = _signed_area(polygon)
            assert area > _EPSILON, "Triangle orientation or area is invalid"
            triangle_area += area
            notch = _clip_to_rectangle(polygon, 2, 4, 2, 5)
            assert abs(_signed_area(notch)) < _EPSILON, \
                f"Triangle crossed the entrance notch: {polygon}"
        assert math.isclose(triangle_area, 24.0, abs_tol=_EPSILON), \
            f"Triangulation changed floor area: {triangle_area}"

    for invalid in ([], _outline([(0, 0), (1, 0)]),
                    _outline([(0, 0), (1, 0), (2, 0)]),
                    [{"x": math.nan, "z": 0}, {"x": 1, "z": 0}, {"x": 0, "z": 1}],
                    [{"x": 0, "z": 0}, {"x": 1}, {"x": 0, "z": 1}]):
        assert triangulate_outline(invalid) == ([], []), "Invalid outline created geometry"


def check_outline_validation():
    invalid_outlines = (
        # A self-crossing outline with nonzero signed area used to emit a
        # reversed final triangle after accepting two overlapping ears.
        [(0, 0), (4, 0), (0, 3), (4, 3), (1, 1)],
        # A nonadjacent vertex touches the first edge; the old final triangle
        # was collinear even though the whole outline has positive area.
        [(0, 0), (4, 0), (4, 4), (2, 0), (0, 4)],
        [(0, 0), (4, 0), (4, 4), (2, 2), (0, 4), (2, 2)],
        # Nonadjacent collinear edges overlap, including a reversed return.
        [(0, 0), (4, 0), (4, 4), (3, 0), (1, 0), (0, 4)],
    )
    for source in invalid_outlines:
        for direction in (source, list(reversed(source))):
            for start in range(len(direction)):
                outline = _outline(direction[start:] + direction[:start])
                assert triangulate_outline(outline) == ([], []), \
                    f"Intersecting or touching outline created triangles: {outline}"
                assert floor_mesh(outline, 0.22) == ((), ()), \
                    "Rejected outline retained partial floor geometry"

    # Straight perimeter segments remain legal. Exercise every starting corner
    # and both windings so closing-edge adjacency has the same treatment.
    collinear_outlines = (
        ([(0, 0), (2, 0), (4, 0), (4, 1.5), (4, 3),
          (2, 3), (0, 3), (0, 1.5)], 12.0),
        ([_FOOTPRINT[0], (3, 0), *_FOOTPRINT[1:4], (4, 3.5),
          *_FOOTPRINT[4:]], 24.0),
    )
    for source, expected_area in collinear_outlines:
        for direction in (source, list(reversed(source))):
            for start in range(len(direction)):
                points, triangles = triangulate_outline(
                    _outline(direction[start:] + direction[:start]))
                assert len(points) == len(source) and len(triangles) == len(source) - 2, \
                    "Legal straight perimeter segment was rejected"
                areas = [_signed_area([points[index] for index in triangle])
                         for triangle in triangles]
                assert all(area > _EPSILON for area in areas), \
                    "Straight perimeter produced a degenerate or reversed triangle"
                assert math.isclose(sum(areas), expected_area, abs_tol=_EPSILON)


def check_floor_normals():
    for footprint in (_FOOTPRINT, list(reversed(_FOOTPRINT))):
        vertices, indices = floor_mesh(_outline(footprint), 0.22)
        unpacked = _unpack_mesh(vertices, indices)
        positions = [vertex[0] for vertex in unpacked]
        assert {round(position[1], 6) for position in positions} == {0.0, -22.0}, \
            "Floor thickness or metre-to-centimetre conversion changed"
        assert min(p[0] for p in positions) == 0 and max(p[0] for p in positions) == 600
        assert min(p[2] for p in positions) == 0 and max(p[2] for p in positions) == 500
        areas = {"top": 0.0, "bottom": 0.0, "side": 0.0}
        for offset in range(0, len(indices), 3):
            triangle = [unpacked[index] for index in indices[offset:offset + 3]]
            positions = [vertex[0] for vertex in triangle]
            normals = [vertex[1] for vertex in triangle]
            geometric_normal = _face_normal(*positions)
            area_cm2 = math.sqrt(sum(value * value for value in geometric_normal)) / 2
            assert area_cm2 > _EPSILON, "Degenerate floor triangle"
            assert all(sum(a * b for a, b in zip(geometric_normal, normal)) > 0
                       for normal in normals), "Floor winding opposes its vertex normals"
            if all(abs(position[1]) < _EPSILON for position in positions):
                kind, expected = "top", (0.0, 1.0, 0.0)
            elif all(abs(position[1] + 22.0) < _EPSILON for position in positions):
                kind, expected = "bottom", (0.0, -1.0, 0.0)
            else:
                kind, expected = "side", normals[0]
                assert abs(expected[1]) < _EPSILON, "Side normal has a vertical component"
                x = sum(position[0] for position in positions) / 300
                z = sum(position[2] for position in positions) / 300
                assert not _inside_footprint(x + expected[0] * 0.001,
                                             z + expected[2] * 0.001), \
                    "Side normal points into the floor"
                assert _inside_footprint(x - expected[0] * 0.001,
                                         z - expected[2] * 0.001), \
                    "Side face lies outside the footprint perimeter"
            assert all(normal == expected for normal in normals)
            areas[kind] += area_cm2 / 10_000
        assert math.isclose(areas["top"], 24.0, abs_tol=_EPSILON)
        assert math.isclose(areas["bottom"], 24.0, abs_tol=_EPSILON)
        # Outer perimeter 22m plus two 3m notch returns = 28m.
        assert math.isclose(areas["side"], 28 * 0.22, abs_tol=_EPSILON)

    assert floor_mesh([], 0.22) == ((), ())
    flat_vertices, flat_indices = floor_mesh(_outline(_FOOTPRINT), 0)
    assert all(abs(flat_vertices[index]) < _EPSILON
               for index in range(1, len(flat_vertices), 6)), "Zero-thickness floor has height"
    _unpack_mesh(flat_vertices, flat_indices)


def check_rounded_furniture():
    for dimensions in ((1.0, 1.0, 1.0, 0.1), (1.8, 0.04, 0.68, 0.34),
                       (0.05, 1.6, 0.05, 0.03), (0.6, 0.4, 0.3, 0.0),
                       (0.6, 0.4, 0.3, 10.0)):
        width, height, depth, radius = dimensions
        vertices, indices = rounded_box_mesh(*dimensions)
        unpacked = _unpack_mesh(vertices, indices)
        assert unpacked and indices
        for axis, dimension in enumerate((width, height, depth)):
            values = [point[axis] for point, _normal in unpacked]
            assert min(values) >= -dimension * 50 - _EPSILON
            assert max(values) <= dimension * 50 + _EPSILON, \
                f"Rounding inflated furniture dimensions: {dimensions}"
            assert math.isclose(min(values), -dimension * 50, abs_tol=_EPSILON)
            assert math.isclose(max(values), dimension * 50, abs_tol=_EPSILON)
        for offset in range(0, len(indices), 3):
            triangle = [unpacked[index] for index in indices[offset:offset + 3]]
            normal = _face_normal(*(vertex[0] for vertex in triangle))
            assert sum(value * value for value in normal) > _EPSILON, \
                "Degenerate rounded-box triangle"
            assert sum(normal[axis] * sum(vertex[1][axis] for vertex in triangle)
                       for axis in range(3)) > 0, "Rounded-box winding points inward"

    # A 4cm-thick tabletop still needs 34cm horizontal corner rounding. Checking
    # the capsule silhouette catches a single global-radius clamp to height/2.
    vertices, indices = rounded_box_mesh(1.8, 0.04, 0.68, 0.34)
    capsule = _unpack_mesh(vertices, indices)
    for (x, y, z), _normal in capsule:
        x, y, z = x / 100, y / 100, z / 100
        distance_from_spine = math.hypot(max(0, abs(x) - 0.56), z)
        assert distance_from_spine <= 0.34 + _EPSILON, \
            "Thin tabletop lost its capsule silhouette"
        assert abs(y) <= 0.02 + _EPSILON, "Capsule rounding inflated tabletop thickness"
    assert any(abs(x) > 85 and abs(z) < 1 for (x, _y, z), _normal in capsule), \
        "Capsule is missing the centre of its rounded ends"
    assert any(abs(x) < 57 and abs(z) > 33 for (x, _y, z), _normal in capsule), \
        "Capsule is missing its straight long edges"


def check_wall_openings():
    engine = QQmlEngine()
    path = Path(__file__).resolve().parents[1] / "app/qml/prototype/GlassWall.qml"
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
    assert component.isReady(), [error.toString() for error in component.errors()]
    cases = (
        ([{"type": "door", "at": 0.25, "w": 1, "h": 2.1, "mullions": 0},
          {"type": "window", "at": 0.68, "w": 1, "h": 1.2, "sill": 0.8,
           "mullions": 0}], 7.3),
        ([{"type": "door", "at": 0.5, "w": 8, "h": 3}], 0),
        ([{"type": "window", "at": 0.1, "w": 2, "h": 1.2, "sill": 0.6},
          {"type": "window", "at": 0.3, "w": 2, "h": 1.5, "sill": 1.0}],
         10.6 - (1.4 * 1.2 + 2 * 1.5 - 1.2 * 0.8)),
        ([{"type": "door", "at": 0.4, "w": 1.4, "h": 2.0},
          {"type": "window", "at": 0.5, "w": 1.4, "h": 1.0, "sill": 1.4}],
         10.6 - (1.4 * 2 + 1.4 * 1 - 1.0 * 0.6)),
        ([{"type": "window", "at": -0.2, "w": 1, "h": 1, "sill": 3}], 10.6),
    )
    for openings, expected_area in cases:
        wall = component.createWithInitialProperties({
            "x1": 0.0, "z1": 0.0, "x2": 4.0, "z2": 0.0,
            "wallHeight": 2.65, "kind": "solid", "alpha": 1.0,
            "sceneCenterM": QVector3D(2, 0, 2), "openings": openings,
        })
        assert wall is not None, [error.toString() for error in component.errors()]
        cuts = wall.property("sortedOpenings").toVariant()
        segments = wall.property("segments").toVariant()
        assert wall.property("panelAlpha") == 1.0, "Solid partitions became transparent"
        remaining_area = 0.0
        for segment in segments:
            assert -2 <= segment["from"] < segment["to"] <= 2
            assert 0 <= segment["bottom"] < segment["top"] <= 2.65
            remaining_area += ((segment["to"] - segment["from"])
                               * (segment["top"] - segment["bottom"]))
            for cut in cuts:
                overlap_x = min(segment["to"], cut["to"]) - max(segment["from"], cut["from"])
                overlap_y = min(segment["top"], cut["top"]) - max(segment["bottom"], cut["bottom"])
                assert overlap_x <= _EPSILON or overlap_y <= _EPSILON, \
                    "Wall geometry still covers a window or door"
        assert math.isclose(remaining_area, expected_area, abs_tol=_EPSILON), \
            f"Wall cut removed the wrong area: {remaining_area} vs {expected_area}"
        if expected_area == 7.3:
            assert len(cuts) == 2 and all(cut["mullions"] == 0 for cut in cuts), \
                "Narrow windows ignored the no-mullion option"
        for cut in cuts:
            if cut["type"] == "door":
                assert cut["bottom"] == 0, "Door openings must begin at floor level"
        wall.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


check_concave_triangulation()
check_outline_validation()
check_floor_normals()
check_rounded_furniture()
check_wall_openings()
print("SCENE GEOMETRY PASS: outline validation, concave floor, normals, capsule rounding and real wall openings")
