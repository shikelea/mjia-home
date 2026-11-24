import QtQuick

// 对话框输入框：圆角描边，聚焦时用主题色
Rectangle {
    property alias text: input.text
    property alias echoMode: input.echoMode
    // 常用编辑操作转发给内部 TextInput（外部直接调用）
    function selectAll(): void { input.selectAll() }
    function forceActiveFocus(): void { input.forceActiveFocus() }
    signal accepted(string value)

    width: parent ? parent.width : 200
    height: 34
    radius: 8
    color: Theme.panelCard
    border.width: 1
    border.color: input.activeFocus ? Theme.accent : Theme.panelBorder

    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        verticalAlignment: TextInput.AlignVCenter
        color: Theme.panelText
        font.pixelSize: 13
        clip: true
        onAccepted: parent.accepted(text)
    }
}
