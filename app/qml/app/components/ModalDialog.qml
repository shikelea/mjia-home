import QtQuick

// 居中模态对话框底座：遮罩 + 居中实体面板 + 缩放淡入。
// 配色用 panel* 系列（跟随深浅主题），与玻璃浮层区分。
// 通用控件（ModalTitle/ModalHint/ModalInput/ModalButton）是同目录的独立文件。
Rectangle {
    id: modal

    property bool open: false
    default property alias content: panelContent.data
    property real panelWidth: 420
    property string title: ""

    anchors.fill: parent
    visible: open || mask.opacity > 0
    color: "transparent"

    onOpenChanged: {
        if (open) { mask.opacity = 1; panel.scale = 1; panel.opacity = 1 }
        else { mask.opacity = 0; panel.scale = 0.94; panel.opacity = 0 }
    }

    Rectangle {
        id: mask
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.35)
        opacity: 0
        MouseArea { anchors.fill: parent; onClicked: modal.close_() }
        Behavior on opacity { NumberAnimation { duration: 180 } }
    }

    Rectangle {
        id: panel
        width: Math.min(modal.panelWidth, parent.width - 40)
        height: panelContent.implicitHeight + 40
        anchors.centerIn: parent
        radius: 16
        color: Theme.panelBg
        border.width: 1
        border.color: Theme.panelBorder
        scale: 0.94
        opacity: 0

        Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 180 } }

        Column {
            id: panelContent
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 20
            spacing: 12
        }
    }

    function close_(): void {
        modal.open = false
    }
}
