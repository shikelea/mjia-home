import QtQuick

// 左上角家庭信息卡：家庭名、开启数、设备总数。
// 阶段 3 接真实环境数据（温度 / 湿度 / 空气质量）。
GlassCard {
    id: card
    width: 300
    height: 84
    hoverable: false

    Column {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: 18
        spacing: 6

        Row {
            spacing: 10
            Text {
                id: title
                text: "我的家"
                color: Theme.glassText
                font.pixelSize: 20
                font.bold: true
            }
            Text {
                text: App.onCount + " 台开启"
                color: Theme.glassTextDim
                font.pixelSize: 14
                // 用标题的实际高度做底对齐：Row 没有 baseline 可锚
                anchors.bottom: title.bottom
                anchors.bottomMargin: 3
            }
        }

        Text {
            text: App.deviceCount + " 台设备"
            color: Theme.glassTextDim
            font.pixelSize: 12
        }
    }
}
