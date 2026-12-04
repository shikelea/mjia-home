import QtQuick
import QtQuick.Controls

Popup {
    id: surface
    parent: Overlay.overlay
    property color surfaceColor: Theme.panelBg
    property real cornerRadius: 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    Overlay.modal: Rectangle { color: "#660e1c2b" }
    background: Rectangle {
        radius: surface.cornerRadius
        color: surface.surfaceColor
        // Popup content can contain empty cells. They must consume input too.
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            onWheel: wheel => { wheel.accepted = true }
        }
    }
}
