import QtQuick
import QtQuick.Controls

// 设备网格 + 房间筛选条。
// 镜像 QtWidgets 前端：按房间分页、离线设备可选隐藏。
Item {
    id: gridRoot

    // 网格区域高度 = 总高度 - 筛选条
    readonly property int tabBarHeight: 36

    // ---- 房间筛选条 ----
    Row {
        id: tabBar
        anchors.left: parent.left
        anchors.top: parent.top
        spacing: 6

        Repeater {
            // 第一项固定是「全部」
            model: [""].concat(App.rooms)

            Rectangle {
                id: tab
                required property string modelData
                readonly property bool active: App.currentRoom === modelData

                width: tabLabel.implicitWidth + 24
                height: 30
                radius: 15
                color: active ? Qt.rgba(1, 1, 1, 0.28) : Qt.rgba(1, 1, 1, 0.08)
                border.width: 1
                border.color: active ? Qt.rgba(1, 1, 1, 0.5) : Qt.rgba(1, 1, 1, 0.15)

                Text {
                    id: tabLabel
                    anchors.centerIn: parent
                    text: tab.modelData.length ? tab.modelData : "全部"
                    color: tab.active ? Theme.glassText : Theme.glassTextDim
                    font.pixelSize: 12
                }

                TapHandler {
                    onTapped: App.select_room(tab.modelData)
                }

                Behavior on color { ColorAnimation { duration: 120 } }
            }
        }
    }

    // ---- 网格 ----
    GridView {
        id: grid
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: tabBar.bottom
        anchors.topMargin: 10
        anchors.bottom: parent.bottom
        clip: true
        // cellWidth = 卡片宽 200 + 间隔 12
        cellWidth: 212
        cellHeight: 104
        boundsBehavior: Flickable.StopAtBounds
        // 关键：model 绑到 visibleDevices，切房间时整体重算
        model: App.visibleDevices

        delegate: DeviceCard {
            required property var modelData
            device: modelData
        }

        Text {
            anchors.centerIn: parent
            visible: grid.count === 0 && App.loggedIn
            text: App.currentRoom.length ? "这个房间还没有设备" : "还没有设备"
            color: Theme.glassTextDim
            font.pixelSize: 13
        }

        ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            // 细半透明轨道 + 圆角滑块，和玻璃浮层一个调子
            width: 6
            contentItem: Rectangle {
                implicitWidth: 6
                radius: 3
                color: Qt.rgba(1, 1, 1, 0.35)
                opacity: parent.active ? 1.0 : 0.6
            }
            background: Rectangle {
                implicitWidth: 6
                radius: 3
                color: Qt.rgba(1, 1, 1, 0.08)
            }
        }
    }
}
