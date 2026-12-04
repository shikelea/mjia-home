import QtQuick
import QtQuick.Controls
import "../../icons"

ComboBox {
    id: box
    implicitHeight: 38
    leftPadding: 11
    rightPadding: 30
    font.pixelSize: 12
    contentItem: Text {
        text: box.displayText
        font: box.font
        color: box.enabled ? Theme.panelText : Theme.panelTextDim
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: AppIcon {
        x: box.width - width - 10
        y: (box.height - height) / 2
        name: "down"; width: 12; height: 12; color: Theme.panelTextDim
    }
    background: Rectangle {
        radius: 8; color: Theme.panelBg
        border.color: box.activeFocus ? Theme.accent : Theme.panelBorder
    }
    delegate: ItemDelegate {
        id: row
        required property int index
        width: box.width; height: 38
        highlighted: box.highlightedIndex === index
        contentItem: Text {
            text: box.textAt(row.index)
            color: Theme.panelText; font.pixelSize: 12
            verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
        }
        background: Rectangle { color: row.highlighted || row.hovered ? Theme.panelBorder : Theme.panelCard; radius: 6 }
    }
    popup: Popup {
        y: box.height + 4; width: box.width
        implicitHeight: Math.min(260, list.contentHeight + 12)
        padding: 6
        contentItem: ListView {
            id: list
            clip: true; implicitHeight: contentHeight
            model: box.popup.visible ? box.delegateModel : null
            currentIndex: box.highlightedIndex
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        }
        background: Rectangle { radius: 10; color: Theme.panelCard; border.color: Theme.panelBorder }
    }
}
