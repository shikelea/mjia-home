import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Pure scene controls shared by the production shell and the standalone demo.
Rectangle {
    id: tools
    property var scene: null
    property real uiScale: 1
    signal closeRequested()

    implicitWidth: 390 * uiScale
    implicitHeight: 128 * uiScale
    color: "#eb345f96"
    radius: 8 * uiScale
    border.width: 1
    border.color: "#30ffffff"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16 * tools.uiScale
        spacing: 14 * tools.uiScale

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: "视图"
                color: "#ffffff"
                font.pixelSize: Math.max(12, 14 * tools.uiScale)
            }
            Item { Layout.fillWidth: true }
            ToolAction {
                text: "×"
                Accessible.name: "关闭视图工具"
                onClicked: tools.closeRequested()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8 * tools.uiScale
            ToolAction {
                Layout.fillWidth: true
                enabled: !!tools.scene
                text: tools.scene && tools.scene.autoRotate ? "暂停旋转" : "自动旋转"
                onClicked: tools.scene.autoRotate = !tools.scene.autoRotate
            }
            ToolAction {
                Layout.fillWidth: true
                enabled: !!tools.scene
                text: tools.scene && tools.scene.lightWarmth > 0.5 ? "暖光" : "冷光"
                onClicked: tools.scene.lightWarmth = tools.scene.lightWarmth > 0.5 ? 0 : 1
            }
            ToolAction {
                enabled: !!tools.scene
                text: "−"
                Accessible.name: "缩小户型"
                onClicked: tools.scene.zoom = Math.max(0.5, tools.scene.zoom / 1.12)
            }
            ToolAction {
                enabled: !!tools.scene
                text: "+"
                Accessible.name: "放大户型"
                onClicked: tools.scene.zoom = Math.min(2.2, tools.scene.zoom * 1.12)
            }
        }
    }

    component ToolAction: Button {
        id: action
        implicitWidth: Math.max(32 * tools.uiScale, label.implicitWidth + 18 * tools.uiScale)
        implicitHeight: 30 * tools.uiScale
        focusPolicy: Qt.StrongFocus
        Accessible.name: text
        contentItem: Text {
            id: label
            text: action.text
            color: action.enabled ? "#ffffff" : "#68ffffff"
            font.pixelSize: Math.max(12, 13 * tools.uiScale)
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            color: action.down ? "#30ffffff" : action.hovered ? "#20ffffff" : "#0cffffff"
            radius: 4 * tools.uiScale
            border.width: action.activeFocus ? 1 : 0
            border.color: "#b3ffffff"
            Behavior on color { ColorAnimation { duration: 120 } }
        }
    }
}
