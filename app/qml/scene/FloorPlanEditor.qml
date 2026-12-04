import QtQuick
import QtQuick.Controls
import "../icons"
import "FloorPlanGeometry.js" as FloorPlanGeometry
import "FloorPlanDocument.js" as PlanDocument
import "WallLayout.js" as WallLayout

Item {
    id: editor
    objectName: "floorPlanEditor"

    property var floorPlan: ({})
    property var planValidator: null
    property var roomBindingSource: null
    property bool viewManagementEnabled: false
    // Embedded editors delegate Escape to their host to avoid ambiguous shortcuts.
    property bool escapeShortcutEnabled: true
    readonly property bool interactionDialogOpen: roomMatchDialog.visible
                                                  || clearFloorDialog.visible || addFloorDialog.visible
    readonly property var roomCatalog: roomBindingSource
                                       ? roomBindingSource.roomCatalog : ({account: "", rooms: []})
    readonly property var roomChoices: {
        if (!roomBindingSource) return []
        const keys = roomBindingSource.navigationRooms || roomBindingSource.rooms || []
        return keys.map(key => ({key: key, label: roomBindingSource.room_label(key)}))
    }
    readonly property var selectedRoomBinding: selectedRegion >= 0
                                               && selectedRegion < draft.floor.regions.length
                                               ? draft.floor.regions[selectedRegion].roomBinding || ({}) : ({})
    property var draft: clonePlan(floorPlan)
    property string tool: "select"
    property string furnitureType: "sofa"
    // Catalog entry, so entries sharing a type keep their own defaults/highlight.
    property string furnitureKey: "sofa"
    property string editorMode: "structure"
    property string furnitureTab: "furniture"
    property int selectedWall: -1
    property int selectedFurniture: -1
    property int selectedRegion: -1
    property int selectedOpeningWall: -1
    property int selectedOpening: -1
    property var pendingStart: null
    property var pendingEnd: null
    property var undoStack: []
    property var redoStack: []
    property real zoom: 1.0
    property string notice: "点击平面图选择对象，也可以拖动画墙"
    // Bumped for every new message so the canvas banner highlights it again.
    property int noticeRevision: 0
    onNoticeChanged: noticeRevision++
    property string matchingRegion: ""
    property var dragOrigin: null
    property string savedPlanText: ""
    property var floorDrafts: []
    property var floorHistories: ({})
    // Editor-only coordinate rebases; never serialized into the plan document.
    property point coordinateOrigin: Qt.point(0, 0)
    property int activeFloor: 0
    property var initialFurniture: []
    property bool furnitureMoveEnabled: false
    property var furnitureMoveStart: null
    property var furnitureMoveAnchor: null
    property point furnitureMovePan
    property bool showFurnitureActions: false
    property real panX: 0
    property real panY: 0
    property real baseScale: 50
    property bool paletteDragging: false
    property point paletteDragPoint: Qt.point(0, 0)
    property string paletteDragType: ""
    property string paletteDragLabel: ""
    readonly property int maximumFloors: planValidator ? planValidator.maximumFloors || 32 : 32
    readonly property real gridSpacing: Number(draft.gridSpacing) || 0.1
    readonly property real visibleGridSpacing: {
        var step = gridSpacing
        while (step * pixelsPerMetre < 4) step *= 5
        return step
    }
    readonly property string activeFloorName: floorDrafts[activeFloor]
                                              ? floorDrafts[activeFloor].name : "一楼"

    signal planEdited(var plan)
    signal saveRequested(var plan)
    signal generateRequested(var plan)
    signal closeRequested()
    signal manageViewsRequested()
    signal roomMatchRequested(string regionId)

    function bindSelectedRoom(key) {
        if (selectedRegion < 0 || selectedRegion >= draft.floor.regions.length)
            return false
        var binding = key && roomBindingSource ? roomBindingSource.binding_for_room(key) : ({})
        if (key && !binding.account) {
            notice = "房间目录暂不可用，请先同步设备"
            return false
        }
        var next = clonePlan(draft)
        snapshot()
        if (key) {
            next.floor.regions[selectedRegion].roomBinding = binding
            next.floor.regions[selectedRegion].name = roomBindingSource.room_label(key)
        } else
            delete next.floor.regions[selectedRegion].roomBinding
        finishEdit(next)
        notice = key ? "已设置米家房间绑定，保存后在 3D 中点击该区域筛选设备"
                     : "已解除绑定，保存后生效"
        return true
    }

    function acceptSavedPlan(plan) {
        // Keep newly assigned stable IDs while continuing in this editor.
        var level = activeFloor
        var history = undoStack, future = redoStack, histories = floorHistories
        var view = {x: panX, y: panY, zoom: zoom, scale: baseScale, tool: tool,
                    originX: coordinateOrigin.x, originZ: coordinateOrigin.y}
        var selection = {wall: selectedWall, furniture: selectedFurniture, region: selectedRegion,
                         openingWall: selectedOpeningWall, opening: selectedOpening,
                         actions: showFurnitureActions}
        loadPlan(plan)
        switchFloor(Math.min(level, floorDrafts.length - 1))
        floorHistories = histories; undoStack = history; redoStack = future
        coordinateOrigin = Qt.point(view.originX, view.originZ)
        panX = view.x; panY = view.y; zoom = view.zoom; baseScale = view.scale
        setTool(view.tool)
        selectedWall = selection.wall < draft.walls.length ? selection.wall : -1
        selectedFurniture = selection.furniture < draft.furniture.length ? selection.furniture : -1
        selectedRegion = selection.region < draft.floor.regions.length ? selection.region : -1
        selectedOpeningWall = selection.openingWall < draft.walls.length ? selection.openingWall : -1
        selectedOpening = selectedOpeningWall >= 0 && selection.opening
                          < (draft.walls[selectedOpeningWall].openings || []).length ? selection.opening : -1
        showFurnitureActions = selection.actions
        drawingCanvas.requestPaint()
    }

    function hasUnsavedChanges() {
        // Check only when leaving/switching; never serialize on each drag frame.
        return JSON.stringify(exportPlan()) !== savedPlanText
    }

    readonly property real planWidth: Number(draft.floor && draft.floor.w) || 6.65
    readonly property real planDepth: Number(draft.floor && draft.floor.d) || 10.0
    readonly property real pixelsPerMetre: baseScale * zoom
    readonly property real planCanvasLeft: drawing.width * 0.59 - planWidth * pixelsPerMetre / 2 + panX
    readonly property real planCanvasTop: drawing.height * 0.55 - planDepth * pixelsPerMetre / 2 + panY

    function exportPlan() {
        return floorDrafts.length ? PlanDocument.assemble(floorDrafts, activeFloor, draft)
                                  : clonePlan(draft)
    }

    function fitView() {
        zoom = 1
        panX = 0; panY = 0
        baseScale = Math.max(0.001, Math.min((drawing.width - toolPanel.width - 160) / planWidth,
                                            (drawing.height - 220) / planDepth))
        drawingCanvas.requestPaint()
    }

    function switchFloor(index) {
        if (index < 0 || index >= floorDrafts.length || index === activeFloor) return false
        finishFurnitureMove(true)
        var levels = floorDrafts.slice()
        var histories = Object.assign({}, floorHistories)
        histories[levels[activeFloor].id] = {undo: undoStack, redo: redoStack,
                                           originX: coordinateOrigin.x, originZ: coordinateOrigin.y}
        floorHistories = histories
        levels[activeFloor] = {id: levels[activeFloor].id, name: levels[activeFloor].name,
                               plan: clonePlan(draft)}
        floorDrafts = levels
        activeFloor = index
        draft = clonePlan(levels[index].plan)
        initialFurniture = PlanDocument.copy(draft.furniture || [])
        var history = histories[levels[index].id]
        undoStack = history ? history.undo : []; redoStack = history ? history.redo : []
        coordinateOrigin = history ? Qt.point(history.originX, history.originZ) : Qt.point(0, 0)
        clearSelection(); setTool("select"); fitView()
        notice = "正在编辑" + activeFloorName
        return true
    }

    function addFloor() {
        if (floorDrafts.length >= maximumFloors) { notice = "最多支持 " + maximumFloors + " 个楼层"; return false }
        var levels = floorDrafts.slice()
        levels.push({id: "floor-" + Date.now() + "-" + levels.length,
                     name: PlanDocument.floorName(levels.length), plan: PlanDocument.emptyPlan(gridSpacing)})
        floorDrafts = levels
        switchFloor(levels.length - 1)
        editorMode = "structure"
        toolScroll.contentY = 0
        setTool("wall")
        notice = "已新建空白" + activeFloorName + "，直接绘制墙体开始设计"
        return true
    }

    function clearFloor() {
        finishFurnitureMove(true)
        snapshot()
        finishEdit(PlanDocument.emptyPlan(gridSpacing))
        editorMode = "structure"
        toolScroll.contentY = 0
        clearSelection(); setTool("wall")
        notice = "当前楼层已清空；先画墙，再放门窗，墙体闭合后设置房间用途"
    }

    function setGridSpacing(value) {
        value = Number(value)
        if (!isFinite(value) || value < 0.05 || value > 10) return false
        if (Math.abs(value - gridSpacing) < 0.000001) return true
        finishFurnitureMove(true)
        snapshot()
        var next = clonePlan(draft); next.gridSpacing = value; finishEdit(next)
        return true
    }

    function createOutline(start, end) {
        if ((draft.floor.outline || []).length) {
            notice = "请先清空当前楼层，或使用编辑边界调整现有外轮廓"; return false
        }
        var x1 = Math.min(start.x, end.x), z1 = Math.min(start.z, end.z)
        var x2 = Math.max(start.x, end.x), z2 = Math.max(start.z, end.z)
        if (x2 - x1 < 0.5 || z2 - z1 < 0.5) { notice = "外轮廓长宽至少 0.5 米"; return false }
        var next = clonePlan(draft)
        next.floor.outline = [{x:x1,z:z1},{x:x2,z:z1},{x:x2,z:z2},{x:x1,z:z2}]
        next.floor.regions = [{name: "新房间", color: "#eaf0fc",
                               outline: clonePlan(next.floor.outline)}]
        for (var i = 0; i < 4; ++i) {
            var a = next.floor.outline[i], b = next.floor.outline[(i + 1) % 4]
            next.walls.push({x1:a.x,z1:a.z,x2:b.x,z2:b.z,kind:"exterior",openings:[]})
        }
        var shift = PlanDocument.expand(next)
        if (planValidator && planValidator.validationError(next).length) return false
        snapshot(); finishEdit(next, shift)
        setTool("select"); notice = "外轮廓已绘制，可画隔墙、设置空间用途或放置家具"
        return true
    }

    function clonePlan(source) {
        if (!source || !Object.keys(source).length)
            return PlanDocument.emptyPlan(0.1)
        return JSON.parse(JSON.stringify(source))
    }

    function clearSelection() {
        finishFurnitureMove(true)
        selectedWall = -1
        selectedFurniture = -1
        selectedRegion = -1
        selectedOpeningWall = -1
        selectedOpening = -1
        furnitureMoveEnabled = false
        showFurnitureActions = false
        drawingCanvas.requestPaint()
    }

    function cancelInteraction() {
        if (interactionDialogOpen) return false
        if (furnitureMoveEnabled) {
            finishFurnitureMove(false)
            return true
        }
        // Esc on a half-drawn segment used to drop the drawing tool as well,
        // so every slip meant picking the tool again. The first Esc cancels
        // the segment only; the next one leaves the tool.
        if (tool !== "select" && (pendingStart !== null || pendingEnd !== null)) {
            pendingStart = null
            pendingEnd = null
            notice = "已取消这一段；继续点击或拖动重新开始，再按 Esc 退出当前工具"
            return true
        }
        var active = tool !== "select" || pendingStart !== null || pendingEnd !== null
                || selectedWall >= 0 || selectedFurniture >= 0 || selectedRegion >= 0
                || selectedOpeningWall >= 0 || paletteDragging
        if (!active) return false
        paletteDragging = false
        setTool("select")
        clearSelection()
        return true
    }

    function setTool(nextTool) {
        finishFurnitureMove(true)
        tool = nextTool
        pendingStart = null
        pendingEnd = null
        furnitureMoveEnabled = false
        showFurnitureActions = false
        notice = nextTool === "outline" ? "拖动绘制外轮廓；滚轮缩放，中键或右键拖动画布"
                : nextTool === "wall" ? "拖动或点击两次画墙；实时显示墙长，自动横平竖直并吸附网格"
                : nextTool === "roomDivider" ? "从房间一侧边界画到另一侧，自动生成新房间"
                : nextTool === "geometry" ? "拖动蓝色节点或青色共享墙边，调整房间轮廓"
                : nextTool === "door" ? "点选一面墙来放置门洞"
                : nextTool === "window" ? "点选一面墙来放置窗洞"
                : nextTool === "furniture" ? "点击图纸放置，或将目录中的家具拖到图纸；松开即固定"
                : nextTool === "room" ? "点击房间并为它匹配空间类型"
                : "点击家具选中，按住拖动即可移动；再点一次已选中的家具会跟随鼠标，再次点击固定"
        drawingCanvas.requestPaint()
    }

    function historySnapshot(source, origin) {
        var offset = origin || coordinateOrigin
        return {plan: clonePlan(source || draft), origin: {x: offset.x, z: offset.y}}
    }

    function recordUndo(source, origin) {
        undoStack = undoStack.concat([historySnapshot(source, origin)]).slice(-40)
        redoStack = []
    }

    function snapshot() { recordUndo(draft) }

    function replaceDraft(next, shift) {
        var originX = planCanvasLeft + planWidth * pixelsPerMetre
        var originY = planCanvasTop + planDepth * pixelsPerMetre
        draft = next
        panX += originX - (planCanvasLeft + planWidth * pixelsPerMetre)
        panY += originY - (planCanvasTop + planDepth * pixelsPerMetre)
        if (shift) {
            coordinateOrigin = Qt.point(coordinateOrigin.x + shift.x, coordinateOrigin.y + shift.z)
            panX += shift.x * pixelsPerMetre; panY += shift.z * pixelsPerMetre
        }
        drawingCanvas.requestPaint()
    }

    function finishEdit(next, shift) {
        replaceDraft(next, shift)
        // Drag notifications describe this floor; assemble the whole building
        // only on Save/Generate/leave, not on every pointer frame.
        planEdited(draft)
    }

    function snappedPoint(x, z) {
        var grid = gridSpacing
        return {
            x: Number((Math.round(x / grid) * grid).toFixed(6)),
            z: Number((Math.round(z / grid) * grid).toFixed(6))
        }
    }

    // Preview and commit use the same grid and dominant-axis constraint.
    function wallStroke(start, end) {
        var a = snappedPoint(start.x, start.z)
        var b = snappedPoint(end.x, end.z)
        if (Math.abs(b.x - a.x) >= Math.abs(b.z - a.z)) b.z = a.z
        else b.x = a.x
        return {start: a, end: b}
    }

    function drawWall(start, end, requireRoom) {
        var stroke = wallStroke(start, end)
        return addDivider(stroke.start.x, stroke.start.z, stroke.end.x, stroke.end.z,
                          requireRoom, true)
    }

    function addDivider(x1, z1, x2, z2, requireRoom, gridLocked) {
        var start = snappedPoint(Number(x1), Number(z1))
        var end = snappedPoint(Number(x2), Number(z2))
        if (!(draft.floor.outline || []).length || draft.floor.wallLayout) {
            try {
                // Proximity projection onto a nearby old wall must not turn a
                // grid-locked stroke diagonal after it has been previewed.
                var tolerance = gridLocked ? 0 : Math.max(0.06, Math.min(0.25, 10 / pixelsPerMetre))
                var freePlan = WallLayout.add(draft, start, end, tolerance)
                var shift = PlanDocument.expand(freePlan)
                var issue = planValidator ? String(planValidator.validationError(freePlan) || "") : "户型校验器尚未就绪"
                if (issue.length) { notice = "墙体无法放置：" + readableIssue(issue); return false }
                snapshot(); clearSelection(); finishEdit(freePlan, shift)
                notice = freePlan.floor.regions.length
                        ? "墙体已绘制；点击「空间用途」再点选围合区域，设置房间名称"
                        : "墙体已绘制，可继续画墙或放置门窗；闭合后自动识别房间"
                return true
            } catch (error) { notice = error.message; return false }
        }
        if (Math.hypot(end.x - start.x, end.z - start.z) < 0.25)
            return false
        var conflict = requireRoom
                ? ""
                : FloorPlanGeometry.dividerConflict(draft, start, end)
        if (conflict) {
            notice = conflict === "wall" ? "隔墙不能与现有墙体交叉或重叠"
                    : "隔墙不能穿过家具，请先移动家具或调整墙线"
            return false
        }
        var next = clonePlan(draft)
        var split = FloorPlanGeometry.splitRegionWithChord(next, start, end)
        if (split && split.blocked) {
            notice = split.blocked === "wall" ? "隔墙不能与现有墙体交叉或重叠"
                    : "隔墙不能穿过家具，请先移动家具或调整墙线"
            return false
        }
        if (requireRoom && !split) {
            notice = "新房间需要从同一房间的一侧边界连到另一侧边界"
            return false
        }
        if (split) {
            if (gridLocked && Math.abs(split.end.x - split.start.x) > 0.000001
                    && Math.abs(split.end.z - split.start.z) > 0.000001) {
                notice = "现有斜边无法保持直角连接，请调整起终点或先编辑房间边界"
                return false
            }
            start = split.start
            end = split.end
        }
        next.walls.push({x1: start.x, z1: start.z, x2: end.x, z2: end.z,
                         kind: "interior", color: "#d3d1d0", alpha: 1.0,
                         openings: []})
        if (!planValidator) {
            notice = "户型校验器尚未就绪，暂不能添加墙体"
            return false
        }
        var dividerValidation = String(planValidator.validationError(next) || "")
        if (dividerValidation.length) {
            notice = "隔墙会造成户型越界、房间重叠或墙体冲突"
            return false
        }
        snapshot()
        selectedWall = next.walls.length - 1
        selectedFurniture = -1
        selectedRegion = -1
        selectedOpeningWall = -1
        selectedOpening = -1
        notice = split ? "已分隔出新房间；点选后可匹配空间用途"
                : "已添加隔墙。选中后可添加门洞或窗洞"
        finishEdit(next)
        return true
    }

    function moveGeometryVertex(scope, regionIndex, vertexIndex, x, z,
                                sourcePlan, recordUndo) {
        var base = sourcePlan || draft
        var target = snappedPoint(Number(x), Number(z))
        var current = scope === "outline" ? draft.floor.outline[vertexIndex]
                      : draft.floor.regions[regionIndex].outline[vertexIndex]
        if (current && Math.abs(current.x - target.x) < 0.000001
                && Math.abs(current.z - target.z) < 0.000001)
            return false
        var start = scope === "outline" ? base.floor.outline[vertexIndex]
                    : base.floor.regions[regionIndex].outline[vertexIndex]
        if (sourcePlan && start && Math.abs(start.x - target.x) < 0.000001
                && Math.abs(start.z - target.z) < 0.000001) {
            // Dragged back onto the start: show the untouched drag-start plan
            // rather than the previous frame, so release records no undo step.
            finishEdit(clonePlan(base))
            return true
        }
        var next = clonePlan(base)
        if (!FloorPlanGeometry.moveVertex(next, scope, regionIndex, vertexIndex, target)) {
            var blockReason = scope === "region"
                    ? FloorPlanGeometry.vertexMoveBlockReason(base, regionIndex, vertexIndex)
                    : ""
            notice = blockReason === "shared-edge"
                    ? "该节点位于未分段的邻区共用边上，无法单独移动"
                    : blockReason === "wall-segment"
                      ? "该节点位于墙段中间；请先拆分墙体再调整边界"
                      : scope === "region" ? "房间边界节点需位于外轮廓以内"
                                            : "节点没有发生移动"
            return false
        }
        next.floor.w = Math.max(next.floor.w, target.x)
        next.floor.d = Math.max(next.floor.d, target.z)
        var shift = recordUndo === false ? {x: 0, z: 0} : PlanDocument.expand(next)
        if (!planValidator) {
            notice = "户型校验器尚未就绪，暂不能编辑边界"
            return false
        }
        var validation = recordUndo === false ? ""
                : String(planValidator.validationError(next) || "")
        if (validation.length) {
            notice = "该位置会形成无效户型，请在轮廓内调整"
            return false
        }
        if (recordUndo !== false)
            snapshot()
        finishEdit(next, shift)
        notice = "边界已调整；相邻房间和连接墙体同步更新"
        return true
    }

    function moveGeometrySharedWall(wallIndex, dx, dz, sourcePlan, recordUndo) {
        var base = sourcePlan || draft
        var grid = gridSpacing
        var snappedDx = Number((Math.round(Number(dx) / grid) * grid).toFixed(6))
        var snappedDz = Number((Math.round(Number(dz) / grid) * grid).toFixed(6))
        var original = base.walls[wallIndex]
        var current = draft.walls[wallIndex]
        if (Math.abs(snappedDx) < 0.000001 && Math.abs(snappedDz) < 0.000001) {
            // A drag returning to its start restores the drag-start plan
            // (including inserted ring vertices) instead of keeping the last frame.
            if (!sourcePlan || JSON.stringify(draft) === JSON.stringify(base))
                return false
            finishEdit(clonePlan(base))
            return true
        }
        if (original && current
                && Math.abs(current.x1 - original.x1 - snappedDx) < 0.000001
                && Math.abs(current.z1 - original.z1 - snappedDz) < 0.000001)
            return false
        var next = clonePlan(base)
        if (!FloorPlanGeometry.moveSharedWall(next, wallIndex, snappedDx, snappedDz)) {
            notice = "该墙体不是可独立移动的完整共享边"
            return false
        }
        if (!planValidator) {
            notice = "户型校验器尚未就绪，暂不能编辑共享墙边"
            return false
        }
        var validation = recordUndo === false ? ""
                : String(planValidator.validationError(next) || "")
        if (validation.length) {
            notice = "该位置会形成无效户型，请在房间范围内调整"
            return false
        }
        if (recordUndo !== false)
            snapshot()
        finishEdit(next)
        notice = "共享墙边已调整；两侧房间和 3D 墙体同步更新"
        return true
    }

    function findOutlineVertexAt(x, z) {
        // Free-wall floors derive this outline (a hull around every wall) from
        // the walls; it is not a boundary the user drew, so it has no handles.
        if (draft.floor.wallLayout)
            return -1
        return FloorPlanGeometry.findVertex(draft.floor.outline || [], x, z,
                                             14 / pixelsPerMetre)
    }

    function findRegionVertexAt(regionIndex, x, z) {
        if (regionIndex < 0 || regionIndex >= draft.floor.regions.length)
            return -1
        var outline = draft.floor.regions[regionIndex].outline || []
        var vertex = FloorPlanGeometry.findVertex(outline, x, z, 14 / pixelsPerMetre)
        if (vertex >= 0 && FloorPlanGeometry.isOnRingBoundary(outline[vertex],
                                                              draft.floor.outline || []))
            return -1
        return vertex
    }

    function findSharedWallAt(x, z) {
        return FloorPlanGeometry.findSharedWallAt(
                    draft, x, z, 14 / pixelsPerMetre)
    }

    function furnitureDimensions(type, key) {
        // Catalog entries that share a stored type keep their own defaults.
        var entrySizes = {
            small_dining_table: [1.2, 0.75, 0.75], large_dining_table: [1.75, 0.82, 0.75],
            single_bed: [1.2, 2.0, 0.6], double_bed: [1.65, 2.0, 0.64]
        }
        var sizes = {
            sofa: [2.0, 0.86, 0.82], bed: [1.65, 2.0, 0.64],
            dining_table: [1.75, 0.82, 0.75], chair: [0.46, 0.46, 0.82],
            coffee_table: [1.05, 0.62, 0.38], tv_stand: [1.55, 0.42, 0.43],
            desk: [1.35, 0.66, 0.76], wardrobe: [1.55, 0.42, 1.9],
            nightstand: [0.43, 0.43, 0.46], kitchen_counter: [1.1, 0.62, 0.84],
            cabinet: [1.35, 0.46, 1.1], office_chair: [0.56, 0.58, 0.92],
            stove: [0.62, 0.64, 0.86], fridge: [0.72, 0.72, 1.84],
            washing_machine: [0.68, 0.69, 0.92], toilet: [0.54, 0.79, 0.78]
        }
        var size = entrySizes[key] || sizes[type] || [0.8, 0.8, 0.72]
        return {w: size[0], d: size[1], h: size[2]}
    }

    function furniturePlacementIssue(item, plan) {
        if (plan.floor.wallLayout && !(plan.floor.regions || []).some(region =>
                    FloorPlanGeometry.furnitureFootprintInside(item, region.outline || [])))
            return "请将家具放在已闭合的房间内"
        if (!FloorPlanGeometry.furnitureFootprintInside(
                    item, plan.floor.outline || []))
            return "家具占地超出户型外轮廓"
        if (!FloorPlanGeometry.furnitureClearOfWalls(
                    item, plan.walls || [], plan.wallThickness))
            return "家具不能与墙体重叠"
        return ""
    }

    function placeFurniture(type, x, z, key) {
        // A move still following the pointer becomes its own undo step first.
        finishFurnitureMove(true)
        if (!(draft.floor.outline || []).length) { notice = "请先画墙围合出房间，再放置家具"; return false }
        var size = furnitureDimensions(type, key)
        var point = snappedPoint(Number(x), Number(z))
        var next = clonePlan(draft)
        var item = {type: type, cx: point.x, cz: point.z,
                    w: size.w, d: size.d, h: size.h, rot: 0,
                    placementOrigin: {cx: point.x, cz: point.z, rot: 0},
                    color: type === "bed" ? "#bfc0ca" : "#abb7ca"}
        var placementIssue = furniturePlacementIssue(item, next)
        if (placementIssue) {
            notice = placementIssue + "，请调整放置位置"
            return false
        }
        next.furniture.push(item)
        var storeIssue = furnitureStoreIssue(next)
        if (storeIssue) {
            notice = "无法放置家具：" + storeIssue
            return false
        }
        snapshot()
        selectedFurniture = next.furniture.length - 1
        selectedWall = -1
        selectedRegion = -1
        selectedOpeningWall = -1
        selectedOpening = -1
        finishEdit(next)
        setTool("select")
        notice = "家具已固定；再次点击可拖拽、旋转、重置或删除"
        return true
    }

    function resetFurnitureAngle() {
        finishFurnitureMove(true)
        if (selectedFurniture < 0 || selectedFurniture >= draft.furniture.length) return false
        var next = clonePlan(draft), item = next.furniture[selectedFurniture]
        var original = item.placementOrigin || initialFurniture.find(f => f.id && f.id === item.id)
                       || initialFurniture[selectedFurniture]
        if (!original) return false
        item.rot = original.rot || 0
        if (furniturePlacementIssue(item, next)) { notice = "初始角度与墙体冲突，无法重置"; return false }
        var storeIssue = furnitureStoreIssue(next)
        if (storeIssue) { notice = "无法重置角度：" + storeIssue; return false }
        snapshot(); finishEdit(next); furnitureMoveEnabled = false
        notice = "已恢复初始旋转角度，位置保持不变"
        return true
    }

    function addOpening(type, x, z) {
        if (selectedWall < 0 || selectedWall >= draft.walls.length)
            return false
        var next = clonePlan(draft)
        var wall = next.walls[selectedWall]
        var length = Math.hypot(wall.x2 - wall.x1, wall.z2 - wall.z1)
        if (length < 0.4)
            return false
        if (!wall.openings)
            wall.openings = []
        if (wall.openings.length >= 16) {
            notice = "这面墙的门窗数量已达到上限"
            return false
        }
        var isDoor = type === "door"
        var openingWidth = Math.min(isDoor ? 0.82 : 1.05, length * 0.65)
        var at = 0.5
        if (x !== undefined && z !== undefined) {
            var dx = wall.x2 - wall.x1
            var dz = wall.z2 - wall.z1
            at = Math.max(0, Math.min(1,
                ((Number(x) - wall.x1) * dx
                 + (Number(z) - wall.z1) * dz) / (length * length)))
        }
        var half = openingWidth / length / 2
        at = Math.max(half, Math.min(1 - half, at))
        var wallHeight = Number(next.wallHeight) || 2.15
        var sill = isDoor ? 0 : Math.min(0.76, wallHeight * 0.3)
        var openingHeight = Math.min(isDoor ? 1.82 : 1.05, wallHeight - sill)
        var candidate = {type: isDoor ? "door" : "window", at: at,
                         w: openingWidth, h: openingHeight, sill: sill,
                         mullions: 0}
        if (openingConflicts(wall, candidate, -1)) {
            notice = "这里已有门窗，请选择墙上其它位置"
            return false
        }
        snapshot()
        wall.openings.push(candidate)
        selectedOpeningWall = selectedWall
        selectedOpening = wall.openings.length - 1
        selectedWall = -1
        selectedFurniture = -1
        selectedRegion = -1
        finishEdit(next)
        notice = isDoor ? "已添加门洞；可拖动或调整宽度" : "已添加窗洞；可拖动或调整宽度"
        return true
    }

    function openingConflicts(wall, candidate, ignoredIndex) {
        var wallLength = Math.hypot(wall.x2 - wall.x1, wall.z2 - wall.z1)
        for (var index = 0; index < (wall.openings || []).length; ++index) {
            if (index === ignoredIndex)
                continue
            var other = wall.openings[index]
            var gap = (Number(candidate.w) + Number(other.w)) / 2 + 0.03
            if (Math.abs((Number(candidate.at) - Number(other.at)) * wallLength) < gap)
                return true
        }
        return false
    }

    function openingCentre(plan, wallIndex, openingIndex) {
        var wall = plan.walls[wallIndex]
        var at = Number(wall.openings[openingIndex].at)
        return {x: wall.x1 + (wall.x2 - wall.x1) * at, z: wall.z1 + (wall.z2 - wall.z1) * at}
    }

    function moveOpeningAt(wallIndex, openingIndex, x, z) {
        if (wallIndex < 0 || wallIndex >= draft.walls.length)
            return false
        var next = clonePlan(draft)
        var wall = next.walls[wallIndex]
        var opening = (wall.openings || [])[openingIndex]
        if (!opening)
            return false
        var dx = wall.x2 - wall.x1
        var dz = wall.z2 - wall.z1
        var length = Math.hypot(dx, dz)
        var half = Number(opening.w) / length / 2
        var at = Math.max(half, Math.min(1 - half,
            ((x - wall.x1) * dx + (z - wall.z1) * dz) / (length * length)))
        var candidate = {type: opening.type, at: at, w: opening.w}
        if (openingConflicts(wall, candidate, openingIndex))
            return false
        opening.at = at
        selectedOpeningWall = wallIndex
        selectedOpening = openingIndex
        finishEdit(next)
        return true
    }

    function adjustSelectedOpening(positionDelta, widthDelta) {
        if (selectedOpeningWall < 0 || selectedOpeningWall >= draft.walls.length)
            return false
        var next = clonePlan(draft)
        var wall = next.walls[selectedOpeningWall]
        var opening = (wall.openings || [])[selectedOpening]
        if (!opening)
            return false
        var length = Math.hypot(wall.x2 - wall.x1, wall.z2 - wall.z1)
        var minimumWidth = Math.min(0.3, length)
        var newWidth = Math.max(minimumWidth, Math.min(length, Number(opening.w) + widthDelta))
        var half = newWidth / length / 2
        var newAt = Math.max(half, Math.min(1 - half,
            Number(opening.at) + positionDelta / length))
        var candidate = {type: opening.type, at: newAt, w: newWidth}
        if (openingConflicts(wall, candidate, selectedOpening)) {
            notice = "调整后会与同墙门窗重叠"
            return false
        }
        snapshot()
        opening.at = newAt
        opening.w = newWidth
        finishEdit(next)
        notice = "已更新门窗位置或宽度"
        return true
    }

    function selectedOpeningRecord(plan) {
        if (selectedOpeningWall < 0 || selectedOpeningWall >= plan.walls.length)
            return null
        var openings = plan.walls[selectedOpeningWall].openings || []
        if (selectedOpening < 0 || selectedOpening >= openings.length)
            return null
        return openings[selectedOpening]
    }

    function updateSelectedOpeningAttributes(heightValue, sillValue, hingeValue) {
        if (selectedOpeningWall < 0 || selectedOpeningWall >= draft.walls.length)
            return false
        var next = clonePlan(draft)
        var wall = next.walls[selectedOpeningWall]
        var opening = (wall.openings || [])[selectedOpening]
        if (!opening)
            return false
        var wallHeight = Number(next.wallHeight) || 2.15
        var sill = opening.type === "door" ? 0 : Number(sillValue)
        var height = Number(heightValue)
        if (!Number.isFinite(height) || !Number.isFinite(sill)) {
            notice = "门窗高度和窗台必须是数字"
            return false
        }
        sill = Math.max(0, Math.min(wallHeight - 0.02, sill))
        height = Math.max(0.02, Math.min(wallHeight - sill, height))
        var hinge = Number(hingeValue)
        hinge = hinge < 0 ? -1 : hinge > 0 ? 1 : 0
        if (Math.abs(Number(opening.h) - height) < 0.000001
                && Math.abs(Number(opening.sill || 0) - sill) < 0.000001
                && Number(opening.hinge || 0) === hinge)
            return false
        snapshot()
        opening.h = height
        opening.sill = sill
        opening.hinge = hinge
        finishEdit(next)
        notice = "已更新门窗高度、窗台和门轴"
        return true
    }

    function adjustSelectedOpeningVertical(heightDelta, sillDelta) {
        var opening = selectedOpeningRecord(draft)
        if (!opening)
            return false
        var nextSill = Number(opening.sill || 0) + Number(sillDelta || 0)
        var nextHeight = Number(opening.h || 0) + Number(heightDelta || 0)
        return updateSelectedOpeningAttributes(nextHeight, nextSill,
                                               Number(opening.hinge || 0))
    }

    function cycleSelectedOpeningHinge() {
        var opening = selectedOpeningRecord(draft)
        if (!opening || opening.type !== "door")
            return false
        var hinge = Number(opening.hinge || 0)
        var nextHinge = hinge === 0 ? -1 : hinge === -1 ? 1 : 0
        return updateSelectedOpeningAttributes(opening.h, opening.sill, nextHinge)
    }

    function setSelectedRegionName(name) {
        if (selectedRegion < 0 || selectedRegion >= draft.floor.regions.length)
            return false
        var value = String(name || "").trim()
        if (!value) {
            notice = "房间名称不能为空"
            return false
        }
        var current = draft.floor.regions[selectedRegion]
        if (value === String(current.name || ""))
            return false
        var next = clonePlan(draft)
        snapshot()
        next.floor.regions[selectedRegion].name = value
        finishEdit(next)
        notice = "已更新房间名称"
        return true
    }

    function removeSelection() {
        finishFurnitureMove(true)
        var hasFurniture = selectedFurniture >= 0 && selectedFurniture < draft.furniture.length
        var hasWall = selectedWall >= 0 && selectedWall < draft.walls.length
        var hasOpening = selectedOpeningWall >= 0 && selectedOpeningWall < draft.walls.length
                && selectedOpening >= 0
                && selectedOpening < (draft.walls[selectedOpeningWall].openings || []).length
        if (!hasFurniture && !hasWall && !hasOpening) {
            notice = "先选择要删除的家具或隔墙"
            return false
        }
        if (hasWall && draft.walls[selectedWall].kind === "exterior") {
            notice = "保留外墙轮廓，选择家具或隔墙后再删除"
            return false
        }
        var next = clonePlan(draft)
        if (hasOpening) {
            next.walls[selectedOpeningWall].openings.splice(selectedOpening, 1)
            selectedOpening = -1
            selectedOpeningWall = -1
        } else if (hasFurniture) {
            next.furniture.splice(selectedFurniture, 1)
            selectedFurniture = -1
        } else if (hasWall) {
            next.walls.splice(selectedWall, 1)
            if (next.floor.wallLayout) {
                WallLayout.rebuild(next)
                var issue = planValidator ? String(planValidator.validationError(next) || "") : "户型校验器尚未就绪"
                if (issue.length) {
                    notice = "删除后家具或房间将失去围合边界，请先移除相关家具"
                    return false
                }
            }
            selectedWall = -1
        }
        snapshot()
        finishEdit(next)
        notice = "已删除选中的对象"
        return true
    }

    function undo() {
        finishFurnitureMove(true)
        if (!undoStack.length)
            return false
        redoStack = redoStack.concat([historySnapshot()])
        restoreHistory(undoStack[undoStack.length - 1])
        undoStack = undoStack.slice(0, -1)
        clearSelection()
        planEdited(exportPlan())
        return true
    }

    function redo() {
        finishFurnitureMove(true)
        if (!redoStack.length)
            return false
        undoStack = undoStack.concat([historySnapshot()])
        restoreHistory(redoStack[redoStack.length - 1])
        redoStack = redoStack.slice(0, -1)
        clearSelection()
        planEdited(exportPlan())
        return true
    }

    function restoreHistory(entry) {
        // Preserve the currently viewed world point, even after later pan/zoom.
        replaceDraft(clonePlan(entry.plan), {x: entry.origin.x - coordinateOrigin.x,
                                             z: entry.origin.z - coordinateOrigin.y})
    }

    function loadPlan(plan) {
        finishFurnitureMove(false)
        undoStack = []
        redoStack = []
        floorHistories = ({})
        coordinateOrigin = Qt.point(0, 0)
        pendingStart = null
        clearSelection()
        floorDrafts = PlanDocument.floors(clonePlan(plan))
        activeFloor = 0
        draft = clonePlan(floorDrafts[0].plan)
        initialFurniture = PlanDocument.copy(draft.furniture || [])
        fitView()
        savedPlanText = JSON.stringify(exportPlan())
    }

    function save() {
        finishFurnitureMove(true)
        saveRequested(exportPlan())
        return true
    }
    function generate() {
        finishFurnitureMove(true)
        generateRequested(exportPlan())
        return true
    }
    function showNotice(message) {
        notice = readableIssue(message)
        // Hosts report save results here; re-highlight even an identical message.
        noticeRevision++
    }

    // The store's messages are developer-facing; translate the ones editing can
    // produce and keep anything else verbatim rather than hiding the cause.
    function readableIssue(message) {
        var rules = [
            [/furniture\[(\d+)\] intersects walls\[\d+\]/,
             (match, index) => "第 " + (Number(index) + 1) + " 件家具与墙体重叠"],
            [/furniture\[(\d+)\] footprint must stay inside floor\.outline/,
             (match, index) => "第 " + (Number(index) + 1) + " 件家具超出户型外轮廓"],
            [/walls\[\d+\] crosses or overlaps walls\[\d+\]/, () => "墙体之间交叉或重叠"],
            [/walls\[\d+\] must stay inside floor\.outline/, () => "墙体超出户型外轮廓"],
            [/floor\.regions\[\d+\] overlaps floor\.regions\[\d+\]/, () => "房间区域互相重叠"],
            [/floor\.regions\[\d+\] must stay inside floor\.outline/, () => "房间超出户型外轮廓"],
            [/walls\[\d+\]\.openings\[\d+\] is too close to another opening/,
             () => "同一面墙上的门窗间距不足 3 厘米"],
            [/walls\[\d+\]\.openings\[\d+\] must fit within its wall/, () => "门窗超出所在墙体"],
            [/region\.name must be non-empty text up to \d+ characters/, () => "房间名称不能为空"]
        ]
        var text = String(message || "")
        for (var index = 0; index < rules.length; ++index)
            text = text.replace(rules[index][0], rules[index][1])
        return text
    }

    // Store-contract check for committed furniture edits; the JS preview
    // stays authoritative only when no validator was injected.
    function furnitureStoreIssue(plan) {
        return planValidator ? readableIssue(planValidator.validationError(plan) || "") : ""
    }

    function matchRoom(key) {
        if (selectedRegion < 0 || selectedRegion >= draft.floor.regions.length)
            return false
        var choice = roomChoices.find(room => room.key === key)
        if (key && !choice) { notice = "房间列表已变化，请重新选择"; return false }
        var binding = key && roomBindingSource ? roomBindingSource.binding_for_room(key) : ({})
        if (key && key.indexOf("/room:") >= 0 && !binding.account) {
            notice = "请先同步家庭信息后指定米家房间"
            return false
        }
        var next = clonePlan(draft)
        var region = next.floor.regions[selectedRegion]
        snapshot()
        // The store rejects empty names; an unnamed room simply omits the field.
        if (choice) region.name = choice.label
        else delete region.name
        delete region.roomType
        if (binding.account) region.roomBinding = binding
        else delete region.roomBinding
        finishEdit(next)
        roomMatchRequested(region.id || String(selectedRegion))
        matchingRegion = ""
        notice = choice ? "已指定为首页房间「" + choice.label + "」"
                        : "已保留未命名空间，可稍后指定房间"
        return true
    }

    // Wall/opening slop matches the 14 px vertex handles at normal zoom, is
    // never narrower than the drawn wall, and stays capped at 0.18 m so a
    // zoomed-out room interior still selects the room.
    function wallHitTolerance(wall) {
        var halfWall = (Number(wall.thickness) || Number(draft.wallThickness) || 0.08) / 2
        return Math.max(halfWall + 0.02, Math.min(0.18, 14 / pixelsPerMetre))
    }

    // loose: the forgiving footprint used after walls; otherwise the exact one.
    function furnitureIndexAt(point, loose) {
        for (var index = (draft.furniture || []).length - 1; index >= 0; --index) {
            var furniture = draft.furniture[index]
            var dx = point.x - furniture.cx
            var dz = point.z - furniture.cz
            var angle = (Number(furniture.rot) || 0) * Math.PI / 180
            // Transform the hit point back into the unrotated furniture
            // footprint; positive Quick3D yaw turns opposite to screen-down Z.
            var localX = Math.cos(angle) * dx - Math.sin(angle) * dz
            var localZ = Math.sin(angle) * dx + Math.cos(angle) * dz
            var halfW = loose ? Math.max(0.16, furniture.w * 0.52) : furniture.w / 2
            var halfD = loose ? Math.max(0.16, furniture.d * 0.52) : furniture.d / 2
            if (Math.abs(localX) <= halfW && Math.abs(localZ) <= halfD)
                return index
        }
        return -1
    }

    function selectFurnitureHit(index) {
        if (selectedFurniture !== index) furnitureMoveEnabled = false
        selectedFurniture = index
        showFurnitureActions = true
        selectedWall = -1
        selectedRegion = -1
        selectedOpeningWall = -1
        selectedOpening = -1
        notice = "已选中家具；按住拖动可移动，再点一次会跟随鼠标；圆形手柄用于旋转"
        drawingCanvas.requestPaint()
        return "furniture"
    }

    function chooseAt(x, z, preferWalls) {
        var point = {x: x, z: z}
        // A press inside a piece's real footprint selects it even when it
        // stands against a wall; door/window placement still prefers walls.
        var insideFurniture = preferWalls ? -1 : furnitureIndexAt(point, false)
        if (insideFurniture >= 0)
            return selectFurnitureHit(insideFurniture)
        var bestWall = -1
        var bestDistance = Infinity
        var bestOpening = null
        var bestOpeningDistance = Infinity
        for (var openingWallIndex = 0; openingWallIndex < (draft.walls || []).length;
             ++openingWallIndex) {
            var openingWall = draft.walls[openingWallIndex]
            var openingDx = openingWall.x2 - openingWall.x1
            var openingDz = openingWall.z2 - openingWall.z1
            var openingLength2 = openingDx * openingDx + openingDz * openingDz
            var openingLength = Math.sqrt(openingLength2)
            if (openingLength2 < 0.000001)
                continue
            var openingAlong = Math.max(0, Math.min(1,
                ((point.x - openingWall.x1) * openingDx
                 + (point.z - openingWall.z1) * openingDz) / openingLength2))
            var openingDistance = Math.hypot(point.x - (openingWall.x1 + openingDx * openingAlong),
                                             point.z - (openingWall.z1 + openingDz * openingAlong))
            var openings = openingWall.openings || []
            for (var openingIndex = 0; openingIndex < openings.length; ++openingIndex) {
                var opening = openings[openingIndex]
                var halfOpening = (Number(opening.w) || 0.7) / openingLength / 2 + 0.12 / openingLength
                if (openingDistance <= bestOpeningDistance
                        && openingDistance <= wallHitTolerance(openingWall)
                        && Math.abs(openingAlong - Number(opening.at)) <= halfOpening) {
                    bestOpeningDistance = openingDistance
                    bestOpening = {wall: openingWallIndex, index: openingIndex}
                }
            }
        }
        if (bestOpening) {
            selectedOpeningWall = bestOpening.wall
            selectedOpening = bestOpening.index
            selectedWall = -1
            selectedFurniture = -1
            selectedRegion = -1
            notice = "已选中门窗，可拖动、调整宽度或删除"
            drawingCanvas.requestPaint()
            return "opening"
        }
        for (var wallIndex = 0; wallIndex < (draft.walls || []).length; ++wallIndex) {
            var wall = draft.walls[wallIndex]
            var dx = wall.x2 - wall.x1
            var dz = wall.z2 - wall.z1
            var length2 = dx * dx + dz * dz
            var along = length2 > 0 ? Math.max(0, Math.min(1,
                ((point.x - wall.x1) * dx + (point.z - wall.z1) * dz) / length2)) : 0
            var distance = Math.hypot(point.x - (wall.x1 + dx * along),
                                      point.z - (wall.z1 + dz * along))
            if (distance < bestDistance && distance <= wallHitTolerance(wall)) {
                bestDistance = distance
                bestWall = wallIndex
            }
        }
        if (bestWall >= 0) {
            selectedWall = bestWall
            selectedFurniture = -1
            selectedRegion = -1
            selectedOpeningWall = -1
            selectedOpening = -1
            notice = "已选中墙体，可从右侧添加门窗"
            drawingCanvas.requestPaint()
            return "wall"
        }
        var nearFurniture = furnitureIndexAt(point, true)
        if (nearFurniture >= 0)
            return selectFurnitureHit(nearFurniture)
        var regions = draft.floor.regions || []
        for (var regionIndex = regions.length - 1; regionIndex >= 0; --regionIndex) {
            if (containsPoint(regions[regionIndex].outline || [], point.x, point.z)) {
                selectedRegion = regionIndex
                selectedWall = -1
                selectedFurniture = -1
                selectedOpeningWall = -1
                selectedOpening = -1
                notice = "已选中「" + regionLabel(regions[regionIndex]) + "」"
                drawingCanvas.requestPaint()
                return "room"
            }
        }
        clearSelection()
        notice = "空白区域"
        return ""
    }

    function containsPoint(polygon, x, z) {
        return FloorPlanGeometry.containsPoint(polygon, x, z)
    }

    function regionLabel(region) {
        if (!region) return "房间"
        if (roomBindingSource && region.roomBinding
                && region.roomBinding.account === roomCatalog.account) {
            const match = roomCatalog.rooms.find(room => room.homeId === region.roomBinding.homeId
                                                     && room.roomId === region.roomBinding.roomId)
            if (match && roomChoices.some(room => room.key === match.key))
                return roomBindingSource.room_label(match.key)
        }
        if (region.name)
            return region.name
        // A missing (or legacy empty) name is an unnamed room. Only the
        // built-in sample regions keep an ID-derived default label.
        var labels = { main_bedroom: "主卧", study_bedroom: "次卧",
                       bathroom: "卫生间", kitchen: "厨房",
                       living_dining: "客餐厅", balcony: "阳台" }
        return labels[region.id] || "未命名房间"
    }

    function regionCenter(region) {
        if (!region) return {x: 0, z: 0}
        var points = region.outline || []
        if (points.length < 3)
            return {x: 0, z: 0}
        var twiceArea = 0
        var center = {x: 0, z: 0}
        for (var index = 0; index < points.length; ++index) {
            var point = points[index]
            var next = points[(index + 1) % points.length]
            var cross = point.x * next.z - next.x * point.z
            twiceArea += cross
            center.x += (point.x + next.x) * cross
            center.z += (point.z + next.z) * cross
        }
        if (Math.abs(twiceArea) > 0.000001) {
            center.x /= 3 * twiceArea
            center.z /= 3 * twiceArea
            if (containsPoint(points, center.x, center.z))
                return center
        }
        var levels = points.map(function(entry) { return entry.z })
        levels.sort(function(a, b) { return a - b })
        var longest = null
        for (var level = 0; level < levels.length - 1; ++level) {
            if (levels[level + 1] - levels[level] < 0.000001)
                continue
            var z = (levels[level] + levels[level + 1]) / 2
            var crossings = []
            for (var edge = 0; edge < points.length; ++edge) {
                var a = points[edge]
                var b = points[(edge + 1) % points.length]
                if ((a.z > z) !== (b.z > z))
                    crossings.push(a.x + (z - a.z) * (b.x - a.x) / (b.z - a.z))
            }
            crossings.sort(function(a, b) { return a - b })
            for (var crossing = 0; crossing + 1 < crossings.length; crossing += 2) {
                var span = crossings[crossing + 1] - crossings[crossing]
                if (!longest || span > longest.span)
                    longest = {x: (crossings[crossing] + crossings[crossing + 1]) / 2,
                               z: z, span: span}
            }
        }
        if (longest)
            return {x: longest.x, z: longest.z}
        return center
    }

    function beginRoomMatch() {
        if (selectedRegion < 0 || selectedRegion >= draft.floor.regions.length)
            return false
        matchingRegion = draft.floor.regions[selectedRegion].id || String(selectedRegion)
        return true
    }

    function canvasPoint(x, z) {
        // Show the reference orientation while keeping the shared metric plan
        // and 3D renderer in their canonical coordinate system.
        var screenX = (x - planCanvasLeft) / pixelsPerMetre
        var screenZ = (z - planCanvasTop) / pixelsPerMetre
        return {x: planWidth - screenX, z: planDepth - screenZ}
    }

    function moveFurniture(index, x, z) {
        if (index < 0 || index >= draft.furniture.length)
            return false
        var next = clonePlan(draft)
        var point = snappedPoint(x, z)
        rememberFurnitureOrigin(next.furniture[index])
        next.furniture[index].cx = point.x
        next.furniture[index].cz = point.z
        var placementIssue = furniturePlacementIssue(next.furniture[index], next)
        if (placementIssue) {
            notice = placementIssue + "，请调整位置"
            return false
        }
        finishEdit(next)
        return true
    }

    function rotateFurniture(amount) {
        finishFurnitureMove(true)
        if (selectedFurniture < 0 || selectedFurniture >= draft.furniture.length)
            return false
        var next = clonePlan(draft)
        var item = next.furniture[selectedFurniture]
        rememberFurnitureOrigin(item)
        item.rot = ((Number(item.rot) || 0) + amount + 360) % 360
        var placementIssue = furniturePlacementIssue(item, next) || furnitureStoreIssue(next)
        if (placementIssue) {
            notice = "旋转后" + placementIssue
            return false
        }
        snapshot()
        finishEdit(next)
        return true
    }

    function beginFurnitureMove(point) {
        if (selectedFurniture < 0 || tool !== "select") return
        furnitureMoveStart = clonePlan(draft)
        furnitureMovePan = Qt.point(panX, panY)
        var item = draft.furniture[selectedFurniture]
        furnitureMoveAnchor = {x:item.cx-point.x, z:item.cz-point.z}
        furnitureMoveEnabled = true
        showFurnitureActions = true
        notice = "家具正在跟随鼠标；再次点击固定，Esc 取消本次移动"
    }

    function finishFurnitureMove(commit) {
        if (!furnitureMoveStart) { furnitureMoveEnabled = false; return }
        var before = furnitureMoveStart
        furnitureMoveStart = null; furnitureMoveAnchor = null; furnitureMoveEnabled = false
        var storeIssue = ""
        if (commit && JSON.stringify(before) !== JSON.stringify(draft))
            storeIssue = furnitureStoreIssue(draft)
        if (!commit || storeIssue) {
            finishEdit(before); panX = furnitureMovePan.x; panY = furnitureMovePan.y
            notice = storeIssue ? "移动后" + storeIssue + "，已恢复移动前位置" : "已取消本次移动"
        } else {
            if (JSON.stringify(before) !== JSON.stringify(draft)) {
                recordUndo(before)
            }
            notice = "家具已固定；可拖动圆形手柄旋转"
        }
        drawingCanvas.requestPaint()
    }

    function setFurnitureAngle(angle) {
        if (selectedFurniture < 0) return false
        var next = clonePlan(draft), item = next.furniture[selectedFurniture]
        rememberFurnitureOrigin(item)
        item.rot = ((angle % 360) + 360) % 360
        if (furniturePlacementIssue(item, next)) { notice = "旋转后与墙体或边界冲突"; return false }
        finishEdit(next)
        return true
    }

    function rememberFurnitureOrigin(item) {
        if (!item.placementOrigin)
            item.placementOrigin = {cx: item.cx, cz: item.cz, rot: item.rot || 0}
    }

    function adjustSelectedFurnitureDimension(axis, delta) {
        // Commit a move that is still following the pointer as its own undo
        // step, so the resize is separate and Esc can no longer roll it back.
        finishFurnitureMove(true)
        if (selectedFurniture < 0 || selectedFurniture >= draft.furniture.length
                || ["w", "d", "h"].indexOf(axis) < 0)
            return false
        var next = clonePlan(draft)
        var item = next.furniture[selectedFurniture]
        var current = Number(item[axis])
        var adjusted = Math.max(0.05, Math.min(10, current + Number(delta)))
        if (Math.abs(adjusted - current) < 0.000001)
            return false
        item[axis] = adjusted
        var placementIssue = furniturePlacementIssue(item, next) || furnitureStoreIssue(next)
        if (placementIssue) {
            notice = "调整后" + placementIssue
            return false
        }
        snapshot()
        finishEdit(next)
        notice = "已更新家具尺寸"
        return true
    }

    function selectedFurnitureDimension(axis) {
        if (selectedFurniture < 0 || selectedFurniture >= draft.furniture.length)
            return ""
        var value = Number(draft.furniture[selectedFurniture][axis])
        return isFinite(value) ? value.toFixed(2) : ""
    }

    Rectangle {
        anchors.fill: parent
        color: "#f4f5f9"
    }

    Item {
        id: topBar
        objectName: "editorTopBar"
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 92
        z: 10
        MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }

        ToolAction {
            id: closeEditor
            objectName: "closeEditorButton"
            anchors.left: parent.left
            anchors.leftMargin: 28
            anchors.verticalCenter: parent.verticalCenter
            text: "退出"
            tone: "quiet"
            onClicked: editor.closeRequested()
        }

        ToolAction {
            objectName: "manageEditorViewsButton"
            visible: editor.viewManagementEnabled
            anchors.left: closeEditor.right
            anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: "切换视图"
            tone: "quiet"
            onClicked: editor.manageViewsRequested()
        }

        Rectangle {
            id: modeSwitch
            objectName: "editorModeSwitch"
            width: Math.min(470, parent.width - 570)
            height: 50
            radius: 16
            color: "#eeeeef"
            anchors.centerIn: parent

            ToolAction {
                objectName: "structureToolButton"
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.margins: 4
                width: (parent.width - 12) / 2
                text: "房屋结构"
                tone: editor.editorMode === "structure" ? "selected" : "quiet"
                onClicked: {
                    editor.editorMode = "structure"
                    editor.setTool("select")
                }
            }
            ToolAction {
                objectName: "furnitureToolButton"
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.margins: 4
                width: (parent.width - 12) / 2
                text: "家居设备"
                tone: editor.editorMode === "furniture" ? "selected" : "quiet"
                onClicked: {
                    editor.editorMode = "furniture"
                    editor.setTool("select")
                }
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12

            ToolAction {
                objectName: "clearFloorButton"
                text: "清空楼层"
                tone: "danger"
                onClicked: clearFloorDialog.open()
            }
            ToolAction {
                objectName: "savePlanButton"
                text: "保存"
                tone: "quiet"
                onClicked: editor.save()
            }
            ToolAction {
                objectName: "generate3DButton"
                text: "前往生成"
                tone: "quiet"
                onClicked: editor.generate()
            }
        }

    }

    Rectangle {
        id: toolPanelShadow
        anchors.left: toolPanel.left
        anchors.top: toolPanel.top
        anchors.right: toolPanel.right
        anchors.bottom: toolPanel.bottom
        anchors.margins: -1
        radius: 25
        color: "#120f243c"
        z: 2
    }

    Rectangle {
        id: toolPanel
        objectName: "editorToolPanel"
        anchors.left: parent.left
        anchors.leftMargin: 32
        anchors.top: topBar.bottom
        anchors.topMargin: 100
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 44
        width: Math.min(376, Math.max(258, parent.width * 0.21))
        radius: 24
        color: "#ffffff"
        z: 3
        MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }

        Column {
            anchors.fill: parent
            anchors.margins: 18
            spacing: 14

            Text {
                text: editor.selectedRegion >= 0 && editor.selectedRegion < editor.draft.floor.regions.length
                      ? editor.regionLabel(editor.draft.floor.regions[editor.selectedRegion])
                      : editor.editorMode === "structure" ? "画墙与分隔房间"
                      : editor.furnitureTab === "devices" ? "设备" : "家居设备"
                color: "#252a34"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }

            Item {
                visible: editor.editorMode === "furniture"
                width: parent.width
                height: 46
                Rectangle {
                    anchors.fill: parent
                    radius: 12
                    color: "#f0f0f1"
                }
                ToolAction {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.margins: 4
                    width: (parent.width - 12) / 2
                    text: "家具"
                    tone: editor.furnitureTab === "furniture" ? "selected" : "quiet"
                    onClicked: editor.furnitureTab = "furniture"
                }
                ToolAction {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.margins: 4
                    width: (parent.width - 12) / 2
                    text: "设备"
                    tone: editor.furnitureTab === "devices" ? "selected" : "quiet"
                    onClicked: editor.furnitureTab = "devices"
                }
            }

            Flickable {
                id: toolScroll
                objectName: "editorToolScroll"
                width: parent.width
                height: Math.max(0, toolPanel.height - (editor.editorMode === "furniture" ? 132 : 72))
                contentWidth: width
                contentHeight: toolContent.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                Column {
                    id: toolContent
                    width: toolScroll.width
                    spacing: 18

                    Column {
                        visible: editor.editorMode === "structure"
                        width: parent.width
                        spacing: 12
                        Text {
                            text: "① 画墙  →  ② 放门窗  →  ③ 设置房间"
                            color: "#989da7"
                            font.pixelSize: 11
                        }
                        Grid {
                            width: parent.width
                            columns: 2
                            spacing: 10
                            PaletteTile {
                                objectName: "drawWallButton"
                                width: (parent.width - 10) / 2
                                kind: "wall"
                                label: "绘制墙体"
                                selected: editor.tool === "wall"
                                onClicked: editor.setTool("wall")
                            }
                            PaletteTile {
                                objectName: "drawOutlineButton"
                                width: (parent.width - 10) / 2
                                kind: "room"
                                label: "矩形外墙"
                                selected: editor.tool === "outline"
                                onClicked: editor.setTool("outline")
                            }
                            PaletteTile {
                                objectName: "createRoomButton"
                                width: (parent.width - 10) / 2
                                kind: "room"
                                label: "分隔房间"
                                selected: editor.tool === "roomDivider"
                                onClicked: editor.setTool("roomDivider")
                            }
                            PaletteTile {
                                objectName: "editBoundariesButton"
                                width: (parent.width - 10) / 2
                                kind: "room"
                                label: "编辑边界"
                                selected: editor.tool === "geometry"
                                onClicked: editor.setTool("geometry")
                            }
                            PaletteTile {
                                objectName: "addDoorButton"
                                width: (parent.width - 10) / 2
                                kind: "door"
                                label: "门"
                                selected: editor.tool === "door"
                                onClicked: {
                                    if (editor.selectedWall >= 0) editor.addOpening("door")
                                    else editor.setTool("door")
                                }
                            }
                            PaletteTile {
                                objectName: "addWindowButton"
                                width: (parent.width - 10) / 2
                                kind: "window"
                                label: "窗"
                                selected: editor.tool === "window"
                                onClicked: {
                                    if (editor.selectedWall >= 0) editor.addOpening("window")
                                    else editor.setTool("window")
                                }
                            }
                            PaletteTile {
                                objectName: "matchRoomButton"
                                width: (parent.width - 10) / 2
                                kind: "room"
                                label: "指定房间"
                                selected: editor.tool === "room"
                                onClicked: {
                                    editor.setTool("room")
                                    if (editor.selectedRegion >= 0) editor.beginRoomMatch()
                                }
                            }
                        }
                    }

                    Column {
                        visible: editor.editorMode === "furniture" && editor.furnitureTab === "furniture"
                        width: parent.width
                        spacing: 12
                        Text {
                            text: "家具"
                            color: "#989da7"
                            font.pixelSize: 11
                        }
                        Grid {
                            width: parent.width
                            columns: 2
                            spacing: 10
                            Repeater {
                                id: furnitureRepeater
                                objectName: "furniturePaletteRepeater"
                                model: [
                                    {key: "small_dining_table", type: "dining_table", name: "小餐桌", glyph: "dining_table"},
                                    {key: "desk", type: "desk", name: "书桌", glyph: "desk"},
                                    {key: "large_dining_table", type: "dining_table", name: "大餐桌", glyph: "dining_table"},
                                    {key: "coffee_table", type: "coffee_table", name: "茶几", glyph: "coffee_table"},
                                    {key: "nightstand", type: "nightstand", name: "床头柜", glyph: "cabinet"},
                                    {key: "toilet", type: "toilet", name: "马桶", glyph: "toilet"},
                                    {key: "double_bed", type: "bed", name: "双人床", glyph: "bed"},
                                    {key: "single_bed", type: "bed", name: "单人床", glyph: "bed"},
                                    {key: "sofa", type: "sofa", name: "沙发", glyph: "sofa"},
                                    {key: "chair", type: "chair", name: "餐椅", glyph: "chair"},
                                    {key: "tv_stand", type: "tv_stand", name: "电视柜", glyph: "tv_stand"},
                                    {key: "wardrobe", type: "wardrobe", name: "衣柜", glyph: "wardrobe"},
                                    {key: "cabinet", type: "cabinet", name: "储物柜", glyph: "cabinet"},
                                    {key: "office_chair", type: "office_chair", name: "办公椅", glyph: "chair"},
                                    {key: "kitchen_counter", type: "kitchen_counter", name: "厨房柜", glyph: "cabinet"},
                                    {key: "stove", type: "stove", name: "灶台", glyph: "stove"}
                                ]
                                delegate: PaletteTile {
                                    required property var modelData
                                    objectName: "furniture_" + modelData.key
                                    width: (parent.width - 10) / 2
                                    kind: modelData.glyph
                                    modelType: modelData.type
                                    catalogKey: modelData.key
                                    label: modelData.name
                                    selected: editor.tool === "furniture" && editor.furnitureKey === modelData.key
                                    onClicked: {
                                        editor.furnitureType = modelData.type
                                        editor.furnitureKey = modelData.key
                                        editor.setTool("furniture")
                                    }
                                }
                            }
                        }
                    }

                    Column {
                        visible: editor.editorMode === "furniture" && editor.furnitureTab === "devices"
                        width: parent.width
                        spacing: 12
                        Text { text: "家电模型 · 可拖入或点击放置"; color: "#989da7"; font.pixelSize: 11 }
                        Grid {
                            width: parent.width
                            columns: 2
                            spacing: 10
                            Repeater {
                                model: [{type:"fridge", name:"冰箱"}, {type:"washing_machine", name:"洗衣机"},
                                        {type:"stove", name:"灶台"}]
                                delegate: PaletteTile {
                                    required property var modelData
                                    objectName: "appliance_" + modelData.type
                                    width: (parent.width - 10) / 2
                                    modelType: modelData.type; label: modelData.name
                                    selected: editor.tool === "furniture" && editor.furnitureKey === modelType
                                    onClicked: { editor.furnitureType = modelType; editor.furnitureKey = modelType; editor.setTool("furniture") }
                                }
                            }
                        }
                    }

                    Column {
                        width: parent.width
                        spacing: 8
                        Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                        Text { text: "网格实际间距（米 / 格）"; color: "#727b88"; font.pixelSize: 11 }
                        ComboBox {
                            objectName: "gridSpacingChoice"
                            width: parent.width
                            model: [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10]
                            currentIndex: model.indexOf(editor.gridSpacing)
                            displayText: editor.gridSpacing + " 米 / 格"
                            onActivated: editor.setGridSpacing(model[index])
                            Accessible.name: "设置每格实际距离"
                        }
                        Text {
                            width: parent.width; wrapMode: Text.WordWrap
                            text: "当前可见网格 " + Number(editor.visibleGridSpacing.toFixed(3))
                                  + " 米 / 格" + (editor.visibleGridSpacing > editor.gridSpacing ? "（已合并细网格，吸附间距不变）" : "")
                            color: "#989da7"; font.pixelSize: 10
                        }
                        Text { width: parent.width; wrapMode: Text.WordWrap; text: "滚轮缩放；中键或右键拖动画布，向任意方向继续设计。"; color: "#989da7"; font.pixelSize: 11 }
                        ToolAction { objectName: "fitCanvasButton"; text: "定位当前户型"; onClicked: editor.fitView() }
                    }

                    Column {
                        id: inspector
                        objectName: "editorInspector"
                        visible: editor.selectedRegion >= 0 && editor.selectedRegion < editor.draft.floor.regions.length
                                 || editor.selectedWall >= 0 && editor.selectedWall < editor.draft.walls.length
                                 || editor.selectedFurniture >= 0 && editor.selectedFurniture < editor.draft.furniture.length
                                 || editor.selectedOpeningWall >= 0 && editor.selectedOpeningWall < editor.draft.walls.length
                        width: parent.width
                        spacing: 12

                        Column {
                            visible: editor.selectedRegion >= 0 && editor.selectedRegion < editor.draft.floor.regions.length
                            width: parent.width
                            spacing: 8
                            Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                            Text { text: "空间区域"; color: "#969ca6"; font.pixelSize: 11 }
                            TextField {
                                id: regionNameField
                                objectName: "inspectorRoomNameField"
                                width: parent.width
                                implicitHeight: 36
                                placeholderText: "房间名称"
                                readOnly: true
                                text: editor.selectedRegion >= 0
                                      && editor.selectedRegion < editor.draft.floor.regions.length
                                      ? editor.regionLabel(editor.draft.floor.regions[editor.selectedRegion]) : ""
                            }
                            Text { text: "从首页房间中指定名称，也可以暂不命名。"; width: parent.width; wrapMode: Text.WordWrap; color: "#727b88"; font.pixelSize: 11 }
                            ToolAction { objectName: "inspectorMatchRoomButton"; text: "指定首页房间"; tone: "soft"; onClicked: editor.beginRoomMatch() }
                            Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                            Text { text: "米家设备房间"; color: "#596271"; font.pixelSize: 12; font.weight: Font.Medium }
                            Text {
                                objectName: "roomBindingStatus"
                                width: parent.width
                                wrapMode: Text.WordWrap
                                text: {
                                    editor.roomCatalog
                                    return editor.roomBindingSource
                                        ? editor.roomBindingSource.binding_label(editor.selectedRoomBinding)
                                        : "请在主界面同步设备后绑定"
                                }
                                color: "#727b88"
                                font.pixelSize: 11
                            }
                            ComboBox {
                                id: bindingRoomChoice
                                objectName: "bindingRoomChoice"
                                width: parent.width
                                implicitHeight: 44
                                model: (editor.roomCatalog.rooms || []).filter(room =>
                                    !editor.roomBindingSource || !editor.roomBindingSource.currentHome
                                    || room.key.split("/room:")[0] === editor.roomBindingSource.currentHome)
                                textRole: "label"
                                valueRole: "key"
                                enabled: count > 0 && editor.roomBindingSource
                                         && editor.roomBindingSource.loginState === "ready"
                                Accessible.name: "选择绑定的米家家庭与房间"
                                currentIndex: {
                                    var binding = editor.selectedRoomBinding
                                    var rooms = model
                                    if (binding.account !== editor.roomCatalog.account)
                                        return -1
                                    return rooms.findIndex(room => room.homeId === binding.homeId
                                                           && room.roomId === binding.roomId)
                                }
                                displayText: currentIndex >= 0 ? currentText
                                             : count ? "选择米家房间" : "请先同步设备"
                            }
                            Row {
                                spacing: 6
                                ToolAction {
                                    objectName: "bindRoomButton"
                                    text: "绑定所选房间"
                                    tone: "soft"
                                    height: 44
                                    enabled: bindingRoomChoice.enabled && bindingRoomChoice.currentIndex >= 0
                                    onClicked: editor.bindSelectedRoom(bindingRoomChoice.currentValue)
                                }
                                ToolAction {
                                    objectName: "unbindRoomButton"
                                    text: "解绑"
                                    tone: "quiet"
                                    height: 44
                                    enabled: !!editor.selectedRoomBinding.account
                                    onClicked: editor.bindSelectedRoom("")
                                }
                            }
                        }

                        Column {
                            visible: editor.selectedWall >= 0 && editor.selectedWall < editor.draft.walls.length
                            width: parent.width
                            spacing: 8
                            Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                        Text {
                            text: editor.selectedWall >= 0 && editor.selectedWall < editor.draft.walls.length
                                  ? "墙体 · " + Math.hypot(editor.draft.walls[editor.selectedWall].x2 - editor.draft.walls[editor.selectedWall].x1, editor.draft.walls[editor.selectedWall].z2 - editor.draft.walls[editor.selectedWall].z1).toFixed(2) + " 米" : ""
                            color: "#596271"; font.pixelSize: 12; font.weight: Font.Medium
                        }
                            Row {
                                spacing: 6
                                ToolAction { objectName: "inspectorDoorButton"; text: "＋ 门洞"; tone: "soft"; onClicked: editor.addOpening("door") }
                                ToolAction { objectName: "inspectorWindowButton"; text: "＋ 窗户"; tone: "soft"; onClicked: editor.addOpening("window") }
                            }
                            ToolAction { objectName: "deleteWallSelectionButton"; text: "删除墙体"; tone: "danger"; onClicked: editor.removeSelection() }
                        }

                        Column {
                            visible: editor.selectedOpeningWall >= 0
                                    && editor.selectedOpeningWall < editor.draft.walls.length
                                    && editor.selectedOpening >= 0
                                    && editor.selectedOpening < (editor.draft.walls[editor.selectedOpeningWall].openings || []).length
                            width: parent.width
                            spacing: 8
                            Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                            Text {
                                text: visible ? (editor.draft.walls[editor.selectedOpeningWall].openings[editor.selectedOpening].type === "door" ? "门洞" : "窗洞") : ""
                                color: "#596271"; font.pixelSize: 12; font.weight: Font.Medium
                            }
                            Text {
                                text: visible ? "宽度 " + Number(editor.draft.walls[editor.selectedOpeningWall].openings[editor.selectedOpening].w).toFixed(2) + " 米" : ""
                                color: "#8c939f"; font.pixelSize: 11
                            }
                            Text {
                                text: visible ? "高度 " + Number(editor.draft.walls[editor.selectedOpeningWall].openings[editor.selectedOpening].h).toFixed(2)
                                      + " 米 · 窗台 " + Number(editor.draft.walls[editor.selectedOpeningWall].openings[editor.selectedOpening].sill || 0).toFixed(2) + " 米" : ""
                                color: "#8c939f"; font.pixelSize: 11
                            }
                            Row {
                                spacing: 5
                                ToolAction { objectName: "moveOpeningBackButton"; text: "← 10cm"; tone: "quiet"; onClicked: editor.adjustSelectedOpening(-0.1, 0) }
                                ToolAction { objectName: "moveOpeningForwardButton"; text: "10cm →"; tone: "quiet"; onClicked: editor.adjustSelectedOpening(0.1, 0) }
                            }
                            Row {
                                spacing: 5
                                ToolAction { objectName: "shrinkOpeningButton"; text: "窄 10cm"; tone: "quiet"; onClicked: editor.adjustSelectedOpening(0, -0.1) }
                                ToolAction { objectName: "widenOpeningButton"; text: "宽 10cm"; tone: "quiet"; onClicked: editor.adjustSelectedOpening(0, 0.1) }
                            }
                            Row {
                                spacing: 5
                                ToolAction { objectName: "lowerOpeningSillButton"; text: "窗台 −10cm"; tone: "quiet"; visible: { var opening = editor.selectedOpeningRecord(editor.draft); return opening && opening.type === "window" } onClicked: editor.adjustSelectedOpeningVertical(0, -0.1) }
                                ToolAction { objectName: "raiseOpeningSillButton"; text: "窗台 ＋10cm"; tone: "quiet"; visible: { var opening = editor.selectedOpeningRecord(editor.draft); return opening && opening.type === "window" } onClicked: editor.adjustSelectedOpeningVertical(0, 0.1) }
                            }
                            Row {
                                spacing: 5
                                ToolAction { objectName: "shortenOpeningHeightButton"; text: "高度 −10cm"; tone: "quiet"; onClicked: editor.adjustSelectedOpeningVertical(-0.1, 0) }
                                ToolAction { objectName: "raiseOpeningHeightButton"; text: "高度 ＋10cm"; tone: "quiet"; onClicked: editor.adjustSelectedOpeningVertical(0.1, 0) }
                            }
                            ToolAction {
                                objectName: "cycleDoorHingeButton"
                                visible: { var opening = editor.selectedOpeningRecord(editor.draft); return opening && opening.type === "door" }
                                text: {
                                    var opening = editor.selectedOpeningRecord(editor.draft)
                                    var hinge = Number(opening ? opening.hinge || 0 : 0)
                                    return hinge < 0 ? "门轴：左开" : hinge > 0 ? "门轴：右开" : "门轴：未指定"
                                }
                                tone: "soft"
                                onClicked: editor.cycleSelectedOpeningHinge()
                            }
                            ToolAction { objectName: "deleteOpeningSelectionButton"; text: "删除门窗"; tone: "danger"; onClicked: editor.removeSelection() }
                        }

                        Column {
                            visible: editor.selectedFurniture >= 0 && editor.selectedFurniture < editor.draft.furniture.length
                            width: parent.width
                            spacing: 8
                            Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                        Text {
                            text: editor.selectedFurniture >= 0 && editor.selectedFurniture < editor.draft.furniture.length
                                  ? editor.furnitureLabel(editor.draft.furniture[editor.selectedFurniture].type) : ""
                            color: "#596271"; font.pixelSize: 12; font.weight: Font.Medium
                        }
                        Text {
                            text: editor.selectedFurniture >= 0 && editor.selectedFurniture < editor.draft.furniture.length
                                  ? editor.draft.furniture[editor.selectedFurniture].w.toFixed(2) + " × " + editor.draft.furniture[editor.selectedFurniture].d.toFixed(2) + " 米" : ""
                            color: "#8c939f"; font.pixelSize: 11
                        }
                            Text { text: "尺寸调整（每次 10 厘米）"; color: "#989da7"; font.pixelSize: 10 }
                            Row {
                                spacing: 4
                                Text { width: 22; height: 36; text: "宽"; color: "#727b88"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter }
                                ToolAction { objectName: "shrinkFurnitureWidthButton"; text: "−"; tone: "quiet"; onClicked: editor.adjustSelectedFurnitureDimension("w", -0.1) }
                                ToolAction { objectName: "growFurnitureWidthButton"; text: "+"; tone: "quiet"; onClicked: editor.adjustSelectedFurnitureDimension("w", 0.1) }
                                Text { width: 36; height: 36; text: editor.selectedFurnitureDimension("w"); color: "#596271"; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                            Row {
                                spacing: 4
                                Text { width: 22; height: 36; text: "深"; color: "#727b88"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter }
                                ToolAction { objectName: "shrinkFurnitureDepthButton"; text: "−"; tone: "quiet"; onClicked: editor.adjustSelectedFurnitureDimension("d", -0.1) }
                                ToolAction { objectName: "growFurnitureDepthButton"; text: "+"; tone: "quiet"; onClicked: editor.adjustSelectedFurnitureDimension("d", 0.1) }
                                Text { width: 36; height: 36; text: editor.selectedFurnitureDimension("d"); color: "#596271"; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                            Row {
                                spacing: 4
                                Text { width: 22; height: 36; text: "高"; color: "#727b88"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter }
                                ToolAction { objectName: "shrinkFurnitureHeightButton"; text: "−"; tone: "quiet"; onClicked: editor.adjustSelectedFurnitureDimension("h", -0.1) }
                                ToolAction { objectName: "growFurnitureHeightButton"; text: "+"; tone: "quiet"; onClicked: editor.adjustSelectedFurnitureDimension("h", 0.1) }
                                Text { width: 36; height: 36; text: editor.selectedFurnitureDimension("h"); color: "#596271"; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                            Text { text: "点击家具移动，再次点击固定；长按圆形手柄并拖动旋转。"; width: parent.width; wrapMode: Text.WordWrap; color: "#727b88"; font.pixelSize: 11 }
                            ToolAction { objectName: "deleteFurnitureSelectionButton"; text: "删除家具"; tone: "danger"; onClicked: editor.removeSelection() }
                        }
                    }

                    Column {
                        visible: editor.selectedWall < 0 && editor.selectedFurniture < 0 && editor.selectedRegion < 0
                        width: parent.width
                        spacing: 8
                        Rectangle { width: parent.width; height: 1; color: "#eff0f2" }
                        Text { text: "吸附间距 " + editor.gridSpacing + " 米"; color: "#8c939f"; font.pixelSize: 10 }
                        Text { objectName: "editorHint"; text: editor.notice; width: parent.width; wrapMode: Text.WordWrap; color: "#7e8795"; font.pixelSize: 11; lineHeight: 1.35 }
                    }
                }
            }
        }
    }

    Rectangle {
        id: drawingArea
        objectName: "editorCanvasFrame"
        anchors.fill: parent
        anchors.bottom: parent.bottom
        color: "#eeece7"
        z: 0

        Item {
            id: drawing
            objectName: "floorPlanCanvas"
            anchors.fill: parent

            Canvas {
                id: drawingCanvas
                objectName: "floorPlanPainter"
                anchors.fill: parent
                renderStrategy: Canvas.Threaded
                onWidthChanged: requestPaint()
                onHeightChanged: requestPaint()
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    ctx.fillStyle = "#f7f7f9"
                    ctx.fillRect(0, 0, width, height)
                    // Reference grid continues behind the floating panels and
                    // outside the modeled floor, rather than ending at a pane.
                    var gridPixels = editor.visibleGridSpacing * editor.pixelsPerMetre
                    var originX = editor.planCanvasLeft + editor.planWidth * editor.pixelsPerMetre
                    var originY = editor.planCanvasTop + editor.planDepth * editor.pixelsPerMetre
                    for (var gx = ((originX % gridPixels) + gridPixels) % gridPixels; gx <= width; gx += gridPixels) {
                        ctx.beginPath()
                        ctx.moveTo(gx, 0)
                        ctx.lineTo(gx, height)
                        ctx.strokeStyle = "#eceef4"
                        ctx.lineWidth = 1
                        ctx.stroke()
                    }
                    for (var gy = ((originY % gridPixels) + gridPixels) % gridPixels; gy <= height; gy += gridPixels) {
                        ctx.beginPath()
                        ctx.moveTo(0, gy)
                        ctx.lineTo(width, gy)
                        ctx.strokeStyle = "#eceef4"
                        ctx.lineWidth = 1
                        ctx.stroke()
                    }
                    var scale = editor.pixelsPerMetre
                    var left = editor.planCanvasLeft
                    var top = editor.planCanvasTop

                    ctx.save()
                    ctx.translate(left + editor.planWidth * scale,
                                  top + editor.planDepth * scale)
                    ctx.scale(-scale, -scale)

                    var outline = editor.draft.floor.outline || []
                    // Free-wall floors paint only their closed rooms (below): the
                    // hull would show an L-shaped notch as floor nothing can use.
                    if (outline.length >= 3 && !editor.draft.floor.wallLayout) {
                        ctx.beginPath()
                        ctx.moveTo(outline[0].x, outline[0].z)
                        for (var oi = 1; oi < outline.length; ++oi)
                            ctx.lineTo(outline[oi].x, outline[oi].z)
                        ctx.closePath()
                        ctx.fillStyle = "#e5ecfb"
                        ctx.globalAlpha = 0.72
                        ctx.fill()
                        ctx.globalAlpha = 1
                        ctx.strokeStyle = "#b5c3e4"
                        ctx.lineWidth = 0.06
                        ctx.lineJoin = "round"
                        ctx.stroke()
                    }

                    var regions = editor.draft.floor.regions || []
                    for (var ri = 0; ri < regions.length; ++ri) {
                        var region = regions[ri]
                        var points = region.outline || []
                        if (points.length < 3)
                            continue
                        ctx.beginPath()
                        ctx.moveTo(points[0].x, points[0].z)
                        for (var pi = 1; pi < points.length; ++pi)
                            ctx.lineTo(points[pi].x, points[pi].z)
                        ctx.closePath()
                        ctx.fillStyle = ri === editor.selectedRegion ? "#d3e6ff" : "#eaf0fc"
                        ctx.globalAlpha = ri === editor.selectedRegion ? 0.86 : 0.36
                        ctx.fill()
                        ctx.globalAlpha = 1
                        ctx.strokeStyle = ri === editor.selectedRegion ? "#3284f5" : "#b7c5e5"
                        ctx.lineWidth = ri === editor.selectedRegion ? 0.045 : 0.025
                        ctx.stroke()
                    }

                    var walls = editor.draft.walls || []
                    for (var wi = 0; wi < walls.length; ++wi) {
                        var wall = walls[wi]
                        ctx.beginPath()
                        ctx.moveTo(wall.x1, wall.z1)
                        ctx.lineTo(wall.x2, wall.z2)
                        ctx.strokeStyle = wi === editor.selectedWall ? "#3284f5"
                                                 : wall.kind === "exterior" ? "#aab9dd" : "#aab4c9"
                        ctx.lineWidth = wi === editor.selectedWall ? 0.09
                                        : wall.kind === "exterior" ? 0.065 : 0.052
                        ctx.lineCap = "round"
                        ctx.stroke()

                        var dx = wall.x2 - wall.x1
                        var dz = wall.z2 - wall.z1
                        var wallLength = Math.hypot(dx, dz)
                        var angle = Math.atan2(dz, dx)
                        var openings = wall.openings || []
                        for (var op = 0; op < openings.length; ++op) {
                            var opening = openings[op]
                            var middle = (Number(opening.at) - 0.5) * wallLength
                            var openingWidth = Math.max(0.12, Number(opening.w) || 0.7)
                            var centerX = (wall.x1 + wall.x2) / 2 + Math.cos(angle) * middle
                            var centerZ = (wall.z1 + wall.z2) / 2 + Math.sin(angle) * middle
                            ctx.save()
                            ctx.translate(centerX, centerZ)
                            ctx.rotate(angle)
                            var openingSelected = wi === editor.selectedOpeningWall
                                    && op === editor.selectedOpening
                            ctx.strokeStyle = openingSelected ? "#3284f5" : "#dfe4ee"
                            ctx.lineWidth = 0.14
                            ctx.beginPath()
                            ctx.moveTo(-openingWidth / 2, 0)
                            ctx.lineTo(openingWidth / 2, 0)
                            ctx.stroke()
                            if (opening.type === "window") {
                                ctx.strokeStyle = openingSelected ? "#3284f5" : "#7893ad"
                                ctx.lineWidth = 0.025
                                ctx.beginPath()
                                ctx.moveTo(-openingWidth / 2, -0.045)
                                ctx.lineTo(openingWidth / 2, -0.045)
                                ctx.moveTo(-openingWidth / 2, 0.045)
                                ctx.lineTo(openingWidth / 2, 0.045)
                                ctx.stroke()
                            }
                            ctx.restore()
                        }
                    }

                    if (editor.tool === "geometry") {
                        ctx.save()
                        ctx.setLineDash([0.11, 0.08])
                        ctx.lineCap = "round"
                        ctx.strokeStyle = "#2c9d91"
                        ctx.lineWidth = 0.035
                        for (var sharedWallIndex = 0;
                             sharedWallIndex < walls.length; ++sharedWallIndex) {
                            if (!FloorPlanGeometry.isSharedWallEditable(
                                        editor.draft, sharedWallIndex))
                                continue
                            var sharedWall = walls[sharedWallIndex]
                            ctx.beginPath()
                            ctx.moveTo(sharedWall.x1, sharedWall.z1)
                            ctx.lineTo(sharedWall.x2, sharedWall.z2)
                            ctx.stroke()
                        }
                        ctx.setLineDash([])
                        ctx.restore()
                    }

                    var furniture = editor.draft.furniture || []
                    for (var fi = 0; fi < furniture.length; ++fi) {
                        var item = furniture[fi]
                        ctx.save()
                        ctx.translate(item.cx, item.cz)
                        ctx.rotate(-(Number(item.rot) || 0) * Math.PI / 180)
                        var fw = Math.max(0.18, Number(item.w) || 0.6)
                        var fd = Math.max(0.18, Number(item.d) || 0.6)
                        var round = Math.min(0.17, fd * 0.31, fw * 0.18)
                        if (fi === editor.selectedFurniture) {
                            ctx.strokeStyle = "#718aa9"
                            ctx.lineWidth = 0.045
                            roundedRect(ctx, -fw / 2 - 0.045, -fd / 2 - 0.045,
                                        fw + 0.09, fd + 0.09, round + 0.045)
                            ctx.stroke()
                        }
                        ctx.fillStyle = item.color || "#abb7ca"
                        ctx.strokeStyle = fi === editor.selectedFurniture ? "#687e9b" : "#8893a4"
                        ctx.lineWidth = 0.018
                        roundedRect(ctx, -fw / 2, -fd / 2, fw, fd, round)
                        ctx.fill()
                        ctx.stroke()
                        ctx.fillStyle = "rgba(255,255,255,0.44)"
                        if (item.type === "bed") {
                            roundedRect(ctx, -fw * 0.39, -fd * 0.40, fw * 0.78, fd * 0.20,
                                        Math.min(0.09, round * 0.72))
                            ctx.fill()
                            ctx.fillStyle = "rgba(139,145,160,0.18)"
                            roundedRect(ctx, -fw * 0.39, -fd * 0.06, fw * 0.78, fd * 0.38,
                                        Math.min(0.13, round * 0.8))
                            ctx.fill()
                        } else if (item.type === "sofa") {
                            roundedRect(ctx, -fw * 0.38, -fd * 0.24, fw * 0.76, fd * 0.55,
                                        Math.min(0.12, round * 0.74))
                            ctx.fill()
                        } else if (item.type === "chair") {
                            ctx.beginPath()
                            ctx.arc(0, 0, Math.min(fw, fd) * 0.23, 0, 2 * Math.PI)
                            ctx.fill()
                        } else if (item.type !== "nightstand") {
                            roundedRect(ctx, -fw * 0.37, -fd * 0.31, fw * 0.74, fd * 0.62,
                                        Math.min(0.095, round * 0.74))
                            ctx.fill()
                        }
                        ctx.restore()
                    }

                    if (editor.selectedRegion >= 0 && editor.selectedRegion < regions.length) {
                        var selectedRoomBorder = regions[editor.selectedRegion].outline || []
                        if (selectedRoomBorder.length >= 3) {
                            ctx.beginPath()
                            ctx.moveTo(selectedRoomBorder[0].x, selectedRoomBorder[0].z)
                            for (var selectedEdge = 1; selectedEdge < selectedRoomBorder.length; ++selectedEdge)
                                ctx.lineTo(selectedRoomBorder[selectedEdge].x,
                                           selectedRoomBorder[selectedEdge].z)
                            ctx.closePath()
                            ctx.strokeStyle = "#3284f5"
                            ctx.lineWidth = 0.08
                            ctx.lineJoin = "round"
                            ctx.stroke()
                        }
                    }

                    if (editor.pendingStart) {
                        if (editor.pendingEnd) {
                            ctx.beginPath()
                            ctx.moveTo(editor.pendingStart.x, editor.pendingStart.z)
                            ctx.lineTo(editor.pendingEnd.x, editor.pendingEnd.z)
                            ctx.strokeStyle = "#66809d"
                            ctx.lineWidth = 0.04
                            ctx.setLineDash([0.12, 0.08])
                            ctx.stroke()
                            ctx.setLineDash([])
                        }
                        ctx.fillStyle = "#4c8b9c"
                        ctx.beginPath()
                        ctx.arc(editor.pendingStart.x, editor.pendingStart.z, 0.085, 0, 2 * Math.PI)
                        ctx.fill()
                    }
                    if (editor.tool === "geometry") {
                        var handleRadius = 8 / scale
                        var outlineHandles = editor.draft.floor.wallLayout ? [] : outline
                        for (var outlineHandle = 0; outlineHandle < outlineHandles.length; ++outlineHandle) {
                            var outlinePoint = outlineHandles[outlineHandle]
                            ctx.beginPath()
                            ctx.arc(outlinePoint.x, outlinePoint.z, handleRadius, 0, 2 * Math.PI)
                            ctx.fillStyle = "#ffffff"
                            ctx.fill()
                            ctx.strokeStyle = "#3c71b8"
                            ctx.lineWidth = 0.025
                            ctx.stroke()
                        }
                        if (editor.selectedRegion >= 0 && editor.selectedRegion < regions.length) {
                            var selectedOutline = regions[editor.selectedRegion].outline || []
                            for (var roomHandle = 0; roomHandle < selectedOutline.length; ++roomHandle) {
                                var roomPoint = selectedOutline[roomHandle]
                                if (FloorPlanGeometry.isOnRingBoundary(roomPoint, outline))
                                    continue
                                ctx.beginPath()
                                ctx.arc(roomPoint.x, roomPoint.z, handleRadius, 0, 2 * Math.PI)
                                ctx.fillStyle = "#e1edff"
                                ctx.fill()
                                ctx.strokeStyle = "#6d8db9"
                                ctx.lineWidth = 0.025
                                ctx.stroke()
                            }
                        }
                    }
                    ctx.restore()
                }

                function roundedRect(ctx, x, y, width, height, radius) {
                    var r = Math.min(radius, width / 2, height / 2)
                    ctx.beginPath()
                    ctx.moveTo(x + r, y)
                    ctx.lineTo(x + width - r, y)
                    ctx.quadraticCurveTo(x + width, y, x + width, y + r)
                    ctx.lineTo(x + width, y + height - r)
                    ctx.quadraticCurveTo(x + width, y + height, x + width - r, y + height)
                    ctx.lineTo(x + r, y + height)
                    ctx.quadraticCurveTo(x, y + height, x, y + height - r)
                    ctx.lineTo(x, y + r)
                    ctx.quadraticCurveTo(x, y, x + r, y)
                    ctx.closePath()
                }
            }

            Repeater {
                model: editor.draft.floor.regions || []
                delegate: Text {
                    required property var modelData
                    readonly property var center: editor.regionCenter(modelData)
                    x: editor.planCanvasLeft
                       + (editor.planWidth - center.x) * editor.pixelsPerMetre - width / 2
                    y: editor.planCanvasTop
                       + (editor.planDepth - center.z) * editor.pixelsPerMetre - height / 2
                    width: 84
                    height: 18
                    text: editor.regionLabel(modelData)
                    color: "#65717f"
                    font.family: "Microsoft YaHei UI"
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    opacity: 0.95
                    z: 1
                }
            }

            Rectangle {
                id: wallMeasure
                objectName: "wallLengthBadge"
                readonly property var start: editor.pendingStart
                readonly property var end: editor.pendingEnd
                readonly property real metres: start && end ? Math.hypot(end.x-start.x, end.z-start.z) : 0
                readonly property bool horizontal: start && end ? Math.abs(end.x-start.x) >= Math.abs(end.z-start.z) : true
                visible: (editor.tool === "wall" || editor.tool === "roomDivider") && metres > 0.001
                width: wallLengthText.implicitWidth + 20
                height: 30
                x: start && end ? Math.max(4, Math.min(drawing.width-width-4,
                   editor.planCanvasLeft + (editor.planWidth-(start.x+end.x)/2)*editor.pixelsPerMetre
                   + (horizontal ? -width/2 : 14))) : 0
                y: start && end ? Math.max(4, Math.min(drawing.height-height-4,
                   editor.planCanvasTop + (editor.planDepth-(start.z+end.z)/2)*editor.pixelsPerMetre
                   - (horizontal ? height+14 : height/2))) : 0
                radius: 7
                color: "#f8ffffff"
                border.color: "#88a4c4"
                z: 2
                Text {
                    id: wallLengthText
                    objectName: "wallLengthLabel"
                    anchors.centerIn: parent
                    text: wallMeasure.metres.toFixed(2) + " 米"
                    color: "#315d89"
                    font.family: "Microsoft YaHei UI"
                    font.pixelSize: 13
                    font.bold: true
                }
            }

            MouseArea {
                id: canvasInput
                objectName: "editorCanvasInput"
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                property bool panning: false
                property real startPanX: 0
                property real startPanY: 0
                    cursorShape: editor.tool === "wall" || editor.tool === "roomDivider" ? Qt.CrossCursor
                             : editor.tool === "geometry" || editor.tool === "furniture" ? Qt.PointingHandCursor
                             : Qt.ArrowCursor
                property point pressPoint
                property var pressWorld
                property int dragOpening: -1
                property int dragOpeningWall: -1
                property string dragVertexScope: ""
                property int dragVertexRegion: -1
                property int dragVertex: -1
                property int dragSharedWall: -1
                property var dragStartPlan: null
                property point gesturePan
                property point gestureOrigin
                property bool furnitureGesture: false
                property bool wallContinuation: false
                // Set once the pointer leaves the system drag distance: a click
                // with 1 px of jitter must not move anything or add undo history.
                property bool pointerMoved: false
                property bool pendingFurnitureDrag: false
                property bool furniturePressDrag: false
                property bool pickupPress: false
                property point openingGrab

                function toPlan(point) {
                    return editor.canvasPoint(point.x, point.y)
                }

                onPressed: mouse => {
                    pressPoint = Qt.point(mouse.x, mouse.y)
                    pointerMoved = false
                    pendingFurnitureDrag = false
                    furniturePressDrag = false
                    pickupPress = false
                    gesturePan = Qt.point(editor.panX, editor.panY)
                    gestureOrigin = editor.coordinateOrigin
                    if (mouse.button !== Qt.LeftButton) {
                        panning = true; startPanX = editor.panX; startPanY = editor.panY
                        return
                    }
                    pressWorld = toPlan(pressPoint)
                    furnitureGesture = false
                    if (editor.tool === "wall" || editor.tool === "roomDivider") {
                        wallContinuation = editor.pendingStart !== null
                        if (!wallContinuation)
                            editor.pendingStart = editor.snappedPoint(pressWorld.x, pressWorld.z)
                        editor.pendingEnd = editor.wallStroke(editor.pendingStart, pressWorld).end
                        drawingCanvas.requestPaint()
                    }
                    if (editor.furnitureMoveEnabled) {
                        flushDrag()
                        editor.finishFurnitureMove(true)
                        furnitureGesture = true
                        return
                    }
                    if (editor.tool === "geometry") {
                        dragVertex = editor.findOutlineVertexAt(pressWorld.x, pressWorld.z)
                        if (dragVertex >= 0) {
                            dragVertexScope = "outline"
                            dragVertexRegion = -1
                            dragStartPlan = editor.clonePlan(editor.draft)
                        } else if (editor.selectedRegion >= 0) {
                            dragVertex = editor.findRegionVertexAt(
                                editor.selectedRegion, pressWorld.x, pressWorld.z)
                            if (dragVertex >= 0) {
                                dragVertexScope = "region"
                                dragVertexRegion = editor.selectedRegion
                                dragStartPlan = editor.clonePlan(editor.draft)
                            }
                        }
                        if (dragVertex < 0) {
                            var sharedHit = editor.findSharedWallAt(
                                        pressWorld.x, pressWorld.z)
                            if (sharedHit) {
                                dragSharedWall = sharedHit.wall
                                dragStartPlan = editor.clonePlan(editor.draft)
                                editor.selectedWall = sharedHit.wall
                                editor.selectedFurniture = -1
                                editor.selectedRegion = -1
                                editor.selectedOpeningWall = -1
                                editor.selectedOpening = -1
                                editor.notice = "拖动青色共享边可同步调整两侧房间"
                                drawingCanvas.requestPaint()
                            }
                        }
                        if (dragVertex < 0 && dragSharedWall < 0) {
                            var geometryPick = editor.chooseAt(pressWorld.x, pressWorld.z)
                            if (geometryPick === "room")
                                editor.notice = "已选中房间；再次拖动内部蓝色节点可调整边界"
                            else if (geometryPick === "wall")
                                editor.notice = "当前墙与房间边界存在分段或交接，暂不能整体拖动"
                        }
                    }
                    if (editor.tool === "select" || editor.tool === "room") {
                        // The first click only selects a piece (ring and actions
                        // appear); clicking the selected piece picks it up, and
                        // pressing and dragging moves it until release.
                        var shownFurniture = editor.showFurnitureActions ? editor.selectedFurniture : -1
                        var picked = editor.chooseAt(pressWorld.x, pressWorld.z)
                        if (picked === "furniture" && editor.tool === "select") {
                            if (editor.selectedFurniture === shownFurniture) {
                                editor.beginFurnitureMove(pressWorld)
                                pickupPress = true
                            } else {
                                pendingFurnitureDrag = true
                            }
                            furnitureGesture = true
                        }
                        if (picked === "opening" && editor.tool === "select") {
                            dragOpening = editor.selectedOpening
                            dragOpeningWall = editor.selectedOpeningWall
                            dragStartPlan = editor.clonePlan(editor.draft)
                            // Keep where the opening was grabbed instead of
                            // jumping its centre to the cursor on the first frame.
                            var grabbed = editor.openingCentre(dragStartPlan, dragOpeningWall, dragOpening)
                            openingGrab = Qt.point(grabbed.x - pressWorld.x, grabbed.z - pressWorld.z)
                        }
                        if (editor.tool === "room") {
                            if (picked === "room") editor.beginRoomMatch()
                            else if (picked !== "wall" && picked !== "furniture" && picked !== "opening") editor.notice = "点击房间内部进行匹配"
                        }
                    }
                    if (editor.tool === "door" || editor.tool === "window") {
                        var hit = editor.chooseAt(pressWorld.x, pressWorld.z, true)
                        if (hit === "wall") editor.addOpening(editor.tool, pressWorld.x, pressWorld.z)
                        else editor.notice = "点击墙线来放置门窗"
                    }
                }

                property point pendingDragPoint
                property bool hasPendingDrag: false
                Timer {
                    id: dragFrame
                    interval: 16
                    onTriggered: canvasInput.flushDrag()
                }
                function flushDrag() {
                    dragFrame.stop()
                    if (!hasPendingDrag) return
                    hasPendingDrag = false
                    updateDrag(pendingDragPoint)
                }
                onPositionChanged: mouse => {
                    if (pressed && !panning && !pointerMoved
                            && Math.hypot(mouse.x - pressPoint.x, mouse.y - pressPoint.y)
                               >= Qt.styleHints.startDragDistance) {
                        pointerMoved = true
                        if (pendingFurnitureDrag) {
                            pendingFurnitureDrag = false
                            editor.beginFurnitureMove(pressWorld)
                            furniturePressDrag = true
                            editor.notice = "拖动中，松开即固定；Esc 取消本次移动"
                        }
                    }
                    if (editor.furnitureMoveEnabled && !panning) {
                        pendingDragPoint = Qt.point(mouse.x, mouse.y)
                        hasPendingDrag = true
                        if (!dragFrame.running) dragFrame.start()
                        return
                    }
                    if (!pressed) {
                        if (editor.pendingStart && (editor.tool === "wall" || editor.tool === "roomDivider")) {
                            editor.pendingEnd = editor.wallStroke(editor.pendingStart, toPlan(Qt.point(mouse.x, mouse.y))).end
                            drawingCanvas.requestPaint()
                        }
                        return
                    }
                    if (panning) {
                        editor.panX = startPanX + mouse.x - pressPoint.x
                        editor.panY = startPanY + mouse.y - pressPoint.y
                        drawingCanvas.requestPaint(); return
                    }
                    pendingDragPoint = Qt.point(mouse.x, mouse.y)
                    hasPendingDrag = true
                    if (!dragFrame.running) dragFrame.start()
                }
                function updateDrag(mouse) {
                    if (editor.furnitureMoveEnabled && editor.furnitureMoveAnchor) {
                        var world = toPlan(Qt.point(mouse.x, mouse.y))
                        editor.moveFurniture(editor.selectedFurniture,
                            world.x + editor.furnitureMoveAnchor.x, world.z + editor.furnitureMoveAnchor.z)
                        return
                    }
                    if (dragVertex >= 0) {
                        var point = toPlan(Qt.point(mouse.x, mouse.y))
                        var origin = dragVertexScope === "outline"
                                ? dragStartPlan.floor.outline[dragVertex]
                                : dragStartPlan.floor.regions[dragVertexRegion].outline[dragVertex]
                        editor.moveGeometryVertex(dragVertexScope, dragVertexRegion, dragVertex,
                                                  origin.x + point.x - pressWorld.x,
                                                  origin.z + point.z - pressWorld.z,
                                                  dragStartPlan, false)
                    }
                    if (dragSharedWall >= 0) {
                        var edgePoint = toPlan(Qt.point(mouse.x, mouse.y))
                        editor.moveGeometrySharedWall(
                                    dragSharedWall,
                                    edgePoint.x - pressWorld.x,
                                    edgePoint.z - pressWorld.z,
                                    dragStartPlan, false)
                    }
                    if ((editor.tool === "wall" || editor.tool === "roomDivider" || editor.tool === "outline")
                            && Math.hypot(mouse.x - pressPoint.x, mouse.y - pressPoint.y) > 10) {
                        var end = toPlan(Qt.point(mouse.x, mouse.y))
                        if (editor.tool === "outline") {
                            editor.pendingStart = pressWorld
                            editor.pendingEnd = end
                        } else {
                            editor.pendingEnd = editor.wallStroke(editor.pendingStart, end).end
                        }
                        drawingCanvas.requestPaint()
                    }
                    if (dragOpening >= 0 && pointerMoved) {
                        var openingPoint = toPlan(Qt.point(mouse.x, mouse.y))
                        editor.moveOpeningAt(dragOpeningWall, dragOpening,
                                             openingPoint.x + openingGrab.x,
                                             openingPoint.z + openingGrab.y)
                    }
                }

                onCanceled: {
                    panning = false
                    dragFrame.stop()
                    hasPendingDrag = false
                    if (editor.tool === "wall" || editor.tool === "roomDivider") {
                        editor.pendingStart = null; editor.pendingEnd = null
                        drawingCanvas.requestPaint()
                    }
                    if (dragStartPlan) {
                        editor.finishEdit(dragStartPlan)
                        editor.coordinateOrigin = gestureOrigin
                        editor.panX = gesturePan.x; editor.panY = gesturePan.y
                    }
                    dragVertex = -1
                    dragVertexRegion = -1
                    dragVertexScope = ""
                    dragSharedWall = -1
                    dragOpening = -1
                    dragOpeningWall = -1
                    dragStartPlan = null
                    if (furniturePressDrag && editor.furnitureMoveEnabled)
                        editor.finishFurnitureMove(false)
                    furnitureGesture = false
                    pendingFurnitureDrag = false
                    furniturePressDrag = false
                    pickupPress = false
                }
                onReleased: mouse => {
                    if (panning) { panning = false; return }
                    if (hasPendingDrag) {
                        pendingDragPoint = Qt.point(mouse.x, mouse.y)
                        flushDrag()
                    }
                    if (furnitureGesture) {
                        furnitureGesture = false
                        pendingFurnitureDrag = false
                        // A drag commits on release; a plain click on the selected
                        // piece keeps it following the pointer until the next click.
                        if ((furniturePressDrag || (pickupPress && pointerMoved))
                                && editor.furnitureMoveEnabled)
                            editor.finishFurnitureMove(true)
                        furniturePressDrag = false
                        pickupPress = false
                        return
                    }
                    if (dragStartPlan && (dragVertex >= 0 || dragSharedWall >= 0)) {
                        if (dragVertexScope === "outline") {
                            var expanded = editor.clonePlan(editor.draft)
                            var shift = PlanDocument.expand(expanded)
                            editor.finishEdit(expanded, shift)
                        }
                        var issue = planValidator
                                ? String(planValidator.validationError(editor.draft) || "")
                                : "户型校验器尚未就绪"
                        if (issue.length) {
                            editor.finishEdit(dragStartPlan)
                            editor.coordinateOrigin = gestureOrigin
                            editor.panX = gesturePan.x; editor.panY = gesturePan.y
                            editor.notice = "该位置会形成无效户型，已恢复拖动前状态"
                        }
                    }
                    var endWorld = toPlan(Qt.point(mouse.x, mouse.y))
                    if (editor.tool === "furniture") {
                        editor.placeFurniture(editor.furnitureType, endWorld.x, endWorld.z,
                                              editor.furnitureKey)
                    } else if (editor.tool === "outline") {
                        editor.createOutline(pressWorld, endWorld)
                        editor.pendingStart = null; editor.pendingEnd = null
                        drawingCanvas.requestPaint()
                    }
                    if (dragVertex >= 0) {
                        if (JSON.stringify(editor.draft) !== JSON.stringify(dragStartPlan)) {
                            editor.recordUndo(dragStartPlan, gestureOrigin)
                        }
                        dragVertex = -1
                        dragVertexRegion = -1
                        dragVertexScope = ""
                        dragStartPlan = null
                    }
                    if (dragSharedWall >= 0) {
                        if (JSON.stringify(editor.draft) !== JSON.stringify(dragStartPlan)) {
                            editor.recordUndo(dragStartPlan, gestureOrigin)
                        }
                        dragSharedWall = -1
                        dragStartPlan = null
                    }
                    if (editor.tool === "wall" || editor.tool === "roomDivider") {
                        var requireRoom = editor.tool === "roomDivider"
                        if (Math.hypot(mouse.x - pressPoint.x, mouse.y - pressPoint.y) > 10 || wallContinuation) {
                            editor.drawWall(editor.pendingStart, endWorld, requireRoom)
                            editor.pendingStart = null
                            drawingCanvas.requestPaint()
                        } else {
                            editor.notice = requireRoom
                                    ? "起点已记录；移动鼠标到同一房间另一侧边界，再点击完成"
                                    : "移动鼠标查看墙长，再点击完成；墙体自动横平竖直并吸附 " + editor.gridSpacing + " 米网格"
                            drawingCanvas.requestPaint()
                        }
                        editor.pendingEnd = null
                        drawingCanvas.requestPaint()
                    }
                    if (dragOpening >= 0) {
                        var openingPlan = editor.clonePlan(editor.draft)
                        var originalOpening = dragStartPlan.walls[dragOpeningWall].openings[dragOpening]
                        var movedOpening = openingPlan.walls[dragOpeningWall].openings[dragOpening]
                        if (originalOpening.at !== movedOpening.at) {
                            editor.recordUndo(dragStartPlan, gestureOrigin)
                        }
                        dragOpening = -1
                        dragOpeningWall = -1
                        dragStartPlan = null
                    }
                }
                onWheel: event => {
                    var before = editor.canvasPoint(event.x, event.y)
                    var delta = event.angleDelta.y || event.pixelDelta.y
                    editor.zoom = Math.max(0.01, Math.min(100,
                        editor.zoom * Math.pow(1.12, delta / 120)))
                    var sx = editor.planCanvasLeft + (editor.planWidth - before.x) * editor.pixelsPerMetre
                    var sy = editor.planCanvasTop + (editor.planDepth - before.z) * editor.pixelsPerMetre
                    editor.panX += event.x - sx; editor.panY += event.y - sy
                    event.accepted = true
                    drawingCanvas.requestPaint()
                }
            }
        }

        Rectangle {
            anchors.right: parent.right
            anchors.rightMargin: 26
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 22
            width: 188
            height: 56
            radius: 28
            color: "#ffffff"
            border.color: "#eef0f3"

            Row {
                anchors.centerIn: parent
                spacing: 8
                ToolAction {
                    objectName: "undoButton"
                    text: "撤销"
                    contentItem: AppIcon { name: "undo"; color: parent.enabled ? "#586473" : "#aeb3ba"; implicitWidth: 18; implicitHeight: 18 }
                    Accessible.name: "撤销"
                    tone: "quiet"
                    enabled: editor.undoStack.length > 0
                    onClicked: editor.undo()
                }
                ToolAction {
                    objectName: "deleteOnCanvasButton"
                    text: "删除选择"
                    contentItem: AppIcon { name: "delete"; color: "#9f6f70"; implicitWidth: 18; implicitHeight: 18 }
                    Accessible.name: "删除选择"
                    tone: "quiet"
                    onClicked: editor.removeSelection()
                }
                ToolAction {
                    objectName: "redoButton"
                    text: "重做"
                    contentItem: AppIcon { name: "redo"; color: parent.enabled ? "#586473" : "#aeb3ba"; implicitWidth: 18; implicitHeight: 18 }
                    Accessible.name: "重做"
                    tone: "quiet"
                    enabled: editor.redoStack.length > 0
                    onClicked: editor.redo()
                }
            }
        }

        ToolAction {
            objectName: "floorLevelButton"
            x: toolPanel.x + toolPanel.width + 16
            y: parent.height - height - 22
            text: editor.activeFloorName + "⌄"
            tone: "quiet"
            Accessible.name: "楼层：" + editor.activeFloorName
            onClicked: floorMenu.open()
        }
    }

    Item {
        id: rotationRing
        objectName: "furnitureRotationRing"
        visible: editor.showFurnitureActions && !editor.furnitureMoveEnabled
                 && editor.selectedFurniture >= 0 && editor.selectedFurniture < editor.draft.furniture.length
        readonly property var item: visible ? editor.draft.furniture[editor.selectedFurniture] : ({cx:0,cz:0,w:1,d:1,rot:0})
        readonly property real radius: Math.max(44, Math.hypot(item.w, item.d) * editor.pixelsPerMetre / 2 + 24)
        width: radius * 2; height: width
        x: editor.planCanvasLeft + (editor.planWidth-item.cx)*editor.pixelsPerMetre - radius
        y: editor.planCanvasTop + (editor.planDepth-item.cz)*editor.pixelsPerMetre - radius
        z: 5
        Rectangle {
            anchors.fill: parent; radius: width/2
            color: "transparent"; border.width: 1; border.color: "#66718aa9"
        }
        Rectangle {
            objectName: "furnitureRotationHandle"
            width: 36; height: 36; radius: 18
            x: rotationRing.radius + Math.sin(rotationRing.item.rot * Math.PI/180)*rotationRing.radius - 18
            y: rotationRing.radius - Math.cos(rotationRing.item.rot * Math.PI/180)*rotationRing.radius - 18
            color: rotationInput.pressed ? "#496b91" : "#ffffff"
            border.color: "#718aa9"
            Accessible.role: Accessible.Button
            Accessible.name: "按住并拖动旋转家具"
            AppIcon { anchors.centerIn: parent; name: "reload"; width: 21; height: 21; color: rotationInput.pressed ? "white" : "#496b91" }
            MouseArea {
                id: rotationInput
                anchors.fill: parent
                preventStealing: true
                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                property var original: null
                property real startAngle: 0
                property real originalAngle: 0
                function angleAt(mouse) {
                    var p = mapToItem(rotationRing, mouse.x, mouse.y)
                    return Math.atan2(p.x-rotationRing.radius, rotationRing.radius-p.y)*180/Math.PI
                }
                onPressed: mouse => {
                    original = editor.clonePlan(editor.draft)
                    startAngle = angleAt(mouse); originalAngle = Number(rotationRing.item.rot) || 0
                }
                // 15° steps (so 90° is easy to hit); hold Shift to rotate freely.
                function targetAngle(mouse) {
                    var angle = originalAngle + angleAt(mouse) - startAngle
                    return (mouse.modifiers & Qt.ShiftModifier) ? angle : Math.round(angle / 15) * 15
                }
                onPositionChanged: mouse => {
                    if (pressed) editor.setFurnitureAngle(targetAngle(mouse))
                }
                onReleased: mouse => {
                    editor.setFurnitureAngle(targetAngle(mouse))
                    if (JSON.stringify(original) !== JSON.stringify(editor.draft)) {
                        var storeIssue = editor.furnitureStoreIssue(editor.draft)
                        if (storeIssue) {
                            editor.finishEdit(original)
                            original = null
                            editor.notice = "旋转后" + storeIssue + "，已恢复原角度"
                            return
                        }
                        editor.recordUndo(original)
                    }
                    original = null
                    editor.notice = "旋转已固定，可继续拖动圆形手柄调整"
                }
                onCanceled: { if (original) editor.finishEdit(original); original = null }
            }
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter; y: -40
            text: Math.round(rotationRing.item.rot || 0) + "° · 拖动圆钮旋转，每 15° 吸附，按住 Shift 连续"
            color: "#5f7490"; font.pixelSize: 11
        }
    }

    Rectangle {
        id: furnitureActions
        objectName: "furnitureActions"
        visible: editor.showFurnitureActions && editor.selectedFurniture >= 0
                 && editor.selectedFurniture < editor.draft.furniture.length
        readonly property var selected: visible ? editor.draft.furniture[editor.selectedFurniture] : ({cx:0,cz:0})
        x: Math.max(toolPanel.x + toolPanel.width + 12, Math.min(editor.width - width - 12,
               editor.planCanvasLeft + (editor.planWidth - selected.cx) * editor.pixelsPerMetre - width / 2))
        y: Math.max(110, Math.min(editor.height - height - 90,
               editor.planCanvasTop + (editor.planDepth - selected.cz) * editor.pixelsPerMetre + 32))
        width: actionRow.implicitWidth + 16; height: 52
        color: "#ffffff"; radius: 12; border.color: "#d4dde8"
        z: 6
        MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }
        Row {
            id: actionRow
            anchors.centerIn: parent
            spacing: 3
            Text { text: editor.furnitureMoveEnabled ? "移动中 · 再次点击固定" : editor.furnitureLabel(furnitureActions.selected.type); height: 36; verticalAlignment: Text.AlignVCenter; color: "#687589"; font.pixelSize: 11 }
            ToolAction { objectName: "rotateFurnitureButton"; text: "旋转 90°"; onClicked: editor.rotateFurniture(90) }
            ToolAction { objectName: "resetFurnitureButton"; text: "重置角度"; onClicked: editor.resetFurnitureAngle() }
            ToolAction { objectName: "furnitureActionDelete"; text: "删除"; tone: "danger"; onClicked: editor.removeSelection() }
        }
    }

    Rectangle {
        objectName: "paletteDragPreview"
        visible: editor.paletteDragging
        x: editor.paletteDragPoint.x + 12; y: editor.paletteDragPoint.y + 12
        width: dragLabel.implicitWidth + 24; height: 38
        color: "#eeffffff"; border.color: "#91a9c6"; radius: 10; z: 30
        Text { id: dragLabel; anchors.centerIn: parent; text: editor.paletteDragLabel || editor.furnitureLabel(editor.paletteDragType); color: "#486079"; font.pixelSize: 12 }
    }

    // Save results, conflicts and reverted drags used to reach only the hint
    // at the bottom of the side panel, which is off-screen at the default
    // window size and hidden while anything is selected. Echo every new
    // message over the canvas for a few seconds.
    Rectangle {
        id: noticeBanner
        objectName: "editorNoticeBanner"
        property bool shown: false
        readonly property real areaLeft: toolPanel.x + toolPanel.width + 16
        readonly property real areaWidth: Math.max(160, editor.width - areaLeft - 16)
        visible: shown && editor.notice.length > 0
        width: Math.min(areaWidth, noticeMetrics.advanceWidth + 36)
        height: noticeText.implicitHeight + 20
        x: areaLeft + (areaWidth - width) / 2
        y: topBar.height + 12
        radius: 12
        color: "#f7ffffff"
        border.color: "#d4dde8"
        z: 25
        Accessible.role: Accessible.AlertMessage
        Accessible.name: editor.notice
        TextMetrics { id: noticeMetrics; font: noticeText.font; text: editor.notice }
        Text {
            id: noticeText
            objectName: "editorNoticeText"
            anchors.centerIn: parent
            width: parent.width - 36
            text: editor.notice
            wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            color: "#4f5b6b"
            font.pixelSize: 12
        }
        // No MouseArea: the banner must never swallow clicks meant for the canvas.
        Timer { id: noticeTimer; interval: 4000; onTriggered: noticeBanner.shown = false }
        Connections {
            target: editor
            function onNoticeRevisionChanged() {
                noticeBanner.shown = true
                noticeTimer.restart()
            }
        }
    }

    Popup {
        id: floorMenu
        objectName: "editorFloorMenu"
        x: toolPanel.x + toolPanel.width + 16
        y: editor.height - height - 75
        width: 200
        height: Math.min(340, floorChoices.implicitHeight + 24)
        padding: 12
        background: Rectangle { color: "#ffffff"; radius: 14; border.color: "#d8dfe8" }
        ScrollView {
            anchors.fill: parent
            clip: true
            Column {
                id: floorChoices
                width: floorMenu.availableWidth
                spacing: 4
                Repeater {
                    model: editor.floorDrafts
                    delegate: ToolAction {
                        required property var modelData
                        required property int index
                        width: floorChoices.width
                        text: modelData.name
                        tone: index === editor.activeFloor ? "selected" : "quiet"
                        onClicked: { editor.switchFloor(index); floorMenu.close() }
                    }
                }
                ToolAction {
                    objectName: "addFloorButton"; width: parent.width; text: "＋ 添加楼层"
                    enabled: editor.floorDrafts.length < editor.maximumFloors
                    onClicked: { floorMenu.close(); addFloorDialog.open() }
                }
            }
        }
    }

    Dialog {
        id: clearFloorDialog
        objectName: "clearFloorDialog"
        anchors.centerIn: parent
        title: "清空" + editor.activeFloorName + "？"
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        Label { text: "将清除当前楼层的房间、墙体和家具。清空后可撤销恢复。"; wrapMode: Text.WordWrap; width: 340 }
        onAccepted: editor.clearFloor()
    }

    Dialog {
        id: addFloorDialog
        objectName: "addFloorDialog"
        anchors.centerIn: parent
        title: "添加楼层？"
        modal: true
        standardButtons: Dialog.Yes | Dialog.No
        Label { text: "新楼层从空白图纸开始，各楼层分别编辑和预览 3D。"; wrapMode: Text.WordWrap; width: 320 }
        onAccepted: editor.addFloor()
    }

    Popup {
        id: roomMatchDialog
        objectName: "roomMatchDialog"
        anchors.centerIn: parent
        width: Math.min(400, editor.width - 40)
        height: Math.min(440, editor.height - 40)
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: 18; color: "#fcfbf9"; border.color: "#e1ddd7" }

        padding: 22
        Column {
            id: roomMatchHeader
            width: parent.width
            spacing: 12
            Text { text: "指定房间"; color: "#37404d"; font.pixelSize: 18; font.weight: Font.DemiBold }
            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                text: "使用当前家庭首页设置的房间名称。云端房间会同时绑定设备；本地房间仅设置名称。"
                color: "#858b94"; font.pixelSize: 11
            }
        }
        ScrollView {
            anchors.top: roomMatchHeader.bottom
            anchors.topMargin: 14
            anchors.bottom: skipRoomName.top
            anchors.bottomMargin: 14
            width: parent.width
            contentWidth: availableWidth
            clip: true
            Column {
                width: parent.width
                spacing: 8
                Repeater {
                    id: roomTypesRepeater
                    objectName: "roomTypesRepeater"
                    model: editor.roomChoices
                    delegate: ToolAction {
                        required property var modelData
                        required property int index
                        objectName: "roomType_" + index
                        width: parent.width
                        text: modelData.label
                        tone: "soft"
                        onClicked: editor.matchRoom(modelData.key)
                    }
                }
                Text {
                    width: parent.width
                    visible: !editor.roomChoices.length
                    text: "暂无可选房间，请先在首页添加或同步。也可以暂不命名，继续设计。"
                    color: "#858b94"; font.pixelSize: 12; wrapMode: Text.WordWrap
                }
            }
        }
        ToolAction {
            id: skipRoomName
            objectName: "skipRoomNameButton"
            anchors.bottom: parent.bottom
            width: parent.width
            text: "暂不命名"
            tone: "soft"
            onClicked: editor.matchRoom("")
        }

        onClosed: editor.matchingRegion = ""
        Component.onCompleted: visible = false
    }

    onMatchingRegionChanged: {
        if (matchingRegion.length)
            roomMatchDialog.open()
        else if (roomMatchDialog.opened)
            roomMatchDialog.close()
    }

    Component.onCompleted: loadPlan(floorPlan)

    Shortcut {
        sequence: "Escape"
        enabled: editor.escapeShortcutEnabled && !editor.interactionDialogOpen
        onActivated: editor.cancelInteraction()
    }

    Shortcut {
        sequence: "Delete"
        context: Qt.WindowShortcut
        enabled: !roomMatchDialog.opened
        onActivated: editor.removeSelection()
    }
    Shortcut {
        sequence: "Backspace"
        context: Qt.WindowShortcut
        enabled: !roomMatchDialog.opened
        onActivated: editor.removeSelection()
    }
    Shortcut {
        sequence: "Ctrl+Z"
        context: Qt.WindowShortcut
        enabled: !roomMatchDialog.opened
        onActivated: editor.undo()
    }
    Shortcut {
        sequence: "Ctrl+Y"
        context: Qt.WindowShortcut
        enabled: !roomMatchDialog.opened
        onActivated: editor.redo()
    }

    component ToolAction: Button {
        id: action
        property string tone: "quiet"
        implicitHeight: 36
        implicitWidth: Math.max(56, (contentItem ? contentItem.implicitWidth : 0) + 24)
        padding: 10
        focusPolicy: Qt.StrongFocus
        Accessible.name: text
        contentItem: Text {
            id: actionText
            text: action.text
            color: !action.enabled ? "#aeb3ba"
                   : action.tone === "accent" ? "#ffffff"
                   : action.tone === "danger" ? "#9f6f70" : "#586473"
            font.family: "Microsoft YaHei UI"
            font.pixelSize: 12
            font.weight: action.tone === "accent" ? Font.DemiBold : Font.Medium
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            color: action.tone === "accent" ? (action.down ? "#627c9b" : "#718aa7")
                   : action.tone === "selected" ? "#e8edf3"
                   : action.tone === "danger" ? (action.hovered ? "#faeeee" : "#f8f2f1")
                   : action.tone === "soft" ? (action.hovered ? "#f0eee9" : "#f6f4f0")
                   : action.hovered ? "#f1efeb" : "transparent"
            radius: action.tone === "accent" ? 10 : 8
            border.color: action.activeFocus ? "#99a9bc"
                          : action.tone === "selected" ? "#cbd3df" : "transparent"
            border.width: action.activeFocus || action.tone === "selected" ? 1 : 0
        }
    }

    component PaletteTile: Button {
        id: paletteAction
        property string kind: modelType
        property string modelType: ""
        // Catalog entry: small and large dining tables share one stored type,
        // so defaults and highlighting key off this instead.
        property string catalogKey: modelType
        property string label: ""
        property bool selected: false
        implicitWidth: 148
            property real tileHeight: modelType.length ? 122 : 96
            implicitHeight: tileHeight
        padding: 8
        focusPolicy: Qt.StrongFocus
        Accessible.name: label
        MouseArea {
            anchors.fill: parent
            enabled: paletteAction.modelType.length > 0
            preventStealing: true
            property point start
            onPressed: mouse => { start = Qt.point(mouse.x, mouse.y) }
            onPositionChanged: mouse => {
                if (!pressed) return
                if (!editor.paletteDragging && Math.hypot(mouse.x - start.x, mouse.y - start.y)
                        < Qt.styleHints.startDragDistance) return
                editor.paletteDragging = true
                editor.paletteDragType = paletteAction.modelType
                editor.paletteDragLabel = paletteAction.label
                editor.paletteDragPoint = mapToItem(editor, mouse.x, mouse.y)
            }
            onReleased: mouse => {
                var p = mapToItem(editor, mouse.x, mouse.y)
                if (editor.paletteDragging) {
                    if (p.x > toolPanel.x + toolPanel.width + 8 && p.x < editor.width
                            && p.y > topBar.height && p.y < editor.height - 80) {
                        var world = editor.canvasPoint(p.x, p.y)
                        editor.placeFurniture(paletteAction.modelType, world.x, world.z,
                                              paletteAction.catalogKey)
                    }
                } else {
                    editor.furnitureType = paletteAction.modelType
                    editor.furnitureKey = paletteAction.catalogKey
                    editor.setTool("furniture")
                }
                editor.paletteDragging = false
            }
            onCanceled: editor.paletteDragging = false
        }
        contentItem: Column {
            spacing: 4
            anchors.centerIn: parent
            Canvas {
                id: tilePreview
                visible: true
                width: 60
                height: 42
                anchors.horizontalCenter: parent.horizontalCenter
                Component.onCompleted: requestPaint()
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    ctx.save()
                    ctx.scale(width / 60, height / 42)
                    ctx.lineWidth = 1.1
                    ctx.strokeStyle = "#9da9bd"
                    ctx.fillStyle = "#cbd4e4"

                    function rounded(x, y, w, h, r, fill) {
                        var radius = Math.min(r, w / 2, h / 2)
                        ctx.beginPath()
                        ctx.moveTo(x + radius, y)
                        ctx.lineTo(x + w - radius, y)
                        ctx.quadraticCurveTo(x + w, y, x + w, y + radius)
                        ctx.lineTo(x + w, y + h - radius)
                        ctx.quadraticCurveTo(x + w, y + h, x + w - radius, y + h)
                        ctx.lineTo(x + radius, y + h)
                        ctx.quadraticCurveTo(x, y + h, x, y + h - radius)
                        ctx.lineTo(x, y + radius)
                        ctx.quadraticCurveTo(x, y, x + radius, y)
                        ctx.closePath()
                        if (fill) ctx.fill()
                        ctx.stroke()
                    }
                    function line(x1, y1, x2, y2) {
                        ctx.beginPath()
                        ctx.moveTo(x1, y1)
                        ctx.lineTo(x2, y2)
                        ctx.stroke()
                    }
                    function circle(x, y, radius) {
                        ctx.beginPath()
                        ctx.arc(x, y, radius, 0, Math.PI * 2)
                        ctx.fill()
                        ctx.stroke()
                    }

                    var kind = paletteAction.kind
                    ctx.fillStyle = "#cbd4e4"
                    if (kind === "wall" || kind === "room") {
                        ctx.strokeStyle = "#aeb8c8"
                        ctx.lineWidth = 3
                        ctx.strokeRect(14, 5, 32, 32)
                        if (kind === "room") {
                            ctx.lineWidth = 1.5
                            line(30, 5, 30, 37)
                            line(14, 21, 46, 21)
                        }
                    } else if (kind === "door") {
                        ctx.lineWidth = 2
                        line(18, 6, 18, 36)
                        line(18, 6, 42, 6)
                        ctx.beginPath()
                        ctx.arc(18, 6, 24, 0, Math.PI / 2)
                        ctx.stroke()
                        circle(20, 8, 1)
                    } else if (kind === "window") {
                        ctx.lineWidth = 2
                        ctx.strokeRect(12, 7, 36, 28)
                        line(30, 7, 30, 35)
                        line(12, 21, 48, 21)
                    } else if (kind === "sofa") {
                        rounded(10, 6, 40, 31, 7, true)
                        ctx.fillStyle = "#dfe5ef"
                        rounded(17, 11, 26, 20, 6, true)
                        ctx.fillStyle = "#bbc6d9"
                        line(30, 12, 30, 29)
                        rounded(13, 8, 5, 27, 2, true)
                        rounded(42, 8, 5, 27, 2, true)
                    } else if (kind === "bed") {
                        rounded(10, 4, 40, 34, 6, true)
                        ctx.fillStyle = "#e7eaf0"
                        rounded(14, 8, 14, 9, 3, true)
                        rounded(32, 8, 14, 9, 3, true)
                        ctx.fillStyle = "#bdc9dc"
                        rounded(13, 19, 34, 11, 3, true)
                        line(30, 19, 30, 30)
                    } else if (kind === "dining_table") {
                        ctx.fillStyle = "#b7c3d7"
                        rounded(15, 10, 30, 22, 5, true)
                        ctx.fillStyle = "#dce2ed"
                        rounded(19, 13, 22, 16, 4, true)
                        ctx.fillStyle = "#c4cddd"
                        ;[9, 30, 51].forEach(x => { rounded(x - 4, 6, 8, 6, 3, true); rounded(x - 4, 30, 8, 6, 3, true) })
                    } else if (kind === "chair") {
                        rounded(20, 5, 20, 11, 5, true)
                        rounded(17, 14, 26, 22, 8, true)
                        ctx.fillStyle = "#e1e6ee"
                        rounded(21, 18, 18, 14, 6, true)
                    } else if (kind === "coffee_table") {
                        ctx.fillStyle = "#c0cadd"
                        rounded(13, 10, 34, 24, 10, true)
                        ctx.fillStyle = "#dfe4ed"
                        rounded(17, 13, 26, 18, 8, true)
                    } else if (kind === "tv_stand" || kind === "desk") {
                        ctx.fillStyle = "#bcc7da"
                        rounded(8, 9, 44, 25, 5, true)
                        ctx.fillStyle = "#dce2ed"
                        rounded(12, 12, 36, 19, 4, true)
                        ctx.strokeStyle = "#a4b0c4"
                        line(30, 13, 30, 30)
                        if (kind === "desk") {
                            ctx.fillStyle = "#c8d1e1"
                            rounded(22, 31, 16, 6, 3, true)
                        }
                    } else if (kind === "wardrobe" || kind === "cabinet") {
                        ctx.fillStyle = "#c3cddd"
                        rounded(13, 4, 34, 34, 5, true)
                        ctx.fillStyle = "#dce2ec"
                        rounded(17, 8, 13, 26, 3, true)
                        rounded(31, 8, 12, 26, 3, true)
                        ctx.strokeStyle = "#9eabc0"
                        circle(27, 21, 0.8)
                        circle(33, 21, 0.8)
                    } else if (kind === "stove") {
                        rounded(13, 4, 34, 34, 6, true)
                        ctx.fillStyle = "#e4e8ef"
                        circle(22, 14, 5)
                        circle(38, 14, 5)
                        circle(22, 29, 5)
                        circle(38, 29, 5)
                    } else if (kind === "machine") {
                        rounded(15, 4, 30, 34, 6, true)
                        ctx.fillStyle = "#e5e9f0"
                        circle(30, 23, 9)
                        ctx.fillStyle = "#b7c3d6"
                        circle(30, 23, 5)
                        ctx.strokeStyle = "#a2aec1"
                        line(21, 10, 39, 10)
                    } else if (kind === "toilet") {
                        rounded(21, 4, 18, 9, 3, true)
                        ctx.fillStyle = "#dfe5ee"
                        rounded(18, 13, 24, 24, 10, true)
                        ctx.fillStyle = "#f5f6f8"
                        rounded(23, 17, 14, 15, 7, true)
                    } else if (kind === "fridge") {
                        rounded(17, 2, 26, 38, 4, true)
                        line(17, 15, 43, 15); line(22, 7, 22, 11); line(22, 21, 22, 31)
                    } else if (kind === "washing_machine") {
                        rounded(13, 4, 34, 34, 4, true)
                        line(13, 12, 47, 12); circle(30, 25, 10)
                    }
                    ctx.restore()
                }
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: paletteAction.label
                color: paletteAction.enabled ? "#56606d" : "#aeb3ba"
                font.family: "Microsoft YaHei UI"
                 font.pixelSize: paletteAction.modelType.length ? 12 : 11
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
        background: Rectangle {
            color: paletteAction.selected ? "#f3f6fa"
                   : paletteAction.hovered ? "#fafbfc" : "#ffffff"
            radius: 14
            border.color: paletteAction.selected ? "#dce3ed"
                          : paletteAction.hovered ? "#eff1f4" : "transparent"
            border.width: paletteAction.selected || paletteAction.hovered ? 1 : 0
        }
    }

    function furnitureLabel(type) {
        var names = { sofa: "圆角沙发", bed: "软包床", dining_table: "餐桌",
                      chair: "餐椅", coffee_table: "茶几", tv_stand: "电视柜",
                      desk: "书桌", wardrobe: "衣柜", nightstand: "床头柜",
                      kitchen_counter: "厨房柜", cabinet: "储物柜",
                      office_chair: "办公椅", stove: "灶台", fridge: "冰箱",
                      washing_machine: "洗衣机", toilet: "马桶" }
        return names[type] || "家具"
    }
}
