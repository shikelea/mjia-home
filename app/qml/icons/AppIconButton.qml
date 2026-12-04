import QtQuick
import QtQuick.Controls

Button {
    id: button
    property string iconName: ""
    property color iconColor: "#ffffff"
    property color hoverColor: Qt.rgba(iconColor.r, iconColor.g, iconColor.b, 0.10)
    property color pressedColor: Qt.rgba(iconColor.r, iconColor.g, iconColor.b, 0.18)
    property color focusColor: "#51c7af"
    property real iconSize: 18
    implicitWidth: 36
    implicitHeight: 36
    padding: 6
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    ToolTip.visible: hovered && text.length > 0
    ToolTip.delay: 650
    ToolTip.text: text
    contentItem: Item {
        AppIcon {
            anchors.centerIn: parent
            width: button.iconSize
            height: width
            name: button.iconName
            color: button.iconColor
            opacity: button.enabled ? 1 : 0.4
        }
    }
    background: Rectangle {
        radius: Math.min(width, height) / 2
        color: button.down ? button.pressedColor : button.hovered ? button.hoverColor : "transparent"
        border.width: button.activeFocus ? 2 : 0
        border.color: button.focusColor
        Behavior on color { ColorAnimation { duration: 120 } }
    }
}
