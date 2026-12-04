import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    objectName: "floorPlanDraftDialog"
    property string errorText: ""
    signal saveRequested()
    signal discardRequested()
    signal saveAsRequested()
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(480, parent ? parent.width - 40 : 480)
    modal: true
    focus: true
    palette.window: Theme.panelBg
    palette.windowText: Theme.panelText
    palette.base: Theme.panelCard
    palette.text: Theme.panelText
    palette.button: Theme.panelCard
    palette.buttonText: Theme.panelText
    palette.highlight: Theme.accent
    palette.highlightedText: "#ffffff"
    closePolicy: Popup.CloseOnEscape
    padding: 22
    title: "户型还有未保存的更改"
    background: Rectangle {
        color: Theme.panelBg
        border.color: Theme.panelBorder
        border.width: 1
        radius: 12
    }
    header: Label {
        text: dialog.title
        color: Theme.panelText
        font.pixelSize: 18
        padding: 22
        bottomPadding: 0
    }
    onOpened: cancelButton.forceActiveFocus()
    contentItem: ColumnLayout {
        spacing: 16
        Label {
            Layout.fillWidth: true
            text: "保存后继续，或放弃这次编辑。取消会保留当前草稿。"
            color: Theme.panelText
            wrapMode: Text.Wrap
        }
        Label {
            Layout.fillWidth: true
            visible: !!dialog.errorText
            text: dialog.errorText
            color: "#c44747"
            wrapMode: Text.Wrap
            Accessible.role: Accessible.AlertMessage
        }
        Label {
            Layout.fillWidth: true
            visible: !!dialog.errorText
            text: "可以把这份草稿另存为新视图保留下来，原视图和其他窗口的修改都不会被覆盖。"
            color: Theme.panelText
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.fillWidth: true
            Button {
                objectName: "discardFloorPlanDraftButton"
                text: "放弃更改"
                onClicked: dialog.discardRequested()
            }
            Item { Layout.fillWidth: true }
            Button {
                objectName: "saveAsFloorPlanDraftButton"
                visible: !!dialog.errorText
                text: "另存为新视图"
                onClicked: dialog.saveAsRequested()
            }
            Button {
                id: cancelButton
                objectName: "cancelFloorPlanDraftButton"
                text: "取消"
                onClicked: dialog.reject()
            }
            Button {
                objectName: "saveFloorPlanDraftButton"
                text: "保存并继续"
                onClicked: dialog.saveRequested()
            }
        }
    }
}
