import QtQuick
import QtQuick.Controls
import "../app/components"

// One small view over App's existing DeviceVMs. No service or polling here.
// Layout: header → scrollable audio/grid or management list → result message.
ApplicationWindow {
    id: panel
    objectName: "trayQuickWindow"
    visible: false
    title: "米家快捷控制"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    color: "transparent"
    property bool managing: false
    property bool hadActivation: false
    property int maxPanelWidth: 800
    property int maxPanelHeight: 680
    readonly property int effectiveColumns: width >= 480 ? TrayPanel.columns : 1
    readonly property int audioHeight: App.speakerAudio.available ? 164 : 0
    readonly property int voiceHeight: App.voiceCommands.available ? 68 : 0
    width: Math.min(maxPanelWidth, managing || TrayPanel.columns === 2 ? 536 : 352)
    height: Math.min(maxPanelHeight, managing ? 560
                    : Math.min(560, Math.max(230,
                        Math.ceil(TrayPanel.items.length / effectiveColumns) * 84 + 132
                        + audioHeight + voiceHeight)))

    function titleFor(entry) {
        return entry.type === "device" ? (entry.device ? entry.device.name : "不可用设备")
                                       : entry.title
    }
    function subtitleFor(entry) {
        if (entry.type === "scene")
            return entry.available ? entry.subtitle : "场景已不可用，请重新添加"
        if (!entry.device) return "当前账号未找到 · " + entry.id.slice(-6)
        return (entry.device.room || entry.device.home || "设备")
                + (entry.device.online ? (entry.device.metrics ? " · " + entry.device.metrics : "")
                                       : " · 离线")
    }
    readonly property var managementEntries: {
        const saved = TrayPanel.items
        const choices = TrayPanel.catalog
        const keys = saved.map(e => e.type + ":" + e.id)
        const query = search.text.trim().toLowerCase()
        return saved.map(e => ({entry: e, chosen: true}))
            .concat(choices.filter(e => !keys.includes(e.type + ":" + e.id))
                    .map(e => ({entry: e, chosen: false})))
            .filter(e => !query || (titleFor(e.entry) + " " + subtitleFor(e.entry))
                    .toLowerCase().includes(query))
    }

    onClosing: function(event) { event.accepted = false; TrayPanel.hide() }
    onVisibleChanged: {
        // Some Qt platforms retain active=true while a Tool window is hidden.
        // Reopening it may therefore not emit another activeChanged signal.
        hadActivation = visible && active
        if (!visible) {
            dismissTimer.stop()
        }
    }
    onActiveChanged: {
        if (active) {
            hadActivation = true
            dismissTimer.stop()
        } else if (visible && hadActivation) {
            // Let a tray Trigger capture the visible state before dismissing.
            dismissTimer.restart()
        }
    }
    Timer {
        id: dismissTimer
        interval: 80
        onTriggered: if (!panel.active) TrayPanel.hide()
    }
    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (panel.managing) {
                panel.managing = false
                manageButton.forceActiveFocus()
            } else TrayPanel.hide()
        }
    }

    component PanelButton: Button {
        id: control
        implicitWidth: Math.max(32, label.implicitWidth + 20)
        implicitHeight: 34
        leftPadding: 6
        rightPadding: 6
        Accessible.name: text
        contentItem: Text {
            id: label
            text: control.text
            color: control.enabled ? Theme.panelText : Theme.panelTextDim
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 8
            color: control.down ? Theme.panelBorder
                               : control.hovered ? Theme.panelCard : "transparent"
            border.width: control.activeFocus ? 2 : 1
            border.color: control.activeFocus ? Theme.accent : Theme.panelBorder
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: 14
        color: Theme.panelBg
        border.color: Theme.panelBorder
        border.width: 1
    }
    Text {
        x: 16; y: 23
        width: Math.max(0, panel.width - headerActions.width - 46)
        text: panel.managing ? "管理快捷项目" : "快捷控制"
        color: Theme.panelText
        font.pixelSize: 16
        font.weight: Font.DemiBold
        elide: Text.ElideRight
    }
    Row {
        id: headerActions
        anchors.right: parent.right
        anchors.rightMargin: 14
        y: 16
        spacing: 6
        PanelButton {
            objectName: "trayColumns"
            visible: !panel.managing && panel.maxPanelWidth >= 480
            text: TrayPanel.columns === 2 ? "单列" : "双列"
            onClicked: TrayPanel.set_columns(TrayPanel.columns === 2 ? 1 : 2)
        }
        PanelButton {
            id: manageButton
            objectName: "trayManage"
            text: panel.managing ? "完成" : "管理"
            onClicked: {
                panel.managing = !panel.managing
                if (panel.managing) search.forceActiveFocus()
            }
        }
        PanelButton {
            objectName: "trayShowMain"
            text: "主窗口"
            onClicked: TrayPanel.show_main()
        }
    }

    TextField {
        id: search
        objectName: "traySearch"
        x: 16; y: 64
        width: parent.width - 32
        height: 36
        visible: panel.managing && TrayPanel.ready
        placeholderText: "搜索设备、房间或场景"
        Accessible.name: "搜索快捷项目"
        color: Theme.panelText
        placeholderTextColor: Theme.panelTextDim
        background: Rectangle {
            radius: 8
            color: Theme.panelCard
            border.color: search.activeFocus ? Theme.accent : Theme.panelBorder
        }
    }

    GridView {
        id: grid
        objectName: "trayGrid"
        x: 16; y: 64
        width: parent.width - 24
        height: Math.max(0, parent.height - y - 66)
        clip: true
        visible: !panel.managing && TrayPanel.ready
        cellWidth: width / panel.effectiveColumns
        cellHeight: 84
        boundsBehavior: Flickable.StopAtBounds
        model: TrayPanel.items
        header: Item {
            width: grid.width
            height: panel.audioHeight + panel.voiceHeight
            Column {
                anchors.left: parent.left
                anchors.right: parent.right
                spacing: 8
                SpeakerAudioBar {
                    width: parent.width - 8
                    visible: App.speakerAudio.available
                    height: implicitHeight
                    audio: App.speakerAudio
                }
                VoiceCommandInput {
                    controller: App.voiceCommands
                    width: parent.width - 8
                    visible: controller.available && grid.visible && panel.visible
                    onCanceled: TrayPanel.hide()
                }
            }
        }
        footer: Text {
            width: grid.width - 8
            height: TrayPanel.items.length === 0 ? 84 : 0
            visible: height > 0
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
            text: "还没有快捷项目\n点击「管理」添加设备或场景"
            color: Theme.panelTextDim
            font.pixelSize: 13
            lineHeight: 1.5
        }
        ScrollBar.vertical: ScrollBar {}
        delegate: Button {
            id: quick
            required property var modelData
            required property int index
            readonly property var entry: modelData
            readonly property var device: entry.device
            readonly property bool running: {
                const observed = App.scenes
                return entry.type === "scene" && App.scene_running(entry.id)
            }
            objectName: "trayItem_" + entry.type + "_" + entry.id
            width: grid.cellWidth - 8
            height: 76
            padding: 12
            Accessible.name: panel.titleFor(entry) + "，" + panel.subtitleFor(entry)
                             + (entry.type === "device" && device && device.hasPower
                                ? (device.power ? "，已开启" : "，已关闭") : "")
            function execute() {
                if (entry.type === "device") TrayPanel.toggle_device(entry.id)
                else TrayPanel.run_scene(entry.id)
            }
            function open() {
                if (entry.type === "device") TrayPanel.open_device(entry.id)
                else TrayPanel.run_scene(entry.id)
            }
            Keys.onSpacePressed: function(event) {
                if (!event.isAutoRepeat) execute()
                event.accepted = true
            }
            Keys.onReleased: function(event) {
                if (event.key === Qt.Key_Space) event.accepted = true
            }
            Keys.onReturnPressed: function(event) {
                if (!event.isAutoRepeat) open()
                event.accepted = true
            }
            Keys.onEnterPressed: function(event) {
                if (!event.isAutoRepeat) open()
                event.accepted = true
            }
            onClicked: open()
            background: Rectangle {
                radius: 10
                color: quick.down || quick.hovered ? Theme.panelBorder : Theme.panelCard
                border.width: quick.activeFocus ? 2 : 1
                border.color: quick.activeFocus ? Theme.accent : Theme.panelBorder
                Behavior on color { ColorAnimation { duration: 120 } }
            }
            contentItem: Item {
                Column {
                    width: parent.width - action.width - 8
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 5
                    Text {
                        width: parent.width
                        text: panel.titleFor(quick.entry)
                        color: Theme.panelText
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: panel.subtitleFor(quick.entry)
                        color: Theme.panelTextDim
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                }
                PanelButton {
                    id: action
                    objectName: "trayAction_" + quick.entry.type + "_" + quick.entry.id
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 44; height: 36
                    focusPolicy: Qt.NoFocus
                    text: quick.entry.type === "scene" ? (quick.running ? "…" : "运行")
                        : !quick.device || !quick.device.hasPower ? "详情"
                        : quick.device.busy ? "…" : quick.device.power ? "关" : "开"
                    enabled: Boolean(TrayPanel.ready && (quick.entry.type === "scene"
                        ? quick.entry.available && !quick.running
                        : quick.device && (!quick.device.hasPower
                            || (quick.device.online && !quick.device.busy))))
                    Accessible.name: panel.titleFor(quick.entry) + "，" + text
                    onClicked: {
                        if (quick.entry.type === "device" && !quick.device.hasPower) quick.open()
                        else quick.execute()
                    }
                }
            }
        }
    }

    ListView {
        id: manager
        objectName: "trayManagerList"
        x: 16; y: 112
        width: parent.width - 32
        height: Math.max(0, parent.height - y - 66)
        visible: panel.managing && TrayPanel.ready
        clip: true
        spacing: 6
        boundsBehavior: Flickable.StopAtBounds
        model: panel.managementEntries
        ScrollBar.vertical: ScrollBar {}
        property string draggedType: ""
        property string draggedId: ""
        property string dragTargetType: ""
        property string dragTargetId: ""
        property bool dragTargetAfter: false
        property var draggedEntry: null
        property bool dragInProgress: false
        function updateDragTarget() {
            const centerY = dragPreview.mapToItem(
                manager, dragPreview.width / 2, dragPreview.height / 2).y
            for (let index = 0; index < manager.count; index++) {
                const candidate = manager.itemAtIndex(index)
                if (!candidate) continue
                const candidateY = candidate.mapToItem(manager, 0, 0).y
                if (centerY < candidateY || centerY >= candidateY + candidate.height) continue
                dragTargetType = candidate.entry.type
                dragTargetId = candidate.entry.id
                dragTargetAfter = centerY > candidateY + candidate.height / 2
                return
            }
            dragTargetType = ""
            dragTargetId = ""
            dragTargetAfter = false
        }
        function finishDrag(commit) {
            const sourceType = draggedType
            const sourceId = draggedId
            const targetType = dragTargetType
            const targetId = dragTargetId
            const after = dragTargetAfter
            dragInProgress = false
            dragPreview.visible = false
            draggedEntry = null
            draggedType = ""
            draggedId = ""
            dragTargetType = ""
            dragTargetId = ""
            dragTargetAfter = false
            if (commit && targetType)
                TrayPanel.reorder_item(sourceType, sourceId, targetType, targetId, after)
        }

        Item {
            id: dragPreview
            parent: manager.contentItem
            objectName: "trayDragPreview"
            z: 1000
            x: 0
            width: manager.width
            height: 58
            visible: false
            Rectangle {
                anchors.fill: parent
                radius: 8
                color: Theme.panelCard
                border.width: 2
                border.color: Theme.accent
            }
            Column {
                anchors.left: parent.left
                anchors.leftMargin: 14
                anchors.right: parent.right
                anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Text {
                    width: parent.width
                    text: manager.draggedEntry ? panel.titleFor(manager.draggedEntry) : ""
                    color: Theme.panelText
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: manager.draggedEntry ? panel.subtitleFor(manager.draggedEntry) : ""
                    color: Theme.panelTextDim
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
            }
        }

        delegate: Item {
            id: option
            objectName: "trayManage_" + modelData.entry.type + "_" + modelData.entry.id
            required property var modelData
            readonly property var entry: modelData.entry
            width: manager.width
            height: 64
            Rectangle {
                anchors.fill: parent
                radius: 8
                color: manager.dragTargetType === option.entry.type
                        && manager.dragTargetId === option.entry.id
                        ? Theme.panelBorder : Theme.panelCard
                border.width: manager.dragTargetType === option.entry.type
                              && manager.dragTargetId === option.entry.id ? 2 : 0
                border.color: Theme.accent
            }
            Column {
                x: 12
                width: Math.max(0, controls.x - 20)
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Text {
                    width: parent.width
                    text: panel.titleFor(option.entry)
                    color: Theme.panelText
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: (option.modelData.chosen ? "已添加 · " : "")
                          + panel.subtitleFor(option.entry)
                    color: Theme.panelTextDim
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
            }
            Row {
                id: controls
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Item {
                    objectName: "trayDragHandle_" + option.entry.type + "_" + option.entry.id
                    visible: option.modelData.chosen
                    width: visible ? 26 : 0
                    height: 34
                    Accessible.role: Accessible.Button
                    Accessible.name: "拖动排序 " + panel.titleFor(option.entry)
                    Text {
                        anchors.centerIn: parent
                        text: "⋮⋮"
                        color: Theme.panelTextDim
                        font.pixelSize: 16
                    }
                    MouseArea {
                        id: reorderMouse
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton
                        hoverEnabled: true
                        preventStealing: true
                        cursorShape: Qt.SizeVerCursor
                        property real pressY: 0
                        onPressed: function(mouse) {
                            pressY = mouse.y
                            manager.draggedType = option.entry.type
                            manager.draggedId = option.entry.id
                            manager.draggedEntry = option.entry
                            manager.dragTargetType = ""
                            manager.dragTargetId = ""
                            manager.dragTargetAfter = false
                        }
                        onPositionChanged: function(mouse) {
                            if (!pressed) return
                            if (!manager.dragInProgress && Math.abs(mouse.y - pressY) >= 8) {
                                manager.dragInProgress = true
                                dragPreview.y = option.y
                                dragPreview.visible = true
                            }
                            if (manager.dragInProgress) {
                                dragPreview.y = option.y + mouse.y - pressY
                                manager.updateDragTarget()
                            }
                        }
                        onReleased: manager.finishDrag(manager.dragInProgress)
                        onCanceled: manager.finishDrag(false)
                    }
                }
                PanelButton {
                    visible: option.modelData.chosen
                    text: "↑"
                    Accessible.name: "上移 " + panel.titleFor(option.entry)
                    onClicked: TrayPanel.move_item(option.entry.type, option.entry.id, -1)
                }
                PanelButton {
                    visible: option.modelData.chosen
                    text: "↓"
                    Accessible.name: "下移 " + panel.titleFor(option.entry)
                    onClicked: TrayPanel.move_item(option.entry.type, option.entry.id, 1)
                }
                PanelButton {
                    objectName: "traySelect_" + option.entry.type + "_" + option.entry.id
                    text: option.modelData.chosen ? "移除" : "添加"
                    Accessible.name: text + " " + panel.titleFor(option.entry)
                    onClicked: TrayPanel.set_selected(option.entry.type, option.entry.id,
                                                     !option.modelData.chosen)
                }
            }
        }
    }

    Text {
        anchors.centerIn: parent
        width: parent.width - 48
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        visible: !TrayPanel.ready
        text: "请先在主窗口登录并加载设备"
        color: Theme.panelTextDim
        font.pixelSize: 13
        lineHeight: 1.5
    }
    Text {
        objectName: "trayMessage"
        x: 16
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 12
        width: parent.width - 32
        height: 42
        verticalAlignment: Text.AlignVCenter
        text: TrayPanel.message || (panel.managing ? "选择即时保存；上移/下移可调整设备与场景的混排顺序"
                                                 : "空格控制 · 回车打开详情 · Esc 收起")
        color: Theme.panelTextDim
        font.pixelSize: 11
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        elide: Text.ElideRight
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
}
