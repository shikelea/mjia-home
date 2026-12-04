import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// 单个属性控件：按 PropVM.kind 分派，规则镜像 app/ui/prop_widgets.build_prop_section。
//   switch  → 开关行（bool 可写）
//   enum    → 枚举网格（可写且有 value_list）
//   slider  → 滑块（可写且有 range）
//   text    → 文本输入（可写字符串）
//   pill    → 状态胶囊（只读展示）
//   readonly→ 只读展示
Item {
    id: ctl

    // Repeater can briefly clear modelData while replacing an async detail
    // result. Keep the Loader empty during that transition rather than
    // evaluating a transient null property against the component selector.
    property var prop: null
    // 详情 VM，写入用
    required property var detail
    // 还没读到当前值：开关不知道该翻到哪边，不能猜着写
    readonly property bool valueKnown: !!ctl.prop && ctl.prop.loaded

    implicitHeight: loader.item ? loader.item.implicitHeight : 0
    height: implicitHeight

    Loader {
        id: loader
        width: parent.width
        sourceComponent: {
            if (!ctl.prop) return undefined
            switch (ctl.prop.kind) {
            case "switch": return switchComp
            case "enum": return enumComp
            case "slider": return sliderComp
            case "text": return textComp
            case "pill": return pillComp
            default: return readonlyComp
            }
        }
    }

    // ---- 共用：区块卡片 ----
    component SectionLabel: Text {
        color: Theme.panelText
        font.pixelSize: 13
        font.bold: true
    }

    component ValueText: Text {
        color: Theme.panelTextDim
        font.pixelSize: 12
    }

    // ---- 开关行 ----
    component SwitchRow: Rectangle {
        property var p: ctl.prop
        width: parent.width
        implicitHeight: 52
        radius: 12
        color: tap.hovered ? Theme.panelCard : Theme.panelCard
        border.width: 1
        border.color: Theme.panelBorder

        Row {
            id: switchLabels
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 14
            anchors.rightMargin: 70
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Text {
                id: switchLabel
                text: ctl.prop.label
                width: Math.min(implicitWidth, switchLabels.width * 0.65)
                elide: Text.ElideRight
                color: Theme.panelText
                font.pixelSize: 13
                font.bold: true
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: ctl.prop.display
                width: Math.max(0, switchLabels.width-switchLabel.width-10)
                elide: Text.ElideRight
                color: Theme.panelTextDim
                font.pixelSize: 12
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // 右侧开关胶囊
        Rectangle {
            objectName: "propSwitch_" + ctl.prop.name
            opacity: ctl.enabled && ctl.valueKnown ? 1.0 : 0.45
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 44
            height: 24
            radius: 12
            color: ctl.prop.value === true ? Theme.accent : Theme.panelBorder
            Rectangle {
                width: 20; height: 20; radius: 10
                anchors.verticalCenter: parent.verticalCenter
                x: ctl.prop.value === true ? parent.width - 22 : 2
                color: "#ffffff"
                Behavior on x { NumberAnimation { duration: 120 } }
            }
            Behavior on color { ColorAnimation { duration: 120 } }
        }

        TapHandler {
            id: tap
            // 离线时整个控件 disabled；值未知时不响应，避免把「未读到」当成「关」写成开
            enabled: ctl.valueKnown && !ctl.prop.busy
            onTapped: ctl.detail.write(ctl.prop.name, !(ctl.prop.value === true))
        }
        Behavior on color { ColorAnimation { duration: 120 } }
    }

    // ---- 滑块 ----
    component SliderBlock: Rectangle {
        width: parent.width
        implicitHeight: col.implicitHeight + 24
        radius: 12
        color: Theme.panelCard
        border.width: 1
        border.color: Theme.panelBorder

        Column {
            id: col
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 12
            spacing: 6

            RowLayout {
                width: parent.width
                spacing: 8
                SectionLabel { text: ctl.prop.label; Layout.fillWidth: true; elide: Text.ElideRight }
                ValueText { text: ctl.prop.display; Layout.maximumWidth: parent.width * 0.45; elide: Text.ElideRight }
                BusyIndicator {
                    width: 14; height: 14
                    running: ctl.prop.busy
                    visible: running
                    Layout.alignment: Qt.AlignVCenter
                }
            }

            Slider {
                id: slider
                width: parent.width
                from: ctl.prop.min
                to: ctl.prop.max
                stepSize: ctl.prop.step
                value: ctl.prop.value !== null && ctl.prop.value !== undefined
                       ? Number(ctl.prop.value) : ctl.prop.min
                // 拖动中不写入，松手才写，避免连发请求。
                // Qt 6 的 Slider 没有 released 信号，用 pressed 变 false 代替。
                // 只按住手柄不动、松开时值没变，不写入
                property bool userMoved: false
                onMoved: userMoved = true
                onPressedChanged: {
                    if (pressed) {
                        userMoved = false
                        return
                    }
                    const next = Number(value.toFixed(ctl.prop.decimals))
                    if (userMoved && (!ctl.valueKnown || next !== Number(ctl.prop.value)))
                        ctl.detail.write(ctl.prop.name, next)
                    userMoved = false
                }
                enabled: !ctl.prop.busy
            }
        }
    }

    // ---- 枚举网格 ----
    component EnumGrid: Rectangle {
        width: parent.width
        implicitHeight: col.implicitHeight + 24
        radius: 12
        color: Theme.panelCard
        border.width: 1
        border.color: Theme.panelBorder

        Column {
            id: col
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 12
            spacing: 8

            SectionLabel { text: ctl.prop.label }

            Flow {
                width: parent.width
                spacing: 6
                Repeater {
                    model: ctl.prop.options
                    Rectangle {
                        required property var modelData
                        readonly property bool active: ctl.prop.value === modelData.value
                        width: Math.min(parent.width, optLabel.implicitWidth + 20)
                        height: Math.max(30, optLabel.implicitHeight + 12)
                        radius: 15
                        color: active ? Theme.accent : Qt.rgba(1, 1, 1, 0.1)
                        border.width: 1
                        border.color: active ? Theme.accent : Theme.panelBorder
                        Text {
                            id: optLabel
                            anchors.centerIn: parent
                            text: parent.modelData.label
                            width: Math.min(implicitWidth, parent.width-20)
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter
                            color: parent.active ? "#ffffff" : Theme.panelText
                            font.pixelSize: 12
                        }
                        TapHandler {
                            // 已选中的选项再点一次不重复下发
                            onTapped: if (!parent.active) ctl.detail.write(ctl.prop.name, parent.modelData.value)
                        }
                        Behavior on color { ColorAnimation { duration: 120 } }
                    }
                }
            }
        }
    }

    // ---- 文本输入 ----
    component TextInputRow: Rectangle {
        width: parent.width
        implicitHeight: 52
        radius: 12
        color: Theme.panelCard
        border.width: 1
        border.color: Theme.panelBorder

        RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            SectionLabel {
                text: ctl.prop.label
                Layout.maximumWidth: parent.width * 0.4
                elide: Text.ElideRight
            }
            Rectangle {
                Layout.fillWidth: true
                height: 30
                radius: 6
                color: Theme.panelBg
                TextInput {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                    verticalAlignment: TextInput.AlignVCenter
                    text: ctl.prop.value !== null && ctl.prop.value !== undefined
                          ? String(ctl.prop.value) : ""
                    color: Theme.panelText
                    font.pixelSize: 12
                    clip: true
                    // 失焦也会触发 editingFinished：只有内容真的改了才写入
                    onEditingFinished: {
                        const current = ctl.prop.value !== null && ctl.prop.value !== undefined
                            ? String(ctl.prop.value) : ""
                        if (text !== current)
                            ctl.detail.write(ctl.prop.name, text)
                    }
                }
            }
        }
    }

    // ---- 状态胶囊 / 只读 ----
    component PillRow: Rectangle {
        width: parent.width
        implicitHeight: 44
        radius: 12
        color: Theme.panelCard
        border.width: 1
        border.color: Theme.panelBorder

        RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Text {
                text: ctl.prop.label
                Layout.maximumWidth: parent.width * 0.55
                elide: Text.ElideRight
                color: Theme.panelTextDim
                font.pixelSize: 12
            }
            Text {
                text: ctl.prop.display
                color: Theme.panelText
                font.pixelSize: 12
                elide: Text.ElideRight
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
            }
        }
    }

    Component { id: switchComp; SwitchRow {} }
    Component { id: sliderComp; SliderBlock {} }
    Component { id: enumComp; EnumGrid {} }
    Component { id: textComp; TextInputRow {} }
    Component { id: pillComp; PillRow {} }
    Component { id: readonlyComp; PillRow {} }
}
