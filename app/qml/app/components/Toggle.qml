import QtQuick

// 开关：Tab 可聚焦，空格/回车切换，读屏按复选框念出名称和开关状态。
// 只发 toggled(新值)，checked 由调用方绑定到 VM 再写回。
// label 是读屏名称：开关旁边的文字是另一个 Text，读屏不会自动把它们关联起来。
Rectangle {
    id: t
    property bool checked: false
    property string label: ""
    property bool centerInParent: true
    signal toggled(bool value)

    function toggle(): void {
        if (enabled) toggled(!checked)
    }

    width: 44
    height: 24
    radius: height / 2
    color: checked ? Theme.accent : Theme.panelBorder
    opacity: enabled ? 1 : 0.5
    anchors.verticalCenter: centerInParent && parent ? parent.verticalCenter : undefined
    activeFocusOnTab: enabled
    Accessible.role: Accessible.CheckBox
    Accessible.name: label
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onPressAction: t.toggle()
    Accessible.onToggleAction: t.toggle()
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            t.toggle()
            event.accepted = true
        }
    }

    Rectangle {
        width: t.height - 4; height: width; radius: width / 2
        anchors.verticalCenter: parent.verticalCenter
        x: t.checked ? t.width - width - 2 : 2
        color: "#ffffff"
        Behavior on x { NumberAnimation { duration: 120 } }
    }
    TapHandler { onTapped: t.toggle() }
    FocusRing {}
    Behavior on color { ColorAnimation { duration: 120 } }
}
