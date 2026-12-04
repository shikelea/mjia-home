import QtQuick
import QtQuick.Controls

TextField {
    id: field
    implicitHeight: 38
    leftPadding: 11
    rightPadding: 11
    font.pixelSize: 12
    color: Theme.panelText
    placeholderTextColor: Theme.panelTextDim
    selectByMouse: true
    background: Rectangle {
        radius: 8; color: Theme.panelBg
        border.color: field.activeFocus ? Theme.accent : Theme.panelBorder
    }
}
