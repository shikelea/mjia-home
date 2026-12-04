import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../icons"

Item {
    id: page
    objectName: "deviceControlPage"
    property var vm: Detail
    property real uiScale: 1
    property real surfaceRadius: 22
    property bool advancedOpen: false
    readonly property var device: page.vm.did.length ? App.device(page.vm.did) : null
    readonly property bool compact: width < 620
    readonly property var lightAppearance: page.vm.isLight ? (page.vm.lightAppearance || ({})) : ({})
    readonly property bool lightColorAvailable: !!lightAppearance.color && (!device || device.online)
    implicitHeight: (compact ? 32 : 48) + headerRow.implicitHeight + 16
                    + (statusRow.visible ? statusRow.implicitHeight + 16 : 0)
                    + controlsColumn.implicitHeight
    signal backRequested()
    signal renameRequested(string did, string currentName)
    Connections {
        target: page.vm
        function onPropsChanged() { page.advancedOpen = false }
    }

    Rectangle {
        id: lightBackdrop
        objectName: "deviceLightBackdrop"
        anchors.fill: parent
        radius: page.surfaceRadius
        visible: page.vm.isLight
        readonly property color lampColor: page.lightColorAvailable ? page.lightAppearance.color : Theme.panelBg
        readonly property real strength: page.lightColorAvailable
            ? 0.16 + 0.2 * Math.max(0, Math.min(1, page.lightAppearance.brightness)) : 0
        readonly property color glowColor: Qt.rgba(lampColor.r, lampColor.g, lampColor.b, strength)
        gradient: Gradient {
            GradientStop { position: 0; color: lightBackdrop.glowColor }
            GradientStop { position: 0.65; color: "transparent" }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: page.compact ? 16 : 24
        spacing: 16
        RowLayout {
            id: headerRow
            Layout.fillWidth: true
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    objectName: "devicePageDeviceName"
                    text: page.device ? page.device.name : page.vm.name || "设备控制"
                    Layout.fillWidth: true
                    color: Theme.panelText
                    font.family: "Microsoft YaHei UI"
                    font.pixelSize: page.compact ? 18 : 23
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: page.device ? (page.device.online ? "在线" : "离线")
                        + ([page.device.home, page.device.room].filter(Boolean).length
                           ? " · " + [page.device.home, page.device.room].filter(Boolean).join(" · ") : "") : "设备控制"
                    color: page.lightColorAvailable ? Theme.panelText : Theme.panelTextDim
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }
            ControlButton {
                objectName: "devicePageRenameButton"
                text: page.compact ? "改名" : "重命名"
                enabled: !!page.device
                onClicked: page.renameRequested(page.vm.did, page.device ? page.device.name : page.vm.name)
            }
            ControlButton {
                objectName: "devicePageBackButton"
                text: "关闭"
                iconName: "close"
                Accessible.name: "关闭设备控制"
                onClicked: page.backRequested()
            }
        }
        RowLayout {
            id: statusRow
            Layout.fillWidth: true
            visible: page.vm.loading || page.vm.refreshing || page.vm.error.length > 0
            BusyIndicator {
                Layout.preferredWidth: 24; Layout.preferredHeight: 24
                running: page.vm.loading || page.vm.refreshing
                visible: running
            }
            Text {
                objectName: "devicePageStatus"
                Layout.fillWidth: true
                text: page.vm.error || (page.vm.loading ? "正在读取设备能力…" : "正在刷新设备数据…")
                color: page.vm.error ? Theme.palette.errorText : Theme.panelTextDim
                font.pixelSize: 12
                wrapMode: Text.WordWrap
            }
            ControlButton {
                text: "重试"
                visible: !!page.vm.error
                onClicked: page.vm.props.length ? page.vm.refresh()
                                                : App.open_device_from(page.vm.did, App.detailOrigin)
            }
        }
        Flickable {
            id: controlsScroll
            objectName: "devicePageControlsScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: controlsColumn.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            Column {
                id: controlsColumn
                width: controlsScroll.width
                spacing: 16
                ClimatePanel {
                    width: parent.width
                    vm: page.vm
                    visible: page.vm.isClimate
                    height: visible ? implicitHeight : 0
                }
                Loader {
                    width: parent.width
                    active: page.vm.isLight
                    visible: active
                    sourceComponent: LightPanel {
                        vm: page.vm
                        online: !page.device || page.device.online
                    }
                }
                Rectangle {
                    objectName: "devicePageSummary"
                    width: parent.width
                    height: visible ? 108 : 0
                    visible: !page.vm.isClimate && !page.vm.isLight
                    radius: 16
                    color: Theme.panelCard
                    border.color: Theme.panelBorder
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 16; spacing: 14
                        Image {
                            Layout.preferredWidth: page.compact ? 42 : 60
                            Layout.preferredHeight: page.compact ? 42 : 60
                            source: page.device ? page.device.icon : ""
                            fillMode: Image.PreserveAspectFit
                            asynchronous: true
                            visible: status === Image.Ready
                        }
                        Text {
                            Layout.fillWidth: true
                            text: page.device && page.device.metrics ? page.device.metrics : "设备状态与控制"
                            wrapMode: Text.WordWrap
                            color: Theme.panelText
                            font.pixelSize: 14
                        }
                        ControlButton {
                            objectName: "devicePagePowerButton"
                            visible: page.device && page.device.hasPower
                            enabled: visible && page.device.online && !page.device.busy
                            text: page.device && page.device.power ? "已开启" : "已关闭"
                            iconName: "poweroff"
                            primary: page.device && page.device.power
                            Accessible.name: (page.device && page.device.power ? "关闭" : "打开") + (page.device ? page.device.name : "设备")
                            onClicked: App.toggle_power(page.vm.did)
                        }
                    }
                }
                Flow {
                    width: parent.width
                    spacing: 8
                    visible: !page.vm.isLight
                    Repeater {
                        model: page.vm.isLight ? [] : page.vm.actions
                        ControlButton {
                            required property var modelData
                            objectName: "deviceAction_" + modelData.name
                            text: modelData.desc || modelData.name
                            width: Math.min(implicitWidth, parent.width)
                            enabled: (!page.device || page.device.online)
                                && page.vm.pendingActions.indexOf(modelData.name) < 0
                            onClicked: page.vm.run_action(modelData.name)
                        }
                    }
                }
                Flow {
                    id: controlsFlow
                    objectName: "devicePageControls"
                    width: parent.width
                    spacing: 12
                    visible: !page.vm.isLight
                    readonly property var displayedProps: page.vm.isLight ? [] : page.vm.isClimate
                        ? page.vm.props.filter(prop => !["temperature", "humidity", "relative-humidity", "battery-level"].includes(prop.name))
                        : page.vm.props
                    Repeater {
                        model: controlsFlow.displayedProps
                        PropControl {
                            required property var modelData
                            width: controlsFlow.width >= 620 ? (controlsFlow.width-12)/2 : controlsFlow.width
                            prop: modelData
                            detail: page.vm
                            // 离线设备只看不写，与灯光页「更多设置」一致
                            enabled: !page.device || page.device.online
                        }
                    }
                }
                ControlButton {
                    objectName: "deviceAdvancedToggle"
                    width: parent.width
                    visible: page.vm.isLight && (page.vm.advancedProps.length > 0 || page.vm.actions.length > 0)
                    height: visible ? implicitHeight : 0
                    text: page.advancedOpen ? "收起更多设置  ⌃" : "更多设置  ›"
                    onClicked: page.advancedOpen = !page.advancedOpen
                }
                Loader {
                    width: parent.width
                    active: page.vm.isLight && page.advancedOpen
                    visible: active
                    sourceComponent: Column {
                        spacing: 12
                        Text {
                            width: parent.width
                            text: "设备的其他参数和维护功能，请确认用途后调整。"
                            color: Theme.panelTextDim; font.pixelSize: 12; wrapMode: Text.WordWrap
                        }
                        Flow {
                            objectName: "deviceAdvancedControls"
                            width: parent.width
                            spacing: 12
                            Repeater {
                                model: page.vm.advancedProps
                                PropControl {
                                    required property var modelData
                                    width: parent.width >= 620 ? (parent.width-12)/2 : parent.width
                                    prop: modelData; detail: page.vm
                                    enabled: !page.device || page.device.online
                                }
                            }
                        }
                        Flow {
                            width: parent.width; spacing: 8
                            Repeater {
                                model: page.vm.actions
                                ControlButton {
                                    required property var modelData
                                    objectName: "deviceAction_" + modelData.name
                                    text: modelData.desc || modelData.name
                                    width: Math.min(implicitWidth, parent.width)
                                    enabled: (!page.device || page.device.online)
                                        && page.vm.pendingActions.indexOf(modelData.name) < 0
                                    onClicked: page.vm.run_action(modelData.name)
                                }
                            }
                        }
                    }
                }
                Text {
                    objectName: "devicePageEmptyState"
                    width: parent.width
                    visible: !page.vm.loading && page.vm.props.length === 0 && !page.vm.error
                    text: "这台设备暂无可显示的功能"
                    color: Theme.panelTextDim
                    font.pixelSize: 14
                    horizontalAlignment: Text.AlignHCenter
                    topPadding: 32
                }
            }
        }
    }
    component ControlButton: Button {
        id: button
        property bool primary: false
        property string iconName: ""
        padding: 12
        implicitHeight: 40
        Accessible.name: text
        contentItem: RowLayout {
            spacing: 6
            AppIcon {
                visible: button.iconName.length > 0
                name: button.iconName
                Layout.preferredWidth: 17; Layout.preferredHeight: 17
                color: button.primary ? "#ffffff" : Theme.panelText
            }
            Text {
                text: button.text
                color: button.primary ? "#ffffff" : Theme.panelText
                font.pixelSize: 13
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }
        background: Rectangle {
            radius: page.vm.isLight ? 16 : 10
            color: button.primary ? Theme.accent : button.down ? Theme.panelBorder : Theme.panelCard
            border.color: Theme.panelBorder
            opacity: button.enabled ? 1 : 0.5
        }
    }
}
