import QtQuick
import "."

// 设置对话框（第一版）：主题、显示过滤、行为开关。
// 镜像 settings_dialog.py 的常用项；界面缩放/托盘列数等多重启项后续补。
ModalDialog {
    id: dialog

    panelWidth: 460

    function begin(): void { open = true }

    ModalTitle { text: "设置" }

    // ---- 分组：外观 ----
    Text {
        text: "外观"
        color: Theme.panelTextDim
        font.pixelSize: 11
        font.bold: true
        topPadding: 4
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "主题模式"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            spacing: 6
            anchors.verticalCenter: parent.verticalCenter
            Repeater {
                model: [{k: "system", t: "跟随系统"}, {k: "light", t: "浅色"}, {k: "dark", t: "深色"}]
                Rectangle {
                    required property var modelData
                    readonly property bool active: App.themeMode === modelData.k
                    width: txt.implicitWidth + 20
                    height: 30
                    radius: 15
                    color: active ? Theme.accent : Theme.panelCard
                    border.width: 1
                    border.color: active ? Theme.accent : Theme.panelBorder
                    Text {
                        id: txt
                        anchors.centerIn: parent
                        text: parent.modelData.t
                        color: parent.active ? "#ffffff" : Theme.panelText
                        font.pixelSize: 12
                    }
                    TapHandler { onTapped: App.set_theme_mode(parent.modelData.k) }
                    Behavior on color { ColorAnimation { duration: 120 } }
                }
            }
        }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "隐藏离线设备"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { checked: App.hideOffline; onToggled: v => App.set_hide_offline(v) }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "隐藏无功能设备"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { checked: App.hideNoFunc; onToggled: v => App.set_hide_no_func(v) }
    }

    // ---- 分组：行为 ----
    Text {
        text: "行为"
        color: Theme.panelTextDim
        font.pixelSize: 11
        font.bold: true
        topPadding: 4
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "关闭时最小化到托盘"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { checked: App.minimizeToTray; onToggled: v => App.set_minimize_to_tray(v) }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "启动时静默（托盘）"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { checked: App.startMinimized; onToggled: v => App.set_start_minimized(v) }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "启动时检查更新"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { checked: App.checkUpdate; onToggled: v => App.set_check_update(v) }
    }

    // ---- 底部 ----
    Item {
        width: parent.width
        height: 32
        ModalButton {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            label: "关闭"
            onClicked: dialog.close_()
        }
    }

    // ---- 开关组件 ----
    component Toggle: Rectangle {
        id: t
        property bool checked: false
        signal toggled(bool value)

        width: 44
        height: 24
        radius: 12
        color: checked ? Theme.accent : Theme.panelBorder
        anchors.verticalCenter: parent.verticalCenter

        Rectangle {
            width: 20; height: 20; radius: 10
            anchors.verticalCenter: parent.verticalCenter
            x: t.checked ? t.width - 22 : 2
            color: "#ffffff"
            Behavior on x { NumberAnimation { duration: 120 } }
        }
        TapHandler { onTapped: t.toggled(!t.checked) }
        Behavior on color { ColorAnimation { duration: 120 } }
    }
}
