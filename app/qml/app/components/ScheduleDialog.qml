import QtQuick
import QtQuick.Controls
import "."
import "../../icons"

// 定时任务管理对话框：列表（启停开关 + 删除）+ 新增行（设备 / 时刻 / 开关）。
// 镜像 schedule_dialog.py 的语义：
//   - 规则 = 设备 + HH:MM + on/off，每天执行一次
//   - 设备被移除的规则保留并标注，不执行
//   - "今天已过时刻"的新规则从明天开始生效（schedule_store.add 处理）
//   - 时刻输入走 schedule_store.normalize_time 校验，非法输入置红
ModalDialog {
    id: dialog

    panelWidth: 480

    property string newDid: ""
    property string newTime: "08:00"
    property bool newActionOn: true
    property bool timeInvalid: false

    function begin(): void {
        open = true
        newTime = "08:00"
        newActionOn = true
        timeInvalid = false
        // newDid 不在这里取：设备列表可能尚未落地，ComboBox onActivated
        // 与添加时都会回填；初始取值延迟到 deviceBox 的 Component.onCompleted
        newDid = ""
        deviceBox.currentIndex = deviceBox.count ? 0 : -1
        syncDid()
    }

    function syncDid(): void {
        const devs = App.devices
        const idx = deviceBox.currentIndex
        if (devs && idx >= 0 && idx < devs.length) {
            const d = devs[idx]
            if (d && d.did !== undefined) newDid = d.did
        }
    }

    ModalTitle { text: "定时开关" }

    // ---- 规则列表 ----
    Repeater {
        model: App.schedules

        Rectangle {
            id: ruleRow
            required property var modelData
            width: parent.width
            height: 44
            radius: 10
            color: Theme.panelCard
            border.width: 1
            border.color: Theme.panelBorder

            Row {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                spacing: 10

                Rectangle {
                    width: 54; height: 24; radius: 12
                    color: ruleRow.modelData.action === "on" ? Theme.accent : Qt.rgba(0.4, 0.42, 0.5, 1)
                    anchors.verticalCenter: parent.verticalCenter
                    Text {
                        anchors.centerIn: parent
                        text: ruleRow.modelData.action === "on" ? "打开" : "关闭"
                        color: "#ffffff"
                        font.pixelSize: 11
                    }
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Text {
                        text: ruleRow.modelData.time + "  " + ruleRow.modelData.device
                        color: Theme.panelText
                        font.pixelSize: 13
                        elide: Text.ElideRight
                        width: 240
                    }
                    Text {
                        visible: ruleRow.modelData.deviceMissing
                        text: "设备已移除，规则保留但不执行"
                        color: Theme.palette.errorText
                        font.pixelSize: 10
                    }
                }
            }

            // 启停开关
            Toggle {
                objectName: "scheduleEnabled_" + ruleRow.modelData.id
                anchors.right: delBtn.left
                anchors.rightMargin: 10
                width: 40; height: 22
                checked: ruleRow.modelData.enabled
                label: "启用规则：" + ruleRow.modelData.time + " "
                       + (ruleRow.modelData.action === "on" ? "打开" : "关闭") + ruleRow.modelData.device
                onToggled: value => App.set_schedule_enabled(ruleRow.modelData.id, value)
            }

            // 删除
            Rectangle {
                id: delBtn
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 26; height: 26; radius: 13
                color: delHover.hovered ? Qt.rgba(0.8, 0.3, 0.3, 0.25) : "transparent"
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: "删除规则：" + ruleRow.modelData.time + " " + ruleRow.modelData.device
                Accessible.onPressAction: App.remove_schedule(ruleRow.modelData.id)
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        App.remove_schedule(ruleRow.modelData.id)
                        event.accepted = true
                    }
                }
                FocusRing {}
                AppIcon {
                    anchors.centerIn: parent
                    name: "delete"
                    color: Theme.panelTextDim
                    width: 16; height: 16
                }
                HoverHandler { id: delHover }
                TapHandler {
                    onTapped: App.remove_schedule(ruleRow.modelData.id)
                }
            }
        }
    }

    // 空态
    Text {
        visible: App.schedules.length === 0
        text: "还没有定时规则。在下方选设备、设时刻，点「添加」。"
        color: Theme.panelTextDim
        font.pixelSize: 12
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        topPadding: 8
    }

    Rectangle { width: parent.width; height: 1; color: Theme.panelBorder }

    // ---- 新增行 ----
    Column {
        width: parent.width
        spacing: 8

        Text {
            text: "新增规则"
            color: Theme.panelText
            font.pixelSize: 13
            font.bold: true
        }

        Row {
            width: parent.width
            spacing: 8

            ComboBox {
                id: deviceBox
                width: parent.width - timeInput.width - actionBtn.width - addBtn.width - 28
                model: App.devices
                textRole: "name"
                currentIndex: 0
                onActivated: dialog.syncDid()
                Component.onCompleted: dialog.syncDid()
            }

            // 时刻输入（HH:MM）
            Rectangle {
                id: timeInput
                width: 72
                height: 32
                radius: 8
                color: Theme.panelCard
                border.width: 1
                border.color: dialog.timeInvalid
                              ? Theme.palette.errorText
                              : (timeField.activeFocus ? Theme.accent : Theme.panelBorder)
                TextInput {
                    id: timeField
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                    verticalAlignment: TextInput.AlignVCenter
                    text: dialog.newTime
                    color: Theme.panelText
                    font.pixelSize: 13
                    onEditingFinished: {
                        const norm = App.normalize_time(text)
                        if (norm) {
                            dialog.newTime = norm
                            dialog.timeInvalid = false
                            text = norm
                        } else {
                            dialog.timeInvalid = true
                        }
                    }
                }
            }

            // 开/关选择
            Rectangle {
                id: actionBtn
                width: 64
                height: 32
                radius: 8
                color: dialog.newActionOn ? Theme.accent : Qt.rgba(0.4, 0.42, 0.5, 1)
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: "到点动作：" + (dialog.newActionOn ? "打开" : "关闭") + "，按下切换"
                Accessible.onPressAction: dialog.newActionOn = !dialog.newActionOn
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        dialog.newActionOn = !dialog.newActionOn
                        event.accepted = true
                    }
                }
                Text {
                    anchors.centerIn: parent
                    text: dialog.newActionOn ? "打开" : "关闭"
                    color: "#ffffff"
                    font.pixelSize: 12
                }
                TapHandler { onTapped: dialog.newActionOn = !dialog.newActionOn }
                FocusRing {}
            }

            ModalButton {
                id: addBtn
                anchors.verticalCenter: parent.verticalCenter
                label: "添加"
                primary: true
                onClicked: {
                    dialog.syncDid()
                    const norm = App.normalize_time(dialog.newTime)
                    if (!norm || !dialog.newDid) {
                        dialog.timeInvalid = !norm
                        return
                    }
                    if (App.add_schedule(dialog.newDid, norm,
                                         dialog.newActionOn ? "on" : "off")) {
                        dialog.newTime = norm
                        dialog.timeInvalid = false
                    } else {
                        dialog.timeInvalid = true
                    }
                }
            }
        }

        Text {
            visible: dialog.timeInvalid
            text: "时刻格式应为 HH:MM（24 小时制），例如 07:30"
            color: Theme.palette.errorText
            font.pixelSize: 11
        }
    }

    // ---- 底部关闭 ----
    Item {
        width: parent.width
        height: 32
        ModalButton {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            label: "关闭"
            onClicked: dialog.close_()
        }
    }
}
