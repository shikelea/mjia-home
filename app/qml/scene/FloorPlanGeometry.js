.pragma library

function cross2(ax, az, bx, bz) {
    return ax * bz - az * bx
}

function projectBoundaryPoint(polygon, x, z) {
    var best = null
    for (var index = 0; index < polygon.length; ++index) {
        var start = polygon[index]
        var end = polygon[(index + 1) % polygon.length]
        var dx = end.x - start.x
        var dz = end.z - start.z
        var length2 = dx * dx + dz * dz
        if (length2 < 0.000001)
            continue
        var along = Math.max(0, Math.min(1,
            ((x - start.x) * dx + (z - start.z) * dz) / length2))
        var point = {x: start.x + along * dx, z: start.z + along * dz}
        var distance = Math.hypot(x - point.x, z - point.z)
        if (!best || distance < best.distance)
            best = {edge: index, point: point, distance: distance}
    }
    return best
}

function chordStaysInside(polygon, start, end) {
    var dx = end.x - start.x
    var dz = end.z - start.z
    var length2 = dx * dx + dz * dz
    if (length2 < 0.0625)
        return false
    var parameters = [0, 1]
    for (var index = 0; index < polygon.length; ++index) {
        var edgeStart = polygon[index]
        var edgeEnd = polygon[(index + 1) % polygon.length]
        var edgeX = edgeEnd.x - edgeStart.x
        var edgeZ = edgeEnd.z - edgeStart.z
        var offsetX = edgeStart.x - start.x
        var offsetZ = edgeStart.z - start.z
        var denominator = cross2(dx, dz, edgeX, edgeZ)
        if (Math.abs(denominator) < 0.0000001) {
            if (Math.abs(cross2(offsetX, offsetZ, dx, dz)) < 0.0000001) {
                var first = (offsetX * dx + offsetZ * dz) / length2
                var second = first + (edgeX * dx + edgeZ * dz) / length2
                if (Math.max(Math.min(first, second), 0)
                        < Math.min(Math.max(first, second), 1) - 0.000001)
                    return false
            }
            continue
        }
        var along = cross2(offsetX, offsetZ, edgeX, edgeZ) / denominator
        var across = cross2(offsetX, offsetZ, dx, dz) / denominator
        if (along >= -0.000001 && along <= 1.000001
                && across >= -0.000001 && across <= 1.000001) {
            if (along > 0.000001 && along < 0.999999)
                parameters.push(along)
        }
    }
    parameters.sort(function(a, b) { return a - b })
    var unique = []
    for (var parameterIndex = 0; parameterIndex < parameters.length; ++parameterIndex) {
        var parameter = Math.max(0, Math.min(1, parameters[parameterIndex]))
        if (!unique.length || Math.abs(parameter - unique[unique.length - 1]) > 0.000001)
            unique.push(parameter)
    }
    if (unique.length !== 2)
        return false
    for (var interval = 0; interval < unique.length - 1; ++interval) {
        var middle = (unique[interval] + unique[interval + 1]) / 2
        if (!containsPoint(polygon, start.x + dx * middle, start.z + dz * middle))
            return false
    }
    return true
}

function boundaryPath(polygon, startHit, endHit) {
    var result = [{x: startHit.point.x, z: startHit.point.z}]
    var index = (startHit.edge + 1) % polygon.length
    var steps = 0
    while (index !== endHit.edge && steps < polygon.length) {
        var vertex = polygon[index]
        var previous = result[result.length - 1]
        if (Math.hypot(previous.x - vertex.x, previous.z - vertex.z) > 0.000001)
            result.push({x: vertex.x, z: vertex.z})
        index = (index + 1) % polygon.length
        ++steps
    }
    var end = endHit.point
    var last = result[result.length - 1]
    if (Math.hypot(last.x - end.x, last.z - end.z) > 0.000001)
        result.push({x: end.x, z: end.z})
    return result
}

function polygonArea(polygon) {
    var twiceArea = 0
    for (var index = 0; index < polygon.length; ++index) {
        var point = polygon[index]
        var next = polygon[(index + 1) % polygon.length]
        twiceArea += point.x * next.z - next.x * point.z
    }
    return Math.abs(twiceArea) * 0.5
}

function chordHitsFurniture(start, end, furniture) {
    var dx = end.x - start.x
    var dz = end.z - start.z
    for (var index = 0; index < furniture.length; ++index) {
        var item = furniture[index]
        var angle = (Number(item.rot) || 0) * Math.PI / 180
        var cosine = Math.cos(angle)
        var sine = Math.sin(angle)
        var offsetX = start.x - Number(item.cx)
        var offsetZ = start.z - Number(item.cz)
        var localStartX = cosine * offsetX - sine * offsetZ
        var localStartZ = sine * offsetX + cosine * offsetZ
        var localDx = cosine * dx - sine * dz
        var localDz = sine * dx + cosine * dz
        var minimumX = -Number(item.w) / 2 - 0.025
        var maximumX = Number(item.w) / 2 + 0.025
        var minimumZ = -Number(item.d) / 2 - 0.025
        var maximumZ = Number(item.d) / 2 + 0.025
        var first = 0
        var last = 1
        var coefficients = [-localDx, localDx, -localDz, localDz]
        var distances = [localStartX - minimumX, maximumX - localStartX,
                         localStartZ - minimumZ, maximumZ - localStartZ]
        var intersects = true
        for (var edge = 0; edge < coefficients.length; ++edge) {
            if (Math.abs(coefficients[edge]) < 0.0000001) {
                if (distances[edge] < 0) {
                    intersects = false
                    break
                }
                continue
            }
            var parameter = distances[edge] / coefficients[edge]
            if (coefficients[edge] < 0)
                first = Math.max(first, parameter)
            else
                last = Math.min(last, parameter)
            if (first > last) {
                intersects = false
                break
            }
        }
        if (intersects && last >= 0 && first <= 1)
            return true
    }
    return false
}

function collinearSegmentsOverlap(firstStart, firstEnd, secondStart, secondEnd) {
    var lineX = firstEnd.x - firstStart.x
    var lineZ = firstEnd.z - firstStart.z
    var length2 = lineX * lineX + lineZ * lineZ
    var length = Math.sqrt(length2)
    if (length < 0.000001
            || Math.abs(cross2(lineX, lineZ,
                               secondStart.x - firstStart.x,
                               secondStart.z - firstStart.z)) > 0.00001 * length
            || Math.abs(cross2(lineX, lineZ,
                               secondEnd.x - firstStart.x,
                               secondEnd.z - firstStart.z)) > 0.00001 * length)
        return false
    var firstAlong = lineParameter(secondStart, firstStart, lineX, lineZ, length2)
    var secondAlong = lineParameter(secondEnd, firstStart, lineX, lineZ, length2)
    return Math.min(1, Math.max(firstAlong, secondAlong))
            - Math.max(0, Math.min(firstAlong, secondAlong)) > 0.000001
}

function chordConflictsWithWalls(start, end, walls) {
    for (var index = 0; index < walls.length; ++index) {
        var wall = walls[index]
        var wallStart = {x: Number(wall.x1), z: Number(wall.z1)}
        var wallEnd = {x: Number(wall.x2), z: Number(wall.z2)}
        if (segmentsProperlyIntersect(start, end, wallStart, wallEnd)
                || collinearSegmentsOverlap(start, end, wallStart, wallEnd))
            return true
    }
    return false
}

function dividerConflict(plan, start, end) {
    if (chordConflictsWithWalls(start, end, plan.walls || []))
        return "wall"
    if (chordHitsFurniture(start, end, plan.furniture || []))
        return "furniture"
    return ""
}

function splitRegionWithChord(plan, start, end) {
    var regions = plan.floor.regions || []
    for (var regionIndex = 0; regionIndex < regions.length; ++regionIndex) {
        var region = regions[regionIndex]
        var polygon = region.outline || []
        if (polygon.length < 3)
            continue
        var startHit = projectBoundaryPoint(polygon, start.x, start.z)
        var endHit = projectBoundaryPoint(polygon, end.x, end.z)
        if (!startHit || !endHit || startHit.distance > 0.18 || endHit.distance > 0.18)
            continue
        if (Math.hypot(startHit.point.x - endHit.point.x,
                       startHit.point.z - endHit.point.z) < 0.25
                || !chordStaysInside(polygon, startHit.point, endHit.point))
            continue
        var conflict = dividerConflict(plan, startHit.point, endHit.point)
        if (conflict)
            return {blocked: conflict}
        var firstSide = boundaryPath(polygon, startHit, endHit)
        var secondSide = boundaryPath(polygon, endHit, startHit)
        var firstArea = polygonArea(firstSide)
        var secondArea = polygonArea(secondSide)
        if (firstSide.length < 3 || secondSide.length < 3
                || firstArea < 0.16 || secondArea < 0.16)
            continue
        var addedOutline
        if (firstArea >= secondArea) {
            region.outline = firstSide
            addedOutline = secondSide
        } else {
            region.outline = secondSide
            addedOutline = firstSide
        }
        regions.push({name: "新房间", color: region.color || plan.floor.color,
                      outline: addedOutline})
        return {start: startHit.point, end: endHit.point, regionIndex: regionIndex,
                newRegionIndex: regions.length - 1}
    }
    return null
}

function pointOnSegment(point, start, end) {
    var dx = end.x - start.x
    var dz = end.z - start.z
    var length2 = dx * dx + dz * dz
    if (length2 < 0.000000001)
        return Math.hypot(point.x - start.x, point.z - start.z) < 0.000001
    var along = ((point.x - start.x) * dx + (point.z - start.z) * dz) / length2
    if (along < -0.000001 || along > 1.000001)
        return false
    return Math.hypot(point.x - (start.x + along * dx),
                      point.z - (start.z + along * dz)) < 0.000001
}

function isOnRingBoundary(point, polygon) {
    for (var index = 0; index < polygon.length; ++index) {
        if (pointOnSegment(point, polygon[index], polygon[(index + 1) % polygon.length]))
            return true
    }
    return false
}

function findVertex(polygon, x, z, tolerance) {
    var nearest = -1
    var distance = tolerance
    for (var index = 0; index < polygon.length; ++index) {
        var candidate = Math.hypot(x - polygon[index].x, z - polygon[index].z)
        if (candidate <= distance) {
            nearest = index
            distance = candidate
        }
    }
    return nearest
}

function replaceMatchingPoint(polygon, origin, target) {
    for (var index = 0; index < polygon.length; ++index) {
        var point = polygon[index]
        if (Math.abs(point.x - origin.x) < 0.000001
                && Math.abs(point.z - origin.z) < 0.000001) {
            point.x = target.x
            point.z = target.z
        }
    }
}

function replaceWallEndpoints(walls, origin, target) {
    for (var index = 0; index < walls.length; ++index) {
        var wall = walls[index]
        if (Math.abs(wall.x1 - origin.x) < 0.000001
                && Math.abs(wall.z1 - origin.z) < 0.000001) {
            wall.x1 = target.x
            wall.z1 = target.z
        }
        if (Math.abs(wall.x2 - origin.x) < 0.000001
                && Math.abs(wall.z2 - origin.z) < 0.000001) {
            wall.x2 = target.x
            wall.z2 = target.z
        }
    }
}

function movedCornerPoint(point, previous, origin, next, target) {
    if (Math.hypot(point.x - origin.x, point.z - origin.z) < 0.000001)
        return target
    var edges = [
        {start: previous, end: origin, newStart: previous, newEnd: target},
        {start: origin, end: next, newStart: target, newEnd: next},
    ]
    for (var index = 0; index < edges.length; ++index) {
        var edge = edges[index]
        if (!pointOnSegment(point, edge.start, edge.end))
            continue
        var dx = edge.end.x - edge.start.x
        var dz = edge.end.z - edge.start.z
        var length2 = dx * dx + dz * dz
        var along = length2 > 0
                ? ((point.x - edge.start.x) * dx + (point.z - edge.start.z) * dz) / length2
                : 0
        return {x: edge.newStart.x + (edge.newEnd.x - edge.newStart.x) * along,
                z: edge.newStart.z + (edge.newEnd.z - edge.newStart.z) * along}
    }
    return null
}

function moveCornerAlongBoundary(points, previous, origin, next, target) {
    for (var index = 0; index < points.length; ++index) {
        var point = points[index]
        var moved = movedCornerPoint(point, previous, origin, next, target)
        if (moved) {
            point.x = moved.x
            point.z = moved.z
        }
    }
}

function moveWallEndpointsAlongBoundary(walls, previous, origin, next, target) {
    for (var index = 0; index < walls.length; ++index) {
        var wall = walls[index]
        var first = movedCornerPoint({x: wall.x1, z: wall.z1},
                                     previous, origin, next, target)
        var second = movedCornerPoint({x: wall.x2, z: wall.z2},
                                      previous, origin, next, target)
        if (first) {
            wall.x1 = first.x
            wall.z1 = first.z
        }
        if (second) {
            wall.x2 = second.x
            wall.z2 = second.z
        }
    }
}

function moveVertex(plan, scope, regionIndex, vertexIndex, target) {
    var floor = plan.floor
    var outline = floor.outline || []
    var regions = floor.regions || []
    var source
    if (scope === "outline") {
        source = outline
    } else if (scope === "region" && regionIndex >= 0 && regionIndex < regions.length) {
        source = regions[regionIndex].outline || []
    } else {
        return null
    }
    if (vertexIndex < 0 || vertexIndex >= source.length
            || (scope !== "outline" && (target.x < 0 || target.x > floor.w
                || target.z < 0 || target.z > floor.d)))
        return null
    var sourcePoint = source[vertexIndex]
    var origin = {x: sourcePoint.x, z: sourcePoint.z}
    if (Math.hypot(origin.x - target.x, origin.z - target.z) < 0.000001)
        return null
    if (scope === "region" && isOnRingBoundary(origin, outline))
        return null

    if (scope === "outline") {
        for (var regionIndex = 0; regionIndex < regions.length; ++regionIndex) {
            var regionOutline = regions[regionIndex].outline || []
            for (var regionEdge = 0; regionEdge < regionOutline.length; ++regionEdge) {
                if (strictPointOnSegment(origin, regionOutline[regionEdge],
                                         regionOutline[(regionEdge + 1) % regionOutline.length]))
                    return null
            }
        }
        var perimeterWalls = plan.walls || []
        for (var perimeterWallIndex = 0;
             perimeterWallIndex < perimeterWalls.length; ++perimeterWallIndex) {
            var perimeterWall = perimeterWalls[perimeterWallIndex]
            if (strictPointOnSegment(origin,
                                     {x: perimeterWall.x1, z: perimeterWall.z1},
                                     {x: perimeterWall.x2, z: perimeterWall.z2}))
                return null
        }
        var previousPoint = outline[(vertexIndex + outline.length - 1) % outline.length]
        var nextPoint = outline[(vertexIndex + 1) % outline.length]
        var previous = {x: previousPoint.x, z: previousPoint.z}
        var nextVertex = {x: nextPoint.x, z: nextPoint.z}
        moveCornerAlongBoundary(outline, previous, origin, nextVertex, target)
        for (var region = 0; region < regions.length; ++region)
            moveCornerAlongBoundary(regions[region].outline || [], previous,
                                    origin, nextVertex, target)
        moveWallEndpointsAlongBoundary(plan.walls || [], previous, origin,
                                       nextVertex, target)
    } else {
        for (var neighborIndex = 0; neighborIndex < regions.length; ++neighborIndex) {
            if (neighborIndex === regionIndex)
                continue
            var neighborOutline = regions[neighborIndex].outline || []
            for (var neighborEdge = 0; neighborEdge < neighborOutline.length; ++neighborEdge) {
                if (strictPointOnSegment(origin, neighborOutline[neighborEdge],
                                         neighborOutline[(neighborEdge + 1) % neighborOutline.length]))
                    return null
            }
        }
        var regionWalls = plan.walls || []
        for (var regionWallIndex = 0; regionWallIndex < regionWalls.length; ++regionWallIndex) {
            var regionWall = regionWalls[regionWallIndex]
            if (strictPointOnSegment(origin,
                                     {x: regionWall.x1, z: regionWall.z1},
                                     {x: regionWall.x2, z: regionWall.z2}))
                return null
        }
        for (var sharedRegion = 0; sharedRegion < regions.length; ++sharedRegion)
            replaceMatchingPoint(regions[sharedRegion].outline || [], origin, target)
    }
    if (scope === "region")
        replaceWallEndpoints(plan.walls || [], origin, target)
    return plan
}

function vertexMoveBlockReason(plan, regionIndex, vertexIndex) {
    var regions = plan.floor.regions || []
    if (regionIndex < 0 || regionIndex >= regions.length)
        return ""
    var outline = regions[regionIndex].outline || []
    if (vertexIndex < 0 || vertexIndex >= outline.length)
        return ""
    var origin = outline[vertexIndex]
    for (var neighborIndex = 0; neighborIndex < regions.length; ++neighborIndex) {
        if (neighborIndex === regionIndex)
            continue
        var neighborOutline = regions[neighborIndex].outline || []
        for (var neighborEdge = 0; neighborEdge < neighborOutline.length; ++neighborEdge) {
            if (strictPointOnSegment(origin, neighborOutline[neighborEdge],
                                     neighborOutline[(neighborEdge + 1) % neighborOutline.length]))
                return "shared-edge"
        }
    }
    var walls = plan.walls || []
    for (var wallIndex = 0; wallIndex < walls.length; ++wallIndex) {
        var wall = walls[wallIndex]
        if (strictPointOnSegment(origin, {x: wall.x1, z: wall.z1},
                                 {x: wall.x2, z: wall.z2}))
            return "wall-segment"
    }
    return ""
}

function samePoint(first, second) {
    return Math.abs(first.x - second.x) < 0.000001
            && Math.abs(first.z - second.z) < 0.000001
}

function strictPointOnSegment(point, start, end) {
    return !samePoint(point, start) && !samePoint(point, end)
            && pointOnSegment(point, start, end)
}

function lineParameter(point, start, lineX, lineZ, length2) {
    return ((point.x - start.x) * lineX + (point.z - start.z) * lineZ) / length2
}

function mergedWallCoverage(polygon, start, end) {
    var lineX = end.x - start.x
    var lineZ = end.z - start.z
    var length2 = lineX * lineX + lineZ * lineZ
    var length = Math.sqrt(length2)
    var intervals = []
    for (var index = 0; index < polygon.length; ++index) {
        var first = polygon[index]
        var second = polygon[(index + 1) % polygon.length]
        var firstCross = cross2(lineX, lineZ, first.x - start.x, first.z - start.z)
        var secondCross = cross2(lineX, lineZ, second.x - start.x, second.z - start.z)
        if (Math.abs(firstCross) <= 0.00001 * length
                && Math.abs(secondCross) <= 0.00001 * length) {
            var firstAlong = lineParameter(first, start, lineX, lineZ, length2)
            var secondAlong = lineParameter(second, start, lineX, lineZ, length2)
            var overlapStart = Math.max(0, Math.min(firstAlong, secondAlong))
            var overlapEnd = Math.min(1, Math.max(firstAlong, secondAlong))
            if (overlapEnd - overlapStart > 0.000001)
                intervals.push([overlapStart, overlapEnd])
        } else if (strictPointOnSegment(first, start, end)
                   || strictPointOnSegment(second, start, end)
                   || segmentsProperlyIntersect(start, end, first, second)) {
            return null
        }
    }
    intervals.sort(function(first, second) { return first[0] - second[0] })
    var merged = []
    for (var intervalIndex = 0; intervalIndex < intervals.length; ++intervalIndex) {
        var interval = intervals[intervalIndex]
        var last = merged.length ? merged[merged.length - 1] : null
        if (!last || interval[0] > last[1] + 0.000001)
            merged.push([interval[0], interval[1]])
        else
            last[1] = Math.max(last[1], interval[1])
    }
    return merged
}

function outlineEdgesContaining(point, outline) {
    var matches = []
    for (var index = 0; index < outline.length; ++index) {
        if (pointOnSegment(point, outline[index], outline[(index + 1) % outline.length]))
            matches.push(index)
    }
    return matches
}

function staysOnMatchingOutlineEdge(origin, target, outline) {
    var sourceEdges = outlineEdgesContaining(origin, outline)
    if (!sourceEdges.length)
        return true
    for (var index = 0; index < sourceEdges.length; ++index) {
        var edge = sourceEdges[index]
        if (pointOnSegment(target, outline[edge], outline[(edge + 1) % outline.length]))
            return true
    }
    return false
}

function segmentsProperlyIntersect(firstStart, firstEnd, secondStart, secondEnd) {
    var firstX = firstEnd.x - firstStart.x
    var firstZ = firstEnd.z - firstStart.z
    var secondX = secondEnd.x - secondStart.x
    var secondZ = secondEnd.z - secondStart.z
    var firstSideStart = cross2(firstX, firstZ,
                                secondStart.x - firstStart.x,
                                secondStart.z - firstStart.z)
    var firstSideEnd = cross2(firstX, firstZ,
                              secondEnd.x - firstStart.x,
                              secondEnd.z - firstStart.z)
    var secondSideStart = cross2(secondX, secondZ,
                                 firstStart.x - secondStart.x,
                                 firstStart.z - secondStart.z)
    var secondSideEnd = cross2(secondX, secondZ,
                               firstEnd.x - secondStart.x,
                               firstEnd.z - secondStart.z)
    return ((firstSideStart < -0.000001 && firstSideEnd > 0.000001)
            || (firstSideStart > 0.000001 && firstSideEnd < -0.000001))
            && ((secondSideStart < -0.000001 && secondSideEnd > 0.000001)
                || (secondSideStart > 0.000001 && secondSideEnd < -0.000001))
}

function sharedWallInfo(plan, wallIndex) {
    var walls = plan.walls || []
    var regions = plan.floor.regions || []
    if (wallIndex < 0 || wallIndex >= walls.length)
        return null
    var wall = walls[wallIndex]
    if (wall.kind === "exterior")
        return null
    var start = {x: Number(wall.x1), z: Number(wall.z1)}
    var end = {x: Number(wall.x2), z: Number(wall.z2)}
    if (Math.hypot(end.x - start.x, end.z - start.z) < 0.000001)
        return null

    var matches = []
    for (var regionIndex = 0; regionIndex < regions.length; ++regionIndex) {
        var polygon = regions[regionIndex].outline || []
        var coverage = mergedWallCoverage(polygon, start, end)
        if (!coverage)
            return null
        if (coverage.length === 1 && coverage[0][0] <= 0.000001
                && coverage[0][1] >= 0.999999) {
            matches.push({region: regionIndex})
        } else if (coverage.length) {
            // Partial room overlap or multiple separated boundary segments
            // indicate a junction or an ambiguous wall/room relationship.
            return null
        } else {
            for (var pointIndex = 0; pointIndex < polygon.length; ++pointIndex) {
                var boundaryStart = polygon[pointIndex]
                var boundaryEnd = polygon[(pointIndex + 1) % polygon.length]
                if (pointOnSegment(boundaryStart, start, end)
                        || pointOnSegment(start, boundaryStart, boundaryEnd)
                        || pointOnSegment(end, boundaryStart, boundaryEnd)
                        || segmentsProperlyIntersect(start, end,
                                                     boundaryStart, boundaryEnd))
                    return null
            }
        }
    }
    if (matches.length !== 2)
        return null

    for (var otherWallIndex = 0; otherWallIndex < walls.length; ++otherWallIndex) {
        if (otherWallIndex === wallIndex)
            continue
        var other = walls[otherWallIndex]
        var otherStart = {x: Number(other.x1), z: Number(other.z1)}
        var otherEnd = {x: Number(other.x2), z: Number(other.z2)}
        if (strictPointOnSegment(otherStart, start, end)
                || strictPointOnSegment(otherEnd, start, end))
            return null
        if (other.kind === "exterior"
                && (samePoint(otherStart, start) || samePoint(otherStart, end)
                    || samePoint(otherEnd, start) || samePoint(otherEnd, end)))
            return null
        var otherLength = Math.hypot(otherEnd.x - otherStart.x, otherEnd.z - otherStart.z)
        if (otherLength < 0.000001)
            continue
        var edgeX = end.x - start.x
        var edgeZ = end.z - start.z
        var otherX = otherEnd.x - otherStart.x
        var otherZ = otherEnd.z - otherStart.z
        if (Math.abs(cross2(edgeX, edgeZ, otherX, otherZ)) < 0.000001
                && Math.abs(cross2(otherStart.x - start.x,
                                   otherStart.z - start.z, edgeX, edgeZ)) < 0.000001) {
            var edgeLength2 = edgeX * edgeX + edgeZ * edgeZ
            var firstAlong = ((otherStart.x - start.x) * edgeX
                              + (otherStart.z - start.z) * edgeZ) / edgeLength2
            var secondAlong = ((otherEnd.x - start.x) * edgeX
                               + (otherEnd.z - start.z) * edgeZ) / edgeLength2
            var overlap = Math.min(1, Math.max(firstAlong, secondAlong))
                    - Math.max(0, Math.min(firstAlong, secondAlong))
            if (overlap > 0.000001)
                return null
        }

        if (segmentsProperlyIntersect(start, end, otherStart, otherEnd))
            return null
    }
    return {wall: wallIndex, start: start, end: end, matches: matches}
}

function isSharedWallEditable(plan, wallIndex) {
    return sharedWallInfo(plan, wallIndex) !== null
}

function findSharedWallAt(plan, x, z, tolerance) {
    var best = null
    var walls = plan.walls || []
    for (var index = 0; index < walls.length; ++index) {
        var info = sharedWallInfo(plan, index)
        if (!info)
            continue
        var hit = projectBoundaryPoint([info.start, info.end], x, z)
        if (hit && hit.distance <= tolerance && (!best || hit.distance < best.distance)) {
            best = {wall: index, distance: hit.distance}
        }
    }
    return best
}

function moveSharedWall(plan, wallIndex, dx, dz) {
    var info = sharedWallInfo(plan, wallIndex)
    if (!info)
        return null
    dx = Number(dx)
    dz = Number(dz)
    var floor = plan.floor
    var targetStart = {x: info.start.x + dx, z: info.start.z + dz}
    var targetEnd = {x: info.end.x + dx, z: info.end.z + dz}
    if (targetStart.x < 0 || targetStart.x > floor.w
            || targetEnd.x < 0 || targetEnd.x > floor.w
            || targetStart.z < 0 || targetStart.z > floor.d
            || targetEnd.z < 0 || targetEnd.z > floor.d)
        return null

    var outerOutline = floor.outline || []
    if (!staysOnMatchingOutlineEdge(info.start, targetStart, outerOutline)
            || !staysOnMatchingOutlineEdge(info.end, targetEnd, outerOutline))
        return null

    for (var matchIndex = 0; matchIndex < info.matches.length; ++matchIndex) {
        var match = info.matches[matchIndex]
        var region = floor.regions[match.region]
        var polygon = region.outline
        var inserted = []
        for (var edgeIndex = 0; edgeIndex < polygon.length; ++edgeIndex) {
            var edgeStart = polygon[edgeIndex]
            var edgeEnd = polygon[(edgeIndex + 1) % polygon.length]
            for (var candidateIndex = 0; candidateIndex < 2; ++candidateIndex) {
                var candidate = candidateIndex === 0 ? info.start : info.end
                if (strictPointOnSegment(candidate, edgeStart, edgeEnd)
                        && Math.abs(cross2(edgeEnd.x - edgeStart.x,
                                           edgeEnd.z - edgeStart.z,
                                           candidate.x - edgeStart.x,
                                           candidate.z - edgeStart.z)) < 0.00001)
                    inserted.push(candidate)
            }
        }
        if (inserted.length) {
            var expanded = []
            for (var vertexIndex = 0; vertexIndex < polygon.length; ++vertexIndex) {
                var current = polygon[vertexIndex]
                var next = polygon[(vertexIndex + 1) % polygon.length]
                expanded.push({x: current.x, z: current.z})
                var pointsOnEdge = []
                for (var insertIndex = 0; insertIndex < inserted.length; ++insertIndex) {
                    if (strictPointOnSegment(inserted[insertIndex], current, next))
                        pointsOnEdge.push(inserted[insertIndex])
                }
                var edgeLength2 = Math.pow(next.x - current.x, 2)
                        + Math.pow(next.z - current.z, 2)
                pointsOnEdge.sort(function(first, second) {
                    return lineParameter(first, current, next.x - current.x,
                                         next.z - current.z, edgeLength2)
                            - lineParameter(second, current, next.x - current.x,
                                            next.z - current.z, edgeLength2)
                })
                for (var pointOnEdge = 0; pointOnEdge < pointsOnEdge.length; ++pointOnEdge)
                    expanded.push({x: pointsOnEdge[pointOnEdge].x,
                                   z: pointsOnEdge[pointOnEdge].z})
            }
            region.outline = expanded
            polygon = region.outline
        }
        for (var endpointIndex = 0; endpointIndex < polygon.length; ++endpointIndex) {
            var point = polygon[endpointIndex]
            if (pointOnSegment(point, info.start, info.end)) {
                var origin = {x: point.x, z: point.z}
                var target = {x: point.x + dx, z: point.z + dz}
                if (!staysOnMatchingOutlineEdge(origin, target, outerOutline))
                    return null
                point.x += dx
                point.z += dz
            }
        }
    }

    var walls = plan.walls || []
    for (var otherWallIndex = 0; otherWallIndex < walls.length; ++otherWallIndex) {
        var wall = walls[otherWallIndex]
        if (otherWallIndex === wallIndex) {
            wall.x1 += dx
            wall.z1 += dz
            wall.x2 += dx
            wall.z2 += dz
            continue
        }
        if (samePoint({x: wall.x1, z: wall.z1}, info.start)
                || samePoint({x: wall.x1, z: wall.z1}, info.end)) {
            wall.x1 += dx
            wall.z1 += dz
        }
        if (samePoint({x: wall.x2, z: wall.z2}, info.start)
                || samePoint({x: wall.x2, z: wall.z2}, info.end)) {
            wall.x2 += dx
            wall.z2 += dz
        }
    }
    return plan
}

function containsPoint(polygon, x, z) {
    var inside = false
    for (var i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
        var a = polygon[i], b = polygon[j]
        if ((a.z > z) !== (b.z > z)
                && x < (b.x - a.x) * (z - a.z) / ((b.z - a.z) || 0.00001) + a.x)
            inside = !inside
    }
    return inside
}

function pointInOrOnRing(point, polygon) {
    if (isOnRingBoundary(point, polygon))
        return true
    return containsPoint(polygon, point.x, point.z)
}

function pointStrictlyInsideRotatedRectangle(point, item) {
    var angle = (Number(item.rot) || 0) * Math.PI / 180
    var offsetX = point.x - Number(item.cx)
    var offsetZ = point.z - Number(item.cz)
    var localX = Math.cos(angle) * offsetX - Math.sin(angle) * offsetZ
    var localZ = Math.sin(angle) * offsetX + Math.cos(angle) * offsetZ
    return Math.abs(localX) < Number(item.w) / 2 - 0.000001
            && Math.abs(localZ) < Number(item.d) / 2 - 0.000001
}

function segmentInsideOrOnRing(start, end, polygon) {
    var dx = end.x - start.x
    var dz = end.z - start.z
    var length2 = dx * dx + dz * dz
    var cuts = [0, 1]
    for (var index = 0; index < polygon.length; ++index) {
        var edgeStart = polygon[index]
        var edgeEnd = polygon[(index + 1) % polygon.length]
        var edgeX = edgeEnd.x - edgeStart.x
        var edgeZ = edgeEnd.z - edgeStart.z
        var offsetX = edgeStart.x - start.x
        var offsetZ = edgeStart.z - start.z
        var denominator = cross2(dx, dz, edgeX, edgeZ)
        if (Math.abs(denominator) > 0.0000001) {
            var along = cross2(offsetX, offsetZ, edgeX, edgeZ) / denominator
            var across = cross2(offsetX, offsetZ, dx, dz) / denominator
            if (along >= -0.000001 && along <= 1.000001
                    && across >= -0.000001 && across <= 1.000001)
                cuts.push(Math.max(0, Math.min(1, along)))
        } else if (Math.abs(cross2(offsetX, offsetZ, dx, dz)) < 0.0000001) {
            for (var endpoint = 0; endpoint < 2; ++endpoint) {
                var point = endpoint === 0 ? edgeStart : edgeEnd
                var parameter = length2 > 0
                        ? ((point.x - start.x) * dx + (point.z - start.z) * dz) / length2
                        : 0
                if (parameter >= -0.000001 && parameter <= 1.000001)
                    cuts.push(Math.max(0, Math.min(1, parameter)))
            }
        }
    }
    cuts.sort(function(first, second) { return first - second })
    for (var cutIndex = 0; cutIndex < cuts.length - 1; ++cutIndex) {
        if (cuts[cutIndex + 1] - cuts[cutIndex] < 0.000001)
            continue
        var middle = (cuts[cutIndex] + cuts[cutIndex + 1]) / 2
        if (!pointInOrOnRing({x: start.x + dx * middle,
                              z: start.z + dz * middle}, polygon))
            return false
    }
    return pointInOrOnRing(start, polygon) && pointInOrOnRing(end, polygon)
}

function furnitureFootprintInside(item, polygon) {
    if (!item || !polygon || polygon.length < 3)
        return false
    var angle = (Number(item.rot) || 0) * Math.PI / 180
    var halfWidth = Number(item.w) / 2
    var halfDepth = Number(item.d) / 2
    var corners = []
    var localCorners = [[-halfWidth, -halfDepth], [halfWidth, -halfDepth],
                        [halfWidth, halfDepth], [-halfWidth, halfDepth]]
    for (var cornerIndex = 0; cornerIndex < localCorners.length; ++cornerIndex) {
        var local = localCorners[cornerIndex]
        corners.push({x: Number(item.cx) + Math.cos(angle) * local[0]
                       + Math.sin(angle) * local[1],
                      z: Number(item.cz) - Math.sin(angle) * local[0]
                       + Math.cos(angle) * local[1]})
    }
    for (var edge = 0; edge < corners.length; ++edge) {
        if (!segmentInsideOrOnRing(corners[edge], corners[(edge + 1) % corners.length],
                                   polygon))
            return false
    }
    for (var pointIndex = 0; pointIndex < polygon.length; ++pointIndex) {
        if (pointStrictlyInsideRotatedRectangle(polygon[pointIndex], item))
            return false
    }
    return true
}

function segmentIntersectsExpandedFurniture(start, end, item, margin) {
    // Mirrors floor_plan_store._segment_crosses_rotated_rectangle, including
    // its 1e-9 tolerance: a wall face exactly touching the footprint counts as
    // a collision on both sides, so the editor and the store always agree.
    var epsilon = 0.000000001
    var angle = (Number(item.rot) || 0) * Math.PI / 180
    var cosine = Math.cos(angle)
    var sine = Math.sin(angle)
    function toLocal(point) {
        var offsetX = point.x - Number(item.cx)
        var offsetZ = point.z - Number(item.cz)
        return {x: cosine * offsetX - sine * offsetZ,
                z: sine * offsetX + cosine * offsetZ}
    }
    var localStart = toLocal(start)
    var localEnd = toLocal(end)
    var dx = localEnd.x - localStart.x
    var dz = localEnd.z - localStart.z
    var halfWidth = Number(item.w) / 2 + margin
    var halfDepth = Number(item.d) / 2 + margin
    var first = 0
    var last = 1
    var axes = [
        {origin: localStart.x, delta: dx, minimum: -halfWidth, maximum: halfWidth},
        {origin: localStart.z, delta: dz, minimum: -halfDepth, maximum: halfDepth},
    ]
    for (var axis = 0; axis < axes.length; ++axis) {
        var slab = axes[axis]
        if (Math.abs(slab.delta) <= epsilon) {
            if (slab.origin < slab.minimum - epsilon || slab.origin > slab.maximum + epsilon)
                return false
            continue
        }
        var enter = (slab.minimum - slab.origin) / slab.delta
        var leave = (slab.maximum - slab.origin) / slab.delta
        first = Math.max(first, Math.min(enter, leave))
        last = Math.min(last, Math.max(enter, leave))
        if (last - first <= epsilon)
            return false
    }
    return last - first > epsilon
}

function furnitureClearOfWalls(item, walls, defaultWallThickness) {
    var entries = walls || []
    for (var index = 0; index < entries.length; ++index) {
        var wall = entries[index]
        var thickness = Number(wall.thickness)
        if (!isFinite(thickness) || thickness <= 0)
            thickness = Number(defaultWallThickness) || 0
        if (segmentIntersectsExpandedFurniture(
                    {x: Number(wall.x1), z: Number(wall.z1)},
                    {x: Number(wall.x2), z: Number(wall.z2)},
                    item, thickness / 2))
            return false
    }
    return true
}
