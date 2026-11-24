import QtQuick

// 轻提示：底部控制条上方淡入淡出，2.5s 自动消失。
// 镜像 app.ui.toast 的语义（info / warn / error），但不依赖 QtWidgets。
Item {
    id: toast
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: 96
    width: pill.width
    height: pill.height
    opacity: 0
    visible: opacity > 0

    property string kind: "info"

    function show(message: string, k: string): void {
        label.text = message
        toast.kind = k || "info"
        toast.opacity = 1
        hideTimer.restart()
    }

    Rectangle {
        id: pill
        width: label.implicitWidth + 40
        height: 38
        radius: 19
        color: {
            switch (toast.kind) {
            case "error": return Qt.rgba(0.75, 0.25, 0.25, 0.92)
            case "warn": return Qt.rgba(0.85, 0.65, 0.25, 0.92)
            default: return Qt.rgba(0.15, 0.16, 0.2, 0.88)
            }
        }

        Text {
            id: label
            anchors.centerIn: parent
            color: "#ffffff"
            font.pixelSize: 13
        }
    }

    Timer {
        id: hideTimer
        interval: 2500
        onTriggered: toast.opacity = 0
    }

    Behavior on opacity { NumberAnimation { duration: 180 } }
}
