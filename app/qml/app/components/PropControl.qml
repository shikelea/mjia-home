import QtQuick
import QtQuick.Controls

// 单个属性控件：按 PropVM.kind 分派，规则镜像 app/ui/prop_widgets.build_prop_section。
//   switch  → 开关行（bool 可写）
//   enum    → 枚举网格（可写且有 value_list）
//   slider  → 滑块（可写且有 range）
//   text    → 文本输入（可写字符串）
//   pill    → 状态胶囊（只读展示）
//   readonly→ 只读展示
Item {
    id: ctl

    required property var prop
    // 详情 VM，写入用
    required property var detail

    implicitHeight: loader.item ? loader.item.implicitHeight : 0
    height: implicitHeight

    Loader {
        id: loader
        width: parent.width
        sourceComponent: {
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
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Text {
                text: ctl.prop.label
                color: Theme.panelText
                font.pixelSize: 13
                font.bold: true
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: ctl.prop.display
                color: Theme.panelTextDim
                font.pixelSize: 12
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // 右侧开关胶囊
        Rectangle {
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

            Row {
                spacing: 8
                SectionLabel { text: ctl.prop.label }
                ValueText { text: ctl.prop.display }
                BusyIndicator {
                    width: 14; height: 14
                    running: ctl.prop.busy
                    visible: running
                    anchors.verticalCenter: parent.verticalCenter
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
                onPressedChanged: {
                    if (!pressed) {
                        ctl.detail.write(ctl.prop.name, Number(value.toFixed(ctl.prop.decimals)))
                    }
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
                        width: optLabel.implicitWidth + 20
                        height: 30
                        radius: 15
                        color: active ? Theme.accent : Qt.rgba(1, 1, 1, 0.1)
                        border.width: 1
                        border.color: active ? Theme.accent : Theme.panelBorder
                        Text {
                            id: optLabel
                            anchors.centerIn: parent
                            text: parent.modelData.label
                            color: parent.active ? "#ffffff" : Theme.panelText
                            font.pixelSize: 12
                        }
                        TapHandler {
                            onTapped: ctl.detail.write(ctl.prop.name, parent.modelData.value)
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

        Row {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            SectionLabel {
                text: ctl.prop.label
                anchors.verticalCenter: parent.verticalCenter
            }
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 120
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
                    onEditingFinished: ctl.detail.write(ctl.prop.name, text)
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

        Row {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Text {
                text: ctl.prop.label
                color: Theme.panelTextDim
                font.pixelSize: 12
                anchors.verticalCenter: parent.verticalCenter
            }
            Item { width: 1; height: 1 }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: ctl.prop.display
                color: Theme.panelText
                font.pixelSize: 12
                elide: Text.ElideRight
                width: parent.width - 160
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
