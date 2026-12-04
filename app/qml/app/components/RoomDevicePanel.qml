import QtQuick
import QtQuick.Controls
import "../../icons"

Item {
    id: panel
    objectName: "roomDevicePanel"

    property real uiScale: 1
    property string roomTitle: ""
    property bool showRoomDevices: true
    signal roomFilterSelected()

    function releaseView() {
        // Cancel queued delegates while their creation context still exists.
        // The host calls this only immediately before unloading the panel.
        deviceList.model = null
        roomOptions.model = null
    }

    readonly property var rooms: App.rooms || []
    readonly property var devices: showRoomDevices ? App.visibleDevices || [] : []
    readonly property string selectedRoom: showRoomDevices ? App.currentRoom || "" : ""
    readonly property string selectedRoomLabel: {
        if (roomTitle.length) return roomTitle
        App.rooms
        return App.room_label(selectedRoom)
    }
    readonly property int roomPowerOffCount: {
        if (!panel.showRoomDevices) return 0
        let count = 0
        const devices = App.devices || []
        for (const device of devices) {
            if ((!panel.selectedRoom || device.roomKey === panel.selectedRoom)
                    && device.online && device.power && device.hasPower && !device.busy)
                ++count
        }
        return count
    }

    implicitWidth: 420 * uiScale
    implicitHeight: 720 * uiScale
    // Let child lists consume wheel input first, then stop it at this boundary.
    MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }

    Column {
        anchors.fill: parent
        spacing: 14 * panel.uiScale

        Row {
            width: parent.width
            height: 48 * panel.uiScale
            spacing: 8 * panel.uiScale

            Column {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                spacing: 2 * panel.uiScale

                Text {
                    objectName: "roomDevicePanelTitle"
                    width: parent.width
                    text: panel.selectedRoomLabel
                    color: "#ffffff"
                    font.family: "Microsoft YaHei UI"
                    font.pixelSize: 23 * panel.uiScale
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    objectName: "roomDeviceCount"
                    text: panel.showRoomDevices ? panel.devices.length + " 台设备" : "尚未绑定米家房间，请在户型设计中绑定"
                    color: "#c8d9ee"
                    font.pixelSize: 12 * panel.uiScale
                }
            }

        }

        ListView {
            id: roomOptions
            objectName: "roomFilterList"
            width: parent.width
            height: 36 * panel.uiScale
            orientation: ListView.Horizontal
            spacing: 7 * panel.uiScale
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: [""].concat(panel.rooms)
            delegate: Button {
                required property string modelData
                required property int index
                objectName: "roomFilterOption_" + index
                width: roomFilterLabel.implicitWidth + 26 * panel.uiScale
                height: 32 * panel.uiScale
                anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                padding: 0
                Accessible.name: "筛选房间：" + App.room_label(modelData)
                contentItem: Text {
                    id: roomFilterLabel
                    text: App.room_label(modelData)
                    color: "#ffffff"
                    font.pixelSize: 12 * panel.uiScale
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 16 * panel.uiScale
                    color: panel.selectedRoom === modelData
                           ? "#43ffffff" : parent.hovered ? "#24ffffff" : "#16ffffff"
                    border.width: 1
                    border.color: panel.selectedRoom === modelData
                                  ? "#6dffffff" : "#28ffffff"
                }
                onClicked: { App.select_room(modelData); panel.roomFilterSelected() }
            }
        }

        GlassCard {
            id: roomPowerAction
            objectName: "roomPowerOffAction"
            width: parent.width
            height: 58 * panel.uiScale
            radiusPx: 8 * panel.uiScale
            opacity: panel.roomPowerOffCount > 0 ? 1 : 0.68
            hoverable: panel.roomPowerOffCount > 0
            Accessible.role: Accessible.Button
            Accessible.name: panel.selectedRoom.length
                              ? "关闭" + panel.selectedRoomLabel + "已开启设备"
                              : "关闭全屋已开启设备"

            Row {
                anchors.fill: parent
                anchors.leftMargin: 18 * panel.uiScale
                anchors.rightMargin: 18 * panel.uiScale
                spacing: 12 * panel.uiScale

                AppIcon {
                    name: "poweroff"
                    color: "#eaf3ff"
                    width: 22 * panel.uiScale; height: width
                    anchors.verticalCenter: parent.verticalCenter
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2 * panel.uiScale
                    Text {
                        text: panel.selectedRoom.length
                              ? panel.selectedRoomLabel + " · 全部关闭"
                              : "全屋设备 · 全部关闭"
                        color: "#ffffff"
                        font.pixelSize: 14 * panel.uiScale
                        font.weight: Font.DemiBold
                    }
                    Text {
                        text: panel.roomPowerOffCount > 0
                              ? "关闭 " + panel.roomPowerOffCount + " 台已开启设备"
                              : "没有需要关闭的在线设备"
                        color: "#cfdeef"
                        font.pixelSize: 11 * panel.uiScale
                    }
                }
                Item { width: 1; height: 1 }
            }

            TapHandler {
                enabled: panel.roomPowerOffCount > 0
                onTapped: App.turn_off_room(panel.selectedRoom)
            }
        }

        ListView {
            id: deviceList
            objectName: "roomDeviceList"
            width: parent.width
            height: Math.max(0, panel.height - 48 * panel.uiScale
                             - roomOptions.height - roomPowerAction.height
                             - parent.spacing * 3)
            clip: true
            spacing: 12 * panel.uiScale
            boundsBehavior: Flickable.StopAtBounds
            model: panel.devices
            delegate: DeviceCard {
                required property var modelData
                device: modelData
                expandedPresentation: true
                width: deviceList.width
            }

            Text {
                anchors.centerIn: parent
                width: parent.width - 32 * panel.uiScale
                visible: deviceList.count === 0
                text: panel.selectedRoom.length
                      ? "这个房间还没有设备" : "还没有可显示的设备"
                color: "#d2dfef"
                font.pixelSize: 13 * panel.uiScale
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
            }

            ScrollBar.vertical: ScrollBar {
                policy: ScrollBar.AsNeeded
                width: 5 * panel.uiScale
            }
        }
    }

}
