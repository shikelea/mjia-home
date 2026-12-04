"""Wall-first geometry, incomplete-draft persistence and room identity checks."""

import json
import os
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from tests._isolate import isolate
isolate()

from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine
from app.core.floor_plan_store import FloorPlanError, FloorPlanStore, validate_plan

app = QCoreApplication([])
engine = QJSEngine()
root = Path(__file__).resolve().parents[1]
for name, file, exports in (("Walls", "WallLayout.js", "add:add,rebuild:rebuild"),
                             ("Document", "FloorPlanDocument.js", "expand:expand,emptyPlan:emptyPlan")):
    script = (root/"app/qml/scene"/file).read_text(encoding="utf-8").replace(".pragma library", "")
    value = engine.evaluate(f"var {name}=(function(){{{script};return {{{exports}}};}})()", file)
    assert not value.isError(), value.toString()


def evaluate(source):
    result = engine.evaluate(source)
    assert not result.isError(), result.toString()
    return result.toVariant()


def draft():
    return evaluate("JSON.parse(JSON.stringify(plan))")


def area(ring):
    return abs(sum(a["x"] * b["z"] - b["x"] * a["z"]
                   for a, b in zip(ring, ring[1:] + ring[:1]))) / 2


def wall(x1, z1, x2, z2):
    evaluate(f"plan=Walls.add(plan,{{x:{x1},z:{z1}}},{{x:{x2},z:{z2}}},0.12); Document.expand(plan); true")
    return validate_plan(draft())


evaluate("var plan=Document.emptyPlan(0.1); true")
first = wall(1, 1, 5, 1)
assert len(first["walls"]) == 1 and first["floor"]["outline"] == []
assert first["floor"]["wallLayout"] is True
store = FloorPlanStore(Path(os.environ["MIHOME_DATA_DIR"])/"open-walls.json")
saved = store.save(first)
assert store.load() == saved, "An open wall draft must survive reopening"
assert json.loads(store.path.read_bytes())["version"] == 5
# Previous v4 libraries remain read-only on load; only an explicit save migrates.
legacy = json.loads(store.path.read_bytes())
legacy["version"] = 4
legacy["views"][0]["plan"] = validate_plan(evaluate("Document.emptyPlan(0.1)"))
legacy_bytes = json.dumps(legacy, ensure_ascii=False).encode("utf-8")
store.path.write_bytes(legacy_bytes)
assert FloorPlanStore(store.path).load()["floor"]["outline"] == []
assert store.path.read_bytes() == legacy_bytes
assert FloorPlanStore(store.path).save(saved)["walls"]
assert json.loads(store.path.read_bytes())["version"] == 5

# Windows/doors can be placed before the floor closes.
evaluate("plan.walls[0].openings=[{type:'window',at:0.3,w:0.7,h:1,sill:0.8}]; true")
wall(5, 1, 5, 5)
wall(5, 5, 1, 5)
closed = wall(1, 5, 1.03, 1.02)
assert len(closed["floor"]["regions"]) == 1
assert closed["walls"][0]["openings"][0]["type"] == "window"
binding = {"account": "a" * 64, "homeId": "h1", "roomId": "r-living"}
evaluate("plan.floor.regions[0].name='客厅'; plan.floor.regions[0].roomType='客厅'; "
         f"plan.floor.regions[0].roomBinding={json.dumps(binding)}; true")
old_id = draft()["floor"]["regions"][0]["id"]

# A T junction splits a wall and must retain opening geometry. The larger half
# keeps the room record; the new half starts unnamed and never copies the binding.
divided = wall(4, 1, 4, 5)
assert len(divided["floor"]["regions"]) == 2
assert len(divided["walls"]) == 7
assert sum(len(w.get("openings", [])) for w in divided["walls"]) == 1
kept, added = sorted(divided["floor"]["regions"], key=lambda r: -area(r["outline"]))
assert (kept["id"], kept["name"], kept.get("roomType"), kept.get("roomBinding")) == (
    old_id, "客厅", "客厅", binding), f"Splitting a room lost its name or binding: {kept}"
assert added["id"] != old_id and added["name"] == "未命名房间"
assert "roomBinding" not in added and "roomType" not in added, "A split-off room inherited a control binding"

# A crossing is decomposed into ordinary wall junctions and four valid rooms;
# each old room survives in exactly one of its pieces.
crossed = wall(1, 3, 5, 3)
assert len(crossed["floor"]["regions"]) == 4
identities = {r["id"] for r in crossed["floor"]["regions"]}
assert {old_id, added["id"]} <= identities
assert [r.get("roomBinding") for r in crossed["floor"]["regions"]].count(binding) == 1
extra = wall(5, 5, 7, 7)
assert {r["id"] for r in extra["floor"]["regions"]} == identities
extra = wall(5, 4, 7, 4)
assert {r["id"] for r in extra["floor"]["regions"]} == identities, "A collinear T junction lost room identities"
invalid = draft()
invalid["furniture"] = [{"type":"chair","cx":6,"cz":5.1,"w":0.4,"d":0.4,"h":0.8,"rot":0,"color":"#abb7ca"}]
try:
    validate_plan(invalid)
except FloorPlanError as error:
    assert "闭合" in str(error)
else:
    raise AssertionError("Furniture was allowed on the invisible outer hull instead of a real room")
invalid["furniture"][0].update(cx=1.8, cz=1.8)
assert validate_plan(invalid)["furniture"]

# Overlaid duplicate strokes do not create duplicate walls or duplicate rooms.
before = len(extra["walls"])
duplicate = wall(1, 3, 5, 3)
assert len(duplicate["walls"]) == before
assert {r["id"] for r in duplicate["floor"]["regions"]} == identities

evaluate("var backup=JSON.stringify(plan); true")
error = engine.evaluate("Walls.add(plan,{x:2.2,z:0},{x:2.2,z:2},0.1)")
assert error.isError() and "门窗" in error.toString()
assert evaluate("JSON.stringify(plan)===backup"), "Rejected intersections mutated the source plan"

# Deleting a divider merges rooms: the merged room keeps the larger old record
# and the smaller room's binding is dropped with that room.
evaluate("plan=Document.emptyPlan(0.1); true")
# A retained room can already have the first ID in the timestamp/serial
# namespace. Hold the clock fixed to cover multiple rebuilds within one ms.
evaluate("var realDateNow=Date.now; Date.now=function(){return 1796209669678}; true")
wall(1, 1, 7, 1); wall(7, 1, 7, 5); wall(7, 5, 1, 5); wall(1, 5, 1, 1)
two = wall(5, 1, 5, 5)
evaluate("Date.now=realDateNow; true")
big, small = sorted(two["floor"]["regions"], key=lambda r: -area(r["outline"]))
study = {"account": "b" * 64, "homeId": "h1", "roomId": "r-study"}
evaluate(f"""plan.floor.regions.forEach(function(r) {{
    if (r.id === {json.dumps(big["id"])}) {{ r.name = '客厅'; r.roomBinding = {json.dumps(binding)} }}
    else {{ r.name = '书房'; r.roomBinding = {json.dumps(study)} }}
}}); true""")
divider = draft()["walls"][-1]
assert divider["x1"] == divider["x2"], divider
evaluate("plan.walls.pop(); Walls.rebuild(plan); true")
merged = validate_plan(draft())["floor"]["regions"]
assert len(merged) == 1
assert (merged[0]["id"], merged[0]["name"], merged[0].get("roomBinding")) == (big["id"], "客厅", binding), merged

# Removing a boundary re-derives rooms; an incomplete draft remains saveable.
evaluate("plan=Document.emptyPlan(0.1); true")
wall(0, 0, 4, 0); wall(4, 0, 4, 4); wall(4, 4, 0, 4); wall(0, 4, 0, 0)
evaluate("plan.walls.pop(); Walls.rebuild(plan); true")
assert draft()["floor"]["outline"] == [] and draft()["floor"]["regions"] == []
validate_plan(draft())

# Negative positions are rebased once and all objects remain aligned.
evaluate("plan=Document.emptyPlan(0.1); plan=Walls.add(plan,{x:-35,z:-2},{x:5,z:-2},0.1); Document.expand(plan); true")
negative = validate_plan(draft())
assert negative["floor"]["w"] == 45 and negative["floor"]["d"] == 12
assert negative["walls"][0]["x1"] == 0 and negative["walls"][0]["z1"] == 0
assert negative["walls"][0]["x2"] == 40
for bad in (False, "true", 1):
    invalid = json.loads(json.dumps(negative))
    invalid["floor"]["wallLayout"] = bad
    try:
        validate_plan(invalid)
    except FloorPlanError:
        pass
    else:
        raise AssertionError("An invalid open-wall marker was accepted")
assert old_id
print("WALL LAYOUT PASS: open drafts, endpoint snapping, room faces, door/window preservation, intersections, identities and expansion")
