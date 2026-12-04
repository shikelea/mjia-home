import QtQuick
import QtQuick.Controls
import "../../icons"

// 单台设备卡片：图标 + 名称 + 副标题 + 右侧圆形电源钮。
// 镜像 app/ui/device_card.py 的视觉语义：
//   - 电源钮初始隐藏，后台探测确认有可写开关属性后才显示（DeviceVM.hasPower）
//   - 离线整卡灰置、hover 不提亮
//   - 点击卡片本体打开详情（阶段 5），电源钮直接开关
GlassCard {
    id: card
    objectName: expandedPresentation ? "roomDevice_" + device.did : ""

    required property var device
    property bool expandedPresentation: false
    readonly property var climateReading:
        (App.climateMeasurements || {})[device.did] || ({})
    readonly property var brightnessVM: device.brightnessVM
    readonly property bool hasBrightness:
        brightnessVM !== null && brightnessVM !== undefined && brightnessVM.available
    readonly property bool showsBrightnessControl:
        expandedPresentation && brightnessVM !== null && brightnessVM !== undefined
        && (hasBrightness || brightnessVM.error.length > 0)
    readonly property bool hasClimateReading:
        climateReading.temperature !== undefined
        || climateReading.humidity !== undefined
        || climateReading["relative-humidity"] !== undefined

    // 尺寸常量：与 QtWidgets 版 device_card.py 的 200x92 对齐，
    // 才能放得下「图标 + 名称 + 副标题 + 电源钮」而不截断
    readonly property int iconSize: expandedPresentation ? 48 : 36
    readonly property int padLeft: expandedPresentation ? 18 : 14
    readonly property int padRight: expandedPresentation ? 18 : 14
    readonly property int btnSize: expandedPresentation ? 40 : 34
    readonly property int gap: expandedPresentation ? 12 : 10

    width: expandedPresentation ? parent.width : 200
    height: expandedPresentation
            ? (hasClimateReading ? 172 : 122) + (showsBrightnessControl ? 58 : 0)
            : 92
    hoverable: device.online
    radiusPx: expandedPresentation ? 8 : Theme.radius

    opacity: device.online ? 1.0 : 0.5
    readonly property color _text: device.online ? Theme.glassText : Theme.glassTextDim
    readonly property color _sub: device.online ? Theme.glassTextDim
                                            : Qt.rgba(1, 1, 1, 0.35)

    // ---- 图标（固定左上）----
    Item {
        id: iconBox
        x: card.padLeft
        width: card.iconSize
        height: card.iconSize
        anchors.verticalCenter: card.expandedPresentation ? undefined : parent.verticalCenter
        anchors.top: card.expandedPresentation ? parent.top : undefined
        anchors.topMargin: card.expandedPresentation ? 17 : 0

        Image {
            id: iconImg
            anchors.fill: parent
            source: card.device.icon
            sourceSize: Qt.size(Math.ceil(width * Screen.devicePixelRatio),
                                Math.ceil(height * Screen.devicePixelRatio))
            asynchronous: true
            fillMode: Image.PreserveAspectFit
            visible: status === Image.Ready
            opacity: card.device.online ? 1.0 : 0.5
        }
        // 无图标时的占位：浅色圆底 + 首字
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: Qt.rgba(1, 1, 1, 0.15)
            visible: !iconImg.visible
            Text {
                anchors.centerIn: parent
                text: card.device.name.length ? card.device.name.charAt(0) : "?"
                color: card._text
                font.pixelSize: 15
                font.bold: true
            }
        }
    }

    // ---- 名称 + 副标题（中间，宽度 = 总宽 - 左右留白 - 图标 - 间隙 - 电源钮）----
    Column {
        id: labels
        anchors.left: iconBox.right
        anchors.leftMargin: card.gap
        anchors.verticalCenter: card.expandedPresentation ? undefined : parent.verticalCenter
        anchors.top: card.expandedPresentation ? parent.top : undefined
        anchors.topMargin: card.expandedPresentation ? 20 : 0
        // 电源钮隐藏时也能占满到右留白
        width: card.width - card.padLeft - card.iconSize - card.gap
               - card.padRight - (card.device.hasPower ? card.btnSize + card.gap : 0)
        spacing: 4

        Text {
            width: parent.width
            text: card.device.name
            color: card._text
            font.pixelSize: card.expandedPresentation ? 15 : 13
            font.weight: card.expandedPresentation ? Font.DemiBold : Font.Normal
            elide: Text.ElideRight
        }
        Text {
            width: parent.width
            // 副标题优先级：外显读数 > 房间名
            text: card.hasClimateReading ? card.device.room
                                         : card.device.metrics || card.device.room
            color: card._sub
            font.pixelSize: card.expandedPresentation ? 12 : 11
            elide: Text.ElideRight
            visible: text.length > 0
        }
    }

    Text {
        objectName: "roomDeviceMetrics_" + card.device.did
        visible: card.expandedPresentation && !card.hasClimateReading
                 && (card.device.metrics || "").length > 0
        anchors.left: parent.left
        anchors.right: powerBtn.left
        anchors.leftMargin: card.padLeft
        anchors.rightMargin: card.gap
        anchors.bottom: parent.bottom
        anchors.bottomMargin: card.showsBrightnessControl ? 66 : 17
        text: card.device.metrics || ""
        color: card.device.online ? "#e2ebf6" : card._sub
        font.pixelSize: 14
        elide: Text.ElideRight
    }

    Row {
        visible: card.expandedPresentation && card.hasClimateReading
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: card.padLeft
        anchors.rightMargin: card.padRight
        anchors.bottomMargin: card.showsBrightnessControl ? 66 : 17

        Column {
            width: parent.width / 2
            spacing: 3
            Text {
                objectName: "roomTemperature_" + card.device.did
                text: {
                    let value = Number(card.climateReading.temperature)
                    if (!Number.isFinite(value)) return "--"
                    if (Math.abs(value) > 60) value /= 10
                    return value.toFixed(1) + "°C"
                }
                color: card.device.online ? "#ffffff" : card._sub
                font.pixelSize: 25
                font.weight: Font.DemiBold
            }
            Text {
                text: "温度"
                color: card._sub
                font.pixelSize: 11
            }
        }
        Column {
            width: parent.width / 2
            spacing: 3
            Text {
                objectName: "roomHumidity_" + card.device.did
                text: {
                    let value = card.climateReading["relative-humidity"]
                    if (value === undefined) value = card.climateReading.humidity
                    value = Number(value)
                    if (!Number.isFinite(value)) return "--"
                    if (value > 100) value /= 10
                    return Math.round(value) + "%"
                }
                color: card.device.online ? "#ffffff" : card._sub
                font.pixelSize: 25
                font.weight: Font.DemiBold
            }
            Text {
                text: "湿度"
                color: card._sub
                font.pixelSize: 11
            }
        }
    }

    Column {
        id: brightnessControl
        objectName: "roomBrightnessControl_" + card.device.did
        visible: card.showsBrightnessControl
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: card.padLeft
        anchors.rightMargin: card.padRight
        anchors.bottomMargin: 10
        spacing: 1

        Row {
            width: parent.width
            height: 16
            spacing: 5
            Text {
                text: "亮度"
                color: card._sub
                font.pixelSize: 11
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                objectName: "roomBrightnessValue_" + card.device.did
                text: card.hasBrightness && card.brightnessVM.hasValue
                      ? card.brightnessVM.percentage + "%"
                      : card.hasBrightness && card.brightnessVM.error.length
                        ? "读取失败 · 重试" : "读取中"
                color: card.device.online ? "#ffffff" : card._sub
                font.pixelSize: 11
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
                TapHandler {
                    enabled: card.brightnessVM !== null
                             && card.brightnessVM !== undefined
                             && card.brightnessVM.error.length > 0
                    onTapped: App.load_card_brightness(card.device.did)
                }
            }
            BusyIndicator {
                width: 14
                height: 14
                running: card.hasBrightness
                         && (card.brightnessVM.loading || card.brightnessVM.busy)
                visible: running
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Slider {
            id: brightnessSlider
            objectName: "roomBrightnessSlider_" + card.device.did
            width: parent.width
            height: 28
            visible: card.hasBrightness
            from: card.hasBrightness ? card.brightnessVM.minimum : 0
            to: card.hasBrightness ? card.brightnessVM.maximum : 100
            stepSize: card.hasBrightness ? card.brightnessVM.step : 1
            value: card.hasBrightness && card.brightnessVM.hasValue
                   ? card.brightnessVM.value
                   : (card.hasBrightness ? card.brightnessVM.minimum : 0)
            enabled: card.hasBrightness && card.device.online
                     && card.brightnessVM.hasValue
                     && !card.brightnessVM.busy
            Accessible.name: "亮度：" + card.device.name
            Accessible.description: card.hasBrightness && card.brightnessVM.hasValue
                                   ? card.brightnessVM.percentage + "%" : "正在读取"
            onPressedChanged: {
                if (!pressed && card.hasBrightness && card.brightnessVM.hasValue)
                    App.set_card_brightness(card.device.did,
                                            Number(value.toFixed(4)))
            }
            background: Rectangle {
                x: brightnessSlider.leftPadding
                y: brightnessSlider.topPadding
                   + (brightnessSlider.availableHeight - height) / 2
                width: brightnessSlider.availableWidth
                height: 5
                radius: 2.5
                color: Qt.rgba(1, 1, 1, 0.20)
                Rectangle {
                    width: brightnessSlider.visualPosition * parent.width
                    height: parent.height
                    radius: parent.radius
                    color: "#ffc21a"
                }
            }
            handle: Rectangle {
                x: brightnessSlider.leftPadding
                   + brightnessSlider.visualPosition
                     * (brightnessSlider.availableWidth - width)
                y: brightnessSlider.topPadding
                   + (brightnessSlider.availableHeight - height) / 2
                width: 18
                height: 18
                radius: 9
                color: "#ffffff"
                border.width: 1
                border.color: "#e3e7ee"
            }
        }
    }

    // ---- 电源钮（右侧圆形）----
    Rectangle {
        id: powerBtn
        visible: card.device.hasPower
        width: card.btnSize
        height: card.btnSize
        radius: width / 2
        anchors.right: parent.right
        anchors.rightMargin: card.padRight
        anchors.verticalCenter: card.expandedPresentation ? undefined : parent.verticalCenter
        anchors.top: card.expandedPresentation ? parent.top : undefined
        anchors.topMargin: card.expandedPresentation ? 16 : 0
        // 亮 = 主题色实心；灭 = 浅底 + 灰描边
        color: card.device.power ? Theme.accent : Qt.rgba(1, 1, 1, 0.08)
        border.width: card.device.power ? 0 : 1
        border.color: Qt.rgba(1, 1, 1, 0.25)

        BusyIndicator {
            anchors.centerIn: parent
            width: 18
            height: 18
            running: card.device.busy
            visible: running
        }

        AppIcon {
            anchors.centerIn: parent
            visible: !card.device.busy
            name: "poweroff"
            color: card.device.power ? "#ffffff" : Qt.rgba(1, 1, 1, 0.75)
            width: 17; height: 17
        }

        // 电源钮自己消费点击；整卡的 TapHandler 在 onTapped 里按位置过滤
        TapHandler {
            enabled: card.device.online && !card.device.busy
            onTapped: App.toggle_power(card.device.did)
        }

        Behavior on color { ColorAnimation { duration: 150 } }
    }

    // ---- 整卡点击：打开详情抽屉（电源钮区域除外，由它自己处理）----
    TapHandler {
        onTapped: function(eventPoint, button) {
            // eventPoint.position 是相对 card 的坐标
            const p = eventPoint.position
            if (powerBtn.visible
                && p.x >= powerBtn.x && p.x <= powerBtn.x + powerBtn.width
                && p.y >= powerBtn.y && p.y <= powerBtn.y + powerBtn.height) {
                return
            }
            const sliderOrigin = brightnessSlider.mapToItem(card, 0, 0)
            if (brightnessControl.visible
                && p.x >= sliderOrigin.x && p.x <= sliderOrigin.x + brightnessSlider.width
                && p.y >= sliderOrigin.y && p.y <= sliderOrigin.y + brightnessSlider.height
                   + 16) {
                return
            }
            // 卡片所在窗口声明了 detailHost（分出的设备窗口）时，详情留在那边呈现
            const host = card.Window.window
            App.open_device_from(card.device.did, host && host.detailHost ? host.detailHost : "main")
        }
    }

    Component.onCompleted: {
        if (expandedPresentation && device.online)
            App.load_card_brightness(device.did)
    }
    Connections {
        target: card.device
        function onOnlineChanged() {
            if (card.expandedPresentation && card.device.online)
                App.refresh_card_brightness(card.device.did)
        }
    }

    Behavior on opacity { NumberAnimation { duration: 150 } }
}
