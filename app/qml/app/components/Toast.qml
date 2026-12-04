import QtQuick

// 轻提示：底部控制条上方淡入淡出，按文字长短停留 2.5～6 秒。
// 镜像 app.ui.toast 的语义（info / warn / error），但不依赖 QtWidgets。
// 宿主窗口应把它放进 Overlay.overlay：z 高于弹窗暗层，设备弹窗打开时也看得见。
Item {
    id: toast
    objectName: "toast"
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: bottomOffset
    z: 1000000
    width: pill.width
    height: pill.height
    opacity: 0
    visible: opacity > 0

    property string kind: "info"
    property real bottomOffset: 96
    readonly property string text: label.text
    // 长错误文本换行显示，不再被单行裁掉
    readonly property real maxWidth: Math.max(160, Math.min(560, (parent ? parent.width : 400) - 48))

    function show(message: string, k: string): void {
        label.text = message
        toast.kind = k || "info"
        toast.opacity = 1
        hideTimer.interval = Math.min(6000, 2500 + Math.max(0, message.length - 24) * 60)
        hideTimer.restart()
    }

    Rectangle {
        id: pill
        width: Math.min(toast.maxWidth, label.width + 40)
        height: Math.max(38, label.height + 20)
        radius: Math.min(19, height / 2)
        color: {
            switch (toast.kind) {
            case "error": return Qt.rgba(0.75, 0.25, 0.25, 0.92)
            case "warn": return Qt.rgba(0.85, 0.65, 0.25, 0.92)
            default: return Qt.rgba(0.15, 0.16, 0.2, 0.88)
            }
        }

        Text {
            id: label
            objectName: "toastLabel"
            anchors.centerIn: parent
            width: Math.min(implicitWidth, toast.maxWidth - 40)
            wrapMode: Text.Wrap
            maximumLineCount: 4
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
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
