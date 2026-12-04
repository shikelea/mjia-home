import QtQuick
import QtQuick.Controls

// 对话框按钮：primary 用主题色实心，次级用描边。
// 基于 Button：Tab 可聚焦，空格/回车触发，读屏念出按钮名；外观与原来的自绘版一致。
Button {
    id: control
    property string label: ""
    property bool primary: false

    text: label
    width: btnLabel.implicitWidth + 36
    height: 32
    padding: 0
    focusPolicy: Qt.StrongFocus
    Accessible.name: label
    Keys.onReturnPressed: control.clicked()
    Keys.onEnterPressed: control.clicked()

    contentItem: Text {
        id: btnLabel
        text: control.label
        color: control.primary ? "#ffffff" : Theme.panelText
        font.pixelSize: 13
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 8
        color: control.primary ? Theme.accent
                               : (control.hovered || control.down ? Theme.panelCard : Theme.panelBg)
        border.width: control.primary ? 0 : 1
        border.color: Theme.panelBorder
        opacity: control.enabled ? 1 : 0.5
        Behavior on color { ColorAnimation { duration: 120 } }
    }
    FocusRing { radius: 11 }
}
