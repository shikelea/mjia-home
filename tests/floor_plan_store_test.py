# SPDX-License-Identifier: GPL-3.0-or-later
"""Validation and atomic persistence for metre-based floor plans."""

from __future__ import annotations

import json
import math
import random
import tempfile
from pathlib import Path

from tests._isolate import isolate

DATA_DIR = Path(isolate())

from app.core import floor_plan_store
from app.core.floor_plan_store import FloorPlanError, FloorPlanStore, validate_plan


def sample_plan() -> dict:
    return {
        "wallHeight": 2.15,
        "wallThickness": 0.028,
        "floor": {
            "w": 4.0,
            "d": 5.0,
            "color": "#7b90b9",
            "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                        {"x": 4, "z": 5}, {"x": 0, "z": 5}],
            "regions": [{"id": "living", "name": "Living", "roomType": "客厅",
                         "color": "#8194bc",
                         "outline": [{"x": 0, "z": 0}, {"x": 4, "z": 0},
                                     {"x": 4, "z": 2}, {"x": 0, "z": 2}]}],
        },
        "walls": [{"x1": 0, "z1": 0, "x2": 0, "z2": 5, "kind": "exterior",
                   "color": "#c8d4e9", "alpha": 0.22, "edgeAlpha": 0.78,
                   "openings": [{"type": "window", "at": 0.4, "w": 1.0,
                                 "h": 1.2, "sill": 0.5, "mullions": 0,
                                 "hinge": -1}]}],
        "furniture": [{"type": "sofa", "cx": 2.0, "cz": 3.1, "w": 2.2,
                       "d": 0.9, "h": 0.8, "rot": -90, "color": "#a2aec5"}],
        "devices": [{"did": "1001", "name": "Lamp", "x": 2.1,
                     "y": 1.6, "z": 3.2}],
    }


def check_json_round_trip_and_copy() -> None:
    path = DATA_DIR / "floor_plan.json"
    store = FloorPlanStore()
    assert store.load() is None
    original = sample_plan()
    normalized = store.save(original)
    assert path.is_file()
    assert normalized["walls"][0]["edgeAlpha"] == 0.78
    assert normalized["walls"][0]["openings"][0]["mullions"] == 0
    assert normalized["walls"][0]["openings"][0]["hinge"] == -1
    assert [{key: value for key, value in device.items() if key != "id"}
            for device in normalized["devices"]] == original["devices"]
    assert normalized["floor"]["regions"][0]["name"] == "Living"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["version"] == 5
    assert stored["views"][0]["plan"] == normalized
    assert stored["activeViewId"] == stored["views"][0]["id"]
    assert normalized["floor"]["regions"][0]["roomType"] == "客厅"
    normalized["floor"]["outline"][0]["x"] = 3
    reread = store.load()
    assert reread is not None and reread["floor"]["outline"][0]["x"] == 0
    assert reread["floor"]["regions"][0]["roomType"] == "客厅"
    original["furniture"].clear()
    assert len(reread["furniture"]) == 1
    assert floor_plan_store._FILENAME == path.name


def check_invalid_documents_never_overwrite() -> None:
    with tempfile.TemporaryDirectory(prefix="mihome-plan-preserve-") as temporary:
        path = Path(temporary) / "floor_plan.json"
        path.write_text("{bad json", encoding="utf-8")
        corrupted_bytes = path.read_bytes()
        store = FloorPlanStore(path)
        for operation in (store.load, lambda: store.save(sample_plan())):
            try:
                operation()
            except FloorPlanError:
                pass
            else:
                raise AssertionError("Damaged JSON should be rejected")
            assert path.read_bytes() == corrupted_bytes, "Damaged source file was modified"

        path.write_text(json.dumps({"version": 98, "plan": sample_plan()}), encoding="utf-8")
        unsupported = path.read_bytes()
        try:
            store.save(sample_plan())
        except FloorPlanError:
            pass
        else:
            raise AssertionError("Unknown document version was silently replaced")
        assert path.read_bytes() == unsupported

        path.write_text(json.dumps({"version": 1, "plan": {"floor": {}}}),
                        encoding="utf-8")
        invalid = path.read_bytes()
        try:
            store.load()
        except FloorPlanError:
            pass
        else:
            raise AssertionError("Malformed geometry in versioned document was accepted")
        assert path.read_bytes() == invalid


def check_invalid_edits_preserve_last_valid_revision() -> None:
    with tempfile.TemporaryDirectory(prefix="mihome-plan-validation-") as temporary:
        path = Path(temporary) / "floor_plan.json"
        store = FloorPlanStore(path)
        saved = store.save(sample_plan())
        before = path.read_bytes()
        bad_edits = []
        invalid_nan = sample_plan()
        invalid_nan["furniture"][0]["cx"] = math.nan
        bad_edits.append(invalid_nan)
        bad_coordinates = sample_plan()
        bad_coordinates["walls"][0]["x2"] = 45
        bad_edits.append(bad_coordinates)
        crossing_ring = sample_plan()
        crossing_ring["floor"]["outline"] = [
            {"x": 0, "z": 0}, {"x": 4, "z": 5},
            {"x": 4, "z": 0}, {"x": 0, "z": 5},
        ]
        bad_edits.append(crossing_ring)
        overlap = sample_plan()
        overlap["furniture"][0]["id"] = store.load()["furniture"][0]["id"]
        overlap["furniture"].append({**overlap["furniture"][0],
                                      "id": store.load()["furniture"][0]["id"]})
        bad_edits.append(overlap)
        opening_too_high = sample_plan()
        opening_too_high["walls"][0]["openings"][0]["sill"] = 1.2
        bad_edits.append(opening_too_high)
        raised_door = sample_plan()
        raised_door["walls"][0]["openings"][0].update(
            type="door", h=1.2, sill=0.5)
        bad_edits.append(raised_door)
        invalid_asset = sample_plan()
        invalid_asset["furniture"][0]["type"] = "unknown"
        bad_edits.append(invalid_asset)

        for edit in bad_edits:
            try:
                store.save(edit)
            except FloorPlanError:
                pass
            else:
                raise AssertionError("Out-of-contract floor plan was accepted")
            assert path.read_bytes() == before, "Rejected edit replaced the last valid plan"
        assert store.load() == saved


def check_delete_then_add_preserves_ids_across_every_category() -> None:
    with tempfile.TemporaryDirectory(prefix="mihome-plan-stable-ids-") as temporary:
        store = FloorPlanStore(Path(temporary) / "floor_plan.json")
        initial = sample_plan()
        initial["floor"]["regions"][0]["id"] = "region-1"
        initial["floor"]["regions"].append({
            "id": "region-2", "name": "Bedroom", "roomType": "卧室",
            "color": "#d6cdc8",
            "outline": [{"x": 0, "z": 2}, {"x": 4, "z": 2},
                        {"x": 4, "z": 5}, {"x": 0, "z": 5}],
        })
        initial["walls"][0]["id"] = "wall-1"
        initial["walls"].append({
            "id": "wall-2", "x1": 4, "z1": 0, "x2": 4, "z2": 5,
            "kind": "exterior", "openings": [],
        })
        initial["furniture"][0]["id"] = "furniture-1"
        initial["furniture"].append({
            "id": "furniture-2", "type": "chair", "cx": 3, "cz": 3,
            "w": 0.5, "d": 0.5, "h": 0.8, "rot": 0, "color": "#9fadc5",
        })
        initial["devices"][0]["id"] = "device-1"
        initial["devices"].append({
            "id": "device-2", "did": "1002", "name": "Bedroom Lamp",
            "x": 2.0, "y": 1.6, "z": 4.0,
        })

        first_save = store.save(initial)
        id_fields = {
            "floor.regions": [region["id"] for region in first_save["floor"]["regions"]],
            "walls": [wall["id"] for wall in first_save["walls"]],
            "furniture": [item["id"] for item in first_save["furniture"]],
            "devices": [device["id"] for device in first_save["devices"]],
        }
        assert all(len(ids) == 2 and len(set(ids)) == 2
                   for ids in id_fields.values()), id_fields

        edited = first_save
        new_entities = [
            ("floor.regions", edited["floor"]["regions"], {
                "name": "Office", "roomType": "书房", "color": "#b6adc0",
                "outline": [{"x": 0, "z": 0}, {"x": 1, "z": 0},
                            {"x": 1, "z": 1}, {"x": 0, "z": 1}],
            }),
            ("walls", edited["walls"], {
                "x1": 0, "z1": 0, "x2": 2, "z2": 0,
                "kind": "interior", "openings": [],
            }),
            ("furniture", edited["furniture"], {
                "type": "nightstand", "cx": 3, "cz": 1,
                "w": 0.45, "d": 0.45, "h": 0.5, "rot": 0,
                "color": "#b8b6b9",
            }),
            ("devices", edited["devices"], {
                "did": "new-lamp", "name": "New lamp", "x": 1, "y": 1.5, "z": 1,
            }),
        ]
        for _name, collection, _appended in new_entities:
            collection.pop(0)

        deleted_save = store.save(edited)
        for name, collection, _appended in new_entities:
            assert len(collection) == 1
            assert collection[0]["id"] == id_fields[name][1], \
                f"Saving the deletion changed the retained {name} ID"

        edited = deleted_save
        new_entities = [
            ("floor.regions", edited["floor"]["regions"], new_entities[0][2]),
            ("walls", edited["walls"], new_entities[1][2]),
            ("furniture", edited["furniture"], new_entities[2][2]),
            ("devices", edited["devices"], new_entities[3][2]),
        ]
        for _name, collection, appended in new_entities:
            collection.append(appended)

        saved = store.save(edited)
        loaded = store.load()
        assert loaded == saved and loaded is not None
        collections = {
            "floor.regions": loaded["floor"]["regions"],
            "walls": loaded["walls"],
            "furniture": loaded["furniture"],
            "devices": loaded["devices"],
        }
        for name, collection in collections.items():
            ids = [item["id"] for item in collection]
            assert len(ids) == len(set(ids)) == 2, f"{name}: {ids}"
            assert id_fields[name][1] in ids, f"Existing {name} id changed: {ids}"
            new_id = next(item["id"] for item in collection
                          if item["id"] != id_fields[name][1])
            assert new_id not in id_fields[name], f"New {name} reused a deleted id"

        renormalized = validate_plan(loaded)
        assert renormalized == loaded, "Normalized ids should remain stable across round-trips"


def check_region_containment_and_non_overlapping_partition() -> None:
    def ring(*points: tuple[float, float]) -> list[dict]:
        return [{"x": x, "z": z} for x, z in points]

    def with_regions(perimeter: list[dict], *outlines: list[dict]) -> dict:
        plan = sample_plan()
        plan["floor"]["outline"] = perimeter
        plan["walls"] = []
        plan["furniture"] = []
        plan["floor"]["regions"] = [
            {"id": f"room-{index}", "color": "#8194bc", "outline": outline}
            for index, outline in enumerate(outlines)
        ]
        return plan

    def rejected(plan: dict, message: str) -> None:
        try:
            validate_plan(plan)
        except FloorPlanError as error:
            assert message in str(error), f"Unexpected validation error: {error}"
        else:
            raise AssertionError(f"Invalid region geometry accepted: {message}")

    rectangle = ring((0, 0), (4, 0), (4, 5), (0, 5))
    # A U-shaped perimeter: its notch lies inside the dimensions' rectangle.
    concave = ring((0, 0), (4, 0), (4, 5), (3, 5),
                   (3, 2), (1, 2), (1, 5), (0, 5))
    rejected(with_regions(concave, ring((1.5, 3), (2.5, 3),
                                        (2.5, 4), (1.5, 4))), "inside floor.outline")
    # All four vertices are on the floor, but the top edge crosses its notch.
    rejected(with_regions(concave, ring((0.5, 1), (3.5, 1),
                                        (3.5, 4), (0.5, 4))), "inside floor.outline")
    # Adjacent regions can share a full edge, partial collinear edges and
    # vertices; a reversed winding and redundant collinear vertex are valid.
    tiled = with_regions(
        concave,
        ring((0, 0), (4, 0), (4, 2), (3, 2), (1, 2), (0, 2)),
        ring((0, 5), (1, 5), (1, 2), (0, 2)),
        ring((3, 2), (4, 2), (4, 5), (3, 5)),
    )
    assert len(validate_plan(tiled)["floor"]["regions"]) == 3
    assert validate_plan(with_regions(concave, list(reversed(concave))))
    vertex_contact = with_regions(
        rectangle,
        ring((0, 0), (1, 0), (0, 1)),
        ring((1, 0), (2, 0), (2, 1)),
    )
    assert len(validate_plan(vertex_contact)["floor"]["regions"]) == 2

    # Reject positive-area overlap even when all rectangle vertices fall on
    # the other boundary, or crossings occur without any vertex containment.
    overlap_cases = [
        (ring((0, 0), (2, 0), (2, 2), (0, 2)),
         ring((1, 0), (3, 0), (3, 2), (1, 2))),
        (ring((0, 0), (4, 0), (4, 5), (0, 5)),
         ring((1, 1), (2, 1), (2, 2), (1, 2))),
        (ring((0, 2), (4, 2), (4, 3), (0, 3)),
         ring((1, 0), (2, 0), (2, 5), (1, 5))),
        (rectangle, list(reversed(rectangle))),
        (rectangle, ring((0, 0), (2, 0), (4, 0), (4, 5), (0, 5))),
        # An inscribed triangle's vertices all lie on the enclosing outline.
        (rectangle, ring((0, 0), (4, 0), (2, 5))),
    ]
    for first, second in overlap_cases:
        rejected(with_regions(rectangle, first, second), "overlaps")
    # Existing self-intersection validation still runs before inter-room
    # geometry checks, including non-zero signed-area crossings.
    rejected(with_regions(rectangle, ring((0, 0), (4, 4), (0, 4), (3, 0))),
             "cross itself")


def check_walls_and_furniture_stay_inside_concave_floor() -> None:
    def ring(*points: tuple[float, float]) -> list[dict]:
        return [{"x": x, "z": z} for x, z in points]

    perimeter = ring((0, 0), (4, 0), (4, 4), (3, 4),
                     (3, 1), (1, 1), (1, 4), (0, 4))

    def plan_with_wall(*segments: tuple[float, float, float, float]) -> dict:
        plan = sample_plan()
        plan["floor"]["outline"] = perimeter
        plan["floor"]["regions"] = []
        plan["walls"] = [
            {"x1": x1, "z1": z1, "x2": x2, "z2": z2,
             "kind": "interior", "openings": []}
            for x1, z1, x2, z2 in segments
        ]
        plan["furniture"] = []
        return plan

    def rejected(plan: dict, message: str) -> None:
        try:
            validate_plan(plan)
        except FloorPlanError as error:
            assert message in str(error), f"Unexpected validation error: {error}"
        else:
            raise AssertionError(f"Invalid geometry accepted: {message}")

    rejected(plan_with_wall((1.5, 2, 2.5, 2)), "inside floor.outline")
    # Endpoints are both on the two floor arms, but the middle crosses the notch.
    rejected(plan_with_wall((0.5, 3, 3.5, 3)), "inside floor.outline")
    valid_floor_wall = validate_plan(plan_with_wall((0.2, 0.5, 3.8, 0.5)))
    assert len(valid_floor_wall["walls"]) == 1

    outside_furniture = plan_with_wall()
    outside_furniture["furniture"] = [{
        "type": "chair", "cx": 2, "cz": 3, "w": 0.46, "d": 0.46,
        "h": 0.82, "rot": 0, "color": "#9fadc5",
    }]
    rejected(outside_furniture, "footprint must stay inside floor.outline")

    # Every corner is inside the outer bounding box; rotation pushes one corner
    # into the notch, so validation must use the rendered oriented footprint.
    rotated_furniture = plan_with_wall()
    rotated_furniture["furniture"] = [{
        "type": "sofa", "cx": 0.85, "cz": 0.85, "w": 1.0, "d": 0.5,
        "h": 0.82, "rot": 45, "color": "#a2aec5",
    }]
    rejected(rotated_furniture, "footprint must stay inside floor.outline")

    boundary_furniture = sample_plan()
    boundary_furniture["furniture"] = [{
        "type": "chair", "cx": 0.3, "cz": 2, "w": 0.5, "d": 1.0,
        "h": 0.82, "rot": 0, "color": "#9fadc5",
    }]
    assert len(validate_plan(boundary_furniture)["furniture"]) == 1


def check_wall_crossings_and_opening_extents() -> None:
    def plan_with_walls(*segments: tuple[float, float, float, float]) -> dict:
        plan = sample_plan()
        plan["walls"] = [
            {"x1": x1, "z1": z1, "x2": x2, "z2": z2,
             "kind": "interior", "openings": []}
            for x1, z1, x2, z2 in segments
        ]
        plan["furniture"] = []
        return plan

    crossed = plan_with_walls((0.5, 2, 3.5, 2), (2, 0.5, 2, 4.5))
    try:
        validate_plan(crossed)
    except FloorPlanError as error:
        assert "crosses or overlaps" in str(error), error
    else:
        raise AssertionError("Crossing walls were accepted")

    overlapping = plan_with_walls((0.5, 2, 2.5, 2), (2, 2, 3.5, 2))
    try:
        validate_plan(overlapping)
    except FloorPlanError as error:
        assert "crosses or overlaps" in str(error), error
    else:
        raise AssertionError("Partially overlapping collinear walls were accepted")

    # A T-junction endpoint is useful for real plans and is not a crossing.
    t_junction = plan_with_walls((0.5, 2, 3.5, 2), (2, 2, 2, 4.5))
    assert len(validate_plan(t_junction)["walls"]) == 2

    wall_through_furniture = plan_with_walls((2, 0.5, 2, 3.5))
    wall_through_furniture["furniture"] = [{
        "type": "sofa", "cx": 2, "cz": 2, "w": 2.0, "d": 0.86,
        "h": 0.82, "rot": 0, "color": "#a2aec5",
    }]
    try:
        validate_plan(wall_through_furniture)
    except FloorPlanError as error:
        assert "intersects walls[0]" in str(error), error
    else:
        raise AssertionError("Furniture intersecting an interior wall was accepted")

    wall_thickness_overlap = plan_with_walls((2, 0.5, 2, 3.5))
    wall_thickness_overlap["walls"][0]["thickness"] = 0.2
    wall_thickness_overlap["furniture"] = [{
        "type": "chair", "cx": 2.32, "cz": 2, "w": 0.46, "d": 0.46,
        "h": 0.82, "rot": 0, "color": "#9fadc5",
    }]
    try:
        validate_plan(wall_thickness_overlap)
    except FloorPlanError as error:
        assert "intersects walls[0]" in str(error), error
    else:
        raise AssertionError("Furniture intersecting wall thickness was accepted")

    clear_of_wall = plan_with_walls((2, 0.5, 2, 3.5))
    clear_of_wall["walls"][0]["thickness"] = 0.2
    clear_of_wall["furniture"] = [{
        "type": "chair", "cx": 2.36, "cz": 2, "w": 0.46, "d": 0.46,
        "h": 0.82, "rot": 0, "color": "#9fadc5",
    }]
    assert len(validate_plan(clear_of_wall)["furniture"]) == 1

    outside_opening = sample_plan()
    outside_opening["walls"][0].update(x1=0, z1=0, x2=4, z2=0)
    outside_opening["walls"][0]["openings"][0].update(at=0.05, w=1.0)
    try:
        validate_plan(outside_opening)
    except FloorPlanError as error:
        assert "must fit within its wall" in str(error), error
    else:
        raise AssertionError("Opening extending beyond a wall endpoint was accepted")

    endpoint_opening = sample_plan()
    endpoint_opening["walls"][0].update(x1=0, z1=0, x2=4, z2=0)
    endpoint_opening["walls"][0]["openings"][0].update(at=0.125, w=1.0)
    assert len(validate_plan(endpoint_opening)["walls"][0]["openings"]) == 1

    floor_level_door = sample_plan()
    floor_level_door["walls"][0]["openings"][0].update(
        type="door", h=2.0, sill=0.0)
    assert validate_plan(floor_level_door)["walls"][0]["openings"][0]["sill"] == 0

    raised_door = sample_plan()
    raised_door["walls"][0]["openings"][0].update(
        type="door", h=1.2, sill=0.5)
    try:
        validate_plan(raised_door)
    except FloorPlanError as error:
        assert "sill must be zero for doors" in str(error), error
    else:
        raise AssertionError("A door with a non-zero sill was accepted")

    overlapping_openings = sample_plan()
    overlapping_openings["walls"][0].update(x2=3, z2=0)
    overlapping_openings["walls"][0]["openings"] = [
        {"type": "door", "at": 0.4, "w": 1.0, "h": 2.0, "sill": 0.0},
        {"type": "window", "at": 0.6, "w": 1.0, "h": 1.2, "sill": 0.5},
    ]
    try:
        validate_plan(overlapping_openings)
    except FloorPlanError as error:
        assert "too close to another opening" in str(error), error
    else:
        raise AssertionError("Overlapping door and window openings were accepted")

    too_close_openings = sample_plan()
    too_close_openings["walls"][0].update(x2=3, z2=0)
    too_close_openings["walls"][0]["openings"] = [
        {"type": "door", "at": 0.4, "w": 0.6, "h": 2.0, "sill": 0.0},
        {"type": "window", "at": 0.605, "w": 0.6, "h": 1.2, "sill": 0.5},
    ]
    try:
        validate_plan(too_close_openings)
    except FloorPlanError as error:
        assert "too close to another opening" in str(error), error
    else:
        raise AssertionError("Openings with less than 3 cm clearance were accepted")

    exactly_clear_openings = sample_plan()
    exactly_clear_openings["walls"][0].update(x2=3, z2=0)
    exactly_clear_openings["walls"][0]["openings"] = [
        {"type": "door", "at": 0.4, "w": 0.6, "h": 2.0, "sill": 0.0},
        {"type": "window", "at": 0.61, "w": 0.6, "h": 1.2, "sill": 0.5},
    ]
    assert len(validate_plan(exactly_clear_openings)["walls"][0]["openings"]) == 2


def check_store_uses_test_data_override() -> None:
    path = DATA_DIR / "floor_plan.json"
    FloorPlanStore().save(sample_plan())
    assert path.is_file() and path.parent == DATA_DIR
    assert Path(floor_plan_store._json_store.data_file("floor_plan.json")) == path


def check_spatial_broad_phase_preserves_exact_collisions() -> None:
    """Deterministic differential checks, including cell boundaries/tolerance."""
    rng = random.Random(11029)
    segments = [((1.0, 1.0), (1.02, 1.0)),
                ((1.005, 1.0 + 1e-8), (1.025, 1.0 + 1e-8)),
                ((2.0, 1.0), (2.0, 3.0))]
    for _ in range(240):
        x, z = rng.uniform(0, 29), rng.uniform(0, 29)
        length, angle = rng.uniform(.02, 1), rng.uniform(-math.pi, math.pi)
        segments.append(((x, z), (x + length * math.cos(angle), z + length * math.sin(angle))))
    spatial = floor_plan_store._BoundsIndex()
    for index, (start, end) in enumerate(segments):
        extent = floor_plan_store._bounds((start, end))
        candidates = set(spatial.candidates(extent))
        for other_index, (a, b) in enumerate(segments[:index]):
            collision = (floor_plan_store._segments_properly_intersect(start, end, a, b)
                         or floor_plan_store._collinear_segments_overlap(start, end, a, b))
            if collision:
                assert other_index in candidates, (index, other_index)
                assert floor_plan_store._bounds_intersect(extent, floor_plan_store._bounds((a, b)))
        spatial.add(index, extent)

    spatial = floor_plan_store._BoundsIndex()
    margins = [rng.uniform(.005, .25) for _ in segments]
    for index, ((start, end), margin) in enumerate(zip(segments, margins)):
        spatial.add(index, floor_plan_store._bounds((start, end)), margin * math.sqrt(2))
    for _ in range(350):
        item = {"cx": rng.uniform(0, 30), "cz": rng.uniform(0, 30),
                "w": rng.uniform(.02, 4), "d": rng.uniform(.02, 4),
                "rot": rng.uniform(-180, 180)}
        extent = floor_plan_store._bounds(floor_plan_store._rotated_rectangle(item))
        candidates = set(spatial.candidates(extent))
        for index, ((start, end), margin) in enumerate(zip(segments, margins)):
            if floor_plan_store._segment_crosses_rotated_rectangle(start, end, item, margin):
                assert index in candidates, (item, index)
                assert floor_plan_store._bounds_intersect(
                    extent, floor_plan_store._bounds((start, end)), margin * math.sqrt(2))


check_json_round_trip_and_copy()
check_invalid_documents_never_overwrite()
check_invalid_edits_preserve_last_valid_revision()
check_delete_then_add_preserves_ids_across_every_category()
check_region_containment_and_non_overlapping_partition()
check_walls_and_furniture_stay_inside_concave_floor()
check_wall_crossings_and_opening_extents()
check_store_uses_test_data_override()
check_spatial_broad_phase_preserves_exact_collisions()
print("FLOOR PLAN STORE PASS: concave partitions, validation, stable ids and preserved atomic writes")
