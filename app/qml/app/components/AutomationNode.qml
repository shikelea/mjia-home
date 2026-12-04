import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../icons"

Rectangle {
    id: node
    required property var workspace
    required property string nodeId
    required property string kind
    required property var config
    objectName: "automationNode_" + nodeId
    property real nodeWidth: 280
    readonly property string title: kind === "process" ? "应用启动" : kind === "scene" ? "运行场景" : "调节设备"
    readonly property color nodeColor: kind === "process" ? "#54b8da" : kind === "scene" ? "#b69ae9" : "#55bea0"
    readonly property var options: {
        if (kind !== "property" || !config.did) return []
        const revision = Automation.properties
        return Automation.device_property_options(config.did || "")
    }
    readonly property var option: options.find(item => item.name === config.property) || null
    width: nodeWidth
    height: body.implicitHeight + 66
    radius: 16
    color: Theme.panelCard
    border.width: workspace.selectedNode === nodeId ? 2 : 1
    border.color: workspace.selectedNode === nodeId ? nodeColor : Theme.panelBorder
    activeFocusOnTab: true
    Accessible.name: title + "组件，方向键移动"
    Keys.onPressed: event => {
        const offsets = { [Qt.Key_Left]: [-16, 0], [Qt.Key_Right]: [16, 0],
                          [Qt.Key_Up]: [0, -16], [Qt.Key_Down]: [0, 16] }
        const offset = offsets[event.key]
        if (offset) workspace.moveNode(nodeId, x + offset[0], y + offset[1])
        else event.accepted = false
    }
    function change(key, value) { workspace.updateConfig(nodeId, key, value) }
    function selectDevice(did) {
        workspace.replaceConfig(nodeId, {did: did, property: "", value: null})
        if (did) Automation.load_device_properties(did)
    }
    function selectProperty(name) {
        const choice = options.find(item => item.name === name)
        if (!choice) return
        workspace.replaceConfig(nodeId, {did: config.did, property: name,
            value: choice.type === "bool" ? true : choice.type === "enum" ? choice.options[0].value : choice.min})
    }
    Component.onCompleted: {
        if (kind === "property" && config.did) Automation.load_device_properties(config.did)
    }
    Rectangle { x: 14; y: 17; width: 4; height: 16; radius: 2; color: node.nodeColor }
    Text { x: 28; y: 15; text: node.title; color: Theme.panelText; font.pixelSize: 14; font.weight: Font.DemiBold }
    MouseArea {
        objectName: "automationNodeHeader_" + node.nodeId
        x: 0; y: 0; width: parent.width - 42; height: 48
        property point pressPoint
        property point origin
        preventStealing: true
        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        onPressed: mouse => {
            workspace.selectedNode = node.nodeId
            pressPoint = mapToItem(node.parent, mouse.x, mouse.y)
            origin = Qt.point(node.x, node.y)
            if (node.kind === "property" && node.config.did) Automation.load_device_properties(node.config.did)
        }
        onPositionChanged: mouse => {
            if (!pressed) return
            const p = mapToItem(node.parent, mouse.x, mouse.y)
            workspace.moveNode(node.nodeId, origin.x + p.x - pressPoint.x, origin.y + p.y - pressPoint.y)
        }
    }
    AppIconButton {
        objectName: "automationRemoveNode_" + node.nodeId
        anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 7
        width: 32; height: 32; iconName: "close"; iconColor: Theme.panelTextDim
        text: "移除" + node.title + "组件"
        onClicked: workspace.removeNode(node.nodeId)
    }
    ColumnLayout {
        id: body
        x: 16; y: 50; width: parent.width - 32
        spacing: 10
        Text {
            Layout.fillWidth: true
            text: node.kind === "process" ? "当此应用从未运行变为运行时"
                : node.kind === "scene" ? "执行米家中已配置的场景" : "将设备属性设置为指定值"
            color: Theme.panelTextDim; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        Loader {
            Layout.fillWidth: true
            active: node.kind === "process"
            visible: active
            sourceComponent: ColumnLayout {
                spacing: 8
                AutomationTextField {
                    objectName: "automationProcessName_" + node.nodeId
                    Layout.fillWidth: true
                    text: node.config.process_label || node.config.process_name || ""
                    placeholderText: "输入进程名，如 Weixin.exe"; selectByMouse: true
                    Accessible.name: "触发应用进程名称"
                    onTextEdited: workspace.replaceConfig(node.nodeId, {process_name: text, process_label: text})
                }
                AutomationComboBox {
                    objectName: "automationProcessPicker_" + node.nodeId
                    Layout.fillWidth: true
                    model: workspace.filteredProcesses; textRole: "name"; currentIndex: -1
                    displayText: "从本机运行的进程中选择"
                    Accessible.name: "选择正在运行的应用"
                    onActivated: {
                        const item = workspace.filteredProcesses[currentIndex]
                        workspace.replaceConfig(node.nodeId, {process_name: item.key, process_label: item.name})
                    }
                    popup.height: Math.min(260, popup.contentItem.implicitHeight + 12)
                }
                Text { text: "输出连接到要执行的动作 →"; color: node.nodeColor; font.pixelSize: 11 }
            }
        }
        Loader {
            Layout.fillWidth: true
            active: node.kind === "scene"
            visible: active
            sourceComponent: ColumnLayout {
                spacing: 8
                AutomationComboBox {
                    objectName: "automationScene_" + node.nodeId
                    Layout.fillWidth: true
                    model: App.scenes || []; textRole: "name"
                    currentIndex: (App.scenes || []).findIndex(item => item.scene_id === node.config.scene_id && item.home_id === node.config.home_id)
                    displayText: currentIndex < 0 ? "选择米家场景" : currentText
                    Accessible.name: "要运行的米家场景"
                    onActivated: {
                        const scene = App.scenes[currentIndex]
                        workspace.replaceConfig(node.nodeId, {scene_id: scene.scene_id, home_id: scene.home_id})
                    }
                }
                Text {
                    visible: !(App.scenes || []).length
                    Layout.fillWidth: true
                    text: App.scenesError || "当前家庭没有可运行的场景"
                    color: Theme.panelTextDim; font.pixelSize: 11; wrapMode: Text.WordWrap
                }
            }
        }
        Loader {
            Layout.fillWidth: true
            active: node.kind === "property"
            visible: active
            sourceComponent: ColumnLayout {
                spacing: 8
                AutomationComboBox {
                    objectName: "automationDevice_" + node.nodeId
                    Layout.fillWidth: true; model: App.devices || []; textRole: "name"
                    currentIndex: (App.devices || []).findIndex(item => item.did === node.config.did)
                    displayText: currentIndex < 0 ? "选择设备" : currentText
                    Accessible.name: "要调节的设备"
                    onActivated: node.selectDevice(App.devices[currentIndex].did)
                }
                RowLayout {
                    Layout.fillWidth: true
                    AutomationComboBox {
                        objectName: "automationProperty_" + node.nodeId
                        Layout.fillWidth: true; model: node.options; textRole: "label"
                        currentIndex: node.options.findIndex(item => item.name === node.config.property)
                        displayText: currentIndex < 0 ? "选择属性" : currentText
                        Accessible.name: "要调整的设备属性"
                        onActivated: node.selectProperty(node.options[currentIndex].name)
                    }
                    AppIconButton {
                        iconName: "reload"; iconColor: Theme.panelTextDim; text: "读取设备属性"
                        enabled: !!node.config.did
                        onClicked: Automation.load_device_properties(node.config.did)
                    }
                }
                Text {
                    visible: Automation.propertiesDid === node.config.did
                        && (Automation.propertiesLoading || !!Automation.propertiesError)
                    Layout.fillWidth: true
                    text: Automation.propertiesLoading ? "正在读取设备属性…" : Automation.propertiesError
                    color: Theme.panelTextDim; font.pixelSize: 11; wrapMode: Text.WordWrap
                }
                RowLayout {
                    visible: !!node.option && node.option.type === "bool"
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true; text: node.config.value === true ? "开启" : "关闭"; color: Theme.panelText; font.pixelSize: 13 }
                    Toggle {
                        objectName: "automationBoolValue_" + node.nodeId
                        centerInParent: false; label: "开关目标值"; checked: node.config.value === true
                        onToggled: value => node.change("value", value)
                    }
                }
                AutomationComboBox {
                    objectName: "automationEnumValue_" + node.nodeId
                    visible: !!node.option && node.option.type === "enum"
                    Layout.fillWidth: true
                    model: node.option && node.option.type === "enum" ? node.option.options : []
                    textRole: "label"
                    currentIndex: node.option && node.option.type === "enum"
                        ? node.option.options.findIndex(item => item.value === node.config.value) : -1
                    Accessible.name: "设备模式目标值"
                    onActivated: node.change("value", node.option.options[currentIndex].value)
                }
                ColumnLayout {
                    Layout.fillWidth: true; visible: !!node.option && node.option.type === "number"
                    Text {
                        text: String(node.config.value === undefined ? "—" : node.config.value) + (node.option ? node.option.unit : "")
                        color: Theme.panelText; font.pixelSize: 14
                    }
                    Slider {
                        objectName: "automationNumberValue_" + node.nodeId
                        Layout.fillWidth: true
                        from: node.option && node.option.type === "number" ? node.option.min : 0
                        to: node.option && node.option.type === "number" ? node.option.max : 100
                        stepSize: node.option && node.option.type === "number" ? node.option.step : 1
                        value: Number(node.config.value || 0); snapMode: Slider.SnapAlways
                        Accessible.name: "属性目标值"
                        onMoved: node.change("value", node.option && node.option.integer ? Math.round(value) : value)
                    }
                }
            }
        }
    }
    Rectangle {
        id: port
        objectName: "automationPort_" + node.nodeId
        x: node.kind === "process" ? node.width - width / 2 : -width / 2
        y: 17; width: 16; height: 16; radius: 8
        color: node.nodeColor; border.width: 3; border.color: Theme.panelBg
        activeFocusOnTab: true
        Accessible.name: node.kind === "process" ? "从此应用开始连线" : "连接到此动作"
        Keys.onReturnPressed: node.kind === "process" ? workspace.beginConnection(node.nodeId) : workspace.connectTo(node.nodeId)
        Keys.onSpacePressed: node.kind === "process" ? workspace.beginConnection(node.nodeId) : workspace.connectTo(node.nodeId)
        MouseArea {
            anchors.fill: parent; anchors.margins: -9
            preventStealing: true; cursorShape: Qt.CrossCursor
            onPressed: {
                workspace.selectedNode = node.nodeId
                if (node.kind === "process") workspace.beginConnection(node.nodeId)
            }
            onPositionChanged: mouse => {
                if (pressed && node.kind === "process") {
                    const p = mapToItem(node.parent, mouse.x, mouse.y)
                    workspace.updateConnection(p.x, p.y)
                }
            }
            onReleased: mouse => {
                if (node.kind === "process") {
                    const p = mapToItem(node.parent, mouse.x, mouse.y)
                    workspace.finishConnectionAt(p.x, p.y)
                } else workspace.connectTo(node.nodeId)
            }
        }
    }
}
