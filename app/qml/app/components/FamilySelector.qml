import QtQuick
import QtQuick.Controls

Button {
    id: selector
    objectName: "homeFamilySelector"
    property real uiScale: 1
    property color textColor: "white"
    property bool menuAlignRight: false
    readonly property var homes: typeof App.homes !== "undefined" ? App.homes : []
    text: typeof App.currentHomeName !== "undefined" ? App.currentHomeName : "我的家"
    implicitWidth: Math.min(280 * uiScale, Math.ceil(familyLabel.implicitWidth) + 2)
    implicitHeight: 45 * uiScale
    padding: 0
    leftPadding: 0
    rightPadding: 0
    Accessible.name: homes.length > 1 ? "点击家庭名称切换家庭" : "当前家庭：" + text
    onClicked: if (homes.length > 1) familyMenu.open()
    contentItem: Text {
        id: familyLabel
        objectName: "homeFamilyName"
        text: selector.text
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        color: selector.textColor; font.family: "Microsoft YaHei UI"
        font.pixelSize: 26 * selector.uiScale; font.weight: Font.DemiBold
    }
    background: Item { }
    ToolTip.visible: hovered && homes.length > 1
    ToolTip.text: "点击名称切换家庭"
    ToolTip.delay: 600
    HoverHandler { cursorShape: selector.homes.length > 1 ? Qt.PointingHandCursor : Qt.ArrowCursor }
    Connections {
        target: App
        function onCurrentHomeChanged() { familyMenu.close() }
        function onLoginStateChanged() { if (!App.loggedIn) familyMenu.close() }
    }
    Popup {
        id: familyMenu
        objectName: "homeFamilyMenu"
        x: selector.menuAlignRight ? selector.width - width : 0
        y: selector.height + 6
        width: Math.min(320, selector.Window.window ? selector.Window.window.width - 40 : 320)
        height: Math.min(420, familyList.contentHeight + 54)
        padding: 12
        focus: true
        background: Rectangle { radius: 12; color: "#f9fbfe"; border.color: "#d5dfec" }
        Column {
            anchors.fill: parent; spacing: 8
            Text { text: "选择家庭"; font.pixelSize: 12; color: "#718096" }
            ListView {
                id: familyList
                width: parent.width; height: Math.max(36, familyMenu.availableHeight-26)
                model: selector.homes; clip: true; spacing: 4
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { }
                delegate: Button {
                    required property var modelData
                    required property int index
                    objectName: "familyChoice_" + index
                    width: ListView.view.width; height: 42
                    text: modelData.name + (App.currentHome === modelData.key ? "  ✓" : "")
                    onClicked: { App.select_home(modelData.key); familyMenu.close() }
                }
            }
        }
    }
}
