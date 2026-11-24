import QtQuick

// 对话框按钮：primary 用主题色实心，次级用描边
Rectangle {
    property string label: ""
    property bool primary: false
    signal clicked()

    width: btnLabel.implicitWidth + 36
    height: 32
    radius: 8
    color: primary ? Theme.accent
                   : (btnHover.hovered ? Theme.panelCard : Theme.panelBg)
    border.width: primary ? 0 : 1
    border.color: Theme.panelBorder

    Text {
        id: btnLabel
        anchors.centerIn: parent
        text: parent.label
        color: parent.primary ? "#ffffff" : Theme.panelText
        font.pixelSize: 13
    }
    HoverHandler { id: btnHover }
    TapHandler { onTapped: parent.clicked() }
    Behavior on color { ColorAnimation { duration: 120 } }
}
