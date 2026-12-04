.pragma library

// The first floor retains the original single-plan contract. Extra floors are
// independent plans, never renderer nodes stacked on top of that first floor.
function copy(value) { return JSON.parse(JSON.stringify(value)) }

function floorName(index) {
    var number = index + 1
    var digits = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九"]
    return (number < 10 ? digits[number]
            : (number < 20 ? "十" : digits[Math.floor(number / 10)] + "十")
              + digits[number % 10]) + "楼"
}

function emptyPlan(spacing) {
    return {wallHeight: 2.4, wallThickness: 0.08,
            gridSpacing: spacing || 0.1,
            floor: {w: 10, d: 10, color: "#d7deeb", outline: [], regions: []},
            walls: [], furniture: []}
}

function floors(plan) {
    var ground = copy(plan)
    delete ground.upperFloors
    return [{id: "ground", name: "一楼", plan: ground}].concat(
                copy(plan.upperFloors || []))
}

function assemble(levels, index, activePlan) {
    var result = copy(index === 0 ? activePlan : levels[0].plan)
    var upper = levels.slice(1).map(function(level, offset) {
        return {id: level.id, name: level.name,
                plan: copy(offset + 1 === index ? activePlan : level.plan)}
    })
    if (upper.length) result.upperFloors = upper
    return result
}

// Expand model bounds as users draw beyond the original viewport. Negative
// world positions are rebased together, keeping the storage schema compatible.
function expand(plan) {
    var points = (plan.floor.outline || []).slice()
    var wallPoints = []
    ;(plan.walls || []).forEach(w => { wallPoints.push({x:w.x1,z:w.z1},{x:w.x2,z:w.z2}) })
    var bounds = points.concat(wallPoints).map(p => ({x:p.x,z:p.z}))
    if (!bounds.length) return {x: 0, z: 0}
    var dx = -Math.min(0, Math.min.apply(null, bounds.map(p => p.x)))
    var dz = -Math.min(0, Math.min.apply(null, bounds.map(p => p.z)))
    function shift(p) { p.x += dx; p.z += dz }
    points.forEach(shift)
    ;(plan.floor.regions || []).forEach(r => r.outline.forEach(shift))
    ;(plan.walls || []).forEach(w => {
        w.x1 += dx; w.x2 += dx; w.z1 += dz; w.z2 += dz
    })
    ;(plan.furniture || []).forEach(f => {
        f.cx += dx; f.cz += dz
        if (f.placementOrigin) { f.placementOrigin.cx += dx; f.placementOrigin.cz += dz }
    })
    ;(plan.devices || []).forEach(d => { d.x += dx; d.z += dz })
    plan.floor.w = Math.max(plan.floor.w + dx, Math.max.apply(null, bounds.map(p => p.x + dx)))
    plan.floor.d = Math.max(plan.floor.d + dz, Math.max.apply(null, bounds.map(p => p.z + dz)))
    return {x: dx, z: dz}
}
