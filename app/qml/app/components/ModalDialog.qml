import QtQuick
import QtQuick.Controls

// 居中模态对话框底座：由窗口 Overlay 管理层级、焦点和输入隔离。
// 配色用 panel* 系列（跟随深浅主题），与玻璃浮层区分。
// 通用控件（ModalTitle/ModalHint/ModalInput/ModalButton）是同目录的独立文件。
Item {
    id: modal

    property bool open: false
    default property alias content: panelContent.data
    property real panelWidth: 420
    property string title: ""
    readonly property Item contentItem: panelContent
    readonly property bool modalActive: popup.visible

    anchors.fill: parent

    onOpenChanged: {
        if (open) popup.open()
        else popup.close()
    }

    Popup {
        id: popup
        objectName: "modalPopup"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(modal.panelWidth, parent ? parent.width - 40 : modal.panelWidth)
        height: Math.min(panelContent.implicitHeight + 40,
                         parent ? Math.max(1, parent.height - 40) : panelContent.implicitHeight + 40)
        padding: 20
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onAboutToHide: modal.open = false

        Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
        background: Rectangle {
            radius: 16
            color: Theme.panelBg
            border.width: 1
            border.color: Theme.panelBorder
        }

        enter: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180 }
            NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 180; easing.type: Easing.OutCubic }
        }
        exit: Transition {
            NumberAnimation { property: "opacity"; to: 0; duration: 180 }
            NumberAnimation { property: "scale"; to: 0.94; duration: 180 }
        }

        contentItem: Flickable {
            objectName: "modalContentScroll"
            contentWidth: width
            contentHeight: panelContent.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.VerticalFlick
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            Column {
                id: panelContent
                width: parent.width
                spacing: 12
            }
        }
    }

    function close_(): void {
        modal.open = false
    }
}
