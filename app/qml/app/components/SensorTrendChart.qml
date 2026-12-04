import QtQuick

Rectangle {
    id: chart
    property string title: "温度"
    property string metric: "temperature"
    property string unit: "°C"
    property color lineColor: "#37b4e7"
    property var samples: []
    property string sourceLabel: "本次运行记录"
    property string emptyText: "等待设备读数"
    property real rangeStart: 0
    property real rangeEnd: 0
    readonly property var points: samples.filter(sample => sample[metric] !== undefined
        && sample[metric] !== null && Number.isFinite(Number(sample[metric])))
    implicitHeight: 250
    color: Theme.panelCard
    radius: 16
    border.color: Theme.panelBorder
    Accessible.role: Accessible.StaticText
    Accessible.name: title + "，" + sourceLabel + "，" + points.length + "个实际采样"
    onPointsChanged: plot.requestPaint()
    onRangeStartChanged: plot.requestPaint()
    onRangeEndChanged: plot.requestPaint()

    Text {
        x: 20; y: 17
        text: chart.title
        color: Theme.panelText
        font.pixelSize: 16
        font.weight: Font.DemiBold
    }
    Text {
        anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 20
        text: chart.unit
        color: Theme.panelTextDim
        font.pixelSize: 12
    }
    Canvas {
        id: plot
        anchors.fill: parent
        anchors.margins: 18
        anchors.topMargin: 56
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const left = 5, right = Math.max(left + 1, width - 42)
            const top = 10, bottom = Math.max(top + 1, height - 30)
            const values = chart.points.map(sample => Number(sample[chart.metric]))
            let low = values.length ? Math.min(...values) : (chart.metric === "humidity" ? 0 : 15)
            let high = values.length ? Math.max(...values) : (chart.metric === "humidity" ? 100 : 30)
            const pad = Math.max(chart.metric === "humidity" ? 5 : 1, (high-low)*0.2)
            low = Math.floor(low-pad); high = Math.ceil(high+pad)
            if (chart.metric === "humidity") { low = Math.max(0, low); high = Math.min(100, high) }
            if (high <= low) high = low + 1
            ctx.font = "11px 'Microsoft YaHei UI'"
            ctx.fillStyle = Theme.panelTextDim
            ctx.strokeStyle = Theme.panelBorder
            ctx.lineWidth = 1
            for (let tick = 0; tick <= 3; tick++) {
                const y = top + (bottom-top)*tick/3
                ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke()
                ctx.fillText((high-(high-low)*tick/3).toFixed(0), right+8, y+4)
            }
            const first = chart.rangeStart || (values.length ? chart.points[0].time : 0)
            const last = chart.rangeEnd || (values.length ? chart.points[chart.points.length-1].time : 0)
            const dateFormat = last-first > 2*86400000 ? "MM/dd"
                : last-first >= 86400000 ? "MM/dd HH:mm" : "HH:mm"
            if (first > 0) ctx.fillText(Qt.formatDateTime(new Date(first), dateFormat), left, height-5)
            if (last > first) {
                const endLabel = Qt.formatDateTime(new Date(last), dateFormat)
                ctx.fillText(endLabel, right-ctx.measureText(endLabel).width, height-5)
            }
            if (!values.length) return
            function px(sample) { return last > first ? left+(right-left)*(sample.time-first)/(last-first) : (left+right)/2 }
            function py(value) { return bottom-(bottom-top)*(value-low)/(high-low) }
            ctx.beginPath()
            for (let i = 0; i < chart.points.length; i++) {
                const x = px(chart.points[i]), y = py(values[i])
                if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
            }
            ctx.strokeStyle = chart.lineColor; ctx.lineWidth = 2.5; ctx.stroke()
            if (chart.points.length === 1) {
                ctx.beginPath(); ctx.arc(px(chart.points[0]), py(values[0]), 4, 0, Math.PI*2)
                ctx.fillStyle = chart.lineColor; ctx.fill()
            }
        }
    }
    Connections { target: Theme; function onChanged() { plot.requestPaint() } }
    Text {
        anchors.centerIn: parent
        visible: chart.points.length === 0
        text: chart.emptyText
        width: parent.width - 48
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Theme.panelTextDim
        font.pixelSize: 12
    }
}
