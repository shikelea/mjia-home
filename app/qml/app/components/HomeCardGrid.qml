import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "HomeCardLayout.js" as CardLayout

Flickable {
    id: grid
    objectName: "homeDeviceGrid"
    property real uiScale: 1
    property var devices: App.homeCardDevices || []
    property var sizes: App.homeCardSizes || ({})
    property string scope: App.homeCardScope || ""
    // 视图只由家庭和房间决定：后台刷新时编辑范围暂时为空，不能因此把滚动归零
    property string viewKey: App.currentHome + "|" + App.currentRoom
    property bool editable: App.homeCardsEditable
    // Keep a compact set of devices centered in the available grid width while
    // still growing to six columns for larger homes.  Three columns per square
    // root of the device count keeps one or two cards from becoming too wide,
    // and four cards share a centered row instead of stopping at the left edge.
    readonly property int preferredColumns: Math.max(2, Math.ceil(Math.sqrt(Math.max(1, count) * 3)))
    readonly property int maxColumns: Math.max(2, Math.min(6,
        Math.floor(width / Math.max(150, 195 * uiScale))))
    readonly property int columns: Math.min(maxColumns, preferredColumns)
    readonly property real cellWidth: width / maxColumns
    readonly property real horizontalOffset: Math.max(0, (width - columns * cellWidth) / 2)
    readonly property real cellHeight: Math.min(238 * uiScale, cellWidth * 1.06)
    readonly property int count: sourceDevices.length
    readonly property bool editing: dragActive || sizePopup.visible
    property var sourceDevices: []
    property var order: []
    property var layoutSizes: ({})
    readonly property var packed: CardLayout.pack(order, layoutSizes, columns, cellWidth, cellHeight)
    property string selectedDid: ""
    property bool dragActive: false
    property var originalOrder: []
    property var originalPositions: ({})
    property string dragScope: ""
    property string dragView: ""
    property real dragX: 0
    property real dragY: 0
    property real offsetX: 0
    property real offsetY: 0
    property real pointerX: 0
    property real pointerY: 0
    property real startX: 0
    property real startY: 0
    property real movedDistance: 0
    property bool initialized: false
    clip: true
    contentWidth: width
    contentHeight: packed.height
    interactive: !dragActive
    boundsBehavior: Flickable.StopAtBounds

    function synchronize() {
        if (!initialized) return
        const next = devices || []
        const byDid = new Map(next.map(device => [device.did, device]))
        const sameDevices = sourceDevices.length === next.length
            && sourceDevices.every(device => byDid.get(device.did) === device)
        const sameSizes = JSON.stringify(layoutSizes) === JSON.stringify(sizes)
        if ((!sameDevices || !sameSizes) && dragActive) cancelDrag()
        if (!sameDevices) {
            sizePopup.close()
            sourceDevices = next.slice()
        }
        if (!sameSizes) layoutSizes = Object.assign({}, sizes)
        if (!dragActive) order = next.map(device => device.did)
    }
    function cancelDrag() {
        dragActive = false
        selectedDid = ""
        order = devices.map(device => device.did)
    }
    function cancelInteraction() {
        if (!initialized) return
        cancelDrag()
        sizePopup.close()
    }
    function resetInteraction() {
        if (!initialized) return
        cancelInteraction()
        contentY = 0
    }
    function beginDrag(item, x, y) {
        if (!editable || !scope || dragActive) return
        sizePopup.close()
        cancelFlick()
        selectedDid = item.device.did
        originalOrder = order.slice()
        originalPositions = packed.positions
        dragScope = scope
        dragView = viewKey
        const p = item.mapToItem(grid, x, y)
        const position = packed.positions[selectedDid]
        pointerX = startX = p.x
        pointerY = startY = p.y
        offsetX = p.x - position.x - horizontalOffset
        offsetY = p.y + contentY - position.y
        dragX = position.x + horizontalOffset
        dragY = position.y
        movedDistance = 0
        dragActive = true
    }
    function moveDrag(item, x, y) {
        if (!dragActive || item.device.did !== selectedDid) return
        const p = item.mapToItem(grid, x, y)
        pointerX = p.x
        pointerY = p.y
        movedDistance = Math.max(movedDistance, Math.hypot(p.x-startX, p.y-startY))
        updateDrag()
    }
    function updateDrag() {
        if (!dragActive) return
        const position = originalPositions[selectedDid]
        dragX = horizontalOffset + Math.max(0, Math.min(columns * cellWidth - position.width,
                                                         pointerX-horizontalOffset-offsetX))
        dragY = Math.max(0, pointerY+contentY-offsetY)
        const next = CardLayout.reorderAt(originalOrder, originalPositions, selectedDid,
                                          pointerX-horizontalOffset, pointerY+contentY)
        if (JSON.stringify(next) !== JSON.stringify(order)) order = next
    }
    function finishDrag(canceled) {
        if (!dragActive) return
        const did = selectedDid
        const stationary = movedDistance < 10 * uiScale
        const accepted = !canceled && pointerX >= 0 && pointerX <= width && pointerY >= 0
            && pointerY <= height && scope === dragScope && viewKey === dragView
        if (accepted) {
            if (JSON.stringify(order) !== JSON.stringify(originalOrder))
                App.reorder_home_cards(dragScope, order)
        }
        cancelDrag()
        synchronize()
        if (accepted && stationary) {
            const expectedView = dragView
            Qt.callLater(function() { if (grid.viewKey === expectedView) grid.presentSizes(did) })
        }
    }
    function presentSizes(did) {
        if (!editable || !sourceDevices.some(device => device.did === did)) return
        selectedDid = did
        sizePopup.editScope = scope
        sizePopup.editView = viewKey
        sizePopup.open()
    }
    onDevicesChanged: synchronize()
    onSizesChanged: synchronize()
    onEditableChanged: if (!editable) cancelInteraction()
    onViewKeyChanged: { resetInteraction(); synchronize() }
    onWidthChanged: if (dragActive) cancelDrag()
    onHeightChanged: if (dragActive) cancelDrag()
    onVisibleChanged: if (!visible) resetInteraction()
    Component.onCompleted: { initialized = true; synchronize() }

    Shortcut {
        sequence: "Escape"
        enabled: grid.visible && grid.dragActive
        onActivated: grid.cancelDrag()
    }
    Timer {
        interval: 24
        repeat: true
        running: grid.dragActive
        onTriggered: {
            const edge = Math.min(56 * grid.uiScale, grid.height / 4)
            const speed = 14 * grid.uiScale
            const delta = grid.pointerY < edge ? -speed * (1-grid.pointerY/edge)
                : grid.pointerY > grid.height-edge ? speed * (1-(grid.height-grid.pointerY)/edge) : 0
            if (delta) {
                grid.contentY = Math.max(0, Math.min(Math.max(0, grid.contentHeight-grid.height), grid.contentY+delta))
                grid.updateDrag()
            }
        }
    }
    Rectangle {
        readonly property var position: grid.packed.positions[grid.selectedDid] || ({x: 0, y: 0, width: 0, height: 0})
        x: position.x + grid.horizontalOffset + 6 * grid.uiScale
        y: position.y + 6 * grid.uiScale
        width: Math.max(0, position.width - 12 * grid.uiScale)
        height: Math.max(0, position.height - 12 * grid.uiScale)
        visible: grid.dragActive
        radius: 24 * grid.uiScale
        color: "#18ffffff"
        border.width: 2
        border.color: "#99ffffff"
    }
    Repeater {
        model: grid.sourceDevices
        delegate: Item {
            id: cell
            required property var modelData
            readonly property var position: grid.packed.positions[modelData.did] || ({x: 0, y: 0, width: 0, height: 0})
            readonly property bool dragging: grid.dragActive && grid.selectedDid === modelData.did
            readonly property bool nearViewport: y+height >= grid.contentY-grid.cellHeight
                && y <= grid.contentY+grid.height+grid.cellHeight
            x: dragging ? grid.dragX : position.x + grid.horizontalOffset
            y: dragging ? grid.dragY : position.y
            width: position.width
            height: position.height
            z: dragging ? 10 : 0
            Behavior on x { enabled: grid.dragActive && !cell.dragging; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            Behavior on y { enabled: grid.dragActive && !cell.dragging; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            Loader {
                anchors.fill: parent
                anchors.margins: 6 * grid.uiScale
                active: grid.visible && (cell.dragging || grid.selectedDid === cell.modelData.did || cell.nearViewport)
                sourceComponent: HomeDeviceCard {
                    id: card
                    uiScale: grid.uiScale
                    device: cell.modelData
                    cardSize: grid.layoutSizes[device.did] || "normal"
                    layoutEditable: grid.editable
                    layoutSelected: grid.selectedDid === device.did
                    layoutDragging: cell.dragging
                    onLayoutHoldStarted: (x, y) => grid.beginDrag(card, x, y)
                    onLayoutHoldMoved: (x, y) => grid.moveDrag(card, x, y)
                    onLayoutHoldFinished: canceled => grid.finishDrag(canceled)
                    onLayoutEditRequested: grid.presentSizes(device.did)
                }
            }
        }
    }
    Text {
        anchors.centerIn: parent
        width: parent.width - 24 * grid.uiScale
        visible: grid.count === 0
        text: App.currentRoom.length ? "这个房间还没有设备" : "还没有设备"
        color: "#eaf4fc"
        font.pixelSize: 15 * grid.uiScale
        horizontalAlignment: Text.AlignHCenter
    }
    ScrollBar.vertical: ScrollBar {
        policy: ScrollBar.AsNeeded
        width: 5 * grid.uiScale
        contentItem: Rectangle { radius: width / 2; color: "#88ffffff" }
        background: Item {}
    }

    ModalSurface {
        id: sizePopup
        objectName: "homeCardSizeDialog"
        property string editScope: ""
        property string editView: ""
        readonly property var device: grid.sourceDevices.find(device => device.did === grid.selectedDid) || null
        x: (parent.width-width)/2
        y: (parent.height-height)/2
        width: Math.max(280, Math.min(440, parent.width-48))
        height: sizeContent.implicitHeight + 40
        padding: 20
        cornerRadius: 28
        onClosed: grid.selectedDid = ""
        contentItem: ColumnLayout {
            id: sizeContent
            spacing: 16
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: sizePopup.device ? sizePopup.device.name : "调整卡片"
                    color: Theme.panelText
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Button {
                    id: doneButton
                    objectName: "homeCardSizeDone"
                    text: "完成"
                    implicitHeight: 40
                    implicitWidth: 64
                    contentItem: Text {
                        text: doneButton.text
                        color: Theme.panelText
                        font.pixelSize: 13
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 16
                        color: doneButton.down ? Theme.panelBorder : Theme.panelCard
                        border.color: Theme.panelBorder
                    }
                    onClicked: sizePopup.close()
                }
            }
            Text {
                Layout.fillWidth: true
                text: "选择卡片大小；长按并拖动卡片可以调整顺序"
                color: Theme.panelTextDim
                font.pixelSize: 12
                wrapMode: Text.WordWrap
            }
            GridLayout {
                Layout.fillWidth: true
                columns: 2
                uniformCellWidths: true
                rowSpacing: 10
                columnSpacing: 10
                Repeater {
                    model: [{size: "normal", label: "正常卡片"}, {size: "wide", label: "长卡片"},
                            {size: "tall", label: "高卡片"}, {size: "large", label: "大卡片"}]
                    Button {
                        id: choice
                        required property var modelData
                        readonly property bool selected: (grid.layoutSizes[grid.selectedDid] || "normal") === modelData.size
                        objectName: "homeCardSize_" + modelData.size
                        Layout.fillWidth: true
                        Layout.preferredHeight: 76
                        enabled: grid.editable && sizePopup.editScope === grid.scope && sizePopup.editView === grid.viewKey
                        Accessible.name: modelData.label + (selected ? "，已选择" : "")
                        contentItem: RowLayout {
                            spacing: 10
                            Item {
                                Layout.preferredWidth: 36
                                Layout.preferredHeight: 36
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: CardLayout.span(choice.modelData.size).columns * 13
                                    height: CardLayout.span(choice.modelData.size).rows * 13
                                    radius: 5
                                    color: "transparent"
                                    border.width: 2
                                    border.color: choice.selected ? Theme.accent : Theme.panelTextDim
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: choice.modelData.label
                                color: Theme.panelText
                                font.pixelSize: 14
                                font.weight: choice.selected ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                            }
                        }
                        background: Rectangle {
                            radius: 20
                            color: choice.down ? Theme.panelBorder : Theme.panelCard
                            border.width: choice.selected ? 2 : 1
                            border.color: choice.selected ? Theme.accent : Theme.panelBorder
                        }
                        onClicked: {
                            if (App.resize_home_card(sizePopup.editScope, grid.selectedDid, modelData.size))
                                sizePopup.close()
                        }
                    }
                }
            }
        }
    }
}
