import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../icons"

ApplicationWindow {
    id: manager
    objectName: "boardManagerWindow"

    width: 380
    height: 560
    minimumWidth: 380
    minimumHeight: 560
    maximumWidth: 380
    visible: false
    modality: Qt.WindowModal
    flags: Qt.Dialog
    color: Theme.panelBg
    title: "管理桌面组件"
    palette.window: Theme.panelBg
    palette.base: Theme.panelCard
    palette.button: Theme.panelCard
    palette.text: Theme.panelText
    palette.windowText: Theme.panelText
    palette.buttonText: Theme.panelText
    palette.highlight: Theme.accent
    palette.highlightedText: "#ffffff"
    palette.placeholderText: Theme.panelTextDim
    onClosing: colorDialog.close()

    property string filterText: ""
    // 列出全部家庭的设备，与挂件和「N 项已选」的口径一致
    readonly property bool multiHome: (App.homes || []).length > 1
    readonly property var filteredDevices: {
        const query = filterText.trim().toLowerCase()
        const devices = App.allDevices || []
        if (!query)
            return devices
        return devices.filter(device =>
            (device.name + " " + device.room + " " + (device.home || ""))
                .toLowerCase().includes(query))
    }

    function deviceLabel(device) {
        const parts = [device.name]
        if (multiHome && device.home)
            parts.push(device.home)
        if (device.room)
            parts.push(device.room)
        return parts.join("  ·  ")
    }

    function toggleDevice(did, checked) {
        const selected = Board.deviceDids.slice()
        const index = selected.indexOf(did)
        if (checked && index < 0)
            selected.push(did)
        else if (!checked && index >= 0)
            selected.splice(index, 1)
        Board.set_devices(selected)
    }

    function colorHex(color) {
        const channel = value => Math.round(value * 255).toString(16).padStart(2, "0")
        return "#" + channel(color.r) + channel(color.g) + channel(color.b)
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.panelBg
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 8

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "管理桌面组件"
                color: Theme.panelText
                font.pixelSize: 15
                font.bold: true
            }

            Item { Layout.fillWidth: true }

            AppIconButton {
                objectName: "managerCloseButton"
                iconName: "close"
                text: "关闭管理窗口"
                iconColor: Theme.panelTextDim
                onClicked: manager.close()
            }
        }

        RowLayout {
            Layout.fillWidth: true

            TextField {
                id: searchField
                objectName: "deviceSearch"
                Layout.fillWidth: true
                Layout.preferredHeight: 32
                placeholderText: "搜索设备或房间"
                color: Theme.panelText
                placeholderTextColor: Theme.panelTextDim
                leftPadding: 12
                rightPadding: 12
                selectByMouse: true
                background: Rectangle {
                    radius: 12
                    color: Theme.panelCard
                    border.color: searchField.activeFocus ? Theme.accent : Theme.panelBorder
                }
                onTextChanged: manager.filterText = text
            }

            AppIconButton {
                iconName: "close"
                iconColor: Theme.panelTextDim
                text: "清空搜索"
                visible: searchField.text.length > 0
                onClicked: searchField.clear()
            }
        }

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "设备"
                color: Theme.panelText
                font.pixelSize: 12
                font.bold: true
            }

            Item { Layout.fillWidth: true }

            Text {
                objectName: "selectedDeviceCount"
                text: Board.deviceDids.length + " 项已选"
                color: Theme.panelTextDim
                font.pixelSize: 11
            }
        }

        Item {
            id: deviceListHost
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 84
            clip: true

            ListView {
                id: deviceList
                objectName: "deviceList"
                anchors.fill: parent
                visible: App.loggedIn
                clip: true
                spacing: 2
                model: manager.filteredDevices
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { }

                delegate: CheckDelegate {
                    id: deviceChoice
                    required property var modelData
                    objectName: "device_" + modelData.did
                    width: ListView.view.width
                    height: 40
                    text: manager.deviceLabel(modelData)
                    checked: Board.deviceDids.includes(modelData.did)
                    opacity: modelData.online ? 1.0 : 0.58
                    contentItem: Text {
                        text: deviceChoice.text
                        color: Theme.panelText
                        font.pixelSize: 12
                        leftPadding: 2
                        rightPadding: 36
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 12
                        color: deviceChoice.down || deviceChoice.hovered ? Theme.panelCard : "transparent"
                        border.width: deviceChoice.activeFocus ? 1 : 0
                        border.color: Theme.accent
                    }
                    indicator: Rectangle {
                        width: 24; height: 24; radius: 8
                        x: deviceChoice.width - width - 8
                        anchors.verticalCenter: parent.verticalCenter
                        color: deviceChoice.checked ? Theme.accent : Theme.panelCard
                        border.color: deviceChoice.checked ? Theme.accent : Theme.panelBorder
                        AppIcon { anchors.centerIn: parent; width: 14; height: 14; name: "check"; visible: deviceChoice.checked }
                    }
                    onToggled: manager.toggleDevice(modelData.did, checked)
                }
            }

            Text {
                anchors.centerIn: parent
                visible: !App.loggedIn
                text: "登录后可选择设备"
                color: Theme.panelTextDim
                font.pixelSize: 12
            }

            Text {
                anchors.centerIn: parent
                visible: App.loggedIn && manager.filteredDevices.length === 0
                text: manager.filterText ? "没有匹配的设备" : "当前账号没有可用设备"
                color: Theme.panelTextDim
                font.pixelSize: 12
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Theme.panelBorder
        }

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "单排卡片数"
                color: Theme.panelText
                font.pixelSize: 12
                font.bold: true
            }

            Item { Layout.fillWidth: true }

            Text {
                objectName: "columnsHint"
                text: Board.columns + " 列"
                color: Theme.panelTextDim
                font.pixelSize: 11
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 3

            Repeater {
                model: 9

                AppearanceButton {
                    required property int index
                    objectName: "columns_" + (index + 1)
                    Layout.fillWidth: true
                    Layout.minimumWidth: 24
                    Layout.preferredWidth: 30
                    Layout.preferredHeight: 28
                    padding: 0
                    text: String(index + 1)
                    checkable: true
                    checked: Board.columns === index + 1
                    onClicked: Board.set_columns(index + 1)
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "背景不透明度"
                color: Theme.panelText
                font.pixelSize: 12
                font.bold: true
            }

            Item { Layout.fillWidth: true }

            Text {
                objectName: "opacityValue"
                text: Math.round(Board.backgroundOpacity * 100) + "%"
                color: Theme.panelTextDim
                font.pixelSize: 11
            }
        }

        Slider {
            id: opacitySlider
            objectName: "opacitySlider"
            Layout.fillWidth: true
            Layout.minimumHeight: 28
            Layout.preferredHeight: 28
            from: 0.0
            to: 1.0
            stepSize: 0.01
            value: Board.backgroundOpacity
            onMoved: Board.set_background_opacity(value)
            onPressedChanged: if (!pressed) Board.flush_preferences()
            background: Rectangle {
                x: opacitySlider.leftPadding
                y: opacitySlider.topPadding + (opacitySlider.availableHeight - height) / 2
                width: opacitySlider.availableWidth
                height: 6; radius: 3
                color: Theme.panelBorder
                Rectangle { width: opacitySlider.visualPosition * parent.width; height: parent.height; radius: 3; color: Theme.accent }
            }
            handle: Rectangle {
                x: opacitySlider.leftPadding + opacitySlider.visualPosition * (opacitySlider.availableWidth - width)
                y: opacitySlider.topPadding + (opacitySlider.availableHeight - height) / 2
                width: 20; height: 20; radius: 10
                color: Theme.panelText
                border.color: Theme.accent; border.width: 2
                scale: opacitySlider.pressed ? 1.1 : 1
                Behavior on scale { NumberAnimation { duration: 100 } }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Text { text: "全透明"; color: Theme.panelTextDim; font.pixelSize: 11 }
            Item { Layout.fillWidth: true }
            Text { text: "文字和按钮保持清晰"; color: Theme.panelTextDim; font.pixelSize: 11 }
        }

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "背景色"
                color: Theme.panelText
                font.pixelSize: 12
                font.bold: true
            }

            Item { Layout.fillWidth: true }

            Text {
                objectName: "backgroundValue"
                text: Board.background || "跟随主题"
                color: Theme.panelTextDim
                font.pixelSize: 11
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            AppearanceButton {
                objectName: "backgroundAuto"
                Layout.preferredHeight: 30
                text: "跟随主题"
                checkable: true
                checked: Board.background.length === 0
                onClicked: Board.set_background("")
            }

            AppearanceButton {
                objectName: "backgroundCustom"
                Layout.preferredHeight: 30
                text: "自定义颜色"
                onClicked: colorDialog.open()
            }

            Item { Layout.fillWidth: true }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Repeater {
                model: ["#000000", "#1e1f22", "#2c2e33", "#16202e", "#ffffff", "#f5f1e8"]

                Button {
                    required property int index
                    required property var modelData
                    objectName: "backgroundPreset_" + index
                    Layout.preferredWidth: 26
                    Layout.preferredHeight: 26
                    checkable: true
                    checked: Board.background.toLowerCase() === modelData
                    Accessible.name: modelData
                    ToolTip.visible: hovered
                    ToolTip.text: modelData
                    background: Rectangle {
                        radius: 9
                        color: modelData
                        border.width: checked ? 2 : 1
                        border.color: checked ? Theme.accent : Theme.panelBorder
                    }
                    onClicked: Board.set_background(modelData)
                }
            }

            Item { Layout.fillWidth: true }
        }
    }

    ColorDialog {
        id: colorDialog
        objectName: "customColorDialog"
        title: "选择桌面组件背景色"
        selectedColor: Board.background || Theme.panelBg
        onAccepted: Board.set_background(manager.colorHex(selectedColor))
    }

    component AppearanceButton: Button {
        id: action
        padding: 8
        implicitHeight: 32
        contentItem: Text {
            text: action.text
            color: action.checked ? "#ffffff" : Theme.panelText
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 11
            color: action.checked ? Theme.accent : action.hovered || action.down ? Theme.panelBorder : Theme.panelCard
            border.width: action.activeFocus ? 2 : 0
            border.color: Theme.accent
            Behavior on color { ColorAnimation { duration: 120 } }
        }
    }
}
