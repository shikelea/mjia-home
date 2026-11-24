import QtQuick
import QtQuick.Controls

// 单台设备卡片：图标 + 名称 + 副标题 + 右侧圆形电源钮。
// 镜像 app/ui/device_card.py 的视觉语义：
//   - 电源钮初始隐藏，后台探测确认有可写开关属性后才显示（DeviceVM.hasPower）
//   - 离线整卡灰置、hover 不提亮
//   - 点击卡片本体打开详情（阶段 5），电源钮直接开关
GlassCard {
    id: card

    required property var device

    // 尺寸常量：与 QtWidgets 版 device_card.py 的 200x92 对齐，
    // 才能放得下「图标 + 名称 + 副标题 + 电源钮」而不截断
    readonly property int iconSize: 36
    readonly property int padLeft: 14
    readonly property int padRight: 14
    readonly property int btnSize: 34
    readonly property int gap: 10

    width: 200
    height: 92
    hoverable: device.online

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
        anchors.verticalCenter: parent.verticalCenter

        Image {
            id: iconImg
            anchors.fill: parent
            source: card.device.icon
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
        anchors.verticalCenter: parent.verticalCenter
        // 电源钮隐藏时也能占满到右留白
        width: card.width - card.padLeft - card.iconSize - card.gap
               - card.padRight - (card.device.hasPower ? card.btnSize + card.gap : 0)
        spacing: 4

        Text {
            width: parent.width
            text: card.device.name
            color: card._text
            font.pixelSize: 13
            elide: Text.ElideRight
        }
        Text {
            width: parent.width
            // 副标题优先级：外显读数 > 房间名
            text: card.device.metrics || card.device.room
            color: card._sub
            font.pixelSize: 11
            elide: Text.ElideRight
            visible: text.length > 0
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
        anchors.verticalCenter: parent.verticalCenter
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

        Text {
            anchors.centerIn: parent
            visible: !card.device.busy
            text: "⏻"
            color: card.device.power ? "#ffffff" : Qt.rgba(1, 1, 1, 0.75)
            font.pixelSize: 15
        }

        // 电源钮自己消费点击；整卡的 TapHandler 在 onTapped 里按位置过滤
        TapHandler {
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
            App.open_device(card.device.did)
        }
    }

    Behavior on opacity { NumberAnimation { duration: 150 } }
}
