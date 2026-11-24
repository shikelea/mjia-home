import QtQuick
import QtQuick.Controls

// 第 0 阶段原型外壳：3D 场景 + 左上角信息卡 + 右侧场景按钮（玻璃拟态）。
// 这些 2D 浮层的观感同样是原型要验证的内容之一。
Window {
    id: win
    width: 1280
    height: 720
    visible: true
    title: "MiHome 3D 原型"
    color: "#4f7cb4"

    property real fps: 0
    property int frames: 0
    property double lastSample: 0

    // 标定覆盖值（由 main.py 的 --mag / --pitch / --yaw 注入）
    property real magOverride: 0
    property real camPitchOverride: 0
    property real camYawOverride: 0

    // 供 WebEngine 之外的截图与调试读取
    property alias autoRotate: scene.autoRotate
    property alias zoomLevel: scene.zoom

    FloorPlan3D {
        id: scene
        anchors.fill: parent

        // 标定覆盖值转发
        magOverride: win.magOverride > 0 ? win.magOverride : 0
        camPitch: win.camPitchOverride !== 0 ? win.camPitchOverride : -42
        camYawBase: win.camYawOverride !== 0 ? win.camYawOverride : 45
    }

    // ---- FPS 采样：FrameAnimation 每渲染一帧触发一次 ----
    FrameAnimation {
        running: true
        onTriggered: win.frames++
    }

    Timer {
        interval: 500
        running: true
        repeat: true
        onTriggered: {
            const now = Date.now()
            if (win.lastSample > 0) {
                const dt = (now - win.lastSample) / 1000
                if (dt > 0) win.fps = win.frames / dt
            }
            win.frames = 0
            win.lastSample = now
        }
    }

    Text {
        id: fpsLabel
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.margins: 16
        text: win.fps.toFixed(0) + " FPS"
        color: Qt.rgba(1, 1, 1, 0.75)
        font.pixelSize: 13
        font.family: "Consolas"
    }

    // ---- 左上角信息卡（玻璃拟态）----
    Rectangle {
        x: 28
        y: 24
        width: 300
        height: 84
        radius: 14
        color: Qt.rgba(1, 1, 1, 0.12)
        border.color: Qt.rgba(1, 1, 1, 0.20)
        border.width: 1

        Column {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: 18
            spacing: 6

            Row {
                spacing: 10
                Text {
                    text: "惟睦港"
                    color: "#ffffff"
                    font.pixelSize: 20
                    font.bold: true
                }
                Text {
                    text: "26°"
                    color: Qt.rgba(1, 1, 1, 0.82)
                    font.pixelSize: 17
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 2
                }
            }

            Text {
                text: "27.4 ~ 30.6°   61.0 ~ 75.5%   优"
                color: Qt.rgba(1, 1, 1, 0.62)
                font.pixelSize: 12
            }
        }
    }

    // ---- 右侧场景按钮（玻璃拟态）----
    Column {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 24
        spacing: 14

        Repeater {
            model: [
                { label: "离家", glyph: "⏻" },
                { label: "回家", glyph: "⌂" },
                { label: "全屋·晚安", glyph: "☾" }
            ]
            delegate: Rectangle {
                id: sceneBtn
                required property var modelData
                width: 132
                height: 44
                radius: 22
                color: btnHover.hovered ? Qt.rgba(1, 1, 1, 0.20) : Qt.rgba(1, 1, 1, 0.12)
                border.color: Qt.rgba(1, 1, 1, 0.22)
                border.width: 1

                Row {
                    anchors.centerIn: parent
                    spacing: 10
                    Text {
                        text: sceneBtn.modelData.glyph
                        color: Qt.rgba(1, 1, 1, 0.88)
                        font.pixelSize: 14
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: sceneBtn.modelData.label
                        color: "#ffffff"
                        font.pixelSize: 14
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                HoverHandler { id: btnHover }
            }
        }
    }

    // ---- 底部控制条 ----
    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 26
        width: 400
        height: 52
        radius: 26
        color: Qt.rgba(1, 1, 1, 0.12)
        border.color: Qt.rgba(1, 1, 1, 0.20)
        border.width: 1

        Row {
            anchors.centerIn: parent
            spacing: 18

            Text {
                id: rotBtn
                text: scene.autoRotate ? "⏸ 暂停旋转" : "▶ 自动旋转"
                color: "#ffffff"
                font.pixelSize: 13
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -8
                    cursorShape: Qt.PointingHandCursor
                    onClicked: scene.autoRotate = !scene.autoRotate
                }
            }

            Rectangle {
                width: 1
                height: 20
                color: Qt.rgba(1, 1, 1, 0.25)
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                id: lightBtn
                text: scene.lightWarmth > 0.5 ? "☀ 暖光" : "☀ 冷光"
                color: "#ffffff"
                font.pixelSize: 13
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -8
                    cursorShape: Qt.PointingHandCursor
                    onClicked: scene.lightWarmth = scene.lightWarmth > 0.5 ? 0.0 : 1.0
                }
            }

            Rectangle {
                width: 1
                height: 20
                color: Qt.rgba(1, 1, 1, 0.25)
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: "＋"
                color: "#ffffff"
                font.pixelSize: 16
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -8
                    cursorShape: Qt.PointingHandCursor
                    onClicked: scene.zoom = Math.min(2.2, scene.zoom * 1.15)
                }
            }

            Text {
                text: "－"
                color: "#ffffff"
                font.pixelSize: 16
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -8
                    cursorShape: Qt.PointingHandCursor
                    onClicked: scene.zoom = Math.max(0.5, scene.zoom / 1.15)
                }
            }
        }
    }

    // 拖拽旋转（放最底层，不挡浮层按钮）
    // 提示：主场景的 magOverride 自动值约 0.28
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton
        property real lastX: 0
        onPressed: (mouse) => {
            lastX = mouse.x
            scene.autoRotate = false
        }
        onPositionChanged: (mouse) => {
            if (!pressed) return
            const dx = mouse.x - lastX
            lastX = mouse.x
            scene.yawOffset += dx * 0.4
        }
    }
}
