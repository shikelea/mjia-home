import QtQuick
import QtQuick.Controls
import "../icons"

// 桌面挂件窗口（阶段 6）：常驻的小尺寸设备开关面板。
// 复用主窗口的 AppVM（同一份 DeviceVM 列表），开关操作与主界面共享
// 乐观更新 / generation 防竞态；不重复轮询。
// Board = 可通知、可持久化的挂件设置（由 qml_board 注入）。
ApplicationWindow {
    id: board
    objectName: "boardWindow"
    property var managerWindow: null
    property bool geometryReady: false

    visible: true
    readonly property var savedGeometry: Board.geometry
    readonly property bool hasSavedGeometry: savedGeometry.length === 4
    readonly property int columns: Math.max(1, Number(Board.columns) || 3)
    // 挂件跨家庭：主窗切换家庭不影响挂件里选好的设备
    readonly property var visibleDevices: {
        const tracked = board.trackedDids || []
        const all = App.allDevices || []
        if (!tracked.length)
            return []
        return all.filter(d => tracked.includes(d.did))
    }
    readonly property int rows: Math.max(1, Math.ceil(visibleDevices.length / columns))
    // 140 px cards fitted about six 11 px characters, so most Chinese device
    // names were cut off with no way to read them.
    readonly property int cardWidth: 160
    readonly property int contentHeight: 32 + 12 + rows * 44 + (rows - 1) * 8 + 12
    readonly property int contentWidth: columns * cardWidth + (columns - 1) * 8 + 24

    // 挂件没有缩放手柄，尺寸只由列数和设备数决定：减少设备或列数后随之收缩。
    // 保存的宽高只用于恢复位置，不再参与计算，否则只会越变越大。
    x: hasSavedGeometry ? savedGeometry[0] : 80
    y: hasSavedGeometry ? savedGeometry[1] : 80
    width: contentWidth
    height: Board.collapsed ? 48 : contentHeight
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Tool
           | (Board.topmost ? Qt.WindowStaysOnTopHint : 0)

    // 挂件显示的设备：由管理窗修改并通过 Board.devicesChanged 实时通知。
    readonly property var trackedDids: Board.deviceDids

    // Only the surface fades; a stable native window keeps text crisp while moving.
    readonly property real boardOpacity: Board.backgroundOpacity
    readonly property color boardBackground: Board.background || Theme.panelBg
    readonly property bool lightBackground: (boardBackground.r * 0.2126
                                              + boardBackground.g * 0.7152
                                              + boardBackground.b * 0.0722) > 0.6
    readonly property color boardForeground: lightBackground ? "#1e1f24" : "#ffffff"

    function foreground(alpha) {
        return Qt.rgba(boardForeground.r, boardForeground.g, boardForeground.b, alpha)
    }

    title: "米家桌面组件"

    function saveGeometry(): void {
        if (geometryReady) {
            const fullHeight = Board.collapsed ? contentHeight : height
            Board.schedule_geometry_save(x, y, width, fullHeight)
        }
    }

    // Coalesce native move events on the QML side instead of crossing into
    // Python and restarting a disk-save timer for every x/y event.
    Timer {
        id: geometrySaveTimer
        interval: 180
        onTriggered: board.saveGeometry()
    }
    onXChanged: if (geometryReady) geometrySaveTimer.restart()
    onYChanged: if (geometryReady) geometrySaveTimer.restart()
    onWidthChanged: if (geometryReady) geometrySaveTimer.restart()
    onHeightChanged: if (geometryReady) geometrySaveTimer.restart()
    Component.onCompleted: geometryReady = true
    onClosing: {
        geometrySaveTimer.stop()
        if (managerWindow)
            managerWindow.close()
        saveGeometry()
        Board.flush_geometry()
    }
    onVisibleChanged: {
        if (!visible) {
            geometrySaveTimer.stop()
            if (managerWindow)
                managerWindow.close()
            saveGeometry()
            Board.flush_geometry()
        }
    }

    function openManager(): void {
        if (!managerWindow)
            managerWindow = managerWindowComponent.createObject(board, {
                "transientParent": board
            })
        if (!managerWindow)
            return
        managerWindow.x = board.x + Math.round((board.width - managerWindow.width) / 2)
        managerWindow.y = board.y + Math.round((board.height - managerWindow.height) / 2)
        managerWindow.show()
        managerWindow.raise()
        managerWindow.requestActivate()
    }

    // 圆角透明底：无边框窗口的形状
    Rectangle {
        objectName: "boardSurface"
        anchors.fill: parent
        radius: 20
        color: Qt.rgba(board.boardBackground.r, board.boardBackground.g,
                       board.boardBackground.b, board.boardOpacity)
        border.width: 1
        border.color: board.foreground(0.12 * board.boardOpacity)

        // 标题栏（可拖动窗口）
        Item {
            id: titleBar
            width: parent.width
            height: 32

            Text {
                objectName: "boardTitle"
                anchors.left: parent.left
                anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                text: "米家"
                color: board.foreground(0.85)
                font.pixelSize: 12
                font.bold: true
            }

            Row {
                id: titleActions
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4

                AppIconButton {
                    objectName: "managerButton"
                    width: 28; height: 28
                    text: "管理设备和外观"
                    iconName: "setting"
                    iconColor: board.foreground(0.80)
                    onClicked: board.openManager()
                }

                AppIconButton {
                    objectName: "lockButton"
                    width: 28; height: 28
                    text: Board.locked ? "解锁桌面组件" : "锁定桌面组件"
                    iconName: Board.locked ? "lock" : "unlock"
                    iconColor: Board.locked ? Theme.accent : board.foreground(0.72)
                    onClicked: Board.set_locked(!Board.locked)
                }

                AppIconButton {
                    objectName: "topmostButton"
                    width: 28; height: 28
                    text: Board.topmost ? "取消置顶" : "窗口置顶"
                    iconName: "pushpin"
                    iconColor: Board.topmost ? Theme.accent : board.foreground(0.65)
                    onClicked: Board.set_topmost(!Board.topmost)
                }

                AppIconButton {
                    objectName: "collapseButton"
                    width: 28; height: 28
                    text: Board.collapsed ? "展开桌面组件" : "收起桌面组件"
                    iconName: Board.collapsed ? "down" : "up"
                    iconColor: board.foreground(0.72)
                    onClicked: Board.set_collapsed(!Board.collapsed)
                }
            }

            MouseArea {
                objectName: "boardDragArea"
                width: parent.width - titleActions.width - 16
                height: parent.height
                enabled: !Board.locked
                cursorShape: Qt.SizeAllCursor
                property point startPt
                property point startWin
                property bool systemMoving: false

                onPressed: (mouse) => {
                    startPt = mapToGlobal(mouse.x, mouse.y)
                    startWin = Qt.point(board.x, board.y)
                    systemMoving = board.startSystemMove()
                }
                onPositionChanged: (mouse) => {
                    if (pressed && !systemMoving) {
                        const globalPoint = mapToGlobal(mouse.x, mouse.y)
                        board.x = startWin.x + globalPoint.x - startPt.x
                        board.y = startWin.y + globalPoint.y - startPt.y
                    }
                }
                onReleased: { systemMoving = false; geometrySaveTimer.restart() }
                onCanceled: { systemMoving = false; geometrySaveTimer.restart() }
            }
        }

        // 设备网格
        Grid {
            id: grid
            objectName: "deviceGrid"
            anchors.top: titleBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 12
            columns: board.columns
            spacing: 8
            visible: !Board.collapsed

            Repeater {
                model: board.visibleDevices

                Rectangle {
                    id: mini
                    objectName: "device_" + modelData.did
                    required property var modelData

                    width: board.cardWidth
                    height: 44
                    radius: 14
                    color: board.foreground(0.08)
                    border.width: 1
                    border.color: board.foreground(0.10)
                    opacity: mini.modelData.online ? 1.0 : 0.45

                    Row {
                        id: cardLabel
                        anchors.left: parent.left
                        anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 8

                        Image {
                            id: cardIcon
                            width: 24; height: 24
                            source: mini.modelData.icon
                            fillMode: Image.PreserveAspectFit
                            anchors.verticalCenter: parent.verticalCenter
                            visible: status === Image.Ready
                        }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            // Stop before the power button instead of running under it.
                            width: mini.width - cardLabel.anchors.leftMargin
                                   - (cardIcon.visible ? cardIcon.width + cardLabel.spacing : 0)
                                   - (powerButton.visible ? powerButton.width + 14 : 10)
                            spacing: 2
                            Text {
                                id: cardName
                                objectName: "deviceName_" + mini.modelData.did
                                text: mini.modelData.name
                                color: board.boardForeground
                                font.pixelSize: 12
                                elide: Text.ElideRight
                                width: parent.width
                            }
                            Text {
                                id: cardDetail
                                text: mini.modelData.metrics || mini.modelData.room
                                color: board.foreground(0.55)
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                width: parent.width
                                visible: text.length > 0
                            }
                        }
                    }

                    // 电源钮（有开关能力才显示）
                    Rectangle {
                        id: powerButton
                        objectName: "power_" + mini.modelData.did
                        visible: mini.modelData.hasPower
                        anchors.right: parent.right
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        width: 24; height: 24; radius: 12
                        color: mini.modelData.power ? Theme.accent : board.foreground(0.12)
                        AppIcon {
                            anchors.centerIn: parent
                            width: 14; height: 14
                            name: "poweroff"
                            color: mini.modelData.power ? "#fff" : board.foreground(0.6)
                        }
                        Behavior on color { ColorAnimation { duration: 120 } }
                    }

                    HoverHandler { id: cardHover }
                    ToolTip.visible: cardHover.hovered && (cardName.truncated || cardDetail.truncated)
                    ToolTip.delay: 600
                    ToolTip.text: mini.modelData.name
                                  + (cardDetail.text.length ? "\n" + cardDetail.text : "")

                    TapHandler {
                        onTapped: function(eventPoint, button) {
                            const p = eventPoint.position
                            if (powerButton.visible
                                && p.x >= powerButton.x
                                && p.x <= powerButton.x + powerButton.width
                                && p.y >= powerButton.y
                                && p.y <= powerButton.y + powerButton.height) {
                                if (!mini.modelData.online || mini.modelData.busy) return
                                App.toggle_power(mini.modelData.did)
                                return
                            }
                            App.open_board_device(mini.modelData.did)
                        }
                    }
                }
            }
        }

        Text {
            anchors.top: titleBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 12
            height: 44
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            visible: !Board.collapsed && board.visibleDevices.length === 0
            text: App.loggedIn ? "尚未选择设备" : "登录后可选择要显示的设备"
            color: board.foreground(0.58)
            font.pixelSize: 11
        }
    }

    Component {
        id: managerWindowComponent
        BoardManagerWindow { }
    }
}
