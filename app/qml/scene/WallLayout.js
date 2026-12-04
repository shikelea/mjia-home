.pragma library

// Pure planar wall graph. Open strokes are valid drafts; bounded graph faces
// become rooms only after a loop closes. No UI, account or persistence access.
function copy(value) { return JSON.parse(JSON.stringify(value)) }
function key(p) { return Number(p.x).toFixed(5) + "," + Number(p.z).toFixed(5) }
function cross(a, b) { return a.x * b.z - a.z * b.x }
function vector(a, b) { return {x: b.x - a.x, z: b.z - a.z} }
function at(a, b, t) { return {x: a.x + (b.x-a.x)*t, z: a.z + (b.z-a.z)*t} }
function projection(p, a, b) {
    var d = vector(a, b), length2 = d.x*d.x + d.z*d.z
    return length2 ? ((p.x-a.x)*d.x + (p.z-a.z)*d.z)/length2 : 0
}
function snap(point, walls, tolerance) {
    var result = point, distance = tolerance
    for (var w of walls) {
        var a = {x:w.x1,z:w.z1}, b = {x:w.x2,z:w.z2}
        for (var p of [a,b]) {
            var d = Math.hypot(p.x-point.x,p.z-point.z)
            if (d <= distance) { result = p; distance = d }
        }
    }
    if (result !== point) return copy(result)
    for (var wall of walls) {
        var start = {x:wall.x1,z:wall.z1}, end = {x:wall.x2,z:wall.z2}
        var t = Math.max(0,Math.min(1,projection(point,start,end)))
        var foot = at(start,end,t), gap = Math.hypot(foot.x-point.x,foot.z-point.z)
        if (gap <= distance) { result = foot; distance = gap }
    }
    return copy(result)
}

function splitIntersections(walls) {
    var cuts = walls.map(function() { return [0,1] })
    for (var i=0; i<walls.length; ++i) {
        var a = {x:walls[i].x1,z:walls[i].z1}, b = {x:walls[i].x2,z:walls[i].z2}
        var r = vector(a,b)
        for (var j=i+1; j<walls.length; ++j) {
            var c = {x:walls[j].x1,z:walls[j].z1}, d = {x:walls[j].x2,z:walls[j].z2}
            var s = vector(c,d), den = cross(r,s), delta = vector(a,c)
            if (Math.abs(den) > 1e-8) {
                var t = cross(delta,s)/den, u = cross(delta,r)/den
                if (t >= -1e-6 && t <= 1+1e-6 && u >= -1e-6 && u <= 1+1e-6) {
                    cuts[i].push(Math.max(0,Math.min(1,t)))
                    cuts[j].push(Math.max(0,Math.min(1,u)))
                }
            } else if (Math.abs(cross(delta,r)) < 1e-7) {
                for (var p of [c,d]) { var v = projection(p,a,b); if (v>0 && v<1) cuts[i].push(v) }
                for (var q of [a,b]) { var v2 = projection(q,c,d); if (v2>0 && v2<1) cuts[j].push(v2) }
            }
        }
    }
    var result = [], seen = {}
    for (var wi=0; wi<walls.length; ++wi) {
        var source = walls[wi], stops = cuts[wi].sort(function(x,y){return x-y})
        var start = {x:source.x1,z:source.z1}, end = {x:source.x2,z:source.z2}
        var length = Math.hypot(end.x-start.x,end.z-start.z), first = true
        for (var si=1; si<stops.length; ++si) {
            var lo = stops[si-1], hi = stops[si]
            if ((hi-lo)*length < 0.02) continue
            var p1 = at(start,end,lo), p2 = at(start,end,hi)
            var edge = [key(p1),key(p2)].sort().join("|")
            if (seen[edge]) continue
            seen[edge] = true
            var part = copy(source)
            part.x1=p1.x; part.z1=p1.z; part.x2=p2.x; part.z2=p2.z
            if (!first) delete part.id
            first = false
            part.openings = []
            for (var opening of source.openings || []) {
                var left = opening.at-opening.w/length/2, right = opening.at+opening.w/length/2
                if (right <= lo+1e-6 || left >= hi-1e-6) continue
                if (left < lo-1e-6 || right > hi+1e-6)
                    throw new Error("墙体交点穿过门窗，请移动门窗或调整墙线")
                var op = copy(opening); op.at=(opening.at-lo)/(hi-lo); part.openings.push(op)
            }
            result.push(part)
        }
    }
    return result
}

function area(ring) {
    var sum=0
    for(var i=0;i<ring.length;++i) { var a=ring[i],b=ring[(i+1)%ring.length]; sum+=a.x*b.z-b.x*a.z }
    return sum/2
}
function ringKey(ring) {
    // Extra T junctions along a straight edge do not change the room itself.
    return ring.filter(function(p,i) {
        var prev=ring[(i+ring.length-1)%ring.length], next=ring[(i+1)%ring.length]
        return Math.abs(cross(vector(prev,p),vector(p,next)))>1e-7
    }).map(key).sort().join("|")
}
function inside(ring, p) {
    var hit=false
    for(var i=0,j=ring.length-1;i<ring.length;j=i++) {
        var a=ring[i], b=ring[j]
        if((a.z>p.z)!==(b.z>p.z) && p.x<(b.x-a.x)*(p.z-a.z)/(b.z-a.z)+a.x) hit=!hit
    }
    return hit
}
function interiorPoint(ring) {
    // Middle of the widest span on a scanline through the tallest vertex band:
    // strictly inside L/U shaped rooms too, where the centroid may fall outside.
    var levels=ring.map(function(p){return p.z}).sort(function(a,b){return a-b})
    var z=null, gap=1e-6
    for(var i=1;i<levels.length;++i) if(levels[i]-levels[i-1]>gap) {
        gap=levels[i]-levels[i-1]; z=(levels[i]+levels[i-1])/2
    }
    if(z===null) return null
    var xs=[]
    for(var k=0;k<ring.length;++k) {
        var a=ring[k], b=ring[(k+1)%ring.length]
        if((a.z>z)!==(b.z>z)) xs.push(a.x+(b.x-a.x)*(z-a.z)/(b.z-a.z))
    }
    xs.sort(function(a,b){return a-b})
    var best=null
    for(var s=0;s+1<xs.length;s+=2)
        if(!best || xs[s+1]-xs[s]>best.w) best={w:xs[s+1]-xs[s], x:(xs[s]+xs[s+1])/2}
    return best ? {x:best.x, z:z} : null
}
function successors(faces, previous, claimed) {
    // A new wall only subdivides rooms and a deleted wall only merges them, so
    // each changed face either lies inside one old room or contains whole old
    // rooms. Pair them by overlap; the largest overlap keeps the old record.
    var pairs=[]
    faces.forEach(function(ring,fi) {
        if(claimed[fi]) return
        var probe=interiorPoint(ring), size=Math.abs(area(ring))
        previous.forEach(function(region) {
            var outline=region.outline || []
            if(outline.length<3 || claimed.indexOf(region)>=0) return
            var back=interiorPoint(outline)
            if((probe && inside(outline,probe)) || (back && inside(ring,back)))
                pairs.push({face:fi, region:region, overlap:Math.min(size,Math.abs(area(outline)))})
        })
    })
    pairs.sort(function(a,b){return b.overlap-a.overlap || a.face-b.face})
    pairs.forEach(function(pair) {
        if(!claimed[pair.face] && claimed.indexOf(pair.region)<0) claimed[pair.face]=pair.region
    })
    return claimed
}
function hull(points) {
    var unique = {}, sorted = []
    points.forEach(function(p) { if(!unique[key(p)]) { unique[key(p)]=true; sorted.push(copy(p)) } })
    sorted.sort(function(a,b){return a.x-b.x || a.z-b.z})
    function half(list) {
        var h=[]
        for(var p of list) {
            while(h.length>1 && cross(vector(h[h.length-2],h[h.length-1]),vector(h[h.length-1],p))<=1e-8) h.pop()
            h.push(p)
        }
        h.pop(); return h
    }
    return half(sorted).concat(half(sorted.slice().reverse()))
}
function rebuild(plan) {
    var nodes = {}, neighbors = {}, points = []
    for(var w of plan.walls) {
        var a={x:w.x1,z:w.z1}, b={x:w.x2,z:w.z2}, ka=key(a), kb=key(b)
        nodes[ka]=a; nodes[kb]=b; points.push(a,b)
        if(!neighbors[ka]) neighbors[ka]=[]
        if(!neighbors[kb]) neighbors[kb]=[]
        if(neighbors[ka].indexOf(kb)<0) neighbors[ka].push(kb)
        if(neighbors[kb].indexOf(ka)<0) neighbors[kb].push(ka)
    }
    // Dangling walls remain in the plan, but cannot define a room boundary.
    var changed=true
    while(changed) {
        changed=false
        for(var n in neighbors) if(neighbors[n].length===1) {
            var other=neighbors[n][0]; neighbors[other]=neighbors[other].filter(function(v){return v!==n})
            neighbors[n]=[]; changed=true
        }
    }
    Object.keys(neighbors).forEach(function(n) {
        neighbors[n].sort(function(a,b) {
            return Math.atan2(nodes[a].z-nodes[n].z,nodes[a].x-nodes[n].x)
                 - Math.atan2(nodes[b].z-nodes[n].z,nodes[b].x-nodes[n].x)
        })
    })
    var faces=[], visited={}
    for(var from in neighbors) for(var to of neighbors[from]) {
        if(visited[from+">"+to]) continue
        var u=from,v=to,ring=[], limit=plan.walls.length*2+2
        while(limit-->0 && !visited[u+">"+v]) {
            visited[u+">"+v]=true; ring.push(copy(nodes[u]))
            var choices=neighbors[v], back=choices.indexOf(u)
            var next=choices[(back+choices.length-1)%choices.length]
            u=v; v=next
        }
        if(u===from && v===to && ring.length>=3 && area(ring)>0.04
                && new Set(ring.map(key)).size===ring.length) faces.push(ring)
    }
    var previous=plan.floor.regions || [], used={}, serial=0
    var claimed=successors(faces, previous, faces.map(function(ring) {
        return previous.find(function(r){return ringKey(r.outline || [])===ringKey(ring)}) || null
    }))
    plan.floor.regions=faces.map(function(ring,fi) {
        // Unchanged faces, the larger half of a split room and the merged room
        // keep the old record (ID, name, binding). Other pieces start unnamed
        // and unbound, so control targets are never copied implicitly.
        var region=claimed[fi] ? copy(claimed[fi]) : {name:"未命名房间",color:"#eaf0fc"}
        if(!region.id || used[region.id]) {
            var candidate
            do { candidate="room-"+Date.now()+"-"+(serial++) }
            while(used[candidate])
            region.id=candidate
        }
        used[region.id]=true; region.outline=ring; return region
    })
    plan.floor.wallLayout=true
    plan.floor.outline=faces.length ? hull(points) : []
    return plan
}

function add(plan,start,end,tolerance) {
    var next=copy(plan)
    start=snap(start,next.walls,tolerance); end=snap(end,next.walls,tolerance)
    if(Math.hypot(end.x-start.x,end.z-start.z)<0.1) throw new Error("墙体至少需要 10 厘米")
    next.walls.push({x1:start.x,z1:start.z,x2:end.x,z2:end.z,kind:"solid",color:"#dedbd6",openings:[]})
    next.walls=splitIntersections(next.walls)
    return rebuild(next)
}
