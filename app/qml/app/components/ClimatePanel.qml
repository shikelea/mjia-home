import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Column {
    id: panel
    property var vm: Detail
    readonly property var reading: vm.climate
    readonly property var cloud: vm.history
    property bool sessionView: false
    readonly property var trendSamples: sessionView ? vm.climateHistory : cloud.samples
    readonly property bool stacked: width < 520
    spacing: 14
    Connections {
        target: panel.vm
        function onPropsChanged() { panel.sessionView = false }
    }

    Rectangle {
        width: parent.width
        height: 172
        radius: 18
        gradient: Gradient {
            GradientStop { position: 0; color: "#428cd9" }
            GradientStop { position: 1; color: "#75afe8" }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top; anchors.topMargin: 23
            width: parent.width - 32
            Repeater {
                model: [{key:"temperature", label:"温度 (°C)", decimals:1},
                        {key:"humidity", label:"湿度 (%)", decimals:0}]
                Column {
                    required property var modelData
                    width: parent.width/2
                    spacing: 4
                    Text {
                        objectName: "climateValue_" + parent.modelData.key
                        width: parent.width
                        text: panel.reading[parent.modelData.key] !== undefined
                              ? Number(panel.reading[parent.modelData.key]).toFixed(parent.modelData.decimals) : "—"
                        color: "#ffffff"; font.pixelSize: panel.width < 450 ? 36 : 46
                        horizontalAlignment: Text.AlignHCenter
                    }
                    Text {
                        width: parent.width; text: parent.modelData.label
                        color: "#e7f2ff"; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter
                    }
                }
            }
        }
        Text {
            objectName: "climateBattery"
            anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 18
            text: panel.reading["battery-level"] !== undefined
                  ? "电量 " + Math.round(panel.reading["battery-level"]) + "%" : "电量暂不可用"
            color: "#e7f2ff"; font.pixelSize: 12
        }
    }
    RowLayout {
        width: parent.width
        Text {
            Layout.fillWidth: true
            text: "历史趋势"
            color: Theme.panelText; font.pixelSize: 16; font.weight: Font.DemiBold
        }
        BusyIndicator {
            Layout.preferredWidth: 20; Layout.preferredHeight: 20
            running: panel.cloud.loading && !panel.sessionView
            visible: running
        }
        Button {
            id: refreshButton
            objectName: "climateHistoryRefresh"
            text: "刷新"
            enabled: !panel.cloud.loading
            implicitWidth: 60; implicitHeight: 32
            Accessible.name: "重新读取云端历史"
            contentItem: Text {
                text: refreshButton.text
                color: Theme.panelTextDim; font.pixelSize: 12
                opacity: refreshButton.enabled ? 1 : 0.5
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                radius: 8
                color: refreshButton.down ? Theme.panelBorder : Theme.panelCard
                border.color: Theme.panelBorder
            }
            onClicked: { panel.sessionView = false; panel.cloud.reload() }
        }
    }
    Row {
        width: parent.width
        spacing: 6
        Repeater {
            model: [{label:"24小时", days:1}, {label:"7天", days:7},
                    {label:"30天", days:30}, {label:"本次", days:0}]
            Button {
                id: periodButton
                required property var modelData
                objectName: "climateHistoryPeriod_" + modelData.days
                readonly property bool selected: modelData.days === 0 ? panel.sessionView
                    : !panel.sessionView && panel.cloud.days === modelData.days
                width: (parent.width - 18) / 4
                height: 36
                Accessible.name: modelData.label + (selected ? "，已选择" : "")
                contentItem: Text {
                    text: periodButton.modelData.label
                    color: periodButton.selected ? "#ffffff" : Theme.panelTextDim
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 10
                    color: periodButton.selected ? Theme.accent : Theme.panelCard
                    border.color: periodButton.selected ? Theme.accent : Theme.panelBorder
                }
                onClicked: {
                    panel.sessionView = modelData.days === 0
                    if (!panel.sessionView) panel.cloud.select_days(modelData.days)
                }
            }
        }
    }
    Text {
        objectName: "climateHistoryStatus"
        width: parent.width
        text: panel.sessionView ? "本次运行记录 · 仅包含实际读取的数据"
            : panel.cloud.error || (panel.cloud.loading ? "正在读取米家云端历史…"
                : panel.cloud.samples.length ? ("米家云端上报记录" + (panel.cloud.truncated ? " · 数据较多，当前展示最近一部分" : ""))
                : "云端暂无该时段记录。历史取决于设备上报和账号权限；蓝牙设备请确认已连接可同步历史的网关。可切换「本次」查看运行期间的读数。")
        color: !panel.sessionView && panel.cloud.error ? Theme.palette.errorText : Theme.panelTextDim
        font.pixelSize: 11; wrapMode: Text.WordWrap
    }
    Flow {
        width: parent.width
        spacing: 14
        SensorTrendChart {
            objectName: "temperatureTrendChart"
            width: panel.stacked ? panel.width : (panel.width-14)/2
            title: "温度"; metric: "temperature"; unit: "°C"
            samples: panel.trendSamples
            sourceLabel: panel.sessionView ? "本次运行记录" : "云端历史"
            rangeStart: panel.sessionView ? 0 : panel.cloud.timeStart
            rangeEnd: panel.sessionView ? 0 : panel.cloud.timeEnd
            emptyText: panel.sessionView ? "等待设备读数" : panel.cloud.loading ? "正在读取历史…"
                : panel.cloud.error ? "历史暂不可用，请刷新重试" : "该时段暂无温度历史"
        }
        SensorTrendChart {
            objectName: "humidityTrendChart"
            width: panel.stacked ? panel.width : (panel.width-14)/2
            title: "湿度"; metric: "humidity"; unit: "%"; lineColor: "#36b6b1"
            samples: panel.trendSamples
            sourceLabel: panel.sessionView ? "本次运行记录" : "云端历史"
            rangeStart: panel.sessionView ? 0 : panel.cloud.timeStart
            rangeEnd: panel.sessionView ? 0 : panel.cloud.timeEnd
            emptyText: panel.sessionView ? "等待设备读数" : panel.cloud.loading ? "正在读取历史…"
                : panel.cloud.error ? "历史暂不可用，请刷新重试" : "该时段暂无湿度历史"
        }
    }
}
