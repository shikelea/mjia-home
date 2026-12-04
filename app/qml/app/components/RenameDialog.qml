import QtQuick
import "."

// 改名对话框：镜像 rename_dialog.py——留空或点「恢复默认」还原云端名。
ModalDialog {
    id: dialog
    objectName: "renameDialog"

    property string did: ""
    property string cloudName: ""
    property string initialName: ""

    panelWidth: 420

    function begin(info: var): void {
        did = info.did || ""
        cloudName = info.cloud || ""
        initialName = info.current || ""
        nameInput.text = initialName
        open = true
        nameInput.forceActiveFocus()
        nameInput.selectAll()
    }

    ModalTitle { text: "修改设备名称" }

    ModalHint {
        text: cloudName.length ? `留空或点「恢复默认」可还原为「${cloudName}」。`
                               : "为这台设备起一个本地显示名，不会同步到云端。"
    }

    ModalInput {
        id: nameInput
        objectName: "renameNameInput"
        onAccepted: dialog._commit(nameInput.text)
    }

    // 按钮行：恢复默认靠左，取消/确定靠右
    Item {
        width: parent.width
        height: 32

        ModalButton {
            id: restoreBtn
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            label: "恢复默认名称"
            onClicked: {
                App.rename_device(dialog.did, "")
                dialog.close_()
            }
        }
        Row {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            ModalButton {
                objectName: "renameCancelButton"
                label: "取消"
                onClicked: dialog.close_()
            }
            ModalButton {
                objectName: "renameConfirmButton"
                label: "确定"
                primary: true
                onClicked: dialog._commit(nameInput.text)
            }
        }
    }

    function _commit(text: string): void {
        App.rename_device(dialog.did, text)
        dialog.close_()
    }
}
