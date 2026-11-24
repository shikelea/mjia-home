import QtQuick

// 底部控制条：旋转 / 光照 / 缩放。
// 阶段 1 只接 3D 场景的属性；阶段 8 之前这些都是原型的控制项。
GlassCard {
    id: bar
    width: row.implicitWidth + 48
    height: 52
    radiusPx: 26

    // 由 main.qml 在 Loader 加载完成后绑定到 FloorPlan3D
    property Item scene: null

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 18

        ControlLabel {
            text: scene && scene.autoRotate ? "⏸ 暂停旋转" : "▶ 自动旋转"
            onClicked: if (scene) scene.autoRotate = !scene.autoRotate
        }

        Separator {}

        ControlLabel {
            text: scene && scene.lightWarmth > 0.5 ? "☀ 暖光" : "☀ 冷光"
            onClicked: if (scene) scene.lightWarmth = scene.lightWarmth > 0.5 ? 0.0 : 1.0
        }

        Separator {}

        ControlLabel {
            text: "＋"
            fontSize: 16
            onClicked: if (scene) scene.zoom = Math.min(2.2, scene.zoom * 1.15)
        }

        ControlLabel {
            text: "－"
            fontSize: 16
            onClicked: if (scene) scene.zoom = Math.max(0.5, scene.zoom / 1.15)
        }
    }

    component ControlLabel: Text {
        id: lbl
        property int fontSize: 13
        signal clicked()

        color: Theme.glassText
        font.pixelSize: lbl.fontSize
        anchors.verticalCenter: parent.verticalCenter

        TapHandler {
            onTapped: lbl.clicked()
        }
    }

    component Separator: Rectangle {
        width: 1
        height: 20
        color: Qt.rgba(1, 1, 1, 0.25)
        anchors.verticalCenter: parent.verticalCenter
    }
}
