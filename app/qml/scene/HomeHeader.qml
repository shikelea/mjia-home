import QtQuick

// Shared, presentation-only header. The host supplies real values or demo data.
Item {
    id: header

    property string homeName: "家"
    property string outdoorTemperature: "--"
    property bool sunny: false
    property string temperature: "--"
    property string humidity: "--"
    property string airQuality: "--"
    property real uiScale: 1

    implicitWidth: Math.max(titleRow.width, climateRow.width)
    implicitHeight: 75 * uiScale
    width: implicitWidth
    height: implicitHeight
    opacity: visible ? 1 : 0
    Accessible.role: Accessible.StaticText
    Accessible.name: homeName + "，室外温度" + outdoorTemperature
                     + "，室内温度" + temperature + "，湿度" + humidity
                     + "，空气质量" + airQuality

    Behavior on opacity {
        NumberAnimation {
            duration: 420
            easing.type: Easing.OutCubic
        }
    }

    Row {
        id: titleRow
        y: -8 * header.uiScale
        spacing: 20 * header.uiScale
        height: 50 * header.uiScale

        Text {
            text: header.homeName
            color: "#ffffff"
            font.family: "Microsoft YaHei UI"
            font.pixelSize: 34 * header.uiScale
            font.weight: Font.DemiBold
            anchors.verticalCenter: parent.verticalCenter
        }

        Row {
            spacing: 7 * header.uiScale
            anchors.verticalCenter: parent.verticalCenter

            HeaderIcon {
                kind: "sun"
                ink: "#ffdfa0"
                width: 30 * header.uiScale
                height: width
                visible: header.sunny
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: header.outdoorTemperature
                color: "#ffffff"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: 31 * header.uiScale
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    Row {
        id: climateRow
        y: 42 * header.uiScale
        spacing: 12 * header.uiScale

        ClimateReading { kind: "temperature"; value: header.temperature }
        Separator { }
        ClimateReading { kind: "humidity"; value: header.humidity }
        Separator { }
        ClimateReading { kind: "leaf"; value: header.airQuality }
    }

    component ClimateReading: Row {
        property string kind
        property string value
        spacing: 6 * header.uiScale

        HeaderIcon {
            kind: parent.kind
            width: 17 * header.uiScale
            height: 20 * header.uiScale
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: parent.value
            color: Qt.rgba(1, 1, 1, 0.78)
            font.family: "Microsoft YaHei UI"
            font.pixelSize: 20 * header.uiScale
            font.weight: Font.DemiBold
        }
    }

    component Separator: Rectangle {
        width: 1
        height: 10 * header.uiScale
        color: Qt.rgba(1, 1, 1, 0.52)
        anchors.verticalCenter: parent.verticalCenter
    }

    component HeaderIcon: Canvas {
        property string kind
        property color ink: "#ffffff"
        onKindChanged: requestPaint()
        onInkChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()

        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.scale(width / 24, height / 24)
            ctx.strokeStyle = ink
            ctx.fillStyle = ink
            ctx.lineWidth = 1.7
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.beginPath()
            if (kind === "sun") {
                const halo = ctx.createRadialGradient(12, 12, 5, 12, 12, 12)
                halo.addColorStop(0, "#60ffe6ad")
                halo.addColorStop(0.72, "#30ffe6ad")
                halo.addColorStop(1, "#00ffe6ad")
                ctx.fillStyle = halo
                ctx.arc(12, 12, 12, 0, Math.PI * 2)
                ctx.fill()
                ctx.beginPath()
                const disc = ctx.createRadialGradient(9, 8, 1, 12, 12, 10)
                disc.addColorStop(0, "#fff0be")
                disc.addColorStop(1, ink)
                ctx.fillStyle = disc
                ctx.arc(12, 12, 9.4, 0, Math.PI * 2)
                ctx.fill()
                ctx.strokeStyle = "#b3fff0c8"
                ctx.lineWidth = 0.9
                ctx.stroke()
                return
            } else if (kind === "temperature") {
                ctx.moveTo(9, 14.2)
                ctx.lineTo(9, 5)
                ctx.bezierCurveTo(9, 1, 15, 1, 15, 5)
                ctx.lineTo(15, 14.2)
                ctx.bezierCurveTo(21, 19.5, 14, 25, 9.7, 21.6)
                ctx.bezierCurveTo(6.9, 19.5, 6.8, 16.6, 9, 14.2)
                ctx.moveTo(12, 8)
                ctx.lineTo(12, 18)
                ctx.moveTo(16.8, 6)
                ctx.lineTo(19, 6)
                ctx.moveTo(16.8, 10)
                ctx.lineTo(18.5, 10)
            } else if (kind === "humidity") {
                ctx.moveTo(12, 2)
                ctx.bezierCurveTo(9, 7, 4.8, 11.1, 4.8, 15.3)
                ctx.bezierCurveTo(4.8, 24.2, 19.2, 24.2, 19.2, 15.3)
                ctx.bezierCurveTo(19.2, 11.1, 15, 7, 12, 2)
                ctx.moveTo(8.2, 15.7)
                ctx.bezierCurveTo(8.2, 18, 9.2, 19, 11, 19.4)
            } else {
                ctx.moveTo(5, 20)
                ctx.bezierCurveTo(1.2, 11, 7.2, 3.5, 21, 2.8)
                ctx.bezierCurveTo(21.6, 15.7, 16, 23, 5, 20)
                ctx.moveTo(3, 23)
                ctx.lineTo(17, 7)
                ctx.moveTo(10, 15)
                ctx.lineTo(9.5, 9)
                ctx.moveTo(10, 15)
                ctx.lineTo(16, 15)
            }
            ctx.stroke()
        }
    }
}
