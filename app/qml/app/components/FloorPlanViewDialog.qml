import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    objectName: "floorPlanViewDialog"
    property var viewSource: null
    property string operation: ""
    property string targetViewId: ""
    property string targetName: ""
    property string errorText: ""
    // Editor draft for "create"; without it Save As copies the saved view.
    property var draftPlan: null
    signal committed()

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(460, parent ? parent.width - 40 : 460)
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
    title: operation === "create" ? "另存为新视图"
           : operation === "rename" ? "修改视图名称" : "删除当前视图"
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

    function begin(kind, plan) {
        if (!viewSource)
            return
        operation = kind
        draftPlan = kind === "create" && plan ? plan : null
        targetViewId = viewSource.currentViewId
        targetName = viewSource.currentViewName
        errorText = ""
        nameInput.text = kind === "create" ? "" : targetName
        open()
    }
    onOpened: {
        if (operation === "delete")
            cancelButton.forceActiveFocus()
        else {
            nameInput.forceActiveFocus()
            nameInput.selectAll()
        }
    }

    function commit() {
        if (!viewSource || targetViewId !== viewSource.currentViewId) {
            errorText = "当前视图已变更，请关闭后重新操作"
            return
        }
        const success = operation === "create"
                        ? (draftPlan ? viewSource.createViewFromPlan(nameInput.text, draftPlan)
                                     : viewSource.createView(nameInput.text))
                      : operation === "rename" ? viewSource.renameView(targetViewId, nameInput.text)
                      : viewSource.deleteView(targetViewId)
        if (!success) {
            errorText = viewSource.status
            return
        }
        close()
        committed()
    }

    contentItem: ColumnLayout {
        spacing: 16
        Label {
            Layout.fillWidth: true
            text: dialog.operation === "delete"
                  ? "确定删除「" + dialog.targetName + "」？其户型和房间绑定会一起删除。"
                    + (dialog.viewSource && dialog.viewSource.views.length === 1
                       ? "删除后返回未保存的示例户型。" : "") + "此操作不可撤销。"
                  : dialog.operation === "create"
                    ? "复制当前户型和房间绑定，作为独立的本地视图。名称不会同步到米家。"
                    : "设置一个本地名称，最多 40 个字符。"
            color: Theme.panelText
            wrapMode: Text.Wrap
            font.pixelSize: 13
        }
        TextField {
            id: nameInput
            objectName: "floorPlanViewNameInput"
            Layout.fillWidth: true
            visible: dialog.operation !== "delete"
            maximumLength: 40
            placeholderText: "例如：家中 · 一层"
            Accessible.name: "视图名称"
            selectByMouse: true
            onAccepted: dialog.commit()
        }
        Label {
            Layout.fillWidth: true
            visible: !!dialog.errorText
            text: dialog.errorText
            color: "#c44747"
            wrapMode: Text.Wrap
            Accessible.role: Accessible.AlertMessage
        }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            Button {
                id: cancelButton
                objectName: "cancelFloorPlanViewButton"
                text: "取消"
                onClicked: dialog.reject()
            }
            Button {
                objectName: "confirmFloorPlanViewButton"
                text: dialog.operation === "delete" ? "确认删除" : "保存"
                onClicked: dialog.commit()
            }
        }
    }
}
