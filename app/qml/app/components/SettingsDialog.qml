import QtQuick
import QtQuick.Controls
import "."

// 设置对话框（第一版）：主题、显示过滤、行为开关。
// 镜像 settings_dialog.py 的常用项；界面缩放/托盘列数等多重启项后续补。
ModalDialog {
    id: dialog
    objectName: "settingsDialog"
    readonly property var voice: App.voiceCommands
    signal edit3DViewRequested()

    panelWidth: 460

    function begin(): void { open = true }

    ModalTitle { text: "设置" }

    // ---- 分组：外观 ----
    Text {
        text: "外观"
        color: Theme.panelTextDim
        font.pixelSize: 11
        font.bold: true
        topPadding: 4
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "主题模式"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            spacing: 6
            anchors.verticalCenter: parent.verticalCenter
            Repeater {
                model: [{k: "system", t: "跟随系统"}, {k: "light", t: "浅色"}, {k: "dark", t: "深色"}]
                // Button 才能 Tab 聚焦、空格触发并让读屏念出选中状态，与下方 3D 选项一致
                delegate: Button {
                    id: themeOption
                    required property var modelData
                    objectName: "themeMode_" + modelData.k
                    width: txt.implicitWidth + 20
                    height: 30
                    padding: 0
                    text: modelData.t
                    checkable: true
                    checked: App.themeMode === modelData.k
                    Accessible.name: "主题模式：" + modelData.t
                    onClicked: App.set_theme_mode(modelData.k)
                    contentItem: Text {
                        id: txt
                        text: themeOption.text
                        color: themeOption.checked ? "#ffffff" : Theme.panelText
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 15
                        color: themeOption.checked ? Theme.accent : Theme.panelCard
                        border.width: 1
                        border.color: themeOption.checked ? Theme.accent : Theme.panelBorder
                        Behavior on color { ColorAnimation { duration: 120 } }
                    }
                    FocusRing { radius: 18 }
                }
            }
        }
    }

    Text {
        text: "3D 场景风格"
        color: Theme.panelTextDim
        font.pixelSize: 11
        font.bold: true
        topPadding: 4
    }

    Row {
        objectName: "sceneStyleOptions"
        width: parent.width
        spacing: 8
        Repeater {
            model: [
                { key: "night", label: "夜晚" },
                { key: "day", label: "白天" },
                { key: "system", label: "跟随系统" },
            ]
            delegate: Button {
                required property var modelData
                objectName: "sceneStyle_" + modelData.key
                width: (parent.width - 16) / 3
                height: 34
                text: modelData.label
                checkable: true
                checked: App.sceneStyle === modelData.key
                Accessible.name: "3D 场景风格：" + modelData.label
                onClicked: App.set_scene_style(modelData.key)
                contentItem: Text {
                    text: parent.text
                    color: parent.checked ? "#ffffff" : Theme.panelText
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    color: parent.checked ? Theme.accent : Theme.panelCard
                    radius: 5
                    border.width: parent.activeFocus ? 1 : 0
                    border.color: Theme.accent
                }
            }
        }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "3D 画质"
            color: Theme.panelText
            font.pixelSize: 13
            width: 120
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            spacing: 6
            Repeater {
                model: [
                    { key: "low", label: "低" },
                    { key: "medium", label: "中" },
                    { key: "high", label: "高" },
                ]
                delegate: Button {
                    required property var modelData
                    objectName: "sceneQuality_" + modelData.key
                    width: 58
                    height: 30
                    text: modelData.label
                    checkable: true
                    checked: App.sceneQuality === modelData.key
                    Accessible.name: "3D 画质：" + modelData.label
                    onClicked: App.set_scene_quality(modelData.key)
                    contentItem: Text {
                        text: parent.text
                        color: parent.checked ? "#ffffff" : Theme.panelText
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        color: parent.checked ? Theme.accent : Theme.panelCard
                        radius: 5
                        border.width: parent.activeFocus ? 1 : 0
                        border.color: Theme.accent
                    }
                }
            }
        }
    }

    Button {
        objectName: "edit3DViewButton"
        width: parent.width
        height: 40
        text: "编辑家庭 3D 视图"
        Accessible.name: text
        onClicked: dialog.edit3DViewRequested()
        contentItem: Text {
            text: parent.text
            color: Theme.panelText
            font.pixelSize: 13
            horizontalAlignment: Text.AlignLeft
            verticalAlignment: Text.AlignVCenter
            leftPadding: 12
        }
        background: Rectangle {
            color: parent.down ? Theme.panelCard : "transparent"
            radius: 5
            border.width: 1
            border.color: Theme.panelBorder
        }
    }

    Text {
        text: "3D 视角"
        color: Theme.panelTextDim
        font.pixelSize: 11
        font.bold: true
        topPadding: 4
    }

    Row {
        objectName: "sceneProjectionOptions"
        width: parent.width
        spacing: 8
        Repeater {
            model: [
                { key: "standard", label: "标准" },
                { key: "perspective", label: "透视" },
            ]
            delegate: Button {
                required property var modelData
                objectName: "sceneProjection_" + modelData.key
                width: (parent.width - 8) / 2
                height: 34
                text: modelData.label
                checkable: true
                checked: App.sceneProjection === modelData.key
                Accessible.name: "3D 视角：" + modelData.label
                onClicked: App.set_scene_projection(modelData.key)
                contentItem: Text {
                    text: parent.text
                    color: parent.checked ? "#ffffff" : Theme.panelText
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    color: parent.checked ? Theme.accent : Theme.panelCard
                    radius: 5
                    border.width: parent.activeFocus ? 1 : 0
                    border.color: Theme.accent
                }
            }
        }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "隐藏离线设备"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { label: "隐藏离线设备"; checked: App.hideOffline; onToggled: v => App.set_hide_offline(v) }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "隐藏无功能设备"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { label: "隐藏无功能设备"; checked: App.hideNoFunc; onToggled: v => App.set_hide_no_func(v) }
    }

    // ---- 分组：行为 ----
    Text {
        text: "行为"
        color: Theme.panelTextDim
        font.pixelSize: 11
        font.bold: true
        topPadding: 4
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "桌面组件"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle {
            objectName: "boardEnabledToggle"
            label: "桌面组件"
            checked: BoardController.enabled
            onToggled: value => BoardController.set_enabled(value)
        }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "首页小爱按钮"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle {
            objectName: "voiceFabToggle"
            label: "首页小爱按钮"
            checked: App.voiceFab
            onToggled: value => App.set_voice_fab(value)
        }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "小爱默认音箱"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        ComboBox {
            id: voiceSpeaker
            objectName: "voiceDefaultSpeaker"
            width: Math.min(240, Math.max(0, parent.width - 170))
            height: 34
            model: dialog.voice ? dialog.voice.choices : []
            textRole: "label"
            valueRole: "did"
            currentIndex: dialog.voice
                ? dialog.voice.choices.findIndex(choice => choice.did === dialog.voice.preferredDid) : -1
            enabled: App.loggedIn && count > 1
            Accessible.name: "小爱默认音箱"
            palette.base: Theme.panelBg
            palette.window: Theme.panelBg
            palette.text: Theme.panelText
            palette.buttonText: Theme.panelText
            palette.highlight: Theme.panelBorder
            palette.highlightedText: Theme.panelText
            onActivated: dialog.voice.select_speaker(currentValue)
            background: Rectangle {
                radius: 8
                color: Theme.panelCard
                border.color: voiceSpeaker.activeFocus ? Theme.accent : Theme.panelBorder
                border.width: voiceSpeaker.activeFocus ? 2 : 1
            }
        }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "关闭时最小化到托盘"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { label: "关闭时最小化到托盘"; checked: App.minimizeToTray; onToggled: v => App.set_minimize_to_tray(v) }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "启动时静默（托盘）"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { label: "启动时静默（托盘）"; checked: App.startMinimized; onToggled: v => App.set_start_minimized(v) }
    }

    Row {
        width: parent.width
        spacing: 10
        Text {
            text: "启动时检查更新"
            color: Theme.panelText
            font.pixelSize: 13
            width: 160
            anchors.verticalCenter: parent.verticalCenter
        }
        Toggle { label: "启动时检查更新"; checked: App.checkUpdate; onToggled: v => App.set_check_update(v) }
    }

    // ---- 底部 ----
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
