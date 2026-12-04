import QtQuick
import QtQuick.Controls

Rectangle {
    id: cover
    objectName: "sceneLoadingOverlay"
    color: "#172333"
    property bool failed: false
    signal backRequested()
    signal retryRequested()
    z: 20
    MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }
    Button {
        x: 28; y: 24; text: "‹ 返回首页"; padding: 12
        onClicked: cover.backRequested()
        contentItem: Text { text: parent.text; color: "#dce9f6"; font.pixelSize: 14 }
        background: Rectangle { radius: 6; color: parent.hovered ? "#18ffffff" : "transparent" }
    }
    Column {
        anchors.centerIn: parent; spacing: 26
        Canvas {
            id: cube
            width: 96; height: 96; anchors.horizontalCenter: parent.horizontalCenter
            onPaint: {
                var c=getContext("2d"); c.reset(); c.strokeStyle="#c5daed"; c.lineWidth=2
                c.beginPath(); c.moveTo(48,7); c.lineTo(84,27); c.lineTo(84,69); c.lineTo(48,90)
                c.lineTo(12,69); c.lineTo(12,27); c.closePath()
                c.moveTo(12,27); c.lineTo(48,48); c.lineTo(84,27)
                c.moveTo(48,48); c.lineTo(48,90); c.moveTo(48,7); c.lineTo(48,48); c.stroke()
            }
            SequentialAnimation on opacity {
                running: cover.visible && !cover.failed; loops: Animation.Infinite
                NumberAnimation { to: 0.35; duration: 600 }
                NumberAnimation { to: 1; duration: 600 }
            }
        }
        ProgressBar {
            width: 260; height: 5
            anchors.horizontalCenter: parent.horizontalCenter
            indeterminate: true; visible: !cover.failed
            background: Rectangle { radius: 2.5; color: "#33465c" }
            contentItem: Item {
                clip: true
                Rectangle {
                    width: 70; height: parent.height; radius: 2.5; color: "#b5cce2"
                    NumberAnimation on x {
                        from: -70; to: 260; duration: 1100; loops: Animation.Infinite
                        running: cover.visible && !cover.failed
                        easing.type: Easing.InOutSine
                    }
                }
            }
        }
        Text { text: cover.failed ? "三维场景加载失败" : "正在构建三维场景…"; color: "#dce9f6"; font.pixelSize: 17; anchors.horizontalCenter: parent.horizontalCenter }
        Text { text: cover.failed ? "请重试或返回首页" : "正在准备户型、墙体与家具"; color: "#8da2b8"; font.pixelSize: 12; anchors.horizontalCenter: parent.horizontalCenter }
        Button { text: "重新加载"; visible: cover.failed; anchors.horizontalCenter: parent.horizontalCenter; onClicked: cover.retryRequested() }
    }
}
