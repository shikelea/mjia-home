import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../icons"

Item {
    id: page
    objectName: "automationPage"
    signal backRequested()
    signal threeDRequested()
    signal myRequested()
    property real uiScale: 1
    property var edges: []
    property string selectedNode: ""
    property string connectingSource: ""
    property point connectionPoint: Qt.point(0, 0)
    property real zoom: Math.min(1, Math.max(0.6, (width - 260) / 760))
    property bool dirty: false
    property bool saving: false
    property int geometryRevision: 0
    property string processFilter: ""
    property string localMessage: ""
    property string saveError: ""
    property string paletteKind: ""
    property point palettePoint: Qt.point(0, 0)
    property bool paletteDragging: false
    readonly property bool monitorVisible: visible && Window.window !== null
        && Window.window.visible && Window.window.visibility !== Window.Minimized
    onMonitorVisibleChanged: Automation.set_editor_visible(monitorVisible)
    readonly property var filteredProcesses: {
        const query = processFilter.trim().toLowerCase()
        return (Automation.processes || []).filter(item => !query || item.name.toLowerCase().includes(query))
    }
    readonly property real sceneWidth: {
        const revision = geometryRevision
        let extent = viewport.width / zoom
        for (let i = 0; i < nodes.count; i++) extent = Math.max(extent, nodes.get(i).px + 440)
        return extent
    }
    readonly property real sceneHeight: {
        const revision = geometryRevision
        let extent = viewport.height / zoom
        for (let i = 0; i < nodes.count; i++) extent = Math.max(extent, nodes.get(i).py + 520)
        return extent
    }
    readonly property var nodePositions: {
        const revision = geometryRevision
        const positions = ({})
        for (let i = 0; i < nodes.count; i++) {
            const node = nodes.get(i)
            positions[node.nodeId] = {x: node.px, y: node.py}
        }
        return positions
    }
    ListModel { id: nodes; dynamicRoles: true }
    function identifier(prefix) { return prefix + Date.now().toString(36) + Math.random().toString(36).slice(2, 8) }
    function nodeIndex(id) {
        for (let i = 0; i < nodes.count; i++) if (nodes.get(i).nodeId === id) return i
        return -1
    }
    function nodeData(id) { const i = nodeIndex(id); return i < 0 ? null : nodes.get(i) }
    function nodeTitle(id) {
        const node = nodeData(id)
        if (!node) return ""
        if (node.kind === "process") return node.config.process_label || node.config.process_name || "选择应用"
        if (node.kind === "scene") {
            const scene = (App.scenes || []).find(item => item.scene_id === node.config.scene_id && item.home_id === node.config.home_id)
            return scene ? scene.name : "运行场景"
        }
        const device = (App.devices || []).find(item => item.did === node.config.did)
        return device ? device.name : "调节设备"
    }
    function changed() { dirty = true; localMessage = ""; saveError = ""; geometryRevision++; connections.requestPaint() }
    function addNode(kind, x, y) {
        const id = identifier("node-")
        nodes.append({nodeId: id, kind: kind,
            px: Math.max(24, Math.round(x / 16) * 16), py: Math.max(24, Math.round(y / 16) * 16), config: {}})
        selectedNode = id
        changed()
        return id
    }
    function addAtCenter(kind) {
        return addNode(kind, (viewport.contentX + 48) / zoom + nodes.count % 3 * 32,
                       (viewport.contentY + 48) / zoom + nodes.count % 3 * 32)
    }
    function moveNode(id, x, y) {
        const i = nodeIndex(id)
        if (i < 0) return
        nodes.setProperty(i, "px", Math.max(16, Math.min(100000, x)))
        nodes.setProperty(i, "py", Math.max(16, Math.min(100000, y)))
        changed()
    }
    function replaceConfig(id, config) {
        const i = nodeIndex(id)
        if (i < 0) return
        nodes.setProperty(i, "config", config)
        changed()
    }
    function updateConfig(id, key, value) {
        const node = nodeData(id)
        if (!node) return
        const config = Object.assign({}, node.config)
        config[key] = value
        replaceConfig(id, config)
    }
    function removeNode(id) {
        const i = nodeIndex(id)
        if (i < 0) return
        edges = edges.filter(edge => edge.source !== id && edge.target !== id)
        if (connectingSource === id) connectingSource = ""
        nodes.remove(i)
        selectedNode = ""
        changed()
    }
    function beginConnection(id) {
        const node = nodeData(id)
        if (!node || node.kind !== "process") return
        connectingSource = id
        connectionPoint = Qt.point(node.px + 330, node.py + 25)
        localMessage = "连接到动作组件左侧的圆点，按 Esc 取消"
        connections.requestPaint()
    }
    function updateConnection(x, y) { connectionPoint = Qt.point(x, y); connections.requestPaint() }
    function connectTo(id) {
        const target = nodeData(id)
        if (!connectingSource || !target || target.kind === "process") return false
        if (edges.some(edge => edge.source === connectingSource && edge.target === id)) {
            localMessage = "这两个组件已经连接"
            connectingSource = ""
            connections.requestPaint()
            return false
        }
        edges = edges.concat([{id: identifier("wire-"), source: connectingSource, target: id, enabled: true}])
        connectingSource = ""
        changed()
        return true
    }
    function finishConnectionAt(x, y) {
        for (let i = 0; i < nodes.count; i++) {
            const node = nodes.get(i)
            if (node.kind !== "process" && Math.abs(x - node.px) < 40 && Math.abs(y - node.py - 25) < 40)
                return connectTo(node.nodeId)
        }
        return false
    }
    function removeEdge(id) { edges = edges.filter(edge => edge.id !== id); changed() }
    function setEdgeEnabled(id, enabled) {
        edges = edges.map(edge => edge.id === id ? Object.assign({}, edge, {enabled: enabled}) : edge)
        changed()
    }
    function document() {
        const result = []
        for (let i = 0; i < nodes.count; i++) {
            const node = nodes.get(i)
            result.push({id: node.nodeId, kind: node.kind, x: node.px, y: node.py, config: Object.assign({}, node.config)})
        }
        return {nodes: result, edges: edges}
    }
    function loadCanvas() {
        const data = Automation.canvas
        nodes.clear()
        for (const node of data.nodes || []) nodes.append({nodeId: node.id, kind: node.kind, px: node.x, py: node.y, config: node.config})
        edges = data.edges || []
        connectingSource = ""
        selectedNode = ""
        dirty = false
        geometryRevision++
        connections.requestPaint()
    }
    function saveCanvas() {
        saving = true
        const ok = Automation.save_canvas(document())
        saving = false
        if (ok) { dirty = false; localMessage = "" }
        saveError = ok ? "" : Automation.message
        return ok
    }
    function changeZoom(value) {
        const centerX = (viewport.contentX + viewport.width / 2) / zoom
        const centerY = (viewport.contentY + viewport.height / 2) / zoom
        zoom = Math.max(0.45, Math.min(1.5, value))
        viewport.contentX = Math.max(0, Math.min(viewport.contentWidth - viewport.width, centerX * zoom - viewport.width / 2))
        viewport.contentY = Math.max(0, Math.min(viewport.contentHeight - viewport.height, centerY * zoom - viewport.height / 2))
    }
    function fitCanvas() {
        let minX = Infinity, minY = Infinity, maxX = 0, maxY = 0
        for (let i = 0; i < nodes.count; i++) {
            const node = nodes.get(i)
            minX = Math.min(minX, node.px); minY = Math.min(minY, node.py)
            const item = nodeRepeater.itemAt(i)
            maxX = Math.max(maxX, node.px + 280); maxY = Math.max(maxY, node.py + (item ? item.height : 350))
        }
        if (!nodes.count) { zoom = 1; viewport.contentX = 0; viewport.contentY = 0; return }
        zoom = Math.max(0.45, Math.min(1, (viewport.width - 80) / (maxX - minX), (viewport.height - 60) / (maxY - minY)))
        viewport.contentX = Math.max(0, minX * zoom - 40)
        viewport.contentY = Math.max(0, minY * zoom - 30)
    }
    function cancelConnection() { connectingSource = ""; localMessage = ""; connections.requestPaint() }
    Connections {
        target: Automation
        function onCanvasChanged() { if (!page.dirty && !page.saving) page.loadCanvas() }
    }
    Rectangle { anchors.fill: parent; color: Theme.panelBg }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 20; spacing: 14
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            Text { text: "编排"; font.pixelSize: 25; font.weight: Font.DemiBold; color: Theme.panelText }
            Rectangle { width: 7; height: 7; radius: 4; color: Automation.monitoring ? Theme.accent : Theme.panelTextDim }
            Text { text: Automation.monitoring ? "监测中" : "未启用"; color: Theme.panelTextDim; font.pixelSize: 12 }
            Item { Layout.fillWidth: true }
            Text { text: page.dirty ? "有未保存的修改" : "已保存"; color: Theme.panelTextDim; font.pixelSize: 12 }
            Button {
                objectName: "automationScanButton"; text: "扫描进程"; Accessible.name: "扫描当前电脑进程"
                leftPadding: 16; rightPadding: 16
                contentItem: Text { text: parent.text; color: Theme.panelText; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                background: Rectangle { radius: 10; color: parent.down ? Theme.panelBorder : Theme.panelCard; border.color: Theme.panelBorder }
                onClicked: Automation.scan_processes()
            }
            Button {
                objectName: "automationSaveButton"; text: "保存画布"; enabled: App.loggedIn && page.dirty
                Accessible.name: "保存画布并应用编排"
                leftPadding: 20; rightPadding: 20
                contentItem: Text { text: parent.text; color: "#ffffff"; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                background: Rectangle { radius: 10; color: parent.enabled ? Theme.accent : Theme.panelBorder }
                onClicked: page.saveCanvas()
            }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 14
            Rectangle {
                Layout.preferredWidth: page.width < 1100 ? 184 : 208
                Layout.fillHeight: true; radius: 16; color: Theme.panelCard
                Flickable {
                    objectName: "automationLibraryScroll"
                    anchors.fill: parent; anchors.margins: 14
                    contentWidth: width; contentHeight: library.implicitHeight
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    ColumnLayout {
                        id: library
                        width: parent.width; spacing: 10
                        Text { text: "组件"; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.panelText }
                        Text { text: "拖到画布，或点击添加"; font.pixelSize: 11; color: Theme.panelTextDim }
                        PaletteItem { kind: "process"; title: "应用启动"; subtitle: "电脑进程开始运行"; iconName: "appstore"; tint: "#54b8da" }
                        PaletteItem { kind: "scene"; title: "运行场景"; subtitle: "打开米家模式"; iconName: "play-circle"; tint: "#b69ae9" }
                        PaletteItem { kind: "property"; title: "调节设备"; subtitle: "开关、模式与数值"; iconName: "control"; tint: "#55bea0" }
                        AutomationTextField {
                            objectName: "automationProcessSearch"
                            Layout.fillWidth: true; placeholderText: "搜索运行的进程"
                            Accessible.name: "筛选组件中的进程选项"
                            onTextChanged: page.processFilter = text
                        }
                        Text { Layout.fillWidth: true; text: page.filteredProcesses.length + " 个进程可选"; font.pixelSize: 11; color: Theme.panelTextDim }
                        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.panelBorder }
                        Text { text: "连接 · " + page.edges.length; font.pixelSize: 13; font.weight: Font.Medium; color: Theme.panelText }
                        ListView {
                            objectName: "automationConnectionsList"
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.min(280, page.edges.length * 96)
                            clip: true; spacing: 8
                            model: page.edges
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                id: wireRow
                                required property var modelData
                                width: ListView.view.width; height: 88; radius: 10; color: Theme.panelBg
                                ColumnLayout {
                                    anchors.fill: parent; anchors.margins: 9; spacing: 4
                                    Text { Layout.fillWidth: true; text: page.nodeTitle(wireRow.modelData.source); color: Theme.panelText; font.pixelSize: 11; elide: Text.ElideRight }
                                    Text { Layout.fillWidth: true; text: "→ " + page.nodeTitle(wireRow.modelData.target); color: Theme.panelTextDim; font.pixelSize: 11; elide: Text.ElideRight }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Toggle {
                                            objectName: "automationEnabled_" + wireRow.modelData.id
                                            centerInParent: false; width: 34; height: 20
                                            checked: wireRow.modelData.enabled; label: "启用此连接"
                                            onToggled: enabled => page.setEdgeEnabled(wireRow.modelData.id, enabled)
                                        }
                                        Item { Layout.fillWidth: true }
                                        AppIconButton {
                                            objectName: "automationRemoveEdge_" + wireRow.modelData.id
                                            width: 26; height: 24; iconSize: 13
                                            iconName: "close"; iconColor: Theme.panelTextDim; text: "移除此连接"
                                            onClicked: page.removeEdge(wireRow.modelData.id)
                                        }
                                    }
                                }
                            }
                        }
                        Text { Layout.fillWidth: true; text: Automation.scanStatus; color: Theme.panelTextDim; font.pixelSize: 10; wrapMode: Text.WordWrap }
                    }
                }
            }
            Rectangle {
                id: canvasFrame
                objectName: "automationCanvasFrame"
                Layout.fillWidth: true; Layout.fillHeight: true; radius: 16; color: Theme.panelBg
                border.color: Theme.panelBorder; clip: true
                Canvas {
                    id: dots
                    anchors.fill: parent
                    onWidthChanged: requestPaint()
                    onHeightChanged: requestPaint()
                    onPaint: {
                        const c = getContext("2d")
                        c.reset()
                        const step = 24 * page.zoom
                        c.fillStyle = Theme.panelBorder
                        c.beginPath()
                        for (let x = step - viewport.contentX % step; x < width; x += step)
                            for (let y = step - viewport.contentY % step; y < height; y += step) {
                                c.moveTo(x + 1, y); c.arc(x, y, 1, 0, Math.PI * 2)
                            }
                        c.fill()
                    }
                }
                Canvas {
                    id: connections
                    anchors.fill: parent
                    onWidthChanged: requestPaint()
                    onHeightChanged: requestPaint()
                    onPaint: {
                        const c = getContext("2d")
                        c.reset()
                        c.save(); c.translate(-viewport.contentX, -viewport.contentY); c.scale(page.zoom, page.zoom)
                        function drawWire(source, target, color) {
                            const bend = Math.max(64, Math.abs(target.x - source.x) / 2)
                            c.strokeStyle = color; c.lineWidth = 2.5; c.beginPath(); c.moveTo(source.x, source.y)
                            c.bezierCurveTo(source.x + bend, source.y, target.x - bend, target.y, target.x, target.y); c.stroke()
                            c.fillStyle = color; c.beginPath(); c.moveTo(target.x - 10, target.y - 5)
                            c.lineTo(target.x, target.y); c.lineTo(target.x - 10, target.y + 5); c.fill()
                        }
                        for (const edge of page.edges) {
                            const from = page.nodePositions[edge.source], to = page.nodePositions[edge.target]
                            if (from && to) drawWire(Qt.point(from.x + 280, from.y + 25), Qt.point(to.x, to.y + 25), edge.enabled ? Theme.accent : Theme.panelTextDim)
                        }
                        if (page.connectingSource) {
                            const from = page.nodeData(page.connectingSource)
                            if (from) drawWire(Qt.point(from.px + 280, from.py + 25), page.connectionPoint, "#54b8da")
                        }
                        c.restore()
                    }
                }
                Connections { target: Theme; function onChanged() { dots.requestPaint(); connections.requestPaint() } }
                Flickable {
                    id: viewport
                    objectName: "automationCanvas"
                    anchors.fill: parent; anchors.margins: 1
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    contentWidth: page.sceneWidth * page.zoom
                    contentHeight: page.sceneHeight * page.zoom
                    onContentXChanged: { dots.requestPaint(); connections.requestPaint() }
                    onContentYChanged: { dots.requestPaint(); connections.requestPaint() }
                    onWidthChanged: { dots.requestPaint(); connections.requestPaint() }
                    onHeightChanged: { dots.requestPaint(); connections.requestPaint() }
                    ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    Item {
                        id: scene
                        width: page.sceneWidth; height: page.sceneHeight
                        scale: page.zoom; transformOrigin: Item.TopLeft
                        Repeater {
                            id: nodeRepeater
                            model: nodes
                            delegate: AutomationNode {
                                required property real px
                                required property real py
                                workspace: page
                                x: px; y: py
                                z: page.selectedNode === nodeId ? 2 : 1
                            }
                        }
                    }
                }
                Column {
                    anchors.centerIn: parent; width: Math.min(340, parent.width - 50); spacing: 12
                    visible: nodes.count === 0
                    AppIcon { anchors.horizontalCenter: parent.horizontalCenter; name: "control"; width: 38; height: 38; color: Theme.accent }
                    Text { width: parent.width; text: "把组件拖到这里"; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 21; color: Theme.panelText }
                    Text { width: parent.width; text: "添加应用启动和执行动作，连接圆点后保存"; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; font.pixelSize: 12; color: Theme.panelTextDim }
                }
                Row {
                    anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 14; spacing: 3
                    AppIconButton { objectName: "automationZoomOut"; iconName: "minus"; iconColor: Theme.panelText; text: "缩小画布"; onClicked: page.changeZoom(page.zoom - 0.1) }
                    Button {
                        text: Math.round(page.zoom * 100) + "%"
                        flat: true
                        contentItem: Text { text: parent.text; color: Theme.panelText; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        onClicked: page.changeZoom(1)
                    }
                    AppIconButton { objectName: "automationZoomIn"; iconName: "plus"; iconColor: Theme.panelText; text: "放大画布"; onClicked: page.changeZoom(page.zoom + 0.1) }
                    AppIconButton { objectName: "automationFitCanvas"; iconName: "expand"; iconColor: Theme.panelText; text: "显示全部组件"; onClicked: page.fitCanvas() }
                }
            }
        }
        Text {
            objectName: "automationMessage"
            Layout.fillWidth: true
            text: page.saveError || page.localMessage || (page.dirty ? "修改保存后生效" : Automation.message || "拖动画布可平移，拖动组件标题可调整位置")
            color: page.saveError || (!page.localMessage && !page.dirty && Automation.messageIsError) ? Theme.palette.errorText : Theme.panelTextDim
            font.pixelSize: 11; elide: Text.ElideRight
        }
        MainBottomNavigation {
            Layout.alignment: Qt.AlignHCenter
            currentPage: "automation"; uiScale: page.uiScale
            onNavigate: destination => {
                if (destination === "home") page.backRequested()
                else if (destination === "3d") page.threeDRequested()
                else if (destination === "mine") page.myRequested()
            }
        }
    }
    Rectangle {
        visible: page.paletteDragging; z: 100
        x: page.palettePoint.x - 70; y: page.palettePoint.y - 22
        width: 140; height: 44; radius: 12; color: Theme.panelCard; border.color: Theme.accent
        Text { anchors.centerIn: parent; text: page.paletteKind === "process" ? "应用启动" : page.paletteKind === "scene" ? "运行场景" : "调节设备"; color: Theme.panelText; font.pixelSize: 13 }
    }
    component PaletteItem: Rectangle {
        id: palette
        required property string kind
        required property string title
        required property string subtitle
        required property string iconName
        required property color tint
        objectName: "automationPalette_" + kind
        Layout.fillWidth: true; implicitHeight: 68; radius: 12
        color: area.pressed ? Theme.panelBorder : Theme.panelBg
        border.color: activeFocus ? tint : "transparent"
        activeFocusOnTab: true
        Accessible.name: "添加" + title + "组件"
        Keys.onReturnPressed: page.addAtCenter(kind)
        Keys.onSpacePressed: page.addAtCenter(kind)
        Row {
            x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            AppIcon { name: palette.iconName; color: palette.tint; width: 20; height: 20; anchors.verticalCenter: parent.verticalCenter }
            Column {
                spacing: 5
                Text { text: palette.title; color: Theme.panelText; font.pixelSize: 13; font.weight: Font.Medium }
                Text { text: palette.subtitle; color: Theme.panelTextDim; font.pixelSize: 10 }
            }
        }
        MouseArea {
            id: area
            anchors.fill: parent; cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            property point start
            onPressed: mouse => { start = mapToItem(page, mouse.x, mouse.y); page.paletteKind = palette.kind }
            onPositionChanged: mouse => {
                if (!pressed) return
                const p = mapToItem(page, mouse.x, mouse.y)
                page.palettePoint = p
                if (Math.hypot(p.x - start.x, p.y - start.y) > 8) page.paletteDragging = true
            }
            onReleased: mouse => {
                if (page.paletteDragging) {
                    const p = mapToItem(viewport, mouse.x, mouse.y)
                    if (p.x >= 0 && p.y >= 0 && p.x <= viewport.width && p.y <= viewport.height)
                        page.addNode(palette.kind, (p.x + viewport.contentX) / page.zoom, (p.y + viewport.contentY) / page.zoom)
                } else page.addAtCenter(palette.kind)
                page.paletteDragging = false
            }
            onCanceled: page.paletteDragging = false
        }
    }
    onZoomChanged: { dots.requestPaint(); connections.requestPaint() }
    Component.onCompleted: { loadCanvas(); Automation.set_editor_visible(monitorVisible) }
    Component.onDestruction: Automation.set_editor_visible(false)
}
