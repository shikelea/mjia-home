import QtQuick
import QtQuick.Controls
import "../../icons"

Item {
    id: card
    objectName: "homeDevice_" + device.did

    required property var device
    property real uiScale: 1
    property string cardSize: "normal"
    property bool layoutEditable: false
    property bool layoutSelected: false
    property bool layoutDragging: false
    signal activated()
    signal layoutHoldStarted(real x, real y)
    signal layoutHoldMoved(real x, real y)
    signal layoutHoldFinished(bool canceled)
    signal layoutEditRequested()
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: device.name + (layoutEditable ? "，长按调整顺序和大小" : "")
    scale: layoutDragging ? 1.025 : 1
    Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
    Keys.onReturnPressed: App.open_device(device.did)
    Keys.onPressed: event => {
        if (layoutEditable && (event.key === Qt.Key_Menu || (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier)))) {
            layoutEditRequested()
            event.accepted = true
        } else event.accepted = false
    }
    readonly property var climateReading:
        (App.climateMeasurements || {})[device.did] || ({})
    readonly property bool hasClimateReading:
        climateReading.temperature !== undefined
        || climateReading.humidity !== undefined
        || climateReading["relative-humidity"] !== undefined

    HoldToEditArea {
        id: bodyArea
        anchors.fill: parent
        editingEnabled: card.layoutEditable
        onTapped: {
            card.activated()
            App.open_device(card.device.did)
        }
        onHoldStarted: (x, y) => card.layoutHoldStarted(x, y)
        onHoldMoved: (x, y) => card.layoutHoldMoved(x, y)
        onHoldFinished: canceled => card.layoutHoldFinished(canceled)
    }

    Rectangle {
        id: surface
        anchors.fill: parent
        radius: 24 * card.uiScale
        color: card.device.online
               ? (card.device.power ? "#f5fbff" : "#dceaf4")
               : "#c7d7e4"
        border.width: card.layoutSelected ? 3 : 1
        border.color: card.layoutSelected ? "#ffffff" : card.device.online ? "#a8ffffff" : "#58ffffff"
        opacity: card.device.online ? 0.97 : 0.77
        Behavior on color { ColorAnimation { duration: 140 } }
        Behavior on opacity { NumberAnimation { duration: 140 } }

        Image {
            id: deviceIcon
            x: 18 * card.uiScale
            y: 20 * card.uiScale
            width: (card.cardSize === "large" ? 88 : card.cardSize === "tall" ? 64 : 44) * card.uiScale
            height: width
            source: card.device.icon
            sourceSize: Qt.size(Math.ceil(width * Screen.devicePixelRatio),
                                Math.ceil(height * Screen.devicePixelRatio))
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            visible: status === Image.Ready
            opacity: card.device.online ? 1 : 0.55
        }

        Rectangle {
            x: 18 * card.uiScale
            y: 20 * card.uiScale
            width: deviceIcon.width
            height: width
            radius: width / 2
            color: "#d7e3eb"
            visible: !deviceIcon.visible

            Text {
                anchors.centerIn: parent
                text: card.device.name.length ? card.device.name.charAt(0) : "?"
                color: "#647786"
                font.pixelSize: 19 * card.uiScale
                font.weight: Font.DemiBold
            }
        }

        Rectangle {
            id: powerButton
            objectName: "homeDevicePower_" + card.device.did
            visible: card.device.hasPower
            width: 44 * card.uiScale
            height: width
            radius: width / 2
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 16 * card.uiScale
            color: card.device.power ? "#0cc99a" : "#d0d8de"
            opacity: card.device.online ? 1 : 0.55
            // 以前只有读屏信息、拿不到焦点：键盘用户只能进详情页再开关
            activeFocusOnTab: visible && card.device.online
            Accessible.role: Accessible.Button
            Accessible.name: (card.device.power ? "关闭" : "打开") + card.device.name
            Accessible.onPressAction: powerButton.togglePower()
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                    powerButton.togglePower()
                    event.accepted = true
                }
            }
            function togglePower(): void {
                if (card.device.online && !card.device.busy)
                    App.toggle_power(card.device.did)
            }
            FocusRing { radius: powerButton.radius + 3 }

            AppIcon {
                anchors.centerIn: parent
                width: 21 * card.uiScale
                height: width
                name: "poweroff"
                color: card.device.power ? "#ffffff" : "#56636d"
            }

            HoldToEditArea {
                id: powerArea
                anchors.fill: parent
                editingEnabled: card.layoutEditable
                cursorShape: held ? Qt.ClosedHandCursor : card.device.online ? Qt.PointingHandCursor : Qt.ArrowCursor
                onTapped: powerButton.togglePower()
                onHoldStarted: (x, y) => { const p = powerArea.mapToItem(card, x, y); card.layoutHoldStarted(p.x, p.y) }
                onHoldMoved: (x, y) => { const p = powerArea.mapToItem(card, x, y); card.layoutHoldMoved(p.x, p.y) }
                onHoldFinished: canceled => card.layoutHoldFinished(canceled)
            }

            BusyIndicator {
                anchors.centerIn: parent
                width: 22 * card.uiScale
                height: width
                running: card.device.busy
                visible: running
            }
        }

        Column {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.leftMargin: 18 * card.uiScale
            anchors.rightMargin: 18 * card.uiScale
            anchors.bottomMargin: 20 * card.uiScale
            spacing: 3 * card.uiScale

            Text {
                objectName: "homeDeviceName_" + card.device.did
                width: parent.width
                text: card.device.name
                color: card.device.online ? "#111820" : "#76828a"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: (card.cardSize === "large" ? 19 : 16) * card.uiScale
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }

            Text {
                width: parent.width
                text: {
                    if (!card.device.online) return (card.device.room || "")
                            + (card.device.room ? " · " : "") + "设备离线"
                    if (card.hasClimateReading) {
                        let temperature = Number(card.climateReading.temperature)
                        if (!Number.isFinite(temperature)) temperature = NaN
                        else if (Math.abs(temperature) > 60) temperature /= 10
                        let humidity = card.climateReading["relative-humidity"]
                        if (humidity === undefined) humidity = card.climateReading.humidity
                        humidity = Number(humidity)
                        if (Number.isFinite(humidity) && humidity > 100) humidity /= 10
                        const values = []
                        if (Number.isFinite(temperature)) values.push(temperature.toFixed(1) + "°C")
                        if (Number.isFinite(humidity)) values.push(Math.round(humidity) + "%")
                        if (values.length) return (card.device.room || "")
                                + (card.device.room ? " · " : "") + values.join("  ")
                    }
                    return card.device.room || card.device.metrics || "设备状态"
                }
                color: card.device.online ? "#74828b" : "#849099"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: 12 * card.uiScale
                elide: Text.ElideRight
            }
        }

        HoverHandler { id: cardHover }
        Rectangle {
            anchors.fill: parent
            radius: surface.radius
            color: cardHover.hovered ? "#10ffffff" : "transparent"
            border.width: cardHover.hovered ? 1 : 0
            border.color: "#a6ffffff"
        }
    }

}
