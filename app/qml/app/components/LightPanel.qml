import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Column {
    id: panel
    objectName: "lightControlPanel"
    property var vm: Detail
    property bool online: true
    readonly property real controlRadius: 24
    readonly property var controls: vm.lightControls
    readonly property var power: controls.power || null
    readonly property var brightness: controls.brightness || null
    readonly property var temperature: controls.colorTemperature || null
    readonly property var mode: controls.mode || null
    readonly property var appearance: vm.lightAppearance || ({})
    readonly property bool powerKnown: !!power && power.loaded && power.value !== null && power.value !== undefined
    readonly property bool isOn: powerKnown && power.value === true
    readonly property bool colorPreviewAvailable: panel.online && panel.powerKnown && panel.isOn
        && !!panel.appearance.color
    readonly property string summary: {
        const parts = []
        if (brightness && brightness.loaded && brightness.value !== null)
            parts.push("亮度 " + Math.round(Number(brightness.value) / Math.max(1, brightness.max) * 100) + "%")
        if (temperature && temperature.loaded && temperature.value !== null)
            parts.push("色温 " + Math.round(Number(temperature.value)) + " K")
        return parts.join("  |  ") || "按需调节你的灯光"
    }
    spacing: 12

    Text {
        objectName: "lightStatusSummary"
        width: parent.width
        text: panel.summary
        color: panel.online && panel.appearance.color ? Theme.panelText : Theme.panelTextDim
        font.pixelSize: 13
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        topPadding: 2; bottomPadding: 6
    }
    Item {
        objectName: "lightColorPreviewSpace"
        width: parent.width
        visible: panel.colorPreviewAvailable
        height: visible ? Math.max(80, Math.min(140, width * 0.24)) : 0
        Accessible.ignored: !visible
        Accessible.role: Accessible.StaticText
        Accessible.name: !panel.online ? "设备离线" : !panel.powerKnown ? "等待灯光状态"
            : !panel.isOn ? "灯光已关闭" : panel.appearance.color
                ? "灯色预览，色温 " + Math.round(panel.appearance.kelvin) + " K" : "灯色暂不可用"
    }
    Rectangle {
        objectName: "lightPowerButton"
        width: parent.width
        height: 82
        radius: panel.controlRadius
        visible: !!panel.power
        color: powerArea.pressed ? Theme.panelBorder : Theme.panelCard
        border.color: Theme.panelBorder
        enabled: panel.online && panel.powerKnown && !panel.power.busy
        opacity: enabled ? 1 : 0.55
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: panel.powerKnown ? (panel.isOn ? "关灯" : "开灯") : "灯光状态暂不可用"
        Keys.onSpacePressed: event => { panel.toggle(); event.accepted = true }
        Keys.onReturnPressed: event => { panel.toggle(); event.accepted = true }
        RowLayout {
            anchors.fill: parent; anchors.margins: 16; spacing: 16
            Rectangle {
                Layout.preferredWidth: 50; Layout.preferredHeight: 50
                radius: 25
                color: panel.isOn ? "#edaa3e" : Theme.panelBorder
                Canvas {
                    anchors.fill: parent; anchors.margins: 13
                    onPaint: {
                        const c = getContext("2d"); c.reset()
                        c.strokeStyle = "#ffffff"; c.lineWidth = 2; c.lineCap = "round"
                        c.beginPath(); c.arc(width/2, height/2+1, width/2-2, -Math.PI*0.32, Math.PI*1.32); c.stroke()
                        c.beginPath(); c.moveTo(width/2, 0); c.lineTo(width/2, height/2); c.stroke()
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: !panel.powerKnown ? "状态暂不可用" : panel.isOn ? "关灯" : "开灯"
                    color: Theme.panelText; font.pixelSize: 19; font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: panel.isOn ? "灯光已开启" : panel.powerKnown ? "灯光已关闭" : "等待设备读数"
                    color: Theme.panelTextDim; font.pixelSize: 12
                }
            }
            BusyIndicator { Layout.preferredWidth: 24; Layout.preferredHeight: 24; visible: !!panel.power && panel.power.busy; running: visible }
        }
        MouseArea {
            id: powerArea
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: panel.toggle()
        }
    }
    LightAdjustment {
        width: parent.width
        radius: panel.controlRadius
        visible: !!panel.brightness
        height: visible ? implicitHeight : 0
        prop: panel.brightness; vm: panel.vm; online: panel.online
    }
    LightAdjustment {
        width: parent.width
        radius: panel.controlRadius
        visible: !!panel.temperature
        height: visible ? implicitHeight : 0
        prop: panel.temperature; vm: panel.vm; online: panel.online; temperature: true
    }
    Rectangle {
        width: parent.width
        height: visible ? modeColumn.implicitHeight + 32 : 0
        visible: !!panel.mode
        radius: panel.controlRadius
        color: Theme.panelCard
        border.color: Theme.panelBorder
        Column {
            id: modeColumn
            x: 16; y: 16
            width: parent.width - 32
            spacing: 12
            Text { text: "灯光模式"; color: Theme.panelText; font.pixelSize: 16; font.weight: Font.DemiBold }
            Flow {
                width: parent.width
                spacing: 8
                Repeater {
                    model: panel.mode ? panel.mode.options : []
                    Button {
                        id: modeButton
                        required property var modelData
                        objectName: "lightMode_" + modelData.value
                        readonly property bool selected: !!panel.mode && panel.mode.loaded && panel.mode.value === modelData.value
                        width: Math.min(implicitWidth, parent.width)
                        implicitHeight: Math.max(44, contentItem.implicitHeight + 20)
                        leftPadding: 16; rightPadding: 16
                        enabled: panel.online && !!panel.mode && panel.mode.loaded && !panel.mode.busy
                        Accessible.name: modelData.label + (selected ? "，已选择" : "")
                        contentItem: Text {
                            text: modeButton.modelData.label
                            color: modeButton.selected ? "#4a3214" : Theme.panelText
                            font.pixelSize: 13
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                            wrapMode: Text.Wrap
                        }
                        background: Rectangle {
                            radius: 22
                            color: modeButton.selected ? "#f6ce79" : modeButton.down ? Theme.panelBorder : Theme.panelBg
                            border.color: modeButton.selected ? "#edb947" : Theme.panelBorder
                        }
                        onClicked: if (!selected) panel.vm.write(panel.mode.name, modelData.value)
                    }
                }
            }
        }
    }
    function toggle() {
        if (panel.power && panel.powerKnown && panel.online && !panel.power.busy)
            panel.vm.write(panel.power.name, !panel.isOn)
    }
}
