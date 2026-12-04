import QtQuick
import QtQuick.Controls
import "../scene"
import "data/FloorPlan.js" as Plan

Window {
    id: win
    width: 1400
    height: 920
    minimumWidth: 840
    minimumHeight: 552
    visible: true
    title: "米家 · 3D 户型"
    color: "#5484bb"

    readonly property real uiScale: Math.max(0.6, Math.min(width / 1400, height / 920))
    property bool toolsOpen: false
    property bool showDiagnostics: false
    property real fps: 0
    property int frames: 0
    property double lastSample: 0
    property real magOverride: 0
    property real camPitchOverride: 0
    property real camYawOverride: 0
    property bool editorOpen: false
    property string editorMode: "structure"
    property int sceneFloorIndex: 0
    readonly property var buildingPlan: FloorPlanStore.plan.floor ? FloorPlanStore.plan : Plan.plan
    readonly property var currentFloorPlan: sceneFloorIndex === 0 ? buildingPlan
        : ((buildingPlan.upperFloors || [])[sceneFloorIndex - 1] || {plan: buildingPlan}).plan
    property alias autoRotate: floorPlan.autoRotate
    property alias zoomLevel: floorPlan.zoom

    Component.onCompleted: FloorPlanStore.initialize(Plan.plan)

    FloorPlan3D {
        id: floorPlan
        anchors.fill: parent
        floorPlan: win.currentFloorPlan
        autoRotate: false
        showBackground: true
        showMarkers: false
        interactive: !win.editorOpen
        magOverride: win.magOverride > 0 ? win.magOverride : 0
    }
    ComboBox {
        objectName: "sceneFloorChoice"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 24 * win.uiScale
        visible: !win.editorOpen && (win.buildingPlan.upperFloors || []).length > 0
        model: [{name: "一楼"}].concat(win.buildingPlan.upperFloors || [])
        textRole: "name"
        currentIndex: win.sceneFloorIndex
        onActivated: { win.sceneFloorIndex = index; floorPlan.resetView() }
    }
    Binding {
        target: floorPlan
        property: "camPitch"
        value: win.camPitchOverride
        when: win.camPitchOverride !== 0
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: floorPlan
        property: "camYawBase"
        value: win.camYawOverride
        when: win.camYawOverride !== 0
        restoreMode: Binding.RestoreBindingOrValue
    }

    // Reference measurements belong to this standalone visual demo only.
    HomeHeader {
        objectName: "homeHeader"
        x: win.width * 0.03
        y: win.height * 0.055
        uiScale: win.uiScale
        homeName: "家"
        sunny: true
        outdoorTemperature: "7°"
        temperature: "27.5"
        humidity: "50%"
        airQuality: "优"
    }

    Button {
        id: settingsEntry
        objectName: "settingsEntry"
        x: win.width * 0.03
        y: win.height * 0.942 - height / 2
        implicitWidth: footerRow.implicitWidth
        implicitHeight: 40 * win.uiScale
        padding: 0
        focusPolicy: Qt.StrongFocus
        Accessible.name: "设置"
        Accessible.description: "打开视图设置，快捷键 Ctrl+逗号"
        onClicked: win.toggleTools()
        contentItem: Row {
            id: footerRow
            anchors.centerIn: parent
            spacing: 9 * win.uiScale
            Canvas {
                width: 23 * win.uiScale
                height: 26 * win.uiScale
                anchors.verticalCenter: parent.verticalCenter
                onPaint: {
                    const ctx = getContext("2d")
                    ctx.reset()
                    ctx.scale(width / 24, height / 26)
                    ctx.fillStyle = "#70d4e0ef"
                    ctx.beginPath()
                    for (let i = 0; i < 6; ++i) {
                        const angle = Math.PI * (i / 3 - 0.5)
                        const x = 12 + Math.cos(angle) * 12
                        const y = 13 + Math.sin(angle) * 12
                        if (i === 0) ctx.moveTo(x, y)
                        else ctx.lineTo(x, y)
                    }
                    ctx.closePath()
                    ctx.fill()
                    ctx.globalCompositeOperation = "destination-out"
                    ctx.beginPath()
                    ctx.arc(12, 13, 4.1, 0, 2 * Math.PI)
                    ctx.fill()
                }
            }
            Text {
                text: "设置"
                color: "#70d4e0ef"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: 20 * win.uiScale
                font.weight: Font.Medium
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        background: Rectangle {
            radius: 4
            color: settingsEntry.hovered ? "#12ffffff" : "transparent"
            border.width: settingsEntry.activeFocus ? 1 : 0
            border.color: "#a6ffffff"
            Behavior on color { ColorAnimation { duration: 120 } }
        }
    }

    SceneTools {
        id: tools
        objectName: "sceneTools"
        x: win.width * 0.03
        y: settingsEntry.y - height - (win.toolsOpen ? 18 : 6) * win.uiScale
        width: implicitWidth
        height: implicitHeight
        uiScale: win.uiScale
        scene: floorPlan
        visible: opacity > 0
        enabled: win.toolsOpen
        opacity: win.toolsOpen ? 1 : 0
        onCloseRequested: {
            win.toolsOpen = false
            settingsEntry.forceActiveFocus()
        }
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on y { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    }

    function toggleTools(): void {
        toolsOpen = !toolsOpen
        if (toolsOpen) tools.forceActiveFocus()
        else settingsEntry.forceActiveFocus()
    }

    Shortcut { sequence: "Ctrl+,"; onActivated: win.toggleTools() }
    Shortcut {
        sequence: "Escape"
        enabled: win.toolsOpen && !win.editorOpen
        onActivated: {
            win.toolsOpen = false
            settingsEntry.forceActiveFocus()
        }
    }
    Shortcut {
        sequence: "Ctrl+E"
        enabled: !win.editorOpen
        onActivated: win.editorOpen = true
    }
    Shortcut { sequence: "F3"; onActivated: win.showDiagnostics = !win.showDiagnostics }

    FrameAnimation {
        running: win.showDiagnostics
        onTriggered: win.frames++
    }
    Timer {
        interval: 500
        running: win.showDiagnostics
        repeat: true
        onTriggered: {
            const now = Date.now()
            if (win.lastSample > 0) {
                const dt = (now - win.lastSample) / 1000
                if (dt > 0) win.fps = win.frames / dt
            }
            win.frames = 0
            win.lastSample = now
        }
    }
    Text {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 24 * win.uiScale
        visible: win.showDiagnostics
        text: win.fps.toFixed(0) + " FPS"
        color: "#bfffffff"
        font.pixelSize: 13 * win.uiScale
        font.family: "Consolas"
    }

    Button {
        objectName: "floorPlanEditorEntry"
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 24 * win.uiScale
        z: 4
        visible: !win.editorOpen
        text: "平面设计"
        Accessible.name: "打开 2D 户型编辑器"
        onClicked: win.editorOpen = true
    }

    Loader {
        id: floorPlanEditorLoader
        objectName: "floorPlanEditorLoader"
        anchors.fill: parent
        z: 8
        active: win.editorOpen
        source: "../scene/FloorPlanEditor.qml"
        onLoaded: {
            item.planValidator = FloorPlanStore
            item.loadPlan(win.buildingPlan)
            item.switchFloor(win.sceneFloorIndex)
            item.editorMode = win.editorMode
        }
    }

    Connections {
        target: floorPlanEditorLoader.item
        function onSaveRequested(plan) {
            if (FloorPlanStore.save(plan)) {
                if (floorPlanEditorLoader.item) {
                    floorPlanEditorLoader.item.acceptSavedPlan(FloorPlanStore.plan)
                    floorPlanEditorLoader.item.showNotice(FloorPlanStore.status)
                }
            } else if (floorPlanEditorLoader.item) {
                floorPlanEditorLoader.item.showNotice(FloorPlanStore.status)
            }
        }
        function onGenerateRequested(plan) {
            var index = floorPlanEditorLoader.item.activeFloor
            if (FloorPlanStore.save(plan)) {
                win.sceneFloorIndex = index
                win.editorOpen = false
            } else if (floorPlanEditorLoader.item) {
                floorPlanEditorLoader.item.showNotice(FloorPlanStore.status)
            }
        }
        function onCloseRequested() { win.closeEditor() }
    }

    // This editor writes the same floor_plan.json as the app; leaving used to
    // drop an unsaved draft without asking.
    function closeEditor(): void {
        const editor = floorPlanEditorLoader.item
        if (editor && editor.hasUnsavedChanges()) {
            leaveDialog.errorText = ""
            leaveDialog.open()
            return
        }
        win.editorOpen = false
    }

    Dialog {
        id: leaveDialog
        objectName: "prototypeLeaveDialog"
        property string errorText: ""
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        closePolicy: Popup.CloseOnEscape
        title: "户型还有未保存的更改"
        onOpened: leaveCancel.forceActiveFocus()
        contentItem: Column {
            spacing: 12
            Label {
                width: 360
                text: "保存后退出，或放弃这次编辑。取消会保留当前草稿。"
                wrapMode: Text.Wrap
            }
            Label {
                width: 360
                visible: !!leaveDialog.errorText
                text: leaveDialog.errorText
                color: "#c44747"
                wrapMode: Text.Wrap
                Accessible.role: Accessible.AlertMessage
            }
            Row {
                spacing: 8
                Button {
                    objectName: "prototypeDiscardDraftButton"
                    text: "放弃更改"
                    onClicked: { leaveDialog.close(); win.editorOpen = false }
                }
                Button {
                    id: leaveCancel
                    objectName: "prototypeCancelLeaveButton"
                    text: "取消"
                    onClicked: leaveDialog.close()
                }
                Button {
                    objectName: "prototypeSaveDraftButton"
                    text: "保存并退出"
                    onClicked: {
                        const editor = floorPlanEditorLoader.item
                        if (editor && !FloorPlanStore.save(editor.exportPlan())) {
                            leaveDialog.errorText = FloorPlanStore.status
                            return
                        }
                        leaveDialog.close()
                        win.editorOpen = false
                    }
                }
            }
        }
    }
}
