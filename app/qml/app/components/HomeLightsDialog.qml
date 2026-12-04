import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../icons"

ModalSurface {
    id: lightsPopup
    objectName: "homeLightsDialog"
    property var lights: []
    readonly property int lightsOn: lights.filter(device => device.online && device.hasPower && device.power).length
    readonly property int columns: Math.max(2, Math.floor((availableWidth+12)/176))
    readonly property var groups: {
        const rooms = []
        for (const device of lights) {
            let group = rooms.find(item => item.key === device.roomKey)
            if (!group) { group = {key: device.roomKey, devices: []}; rooms.push(group) }
            group.devices.push(device)
        }
        return rooms
    }
    parent: Overlay.overlay
    x: (parent.width-width)/2
    y: (parent.height-height)/2
    width: Math.min(780, parent.width-60)
    height: Math.min(700, parent.height-60)
    padding: 24
    modal: true
    focus: true
    cornerRadius: 24
    surfaceColor: "#f2f4f7"
    Connections { target: App; function onCurrentHomeChanged() { lightsPopup.close() } }
    // Keep the popup object cheap while closed.  The grouped repeater creates
    // one card per light, so it must only exist for the visible session.
    contentItem: Item {
        id: contentHost
        anchors.fill: parent
        Loader {
            id: contentLoader
            anchors.fill: parent
            active: lightsPopup.visible
            sourceComponent: ColumnLayout {
                spacing: 16
                RowLayout {
                    Layout.fillWidth: true
                    AppIconButton { objectName: "homeLightsCloseButton"; Layout.preferredWidth: 42; iconName: "close"; iconColor: "#607184"; text: "关闭灯光面板"; onClicked: lightsPopup.close() }
                    Column {
                        Layout.fillWidth: true
                        Text { width: parent.width; text: "灯光"; horizontalAlignment: Text.AlignHCenter; color: "#273546"; font.pixelSize: 23; font.bold: true }
                        Text { width: parent.width; text: lightsPopup.lightsOn + " 个灯亮着"; horizontalAlignment: Text.AlignHCenter; color: "#8b95a1"; font.pixelSize: 13 }
                    }
                    Item { width: 42; height: 1 }
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: availableWidth
                    Column {
                        width: parent.width
                        spacing: 20
                        Repeater {
                            model: lightsPopup.groups
                            Column {
                                required property var modelData
                                width: parent.width
                                spacing: 10
                                Text { text: App.room_label(parent.modelData.key); color: "#8592a3"; font.pixelSize: 15 }
                                Flow {
                                    width: parent.width
                                    spacing: 12
                                    Repeater {
                                        model: parent.parent.modelData.devices
                                        HomeDeviceCard {
                                            required property var modelData
                                            device: modelData
                                            width: (lightsPopup.availableWidth-(lightsPopup.columns-1)*12)/lightsPopup.columns
                                            height: 178
                                            uiScale: 0.82
                                            onActivated: lightsPopup.close()
                                        }
                                    }
                                }
                            }
                        }
                        Text { visible: lightsPopup.lights.length === 0; text: "当前范围没有可识别的灯具"; color: "#8592a3"; font.pixelSize: 14 }
                    }
                }
            }
        }
    }
}
