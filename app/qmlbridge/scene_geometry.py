# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, reusable meshes for the home scene; public dimensions are metres.

Qt Quick 3D uses centimetres in this project. Keeping that conversion here lets
the floor plan and furniture describe real dimensions without asset files.
"""

from __future__ import annotations

import math
from array import array
from functools import lru_cache

from PySide6.QtCore import QByteArray, Property, Signal
from PySide6.QtGui import QVector3D, QVector4D
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick3D import QQuick3DGeometry

_REGISTERED = False
_CM = 100.0
_POLYGON_EPSILON = 1e-9


def _unit(vector):
    length = math.sqrt(sum(value * value for value in vector))
    return tuple(value / length for value in vector) if length else (0.0, 1.0, 0.0)


@lru_cache(maxsize=256)
def rounded_box_mesh(width, height, depth, radius, steps=4):
    """Return interleaved xyz/normal floats and triangle indices.

    Corners are elliptical when a thin part clamps one radius. A generous
    horizontal radius can therefore make a capsule tabletop without inflating
    its thickness. Each cube face projects onto a shared rounded surface.
    """
    half = (width / 2, height / 2, depth / 2)
    radii = tuple(min(max(0.0, radius), value) for value in half)
    inner = tuple(value - rounding for value, rounding in zip(half, radii))
    rounded = min(radii) > 0
    vertices, indices = [], []
    # Each (u,v) basis has an outward cross product.
    faces = ((0, 1, 1, 2), (0, -1, 2, 1), (1, 1, 2, 0),
             (1, -1, 0, 2), (2, 1, 0, 1), (2, -1, 1, 0))

    def samples(axis):
        edge, rounding = half[axis], radii[axis]
        if not rounded:
            return [-edge, edge]
        return sorted({-edge + rounding * i / steps for i in range(steps + 1)}
                      | {edge - rounding * i / steps for i in range(steps + 1)})

    for axis, sign, u_axis, v_axis in faces:
        us, vs = samples(u_axis), samples(v_axis)
        start = len(vertices) // 6
        for v in vs:
            for u in us:
                point = [0.0, 0.0, 0.0]
                point[axis], point[u_axis], point[v_axis] = sign * half[axis], u, v
                if rounded:
                    core = [max(-limit, min(value, limit))
                            for value, limit in zip(point, inner)]
                    direction = _unit([(value - centre) / rounding
                                       for value, centre, rounding in zip(point, core, radii)])
                    point = [centre + normal * rounding
                             for centre, normal, rounding in zip(core, direction, radii)]
                    normal = _unit([value / rounding
                                    for value, rounding in zip(direction, radii)])
                else:
                    normal = [0.0, 0.0, 0.0]
                    normal[axis] = float(sign)
                vertices.extend(value * _CM for value in point)
                vertices.extend(normal)
        stride = len(us)
        for row in range(len(vs) - 1):
            for column in range(stride - 1):
                a = start + row * stride + column
                indices.extend((a, a + 1, a + stride + 1, a, a + stride + 1, a + stride))
    return tuple(vertices), tuple(indices)


def _polygon_points(outline):
    points = []
    for entry in outline:
        try:
            point = (float(entry["x"]), float(entry["z"]))
        except (KeyError, TypeError, ValueError):
            return []
        if not all(math.isfinite(value) for value in point):
            return []
        if not points or point != points[-1]:
            points.append(point)
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    return points


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(a, b, c, d):
    """Include endpoint touches and collinear overlaps in edge intersections."""
    ab_c, ab_d = _cross(a, b, c), _cross(a, b, d)
    cd_a, cd_b = _cross(c, d, a), _cross(c, d, b)

    def opposite(first, second):
        return ((first > _POLYGON_EPSILON and second < -_POLYGON_EPSILON)
                or (first < -_POLYGON_EPSILON and second > _POLYGON_EPSILON))

    if opposite(ab_c, ab_d) and opposite(cd_a, cd_b):
        return True
    return any(abs(cross) <= _POLYGON_EPSILON
               and all(min(start[axis], end[axis]) - _POLYGON_EPSILON
                       <= point[axis]
                       <= max(start[axis], end[axis]) + _POLYGON_EPSILON
                       for axis in (0, 1))
               for start, end, point, cross in ((a, b, c, ab_c), (a, b, d, ab_d),
                                                (c, d, a, cd_a), (c, d, b, cd_b)))


def triangulate_outline(outline):
    """Ear-clip a simple concave x/z outline; reject invalid polygons cleanly."""
    points = _polygon_points(outline)
    if len(points) < 3 or len(set(points)) != len(points):
        return [], []
    for first, a in enumerate(points):
        b = points[(first + 1) % len(points)]
        for second in range(first + 2, len(points)):
            if first == 0 and second == len(points) - 1:
                continue  # Adjacent edges share their endpoint by definition.
            if _segments_intersect(a, b, points[second],
                                   points[(second + 1) % len(points)]):
                return [], []
    area2 = sum(a[0] * b[1] - b[0] * a[1]
                for a, b in zip(points, points[1:] + points[:1]))
    if abs(area2) < 1e-8:
        return [], []
    if area2 < 0:
        points.reverse()
    remaining = list(range(len(points)))
    triangles = []
    while len(remaining) > 3:
        for index, b in enumerate(remaining):
            a, c = remaining[index - 1], remaining[(index + 1) % len(remaining)]
            if _cross(points[a], points[b], points[c]) <= _POLYGON_EPSILON:
                continue
            if any(all(_cross(points[x], points[y], points[p]) >= -_POLYGON_EPSILON
                       for x, y in ((a, b), (b, c), (c, a)))
                   for p in remaining if p not in (a, b, c)):
                continue
            triangles.append((a, b, c))
            remaining.pop(index)
            break
        else:
            return [], []
    if _cross(*(points[index] for index in remaining)) <= _POLYGON_EPSILON:
        return [], []
    triangles.append(tuple(remaining))
    return points, triangles


def floor_mesh(outline, thickness):
    """An extruded slab whose top is y=0, including a stepped/concave perimeter."""
    points, triangles = triangulate_outline(outline)
    if not points:
        return (), ()
    vertices, indices = [], []
    for y, normal in ((0.0, 1.0), (-thickness, -1.0)):
        for x, z in points:
            vertices.extend((x * _CM, y * _CM, z * _CM, 0.0, normal, 0.0))
    count = len(points)
    for a, b, c in triangles:
        indices.extend((a, c, b, a + count, b + count, c + count))
    if thickness > 0:
        for a, b in zip(points, points[1:] + points[:1]):
            normal = _unit((b[1] - a[1], 0.0, a[0] - b[0]))
            start = len(vertices) // 6
            for x, y, z in ((a[0], 0, a[1]), (b[0], 0, b[1]),
                            (b[0], -thickness, b[1]), (a[0], -thickness, a[1])):
                vertices.extend((x * _CM, y * _CM, z * _CM, *normal))
            indices.extend((start, start + 1, start + 2, start, start + 2, start + 3))
    return tuple(vertices), tuple(indices)


class _MeshGeometry(QQuick3DGeometry):
    def _replace_mesh(self, vertices, indices):
        self.clear()
        self.setStride(24)
        self.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
        semantic = QQuick3DGeometry.Attribute.Semantic
        component = QQuick3DGeometry.Attribute.ComponentType
        self.addAttribute(semantic.PositionSemantic, 0, component.F32Type)
        self.addAttribute(semantic.NormalSemantic, 12, component.F32Type)
        self.addAttribute(semantic.IndexSemantic, 0, component.U32Type)
        self.setVertexData(QByteArray(array("f", vertices).tobytes()))
        self.setIndexData(QByteArray(array("I", indices).tobytes()))
        if vertices:
            xyz = [vertices[index:index + 3] for index in range(0, len(vertices), 6)]
            self.setBounds(QVector3D(*(min(p[axis] for p in xyz) for axis in range(3))),
                           QVector3D(*(max(p[axis] for p in xyz) for axis in range(3))))
        self.update()


class RoundedBoxGeometry(_MeshGeometry):
    """A rounded box; set ``dimensions`` to build it with a single mesh.

    Writing width, height, depth and radius one by one rebuilt the mesh after
    each write, so every furniture part was built five times on creation
    (constructor plus four dimensions), four of them at sizes thrown away at
    once. ``dimensions`` (x, y, z = width, height, depth; w = radius) takes all
    four in one write. The mesh is not built until the first write.
    """

    changed = Signal()
    _NAMES = ("width", "height", "depth", "radius")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._width, self._height, self._depth, self._radius = 1.0, 1.0, 1.0, 0.03
        self._built = False

    @staticmethod
    def _clean(name, value):
        value = float(value)
        if not math.isfinite(value):
            return None
        return max(0.0 if name == "radius" else 0.001, value)

    def _apply(self, values):
        changed = False
        for name, value in values.items():
            value = self._clean(name, value)
            if value is not None and getattr(self, "_" + name) != value:
                setattr(self, "_" + name, value)
                changed = True
        if changed or not self._built:
            self._rebuild()
        if changed:
            self.changed.emit()

    def _set_dimension(self, name, value):
        self._apply({name: value})

    def _set_dimensions(self, value):
        self._apply(dict(zip(self._NAMES, (value.x(), value.y(), value.z(), value.w()))))

    width = Property(float, lambda self: self._width,
                     lambda self, value: self._set_dimension("width", value), notify=changed)
    height = Property(float, lambda self: self._height,
                      lambda self, value: self._set_dimension("height", value), notify=changed)
    depth = Property(float, lambda self: self._depth,
                     lambda self, value: self._set_dimension("depth", value), notify=changed)
    radius = Property(float, lambda self: self._radius,
                      lambda self, value: self._set_dimension("radius", value), notify=changed)
    dimensions = Property(QVector4D, lambda self: QVector4D(self._width, self._height,
                                                            self._depth, self._radius),
                          _set_dimensions, notify=changed)

    def _rebuild(self):
        self._built = True
        self._replace_mesh(*rounded_box_mesh(self._width, self._height,
                                            self._depth, self._radius))


class FloorGeometry(_MeshGeometry):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._outline = []
        self._thickness = 0.22

    def _set_outline(self, value):
        if value != self._outline:
            self._outline = list(value)
            self._rebuild()
            self.changed.emit()

    def _set_thickness(self, value):
        value = float(value)
        if math.isfinite(value) and value >= 0 and value != self._thickness:
            self._thickness = value
            self._rebuild()
            self.changed.emit()

    outline = Property("QVariantList", lambda self: self._outline, _set_outline, notify=changed)
    thickness = Property(float, lambda self: self._thickness, _set_thickness, notify=changed)

    def _rebuild(self):
        self._replace_mesh(*floor_mesh(self._outline, self._thickness))


def register_scene_types():
    """Register once before any engine loads the scene or its furniture."""
    global _REGISTERED
    if not _REGISTERED:
        qmlRegisterType(RoundedBoxGeometry, "MiHome.Scene", 1, 0, "RoundedBoxGeometry")
        qmlRegisterType(FloorGeometry, "MiHome.Scene", 1, 0, "FloorGeometry")
        _REGISTERED = True
