import QtQuick
import QtQuick.Controls
import "../../icons"

AppIconButton {
    id: fab
    objectName: "voiceFabBall"
    required property var controller
    readonly property bool composerOpen: composer.visible
    function dismiss(): void { composer.close() }

    width: 48
    height: width
    iconName: "sound"
    iconSize: 24
    iconColor: Theme.panelText
    focusColor: Theme.accent
    text: "小爱文字指令"
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    onClicked: {
        if (composer.visible) dismiss()
        else composer.open()
    }
    onVisibleChanged: if (!visible) dismiss()

    background: Rectangle {
        radius: width / 2
        color: fab.down || fab.hovered ? Theme.panelBorder : Theme.panelCard
        border.color: Theme.accent
        border.width: fab.activeFocus ? 2 : 1
    }

    Popup {
        id: composer
        objectName: "voiceFabComposer"
        x: fab.width - width
        y: -height - 10
        width: 338
        padding: 12
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        onOpened: voiceInput.focusField()
        onClosed: if (fab.visible && fab.Window.active) fab.forceActiveFocus()
        background: Rectangle {
            radius: 14
            color: Theme.panelBg
            border.color: Theme.panelBorder
        }
        contentItem: VoiceCommandInput {
            id: voiceInput
            controller: fab.controller
            onSubmitted: fab.dismiss()
            onCanceled: fab.dismiss()
        }
    }
}
