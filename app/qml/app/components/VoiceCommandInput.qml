import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: input
    required property var controller
    property string homeKey: App.currentHome
    spacing: 6
    signal submitted()
    signal canceled()

    function submit(): void {
        if (controller.submit_command(command.text)) {
            command.clear()
            submitted()
        }
    }

    function focusField(): void { command.forceActiveFocus() }
    onHomeKeyChanged: command.clear()
    onVisibleChanged: if (!visible) command.clear()

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        TextField {
            id: command
            objectName: "voiceCommandField"
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            font.pixelSize: 13
            placeholderText: "输入小爱指令"
            Accessible.name: "小爱文字指令"
            Accessible.description: targetLabel.text
            color: Theme.panelText
            placeholderTextColor: Theme.panelTextDim
            selectByMouse: true
            onAccepted: input.submit()
            Keys.onEscapePressed: event => {
                command.clear()
                input.canceled()
                event.accepted = true
            }
            background: Rectangle {
                radius: 8
                color: Theme.panelCard
                border.color: command.activeFocus ? Theme.accent : Theme.panelBorder
                border.width: command.activeFocus ? 2 : 1
            }
        }
        ModalButton {
            id: send
            objectName: "voiceCommandSend"
            Layout.preferredWidth: 68
            Layout.preferredHeight: 38
            label: input.controller.busy ? "发送中" : "发送"
            enabled: input.controller.available && !input.controller.busy
                     && command.text.trim().length > 0
            Accessible.name: "发送小爱指令"
            onClicked: input.submit()
        }
    }

    Text {
        id: targetLabel
        objectName: "voiceCommandTarget"
        Layout.fillWidth: true
        text: "发送给「" + input.controller.speakerLabel + "」"
              + (input.controller.fallback ? "（默认音箱暂不可用）" : "")
        color: Theme.panelTextDim
        font.pixelSize: 12
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
}
