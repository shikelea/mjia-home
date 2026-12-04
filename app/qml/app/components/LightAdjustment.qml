import QtQuick
import QtQuick.Controls
import "../../icons"
import QtQuick.Layouts

Rectangle {
    id: control
    property var prop: null
    property var vm: Detail
    property bool online: true
    property bool temperature: false
    readonly property bool ready: !!prop && prop.loaded && prop.value !== null && prop.value !== undefined
    readonly property real shownValue: slider.pressed ? slider.value : ready ? Number(prop.value) : 0
    readonly property string valueText: !ready ? "—" : temperature
        ? Math.round(shownValue) + " K" : Math.round(shownValue / Math.max(1, prop.max) * 100) + "%"
    implicitHeight: 122
    radius: 16
    color: Theme.panelCard
    border.color: Theme.panelBorder

    function commit() {
        if (!slider.enabled || !control.prop || !control.vm.did.length) return
        const steps = Math.max(0, Math.min(Math.floor((control.prop.max-control.prop.min)/control.prop.step),
                                         Math.round((slider.value-control.prop.min)/control.prop.step)))
        const next = Number((control.prop.min+steps*control.prop.step).toFixed(control.prop.decimals))
        if (next !== Number(control.prop.value)) control.vm.write(control.prop.name, next)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Text {
                text: control.temperature ? "色温" : "亮度"
                color: Theme.panelText
                font.pixelSize: 16
                font.weight: Font.DemiBold
            }
            Text {
                objectName: control.temperature ? "lightTemperatureValue" : "lightBrightnessValue"
                Layout.fillWidth: true
                text: control.valueText
                color: Theme.panelTextDim
                font.pixelSize: 14
            }
            BusyIndicator {
                Layout.preferredWidth: 20; Layout.preferredHeight: 20
                visible: !!control.prop && control.prop.busy
                running: visible
            }
        }
        Slider {
            id: slider
            objectName: control.temperature ? "lightTemperatureSlider" : "lightBrightnessSlider"
            Layout.fillWidth: true
            Layout.preferredHeight: 46
            leftPadding: 6; rightPadding: 6; topPadding: 6; bottomPadding: 6
            from: control.prop ? control.prop.min : 0
            to: control.prop ? control.prop.max : 100
            stepSize: control.prop ? control.prop.step : 1
            snapMode: Slider.SnapOnRelease
            value: control.ready ? Number(control.prop.value) : from
            enabled: control.ready && control.online && !control.prop.busy
            wheelEnabled: false
            Accessible.name: (control.temperature ? "色温 " : "亮度 ") + control.valueText
            onPressedChanged: if (!pressed) control.commit()
            onMoved: if (!pressed) control.commit()
            background: Rectangle {
                x: 0; y: 0; width: slider.width; height: slider.height
                radius: height / 2
                opacity: slider.enabled ? 1 : 0.4
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: control.temperature ? "#ed942d" : "#f1ae3a" }
                    GradientStop { position: 0.6; color: control.temperature ? "#f9e6ac" : "#f5c45b" }
                    GradientStop { position: 1; color: control.temperature ? "#f2f8ff" : "#f5c45b" }
                }
                Text {
                    anchors.left: parent.left; anchors.leftMargin: 16; anchors.verticalCenter: parent.verticalCenter
                    visible: control.temperature
                    text: "暖"
                    color: "#ffffff"; font.pixelSize: control.temperature ? 13 : 22
                    opacity: slider.visualPosition < 0.12 ? 0 : 1
                }
                Text {
                    anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                    visible: control.temperature
                    text: "冷"
                    color: control.temperature ? "#788491" : "#ffffff"
                    font.pixelSize: control.temperature ? 13 : 24
                    opacity: slider.visualPosition > 0.88 ? 0 : 1
                }
                AppIcon {
                    visible: !control.temperature
                    anchors.left: parent.left; anchors.leftMargin: 16; anchors.verticalCenter: parent.verticalCenter
                    name: "sun"; width: 19; height: 19; color: "#ffffff"
                    opacity: slider.visualPosition < 0.12 ? 0 : 0.65
                }
                AppIcon {
                    visible: !control.temperature
                    anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                    name: "sun"; width: 23; height: 23; color: "#ffffff"
                    opacity: slider.visualPosition > 0.88 ? 0 : 1
                }
            }
            handle: Rectangle {
                x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
                y: (slider.height - height) / 2
                width: 34; height: 34; radius: 17
                color: "#ffffff"
                border.color: slider.pressed ? "#dfae56" : "#e9ebed"
                border.width: slider.activeFocus ? 2 : 1
                opacity: slider.enabled ? 1 : 0.65
            }
        }
    }
}
