import QtQuick
import QtQuick.Controls
import "../../icons"

Item {
    id: dashboard
    objectName: "homeDashboard"

    property real uiScale: 1
    signal openThreeDRequested()
    signal openSettingsRequested()
    signal openMyRequested()
    signal openAutomationRequested()
    readonly property bool modalActive: lightsDialog.visible || roomNavigation.modalActive || deviceGrid.editing

    readonly property var devices: App.devices || []
    readonly property var rooms: App.navigationRooms || []
    readonly property var lights: devices.filter(device => device.isLight
        && (!App.currentRoom || device.roomKey === App.currentRoom))
    readonly property var climate: {
        const readings = App.climateMeasurements || ({})
        const devices = App.currentRoom
            ? dashboard.devices.filter(device => device.roomKey === App.currentRoom)
            : dashboard.devices
        for (const device of devices) {
            const value = readings[device.did]
            if (device.online && value
                    && (value.temperature !== undefined || value.humidity !== undefined
                        || value["relative-humidity"] !== undefined))
                return value
        }
        return ({})
    }
    readonly property string temperatureText: {
        let value = Number(dashboard.climate.temperature)
        if (!Number.isFinite(value)) return "--"
        if (Math.abs(value) > 60) value /= 10
        return value.toFixed(1) + "°"
    }
    readonly property string humidityText: {
        let value = dashboard.climate["relative-humidity"]
        if (value === undefined) value = dashboard.climate.humidity
        value = Number(value)
        if (!Number.isFinite(value)) return "--"
        if (value > 100) value /= 10
        return Math.round(value) + "%"
    }
    readonly property int lightsOn: {
        let count = 0
        for (const device of dashboard.lights) {
            if (device.online && device.hasPower && device.power)
                ++count
        }
        return count
    }
    readonly property int consumablesLowCount: {
        let count = 0
        const items = App.consumables || []
        for (const item of items) {
            const device = dashboard.devices.find(candidate => candidate.did === item.did)
            if (item.low && device
                    && (!App.currentRoom || device.roomKey === App.currentRoom))
                ++count
        }
        return count
    }
    readonly property int offlineCount: {
        let count = 0
        for (const device of dashboard.devices) {
            if (!device.online) ++count
        }
        return count
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#5792c8" }
            GradientStop { position: 0.52; color: "#70abd9" }
            GradientStop { position: 1.0; color: "#86c9e9" }
        }
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "#0073a8ce" }
            GradientStop { position: 0.48; color: "#2088c8e8" }
            GradientStop { position: 1.0; color: "#0073a8ce" }
        }
    }

    FamilySelector {
        id: familySelector
        x: parent.width * 0.065
        y: parent.height * 0.135
        uiScale: dashboard.uiScale
    }

    Row {
        anchors.right: parent.right
        anchors.rightMargin: parent.width * 0.065
        y: parent.height * 0.065
        spacing: 12 * dashboard.uiScale

        Button {
            objectName: "openThreeDPageButton"
            text: "3D 中控"
            Accessible.name: "打开 3D 中控页面"
            implicitHeight: 40 * dashboard.uiScale
            padding: 12 * dashboard.uiScale
            contentItem: Row {
                spacing: 7 * dashboard.uiScale
                AppIcon { name: "build"; width: 18 * dashboard.uiScale; height: width; anchors.verticalCenter: parent.verticalCenter }
                Text { text: "3D 中控"; color: "white"; font.pixelSize: 15 * dashboard.uiScale; anchors.verticalCenter: parent.verticalCenter }
            }
            background: Rectangle {
                radius: 20 * dashboard.uiScale
                color: parent.down ? "#36ffffff" : parent.hovered ? "#25ffffff" : "#14ffffff"
                border.width: 1
                border.color: "#5cffffff"
            }
            onClicked: dashboard.openThreeDRequested()
        }

        Button {
            objectName: "homeSettingsButton"
            text: "设置"
            Accessible.name: "打开设置"
            implicitWidth: 40 * dashboard.uiScale
            implicitHeight: 40 * dashboard.uiScale
            padding: 0
            contentItem: AppIcon {
                name: "setting"
                color: "#ffffff"
                implicitWidth: 20 * dashboard.uiScale
                implicitHeight: implicitWidth
                scale: 0.55
            }
            background: Rectangle {
                radius: width / 2
                color: parent.down ? "#36ffffff" : parent.hovered ? "#25ffffff" : "#14ffffff"
                border.width: 1
                border.color: "#5cffffff"
            }
            onClicked: dashboard.openSettingsRequested()
        }
    }

    WeatherBadge {
        objectName: "homeWeatherBadge"
        anchors.right: parent.right
        anchors.rightMargin: parent.width * 0.065
        width: Math.min(340 * dashboard.uiScale, parent.width * 0.42)
        alignRight: true
        y: parent.height * 0.135
        uiScale: dashboard.uiScale
    }

    ListView {
        id: homeRoomFilters
        objectName: "homeRoomFilters"
        x: parent.width * 0.065
        y: parent.height * 0.222
        width: quickMenu.x - x - 12 * dashboard.uiScale
        height: 38 * dashboard.uiScale
        orientation: ListView.Horizontal
        clip: true
        spacing: 5 * dashboard.uiScale
        boundsBehavior: Flickable.StopAtBounds
        model: [""].concat(dashboard.rooms)

        delegate: Button {
            id: roomButton
            required property string modelData
            required property int index
            readonly property string roomName: App.room_label(modelData)
            readonly property bool selected: App.currentRoom === modelData
            objectName: "homeRoomFilter_" + index
            width: roomLabel.implicitWidth + 28 * dashboard.uiScale
            height: homeRoomFilters.height
            padding: 0
            contentItem: Text {
                id: roomLabel
                text: roomButton.roomName
                color: roomButton.selected ? "#ffffff" : "#d2e1ee"
                opacity: roomButton.selected ? 1 : 0.72
                font.family: "Microsoft YaHei UI"
                font.pixelSize: 17 * dashboard.uiScale
                font.weight: roomButton.selected ? Font.DemiBold : Font.Normal
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            background: Item {
                Rectangle {
                    visible: roomButton.selected
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    width: 31 * dashboard.uiScale
                    height: 2
                    color: "#ffffff"
                }
            }
            onClicked: App.select_room(modelData)
        }
    }

    Button {
        id: quickMenu
        objectName: "homeQuickMenuButton"
        anchors.right: parent.right
        anchors.rightMargin: parent.width * 0.065
        y: parent.height * 0.215
        width: 42 * dashboard.uiScale
        height: 42 * dashboard.uiScale
        text: "房间导航"
        Accessible.name: "打开房间导航"
        padding: 0
        contentItem: AppIcon {
            name: "menu"
            color: "#ffffff"
            scale: 0.5
        }
        background: Rectangle {
            color: parent.down ? "#24ffffff" : "transparent"
            radius: width / 2
        }
        onClicked: roomNavigation.openMenu(quickMenu)
    }

    HomeNavigation { id: roomNavigation; objectName: "homeNavigation"; uiScale: dashboard.uiScale }
    HomeLightsDialog { id: lightsDialog; lights: dashboard.lights }

    Row {
        id: overviewStats
        objectName: "homeOverviewStats"
        x: parent.width * 0.065
        y: parent.height * 0.302
        spacing: 10 * dashboard.uiScale

        SummaryCard { kind: "temperature"; value: dashboard.temperatureText }
        SummaryCard { kind: "humidity"; value: dashboard.humidityText }
        SummaryCard { kind: "light"; value: "亮灯 " + dashboard.lightsOn; onActivated: lightsDialog.open() }
        SummaryCard {
            kind: "offline"
            value: App.consumablesError ? "耗材读取失败"
                   : (!App.consumablesLoaded || App.consumablesLoading) ? "耗材读取中"
                   : dashboard.consumablesLowCount
                     ? "耗材不足 " + dashboard.consumablesLowCount
                     : "耗材正常"
        }
    }

    HomeCardGrid {
        id: deviceGrid
        x: parent.width * 0.065
        y: parent.height * 0.389
        width: parent.width * 0.87
        height: parent.height * 0.466
        uiScale: dashboard.uiScale
    }

    MainBottomNavigation {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 18 * dashboard.uiScale
        uiScale: dashboard.uiScale
        onBlue: true
        onNavigate: destination => {
            if (destination === "3d") dashboard.openThreeDRequested()
            else if (destination === "automation") dashboard.openAutomationRequested()
            else if (destination === "mine") dashboard.openMyRequested()
        }
    }

    component SummaryCard: Rectangle {
        id: summary
        property string kind: "temperature"
        property string value: "--"
        signal activated()
        width: 148 * dashboard.uiScale
        height: 72 * dashboard.uiScale
        radius: 17 * dashboard.uiScale
        color: "#a9334e61"
        border.width: 1
        border.color: "#2effffff"
        objectName: "homeStat_" + summary.kind

        MouseArea {
            anchors.fill: parent
            enabled: summary.kind === "light"
            cursorShape: Qt.PointingHandCursor
            onClicked: summary.activated()
        }

        Canvas {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: 10 * dashboard.uiScale
            width: 22 * dashboard.uiScale
            height: 22 * dashboard.uiScale
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                ctx.scale(width / 24, height / 24)
                ctx.strokeStyle = "#d7e8f7"
                ctx.fillStyle = "#d7e8f7"
                ctx.lineWidth = 2.1
                ctx.lineCap = "round"
                ctx.lineJoin = "round"
                ctx.beginPath()
                if (summary.kind === "temperature") {
                    ctx.moveTo(10, 14); ctx.lineTo(10, 5)
                    ctx.bezierCurveTo(10, 1, 14, 1, 14, 5)
                    ctx.lineTo(14, 14)
                    ctx.bezierCurveTo(19, 18, 16, 22, 12, 22)
                    ctx.bezierCurveTo(8, 22, 5, 18, 10, 14)
                    ctx.moveTo(12, 8); ctx.lineTo(12, 18)
                    ctx.stroke()
                } else if (summary.kind === "humidity") {
                    ctx.moveTo(12, 2)
                    ctx.bezierCurveTo(9, 7, 4, 12, 4, 16)
                    ctx.bezierCurveTo(4, 24, 20, 24, 20, 16)
                    ctx.bezierCurveTo(20, 12, 15, 7, 12, 2)
                    ctx.fill()
                } else if (summary.kind === "light") {
                    ctx.arc(12, 9, 6.5, Math.PI, 0)
                    ctx.bezierCurveTo(18.5, 14, 15, 14, 15, 18)
                    ctx.lineTo(9, 18)
                    ctx.bezierCurveTo(9, 14, 5.5, 14, 5.5, 9)
                    ctx.stroke()
                    ctx.beginPath(); ctx.moveTo(9, 21); ctx.lineTo(15, 21); ctx.stroke()
                } else {
                    ctx.moveTo(7, 3); ctx.lineTo(17, 3)
                    ctx.quadraticCurveTo(20, 3, 20, 6)
                    ctx.lineTo(20, 19)
                    ctx.quadraticCurveTo(12, 23, 4, 19)
                    ctx.lineTo(4, 6)
                    ctx.quadraticCurveTo(4, 3, 7, 3)
                    ctx.stroke()
                    ctx.beginPath(); ctx.moveTo(4, 8); ctx.quadraticCurveTo(12, 11, 20, 8); ctx.stroke()
                }
            }
        }

        Text {
            objectName: "homeStatValue_" + summary.kind
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 9 * dashboard.uiScale
            text: summary.value
            color: "#dce8f5"
            font.family: "Microsoft YaHei UI"
            font.pixelSize: 14 * dashboard.uiScale
            font.weight: Font.Medium
        }
    }

}
