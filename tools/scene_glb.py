"""Read bounds and recolor self-contained, static glTF 2.0 models."""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Sequence

_HEADER = struct.Struct("<4sII")
_CHUNK = struct.Struct("<I4s")
_POSITION = struct.Struct("<3f")
_IDENTITY = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0))


def read_glb(data: bytes) -> tuple[dict, bytes]:
    if len(data) < _HEADER.size + _CHUNK.size:
        raise ValueError("Incomplete GLB header")
    magic, version, size = _HEADER.unpack_from(data)
    if (magic, version, size) != (b"glTF", 2, len(data)):
        raise ValueError("Expected a glTF 2.0 binary with a valid length")
    offset = _HEADER.size
    chunks = []
    while offset + _CHUNK.size <= size:
        length, kind = _CHUNK.unpack_from(data, offset)
        start, end = offset + _CHUNK.size, offset + _CHUNK.size + length
        if length % 4 or end > size:
            raise ValueError("Invalid GLB chunk length")
        chunks.append((kind, data[start:end]))
        offset = end
    if offset != size or [kind for kind, _ in chunks] != [b"JSON", b"BIN\0"]:
        raise ValueError("Expected one JSON chunk and one embedded binary chunk")
    document = json.loads(chunks[0][1])
    binary = chunks[1][1]
    buffers = document.get("buffers", [])
    if (len(buffers) != 1 or "uri" in buffers[0]
            or not 0 < buffers[0]["byteLength"] <= len(binary)):
        raise ValueError("Expected one self-contained GLB buffer")
    if any("uri" in image and not image["uri"].startswith("data:")
           for image in document.get("images", [])):
        raise ValueError("External image references are unsupported")
    if (document.get("asset", {}).get("version") != "2.0"
            or document.get("skins") or document.get("animations")
            or document.get("extensionsRequired")):
        raise ValueError("Expected a static glTF 2.0 model without required extensions")
    return document, binary


def _node_transform(node: dict) -> tuple:
    if "matrix" in node:
        matrix = node["matrix"]
        return tuple(tuple(matrix[column * 4 + row] for column in range(4))
                     for row in range(3))

    qx, qy, qz, qw = node.get("rotation", (0, 0, 0, 1))
    scale = node.get("scale", (1, 1, 1))
    translation = node.get("translation", (0, 0, 0))
    rotation = (
        (1 - 2 * (qy*qy + qz*qz), 2 * (qx*qy - qz*qw), 2 * (qx*qz + qy*qw)),
        (2 * (qx*qy + qz*qw), 1 - 2 * (qx*qx + qz*qz), 2 * (qy*qz - qx*qw)),
        (2 * (qx*qz - qy*qw), 2 * (qy*qz + qx*qw), 1 - 2 * (qx*qx + qy*qy)),
    )
    return tuple(tuple(value * scale[column] for column, value in enumerate(values))
                 + (translation[row],) for row, values in enumerate(rotation))


def _compose(parent: tuple, local: tuple) -> tuple:
    return tuple(tuple(sum(parent[row][axis] * local[axis][column] for axis in range(3))
                       + (parent[row][3] if column == 3 else 0) for column in range(4))
                 for row in range(3))


def _positions(document: dict, binary: bytes, index: int) -> tuple:
    accessor = document["accessors"][index]
    view = document["bufferViews"][accessor["bufferView"]]
    count = accessor["count"]
    stride = view.get("byteStride", _POSITION.size)
    view_offset = view.get("byteOffset", 0)
    start = view_offset + accessor.get("byteOffset", 0)
    end = start + stride * (count - 1) + _POSITION.size
    if (accessor["type"] != "VEC3" or accessor["componentType"] != 5126
            or "sparse" in accessor or view["buffer"] != 0 or count <= 0
            or stride < _POSITION.size or not 0 <= view_offset <= start < end
            or end > min(len(binary), view_offset + view["byteLength"])):
        raise ValueError("Expected a dense float VEC3 position accessor")
    return tuple(_POSITION.unpack_from(binary, offset)
                 for offset in range(start, start + count * stride, stride))


def scene_bounds(document: dict, binary: bytes) -> list[list[float]]:
    """Measure all mesh vertices in the default scene's world coordinates."""
    lower = [math.inf] * 3
    upper = [-math.inf] * 3
    positions_by_accessor = {}
    nodes = document["nodes"]

    def visit(index: int, parent: tuple, ancestors: frozenset[int]) -> None:
        if index in ancestors:
            raise ValueError("Cyclic glTF scene graph")
        node = nodes[index]
        transform = _compose(parent, _node_transform(node))
        if "mesh" in node:
            for primitive in document["meshes"][node["mesh"]]["primitives"]:
                if primitive.get("targets"):
                    raise ValueError("Morph targets are unsupported")
                source = primitive["attributes"]["POSITION"]
                if source not in positions_by_accessor:
                    positions_by_accessor[source] = _positions(document, binary, source)
                for coords in positions_by_accessor[source]:
                    for axis, row in enumerate(transform):
                        value = row[0]*coords[0] + row[1]*coords[1] + row[2]*coords[2] + row[3]
                        if not math.isfinite(value):
                            raise ValueError("Nonfinite vertex in glTF scene")
                        lower[axis] = min(lower[axis], value)
                        upper[axis] = max(upper[axis], value)
        for child in node.get("children", []):
            visit(child, transform, ancestors | {index})

    for root in document["scenes"][document.get("scene", 0)]["nodes"]:
        visit(root, _IDENTITY, frozenset())
    if not all(math.isfinite(value) for value in lower + upper):
        raise ValueError("glTF scene contains no geometry")
    return [[round(value, 8) for value in points] for points in (lower, upper)]


def recolor_glb(document: dict, binary: bytes, colors: dict[str, Sequence[float]]) -> bytes:
    """Replace RGB factors; preserve alpha, material assignment and geometry."""
    for material in document.get("materials", []):
        rgb = colors.get(material.get("name"))
        if rgb is not None:
            pbr = material.setdefault("pbrMetallicRoughness", {})
            alpha = pbr.get("baseColorFactor", [1, 1, 1, 1])[3]
            pbr["baseColorFactor"] = [*rgb, alpha]
            pbr["metallicFactor"] = 0
    encoded = json.dumps(document, separators=(",", ":")).encode()
    encoded += b" " * (-len(encoded) % 4)
    total = _HEADER.size + 2 * _CHUNK.size + len(encoded) + len(binary)
    return (_HEADER.pack(b"glTF", 2, total) + _CHUNK.pack(len(encoded), b"JSON")
            + encoded + _CHUNK.pack(len(binary), b"BIN\0") + binary)
