import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../icons"

Item {
    id: page
    objectName: "myPage"
    signal homeRequested()
    signal settingsRequested()
    signal schedulesRequested()
    signal designRequested()
    signal automationRequested()
    signal threeDRequested()
    readonly property var catalog: App.roomCatalog || ({})
    readonly property var devices: App.devices || []
    readonly property int onlineCount: devices.filter(device => device.online).length
    readonly property int roomCount: (catalog.rooms || []).filter(room => room.key.split("/room:")[0] === App.currentHome).length
    readonly property string accountLabel: catalog.profile ? catalog.profile.accountLabel || "" : ""

    Rectangle { anchors.fill: parent; color: Theme.panelBg }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: width < 1050 ? 24 : 40
        spacing: 22
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            AppIconButton {
                objectName: "myPageBackButton"
                iconName: "left"; iconColor: Theme.panelText; text: "返回米家"
                onClicked: page.homeRequested()
            }
            Text { text: "我的"; color: Theme.panelText; font.pixelSize: 26; font.weight: Font.DemiBold; Layout.fillWidth: true }
            AppIconButton {
                objectName: "myPageSettingsButton"
                iconName: "setting"; iconColor: Theme.panelText; text: "设置"
                onClicked: page.settingsRequested()
            }
        }
        Flickable {
            id: scroll
            objectName: "myPageScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: content.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ColumnLayout {
                id: content
                width: scroll.width
                spacing: 20
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: identity.implicitHeight + 48
                    radius: 28
                    color: Theme.panelCard
                    RowLayout {
                        id: identity
                        anchors.fill: parent; anchors.margins: 24; spacing: 18
                        MiHomeLogo { Layout.preferredWidth: 76; Layout.preferredHeight: 76 }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: "已连接米家账号"
                                color: Theme.panelText; font.pixelSize: 23; font.weight: Font.DemiBold
                            }
                            Text {
                                objectName: "myAccountLabel"
                                Layout.fillWidth: true
                                text: page.accountLabel || (App.devicesRefreshing ? "正在同步账号与家庭信息…" : "账号已连接")
                                color: Theme.panelTextDim; font.pixelSize: 13; elide: Text.ElideRight
                            }
                        }
                        Text { text: (App.homes || []).length + " 个家庭"; color: "#18c886"; font.pixelSize: 15 }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "当前家庭"; color: Theme.panelTextDim; font.pixelSize: 13; Layout.fillWidth: true }
                    FamilySelector { textColor: Theme.panelText; uiScale: 0.75; menuAlignRight: true }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 3; columnSpacing: 12; uniformCellWidths: true
                    Metric { label: "设备"; value: page.devices.length; iconName: "appstore" }
                    Metric { label: "在线"; value: page.onlineCount; iconName: "wifi" }
                    Metric { label: "房间"; value: page.roomCount; iconName: "home" }
                }
                Text { text: "桌面与工具"; color: Theme.panelText; font.pixelSize: 17; font.weight: Font.DemiBold; topPadding: 4 }
                GridLayout {
                    Layout.fillWidth: true
                    columns: scroll.width >= 920 ? 2 : 1
                    rowSpacing: 12; columnSpacing: 12; uniformCellWidths: true
                    Entry {
                        objectName: "myBoardSettingsButton"
                        iconName: "appstore"; title: "桌面组件"
                        description: BoardController.enabled ? "已开启 · 管理设备、透明度和外观" : "在桌面常驻查看和控制设备"
                        onClicked: {
                            if (BoardController.enabled) BoardController.open_manager()
                            else page.settingsRequested()
                        }
                    }
                    Entry {
                        objectName: "mySchedulesButton"
                        iconName: "clock-circle"; title: "定时任务"
                        description: "查看和管理设备的定时开关"
                        onClicked: page.schedulesRequested()
                    }
                    Entry {
                        objectName: "myDesignButton"
                        iconName: "build"; title: "户型与 3D 视图"
                        description: "绘制墙体、布置家具，管理本地视图"
                        onClicked: page.designRequested()
                    }
                    Entry {
                        iconName: "setting"; title: "应用设置"
                        description: "主题、显示过滤与托盘行为"
                        onClicked: page.settingsRequested()
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: "米家 Windows 客户端" + (typeof App.appVersion !== "undefined" ? " · " + App.appVersion : "")
                    color: Theme.panelTextDim; font.pixelSize: 12; topPadding: 8
                }
                Text {
                    Layout.fillWidth: true
                    text: "家庭与设备信息来自米家账号；户型、桌面组件外观与设备别名仅保存在这台电脑。"
                    color: Theme.panelTextDim; font.pixelSize: 12; wrapMode: Text.WordWrap; bottomPadding: 10
                }
            }
        }
        MainBottomNavigation {
            Layout.alignment: Qt.AlignHCenter
            currentPage: "mine"
            uiScale: Math.max(0.68, Math.min(page.width / 1400, page.height / 920))
            onNavigate: destination => {
                if (destination === "home") page.homeRequested()
                else if (destination === "automation") page.automationRequested()
                else if (destination === "3d") page.threeDRequested()
            }
        }
    }
    component Metric: Rectangle {
        property string label: ""
        property int value: 0
        property string iconName: ""
        Layout.fillWidth: true
        implicitHeight: 100
        radius: 22; color: Theme.panelCard
        Row {
            anchors.centerIn: parent; spacing: 15
            AppIcon { name: iconName; width: 25; height: 25; color: "#18c886"; anchors.verticalCenter: parent.verticalCenter }
            Column {
                spacing: 4
                Text { text: value; color: Theme.panelText; font.pixelSize: 25; font.weight: Font.DemiBold }
                Text { text: label; color: Theme.panelTextDim; font.pixelSize: 12 }
            }
        }
    }
    component Entry: Button {
        id: entry
        property string iconName: ""
        property string title: ""
        property string description: ""
        Layout.fillWidth: true
        implicitHeight: 88
        padding: 18
        focusPolicy: Qt.StrongFocus
        Accessible.name: title + "，" + description
        contentItem: RowLayout {
            spacing: 14
            AppIcon { name: entry.iconName; color: Theme.panelText; Layout.preferredWidth: 23; Layout.preferredHeight: 23 }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Text { text: entry.title; color: Theme.panelText; font.pixelSize: 15; font.weight: Font.Medium }
                Text { text: entry.description; color: Theme.panelTextDim; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight }
            }
            AppIcon { name: "right"; color: Theme.panelTextDim; Layout.preferredWidth: 15; Layout.preferredHeight: 15 }
        }
        background: Rectangle {
            radius: 22; color: entry.down ? Theme.panelBorder : Theme.panelCard
            border.color: entry.activeFocus ? "#18c886" : entry.hovered ? Theme.panelBorder : "transparent"
        }
    }
}
