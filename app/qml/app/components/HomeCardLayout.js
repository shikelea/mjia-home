.pragma library

// Pure geometry: all sizes use the same cells and preserve reading order.
function span(size) {
    if (size === "wide") return {columns: 2, rows: 1}
    if (size === "tall") return {columns: 1, rows: 2}
    if (size === "large") return {columns: 2, rows: 2}
    return {columns: 1, rows: 1}
}

function pack(order, sizes, columns, cellWidth, cellHeight) {
    const positions = Object.create(null)
    // QML can evaluate before the window has usable dimensions. Invalid
    // columns make the placement loop impossible to exit.
    if (!Number.isInteger(columns) || columns < 1 || columns > 6
            || !Number.isFinite(cellWidth) || cellWidth <= 0
            || !Number.isFinite(cellHeight) || cellHeight <= 0)
        return {positions: positions, height: 0}
    const occupied = []
    let cursor = 0, rows = 0
    for (const did of order) {
        const extent = span(sizes[did])
        const w = Math.min(columns, extent.columns), h = extent.rows
        let row, column
        // A completely empty row always fits. Bound the search to it.
        for (; cursor <= rows * columns; ++cursor) {
            row = Math.floor(cursor / columns)
            column = cursor % columns
            let fits = column + w <= columns
            const mask = ((1 << w) - 1) << column
            for (let r = row; fits && r < row + h; ++r)
                fits = !((occupied[r] || 0) & mask)
            if (fits) {
                for (let r = row; r < row + h; ++r)
                    occupied[r] = (occupied[r] || 0) | mask
                break
            }
        }
        positions[did] = {x: column * cellWidth, y: row * cellHeight,
                          width: w * cellWidth, height: h * cellHeight}
        rows = Math.max(rows, row + h)
        cursor += w
    }
    return {positions: positions, height: rows * cellHeight}
}

function reorderAt(order, positions, moving, x, y) {
    const from = order.indexOf(moving)
    if (from < 0) return order.slice()
    let closest = from, distance = Infinity
    for (let i = 0; i < order.length; ++i) {
        const p = positions[order[i]]
        const dx = Math.max(p.x - x, 0, x - p.x - p.width)
        const dy = Math.max(p.y - y, 0, y - p.y - p.height)
        const next = dx * dx + dy * dy
        if (next < distance) { closest = i; distance = next }
    }
    const result = order.slice()
    result.splice(from, 1)
    result.splice(closest, 0, moving)
    return result
}
