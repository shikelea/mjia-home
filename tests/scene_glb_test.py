"""Regression coverage for scene-wide GLB bounds and offline recoloring."""

from __future__ import annotations

import copy
import math
import struct

from tools.scene_glb import read_glb, recolor_glb, scene_bounds


def _scene():
    positions = (0, 0, 0, 1, 2, 0, 0, 0, 3)
    binary = struct.pack("<9f", *positions)
    document = {
        "asset": {"version": "2.0"},
        "scene": 1,
        "scenes": [{"nodes": [3]}, {"nodes": [0, 2]}],
        "nodes": [
            {"children": [1], "translation": [10, 20, 30],
             "rotation": [0, math.sqrt(0.5), 0, math.sqrt(0.5)],
             "scale": [2, 3, 4]},
            {"mesh": 0, "matrix": [
                1, 0, 0, 0, 0, 2, 0, 0, 0, 0, -1, 0, 5, -1, 4, 1,
            ]},
            {"mesh": 0, "translation": [-2, 1, -4]},
            {"mesh": 0, "translation": [1000, 2000, 3000]},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [{"buffer": 0, "byteLength": len(binary)}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3,
                       "type": "VEC3", "min": [0, 0, 0], "max": [1, 2, 3]}],
        "materials": [
            {"name": "fabric", "pbrMetallicRoughness": {
                "baseColorFactor": [1, 0, 0, 0.35], "metallicFactor": 0.8,
            }},
            {"name": "unchanged", "pbrMetallicRoughness": {
                "baseColorFactor": [0, 1, 0, 1],
            }},
        ],
    }
    return document, binary


def _expect_invalid(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("Malformed scene passed validation")


def check_scene_transforms():
    document, binary = _scene()
    assert scene_bounds(document, binary) == [[-2, 1, -4], [26, 29, 20]], \
        "Bounds must compose parent TRS with child column-major matrices"

    interleaved = copy.deepcopy(document)
    interleaved["nodes"] = [{"mesh": 0}]
    interleaved["scenes"] = [{"nodes": [0]}]
    interleaved["scene"] = 0
    binary = struct.pack("<2f12f", 99, 98, 0, 0, 0, 97, 1, 2, 0, 96, 0, 0, 3, 95)
    interleaved["buffers"][0]["byteLength"] = len(binary)
    interleaved["bufferViews"][0].update({
        "byteOffset": 4, "byteLength": len(binary) - 4, "byteStride": 16,
    })
    interleaved["accessors"][0]["byteOffset"] = 4
    assert scene_bounds(interleaved, binary) == [[0, 0, 0], [1, 2, 3]], \
        "Bounds must respect buffer-view offsets, accessor offsets and byteStride"


def check_recolor_preserves_geometry():
    document, binary = _scene()
    encoded = recolor_glb(copy.deepcopy(document), binary, {"fabric": [0.2, 0.3, 0.4]})
    recolored, payload = read_glb(encoded)
    assert payload == binary
    assert scene_bounds(recolored, payload) == scene_bounds(document, binary)
    assert recolored["nodes"] == document["nodes"]
    assert recolored["meshes"] == document["meshes"]
    assert recolored["materials"][0]["pbrMetallicRoughness"] == {
        "baseColorFactor": [0.2, 0.3, 0.4, 0.35], "metallicFactor": 0,
    }
    assert recolored["materials"][1] == document["materials"][1]


def check_invalid_scenes():
    document, binary = _scene()
    cyclic = copy.deepcopy(document)
    cyclic["nodes"][1]["children"] = [0]
    _expect_invalid(lambda: scene_bounds(cyclic, binary))

    empty = copy.deepcopy(document)
    empty["scenes"][1]["nodes"] = []
    _expect_invalid(lambda: scene_bounds(empty, binary))

    nonfinite = struct.pack("<9f", math.inf, 0, 0, 1, 2, 0, 0, 0, 3)
    _expect_invalid(lambda: scene_bounds(document, nonfinite))

    malformed = copy.deepcopy(document)
    malformed["accessors"][0]["count"] = 30
    _expect_invalid(lambda: scene_bounds(malformed, binary))

    external = copy.deepcopy(document)
    external["images"] = [{"uri": "texture.png"}]
    _expect_invalid(lambda: read_glb(recolor_glb(external, binary, {})))

    animated = copy.deepcopy(document)
    animated["animations"] = [{"channels": []}]
    _expect_invalid(lambda: read_glb(recolor_glb(animated, binary, {})))

    _expect_invalid(lambda: read_glb(b"glTF\x02\x00\x00\x00"))


check_scene_transforms()
check_recolor_preserves_geometry()
check_invalid_scenes()
print("SCENE GLB PASS: hierarchy bounds, interleaved vertices, recoloring and invalid input")
