import QtQuick
import QtQuick.Controls
import "../../icons"

Row {
    id: navigation
    objectName: "homeBottomNavigation"
    property string currentPage: "home"
    property real uiScale: 1
    property bool onBlue: false
    signal navigate(string page)
    spacing: 42 * uiScale

    NavButton { objectName: "homeNavigationButton"; pageName: "home"; navSymbol: "home"; label: "米家" }
    NavButton { objectName: "threeDNavigationButton"; pageName: "3d"; navSymbol: "build"; label: "3D 中控" }
    NavButton { objectName: "automationNavigationButton"; pageName: "automation"; navSymbol: "control"; label: "编排" }
    NavButton { objectName: "settingsNavigationButton"; pageName: "mine"; navSymbol: "user"; label: "我的" }

    component NavButton: Button {
        id: nav
        property string pageName: ""
        property string navSymbol: ""
        property string label: ""
        readonly property bool selected: navigation.currentPage === pageName
        readonly property color ink: navigation.onBlue ? (selected ? "#ffffff" : "#e3f0fa")
            : selected ? Theme.accent : Theme.panelTextDim
        implicitWidth: Math.max(68, 76 * navigation.uiScale)
        implicitHeight: Math.max(50, 54 * navigation.uiScale)
        padding: 0
        Accessible.name: label
        onClicked: navigation.navigate(pageName)
        contentItem: Column {
            spacing: 2 * navigation.uiScale
            AppIcon {
                name: nav.navSymbol; color: nav.ink
                width: 24 * navigation.uiScale; height: 26 * navigation.uiScale
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Text {
                objectName: "homeNavigationLabel_" + nav.label
                text: nav.label; color: nav.ink
                opacity: nav.selected ? 1 : 0.9
                font.family: "Microsoft YaHei UI"
                font.pixelSize: Math.max(12, 13 * navigation.uiScale)
                horizontalAlignment: Text.AlignHCenter
                width: parent.width
            }
        }
        background: Rectangle {
            radius: 12 * navigation.uiScale
            color: nav.down ? (navigation.onBlue ? "#20ffffff" : Theme.panelBorder)
                : nav.hovered ? (navigation.onBlue ? "#10ffffff" : Theme.panelCard) : "transparent"
            border.width: nav.activeFocus ? 2 : 0
            border.color: nav.ink
        }
    }
}
