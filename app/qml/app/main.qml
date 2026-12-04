import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"
import "../icons"
import "../scene"
import "../prototype/data/FloorPlan.js" as Plan
import "../scene/FloorPlanDocument.js" as PlanDocument

ApplicationWindow {
    id: win
    width: 1400
    height: 920
    minimumWidth: 960
    minimumHeight: 630
    // Optional bridge keeps standalone QML/test engines usable without a tray.
    property var windowSession: typeof WindowSession !== "undefined" ? WindowSession : null
    visibility: windowSession ? windowSession.initial_visibility() : Window.Windowed
    title: "米家"
    color: "#5484bb"
    onClosing: function(event) {
        if (windowSession && windowSession.hide_on_close()) {
            event.accepted = false
            return
        }
        if (floorPlanEditorLoader.item && floorPlanEditorLoader.item.hasUnsavedChanges()) {
            event.accepted = false
            requestPlanAction("quit", "")
        } else {
            finishSessionQuit()
        }
    }

    property bool showFloorPlan: true
    property string currentPage: "home"
    property bool sceneVisited: false
    property bool automationVisited: false
    property bool startupAnimationPending: false
    property bool startupAnimationChecked: false
    function tryStartupAnimation(): void {
        if (!visible || !active || startupAnimationChecked) return
        startupAnimationChecked = true
        startupAnimationPending = typeof StartupAnimationEnabled !== "undefined"
            && StartupAnimationEnabled && windowSession
            && typeof windowSession.take_startup_animation === "function"
            ? windowSession.take_startup_animation() : false
    }
    onVisibleChanged: { tryStartupAnimation(); restoreSceneIfNeeded() }
    onActiveChanged: tryStartupAnimation()
    // 最小化/隐藏前的窗口形态：唤回时还原成它，而不是一律 showNormal()
    // 把最大化、全屏的窗口缩回普通尺寸
    property int restoreVisibility: Window.Windowed
    onVisibilityChanged: {
        if (visibility === Window.Windowed || visibility === Window.Maximized
                || visibility === Window.FullScreen)
            restoreVisibility = visibility
        restoreSceneIfNeeded()
    }
    function bringToFront(): void {
        if (visibility === Window.Minimized) {
            if (restoreVisibility === Window.Maximized) showMaximized()
            else if (restoreVisibility === Window.FullScreen) showFullScreen()
            else showNormal()
        } else if (!visible) {
            // 隐藏期间 Qt 保留窗口状态，show() 原样恢复
            show()
        }
        raise()
        requestActivate()
    }
    property bool sceneLoading: false
    property bool sceneLoadingMinimumElapsed: false
    property int sceneFrames: 0
    property real magOverride: 0
    property real camPitchOverride: 0
    property real camYawOverride: 0
    property var sceneCameraState: null
    function restoreSceneIfNeeded(): void {
        if (currentPage === "3d" && showFloorPlan && visible
                && visibility !== Window.Minimized && !sceneVisited) {
            sceneLoading = true
            sceneFrames = 0
            sceneLoadingMinimumElapsed = false
            sceneLoadingMinimum.restart()
            sceneVisited = true
        }
    }
    property bool utilitiesOpen: false
    property string utilityPage: "devices"
    property bool floorPlanEditorOpen: false
    property bool roomDevicesOpen: false
    property bool roomDevicesDetached: false
    property bool regionDevicesAvailable: true
    property string regionTitle: ""
    property int sceneFloorIndex: 0
    // Read-only compatibility name; the controller is the only saved snapshot.
    readonly property var previewPlan: FloorPlanStore.plan
    property var pendingPlanAction: null
    property string selectedPlanRegion: ""
    property string sceneViewId: ""
    readonly property var buildingPlan: FloorPlanStore.plan.floor ? FloorPlanStore.plan : Plan.plan
    readonly property var sceneFloors: PlanDocument.floors(buildingPlan)
    readonly property var currentFloorPlan: sceneFloorIndex === 0 ? buildingPlan
        : ((buildingPlan.upperFloors || [])[sceneFloorIndex - 1] || {plan: buildingPlan}).plan
    readonly property string effectiveSceneStyle: App.effectiveSceneStyle
    readonly property real uiScale: Math.max(0.68, Math.min(width / 1400, height / 920))

    function updateUtilityDeviceGrid(): void {
        const requested = win.utilitiesOpen && win.utilityPage === "devices"
        if (requested) {
            utilityDeviceGridLoader.active = true
            return
        }
        // Views can be incubating delegates while their Loader is removed.
        // Empty the model first so Qt cancels pending delegate creation before
        // destroying the component context.
        if (utilityDeviceGridLoader.item)
            utilityDeviceGridLoader.item.releaseDelegates()
        utilityDeviceGridLoader.active = false
    }
    onUtilitiesOpenChanged: updateUtilityDeviceGrid()
    onUtilityPageChanged: updateUtilityDeviceGrid()

    onCurrentPageChanged: {
        if (currentPage === "automation") automationVisited = true
        if (currentPage === "3d") {
            sceneLoading = showFloorPlan
            sceneFrames = 0
            sceneLoadingMinimumElapsed = false
            sceneLoadingMinimum.restart()
            sceneVisited = true
        }
    }
    Timer {
        id: sceneLoadingMinimum
        interval: 180
        onTriggered: win.sceneLoadingMinimumElapsed = true
    }
    Timer {
        interval: 15000
        running: floorPlanLoader.active && (win.currentPage !== "3d"
            || !win.visible || win.visibility === Window.Minimized)
        onTriggered: {
            const scene = floorPlanLoader.item
            if (scene) win.sceneCameraState = {
                zoom: scene.zoom, yawOffset: scene.yawOffset, spin: scene.spin,
                camPitch: scene.camPitch, camYawBase: scene.camYawBase
            }
            win.sceneVisited = false
        }
    }
    Connections {
        target: win
        function onFrameSwapped() {
            if (win.active && startupLoader.item) startupLoader.item.presentFrame()
            if (win.currentPage === "3d" && win.sceneLoading && floorPlanLoader.status === Loader.Ready) {
                win.sceneFrames++
                if (win.sceneFrames >= 2 && win.sceneLoadingMinimumElapsed) win.sceneLoading = false
            }
        }
    }

    Component.onCompleted: {
        FloorPlanStore.initialize(Plan.plan)
        tryStartupAnimation()
    }

    // The scene owns the full blue canvas and camera framing.
    Loader {
        id: floorPlanLoader
        objectName: "floorPlanLoader"
        anchors.fill: parent
        active: win.showFloorPlan && App.loggedIn && win.sceneVisited
        asynchronous: true
        visible: win.currentPage === "3d"
        source: "../prototype/FloorPlan3D.qml"
        onLoaded: {
            item.showBackground = true
            item.autoRotate = false
            item.showMarkers = false
            if (win.sceneCameraState) {
                for (const key of Object.keys(win.sceneCameraState))
                    item[key] = win.sceneCameraState[key]
                item.syncFrame()
            }
        }
    }
    Binding {
        target: floorPlanLoader.item
        property: "interactive"
        value: win.currentPage === "3d" && !win.floorPlanEditorOpen && !deviceDialog.visible
        when: !!floorPlanLoader.item
    }
    Binding {
        target: floorPlanLoader.item
        property: "magOverride"
        value: win.magOverride
        when: !!floorPlanLoader.item && win.magOverride > 0
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: floorPlanLoader.item
        property: "floorPlan"
        value: win.currentFloorPlan
        when: !!floorPlanLoader.item
    }
    Binding {
        target: floorPlanLoader.item
        property: "selectedRegionId"
        value: win.selectedPlanRegion
        when: !!floorPlanLoader.item
    }
    Connections {
        target: floorPlanLoader.item
        function onRegionSelected(regionId) {
            if (!win.resolvePlanRegion(regionId)) return
            win.roomDevicesOpen = true
            if (win.roomDevicesDetached) {
                detachedDevices.bringToFront()
            }
        }
    }
    // 按当前目录解析户型区域：已绑定的切到对应房间，未绑定或失效的只显示提示，不沿用全屋设备
    function resolvePlanRegion(regionId: string): bool {
        var regions = win.currentFloorPlan.floor.regions || []
        var region = regions.find(item => item.id === regionId)
        if (!region) return false
        win.regionDevicesAvailable = App.select_plan_room(region)
        win.regionTitle = win.regionDevicesAvailable ? "" : (region.name || region.roomType || "房间")
        win.selectedPlanRegion = regionId
        return true
    }
    function clearPlanRegion(): void {
        win.selectedPlanRegion = ""; win.regionTitle = ""; win.regionDevicesAvailable = true
    }
    Connections {
        target: App
        function onCurrentRoomChanged() { win.clearPlanRegion() }
        function onRoomCatalogChanged() {
            // 后台刷新会先清空目录再换上新目录：期间保持当前区域，刷新结束后按新目录重新解析。
            // 以前这里直接清掉，未绑定区域的提示面板会变成全屋设备
            if (!App.devicesRefreshing) win.clearPlanRegion()
        }
        function onDevicesRefreshingChanged() {
            if (App.devicesRefreshing || !win.selectedPlanRegion) return
            if (!win.resolvePlanRegion(win.selectedPlanRegion)) win.clearPlanRegion()
        }
        function onCurrentHomeChanged() {
            win.selectedPlanRegion = ""; win.regionTitle = ""; win.regionDevicesAvailable = true
            win.roomDevicesOpen = false
        }
    }
    onCurrentFloorPlanChanged: { selectedPlanRegion = ""; regionTitle = ""; regionDevicesAvailable = true }
    Connections {
        target: FloorPlanStore
        function onPlanChanged() {
            win.sceneFloorIndex = Math.min(win.sceneFloorIndex, win.sceneFloors.length - 1)
            if (win.sceneViewId !== FloorPlanStore.currentViewId) {
                win.sceneViewId = FloorPlanStore.currentViewId
                win.selectedPlanRegion = ""
                if (floorPlanLoader.item)
                    floorPlanLoader.item.resetView()
            }
        }
    }
    Binding {
        target: floorPlanLoader.item
        property: "sceneStyle"
        value: win.effectiveSceneStyle
        when: !!floorPlanLoader.item
    }
    Binding {
        target: floorPlanLoader.item
        property: "sceneQuality"
        value: App.sceneQuality
        when: !!floorPlanLoader.item
    }
    Binding {
        target: floorPlanLoader.item
        property: "projectionMode"
        value: App.sceneProjection
        when: !!floorPlanLoader.item
    }
    Binding {
        target: floorPlanLoader.item
        property: "camPitch"
        value: win.camPitchOverride
        when: !!floorPlanLoader.item && win.camPitchOverride !== 0
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: floorPlanLoader.item
        property: "camYawBase"
        value: win.camYawOverride
        when: !!floorPlanLoader.item && win.camYawOverride !== 0
        restoreMode: Binding.RestoreBindingOrValue
    }

    Item {
        id: workspace
        anchors.fill: parent
        visible: App.loggedIn && win.currentPage === "3d" && !win.floorPlanEditorOpen

        Rectangle {
            id: roomDevicesDrawer
            objectName: "roomDevicesDrawer"
            anchors.right: parent.right
            anchors.rightMargin: 26 * win.uiScale
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(420 * win.uiScale, parent.width * 0.38)
            height: Math.min(parent.height - 48 * win.uiScale, 760 * win.uiScale)
            color: "#ee315d95"
            radius: 14 * win.uiScale
            visible: win.roomDevicesOpen && !win.roomDevicesDetached && !win.utilitiesOpen
            z: 4
            MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }
            Loader {
                id: roomDevicePanelLoader
                anchors.fill: parent
                anchors.margins: 16 * win.uiScale
                anchors.topMargin: 48 * win.uiScale
                // Keep the panel's QML object graph scoped to the 3D page.  The
                // drawer itself is hidden with the workspace, but leaving the
                // Loader active while navigating home kept the room list and
                // its bindings alive (and retained the previous selection).
                readonly property bool panelRequested: win.currentPage === "3d"
                    && !win.floorPlanEditorOpen && win.roomDevicesOpen && !win.roomDevicesDetached
                active: false
                source: "components/RoomDevicePanel.qml"
                function updatePanel() {
                    if (!panelRequested && item) item.releaseView()
                    active = panelRequested
                }
                onPanelRequestedChanged: updatePanel()
                Component.onCompleted: updatePanel()
                Binding {
                    target: roomDevicePanelLoader.item
                    property: "uiScale"
                    value: win.uiScale
                    when: !!roomDevicePanelLoader.item
                }
                Binding {
                    target: roomDevicePanelLoader.item
                    property: "roomTitle"
                    value: win.regionTitle
                    when: !!roomDevicePanelLoader.item
                }
                Binding {
                    target: roomDevicePanelLoader.item
                    property: "showRoomDevices"
                    value: win.regionDevicesAvailable
                    when: !!roomDevicePanelLoader.item
                }
                Connections {
                    target: roomDevicePanelLoader.item
                    function onRoomFilterSelected() {
                        win.regionTitle = ""; win.regionDevicesAvailable = true; win.selectedPlanRegion = ""
                    }
                }
            }
            QuietAction {
                objectName: "detachDevicesButton"
                anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 12 * win.uiScale
                text: "分出窗口"
                glyph: "export"
                onClicked: {
                    win.roomDevicesDetached = true
                    detachedDevices.bringToFront()
                }
            }
            QuietAction {
                objectName: "closeRoomDevicesButton"
                anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 12 * win.uiScale
                text: "收起"
                glyph: "right"
                onClicked: win.roomDevicesOpen = false
            }
        }

        QuietAction {
            objectName: "toggleRoomDevicesButton"
            anchors.right: parent.right
            anchors.rightMargin: 22 * win.uiScale
            anchors.top: parent.top
            anchors.topMargin: win.height * 0.055
            text: win.roomDevicesDetached ? "设备窗口" : "设备"
            glyph: win.roomDevicesDetached ? "export" : "left"
            visible: (!win.roomDevicesOpen || win.roomDevicesDetached) && !win.utilitiesOpen
            onClicked: {
                if (win.roomDevicesDetached) { detachedDevices.bringToFront() }
                else win.roomDevicesOpen = true
            }
        }

        FamilySelector {
            id: sceneFamilySelector
            objectName: "sceneFamilySelector"
            x: win.width * 0.03
            y: sceneNavigation.y + sceneNavigation.height + 18 * win.uiScale
            uiScale: win.uiScale
        }
        WeatherBadge {
            x: sceneFamilySelector.x
            y: sceneFamilySelector.y + sceneFamilySelector.height + 8 * win.uiScale
            uiScale: win.uiScale
        }

        ComboBox {
            id: sceneFloorChoice
            objectName: "sceneFloorChoice"
            visible: win.sceneFloors.length > 1
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 24 * win.uiScale
            width: 150 * win.uiScale
            implicitHeight: 40 * win.uiScale
            model: win.sceneFloors
            textRole: "name"
            currentIndex: win.sceneFloorIndex
            Accessible.name: "选择 3D 预览楼层"
            contentItem: Text {
                text: sceneFloorChoice.displayText
                color: "#ffffff"; font.pixelSize: 14 * win.uiScale
                verticalAlignment: Text.AlignVCenter
                leftPadding: 12 * win.uiScale
            }
            indicator: Text {
                anchors.right: parent.right; anchors.rightMargin: 12 * win.uiScale
                anchors.verticalCenter: parent.verticalCenter
                text: "⌄"; color: "#d9e8f8"; font.pixelSize: 16 * win.uiScale
            }
            background: Rectangle { color: "#cc315d95"; radius: 10 * win.uiScale; border.color: "#30ffffff" }
            onActivated: {
                win.sceneFloorIndex = index
                if (floorPlanLoader.item) floorPlanLoader.item.resetView()
            }
        }

        Row {
            id: sceneNavigation
            objectName: "sceneNavigation"
            x: win.width * 0.03
            y: win.height * 0.055
            spacing: 10 * win.uiScale
            height: 36 * win.uiScale

            QuietAction {
                objectName: "returnHomeButton"
                glyph: "left"
                text: "米家"
                Accessible.description: "返回设备总览"
                onClicked: win.currentPage = "home"
            }

            QuietAction {
                id: utilitiesEntry
                objectName: "utilitiesEntry"
                glyph: "appstore"
                text: "设备与视图"
                Accessible.description: "设备、场景与视图工具，快捷键 Ctrl+D"
                onClicked: win.toggleUtilities("devices")
            }

            QuietAction {
                objectName: "settingsEntry"
                glyph: "setting"
                text: "设置"
                Accessible.description: "打开设置，快捷键 Ctrl+逗号"
                onClicked: win.showSettings()
            }
        }

        // Secondary controls occupy the canvas only after an explicit request.
        Rectangle {
            id: utilities
            objectName: "utilitiesPanel"
            x: win.width * 0.03
            y: parent.height - height - 74 * win.uiScale
            width: Math.min(win.width * 0.94, 930 * win.uiScale)
            height: win.utilityPage === "view"
                    ? Math.min(parent.height - 150 * win.uiScale,
                               viewTools.implicitHeight + 96 * win.uiScale)
                    : 330 * win.uiScale
            radius: 8 * win.uiScale
            color: "#ee315d95"
            border.width: 1
            border.color: "#30ffffff"
            opacity: win.utilitiesOpen ? 1 : 0
            visible: opacity > 0
            enabled: win.utilitiesOpen
            clip: true
            Behavior on opacity { NumberAnimation { duration: 160 } }
            Behavior on y { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

            MouseArea { anchors.fill: parent; onWheel: wheel => { wheel.accepted = true } }

            Row {
                id: utilityTabs
                x: 18 * win.uiScale
                y: 10 * win.uiScale
                spacing: 18 * win.uiScale

                QuietAction {
                    id: devicesTab
                    text: "设备"
                    opacity: win.utilityPage === "devices" ? 1 : 0.65
                    onClicked: win.utilityPage = "devices"
                }
                QuietAction {
                    text: "场景"
                    opacity: win.utilityPage === "scenes" ? 1 : 0.65
                    onClicked: win.utilityPage = "scenes"
                }
                QuietAction {
                    text: "定时任务"
                    onClicked: win.showSchedules()
                }
                QuietAction {
                    text: "视图"
                    opacity: win.utilityPage === "view" ? 1 : 0.65
                    onClicked: win.utilityPage = "view"
                }
            }

            QuietAction {
                anchors.right: parent.right
                anchors.rightMargin: 12 * win.uiScale
                y: 10 * win.uiScale
                text: "×"
                Accessible.name: "关闭设备与视图面板"
                onClicked: win.utilitiesOpen = false
            }

            Loader {
                id: utilityDeviceGridLoader
                objectName: "utilityDeviceGridLoader"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: utilityTabs.bottom
                anchors.bottom: parent.bottom
                anchors.margins: 18 * win.uiScale
                active: false
                sourceComponent: DeviceGrid { anchors.fill: parent }
                Component.onCompleted: win.updateUtilityDeviceGrid()
            }

            Flickable {
                anchors.fill: parent
                anchors.topMargin: 60 * win.uiScale
                anchors.margins: 18 * win.uiScale
                contentWidth: width
                contentHeight: scenesColumn.implicitHeight
                clip: true
                visible: win.utilityPage === "scenes"
                boundsBehavior: Flickable.StopAtBounds
                SceneButtons { id: scenesColumn }
                ScrollBar.vertical: ScrollBar { }
            }

            Flickable {
                anchors.fill: parent
                anchors.topMargin: 60 * win.uiScale
                anchors.margins: 18 * win.uiScale
                contentWidth: width
                contentHeight: viewTools.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                visible: win.utilityPage === "view"
                ScrollBar.vertical: ScrollBar { }
                Column {
                    id: viewTools
                    width: Math.min(680 * win.uiScale, parent.width - 12 * win.uiScale)
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 12 * win.uiScale
                    FloorPlanViewPanel {
                        width: parent.width
                        uiScale: win.uiScale
                        viewSource: FloorPlanStore
                        onSwitchRequested: viewId => win.requestPlanAction("switch", viewId)
                        onActionRequested: operation => win.requestPlanAction(operation, "")
                    }
                    SceneTools {
                        width: parent.width
                        height: implicitHeight
                        uiScale: win.uiScale
                        scene: floorPlanLoader.item
                        onCloseRequested: win.utilitiesOpen = false
                    }
                }
            }
        }
    }

    DetachedDeviceWindow {
        id: detachedDevices
        visible: win.roomDevicesDetached && App.loggedIn
        roomTitle: win.regionTitle
        showRoomDevices: win.regionDevicesAvailable
        onReattachRequested: {
            win.roomDevicesDetached = false
            win.roomDevicesOpen = true
            win.utilitiesOpen = false
            win.currentPage = "3d"
            win.bringToFront()
        }
        onRoomFilterSelected: { win.regionTitle = ""; win.regionDevicesAvailable = true; win.selectedPlanRegion = "" }
    }

    HomeDashboard {
        id: homeDashboard
        anchors.fill: parent
        uiScale: win.uiScale
        visible: App.loggedIn && win.currentPage === "home"
        onOpenThreeDRequested: win.currentPage = "3d"
        onOpenSettingsRequested: win.showSettings()
        onOpenMyRequested: win.currentPage = "mine"
        onOpenAutomationRequested: win.currentPage = "automation"
    }

    VoiceFab {
        id: voiceFab
        controller: App.voiceCommands
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 24 * win.uiScale
        anchors.bottomMargin: 30 * win.uiScale
        visible: App.loggedIn && win.currentPage === "home" && App.voiceFab
                 && controller.available && win.visible && win.visibility !== Window.Minimized
                 && !homeDashboard.modalActive && !deviceDialog.visible && !settingsDialog.modalActive
                 && !scheduleDialog.modalActive && !renameDialog.modalActive
        Connections {
            target: App
            function onCurrentHomeChanged() { voiceFab.dismiss() }
        }
    }

    Loader {
        anchors.fill: parent
        active: App.loggedIn && win.currentPage === "mine"
        sourceComponent: MyPage {
            onHomeRequested: win.currentPage = "home"
            onSettingsRequested: win.showSettings()
            onSchedulesRequested: win.showSchedules()
            onDesignRequested: win.requestPlanAction("manage", "")
            onAutomationRequested: win.currentPage = "automation"
            onThreeDRequested: win.currentPage = "3d"
        }
    }

    Loader {
        id: automationLoader
        anchors.fill: parent
        active: App.loggedIn && (win.currentPage === "automation" || win.automationVisited)
        visible: App.loggedIn && win.currentPage === "automation"
        sourceComponent: AutomationPage {
            uiScale: win.uiScale
            onBackRequested: win.currentPage = "home"
            onThreeDRequested: win.currentPage = "3d"
            onMyRequested: win.currentPage = "mine"
        }
    }

    Loader {
        id: startupLoader
        parent: Overlay.overlay
        anchors.fill: parent
        z: 2000000
        active: win.startupAnimationPending && win.visible
        sourceComponent: StartupOverlay {
            onFinished: win.startupAnimationPending = false
        }
    }

    SceneLoadingOverlay {
        anchors.fill: parent
        visible: App.loggedIn && win.showFloorPlan && win.currentPage === "3d" && !win.floorPlanEditorOpen
                 && (win.sceneLoading || floorPlanLoader.status === Loader.Error)
        failed: floorPlanLoader.status === Loader.Error
        onBackRequested: win.currentPage = "home"
        onRetryRequested: {
            win.sceneVisited = false
            Qt.callLater(function() { win.sceneVisited = true })
        }
    }

    DeviceControlDialog {
        id: deviceDialog
        onRenameRequested: (did, currentName) => {
            renameDialog.begin(App.rename_info(did))
        }
    }

    Rectangle {
        anchors.fill: parent
        color: "#5484bb"
        visible: !App.loggedIn && App.loginState !== "logged_out"

        ColumnLayout {
            anchors.centerIn: parent
            spacing: 16
            BusyIndicator {
                Layout.alignment: Qt.AlignHCenter
                running: visible
                visible: App.loginState === "checking" || App.loginState === "loading"
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: {
                    switch (App.loginState) {
                    case "checking": return "正在检查登录状态…"
                    case "loading": return "正在获取设备列表…"
                    case "error": return App.status || "加载失败"
                    default: return "未登录"
                    }
                }
                color: "#ffffff"
                font.pixelSize: 15
            }
            Button {
                Layout.alignment: Qt.AlignHCenter
                text: "重试"
                visible: App.loginState === "error"
                onClicked: App.load_devices()
            }
        }
    }

    LoginDialog { id: loginDialog }
    // 放进 Overlay：设备弹窗、对话框的暗层不会再盖住提示
    Toast { id: toast; parent: Overlay.overlay }

    RenameDialog { id: renameDialog }
    ScheduleDialog { id: scheduleDialog }
    SettingsDialog { id: settingsDialog }
    FloorPlanViewDialog {
        id: viewDialog
        viewSource: FloorPlanStore
        onCommitted: {
            win.floorPlanEditorOpen = false
            toast.show(FloorPlanStore.status, "success")
        }
    }
    FloorPlanDraftDialog {
        id: draftDialog
        onSaveRequested: win.resolveDraftAction(true)
        onDiscardRequested: win.resolveDraftAction(false)
        onSaveAsRequested: win.saveDraftAsView()
        onClosed: win.pendingPlanAction = null
    }

    function saveEditorPlan(plan): bool {
        if (!FloorPlanStore.save(plan)) {
            if (floorPlanEditorLoader.item)
                floorPlanEditorLoader.item.showNotice(FloorPlanStore.status)
            return false
        }
        if (floorPlanEditorLoader.item) {
            floorPlanEditorLoader.item.acceptSavedPlan(FloorPlanStore.plan)
            floorPlanEditorLoader.item.showNotice(FloorPlanStore.status)
        }
        return true
    }

    function requestPlanAction(kind, target): void {
        if (floorPlanEditorLoader.item && floorPlanEditorLoader.item.hasUnsavedChanges()) {
            if (kind === "quit" && windowSession)
                windowSession.activate_main()
            pendingPlanAction = {kind: kind, target: target}
            draftDialog.errorText = ""
            draftDialog.open()
            return
        }
        performPlanAction({kind: kind, target: target})
    }

    function resolveDraftAction(saveFirst): void {
        const action = pendingPlanAction
        if (!action)
            return
        if (saveFirst && floorPlanEditorLoader.item
                && !saveEditorPlan(floorPlanEditorLoader.item.exportPlan())) {
            draftDialog.errorText = FloorPlanStore.status
            return
        }
        pendingPlanAction = null
        draftDialog.close()
        performPlanAction(action)
    }

    // A failed save (e.g. the file changed in another window) used to leave
    // only discard: "reload" dropped the draft and Save As copied the saved
    // view. Keep the draft as a new view instead; the pending action is dropped.
    function saveDraftAsView(): void {
        const editor = floorPlanEditorLoader.item
        if (!editor)
            return
        const plan = editor.exportPlan()
        pendingPlanAction = null
        draftDialog.close()
        viewDialog.begin("create", plan)
    }

    function performPlanAction(action): void {
        if (action.kind === "switch") {
            if (FloorPlanStore.selectView(action.target))
                floorPlanEditorOpen = false
            else
                toast.show(FloorPlanStore.status, "error")
        } else if (["create", "rename", "delete"].indexOf(action.kind) >= 0) {
            viewDialog.begin(action.kind)
        } else if (action.kind === "reload") {
            FloorPlanStore.reload()
            floorPlanEditorOpen = false
            toast.show(FloorPlanStore.status, "info")
        } else if (action.kind === "quit") {
            finishSessionQuit()
        } else {
            floorPlanEditorOpen = false
            if (action.kind === "manage") {
                currentPage = "3d"
                utilityPage = "view"
                utilitiesOpen = true
            } else if (action.kind === "home") {
                currentPage = "home"
            } else if (action.kind === "3d") {
                currentPage = "3d"
            } else if (action.kind === "devices") {
                currentPage = "3d"
                toggleUtilities("devices")
            }
        }
    }

    function requestSessionQuit(): void {
        requestPlanAction("quit", "")
    }

    function finishSessionQuit(): void {
        if (windowSession)
            windowSession.finish_quit()
        else
            Qt.quit()
    }

    function toggleUtilities(page): void {
        if (utilitiesOpen && utilityPage === page) {
            utilitiesOpen = false
            utilitiesEntry.forceActiveFocus()
        } else {
            utilityPage = page
            utilitiesOpen = true
            devicesTab.forceActiveFocus()
        }
    }

    // 提示显示在用户看得见、正在操作的窗口：分出的设备窗口在前台（或主窗口
    // 看不见）时显示在那边；两个窗口都看不见（托盘常驻时挂件、托盘里的操作）
    // 时，错误和警告交给系统通知，普通提示不打扰
    function routeToast(message, kind): void {
        const mainShown = win.visible && win.visibility !== Window.Minimized
        const detachedShown = detachedDevices.visible
            && detachedDevices.visibility !== Window.Minimized
        if (detachedShown && (detachedDevices.active || !mainShown)) {
            detachedDevices.showToast(message, kind)
            return
        }
        if (!mainShown && (kind === "error" || kind === "warn")
                && typeof windowSession !== "undefined" && windowSession
                && typeof windowSession.notify === "function"
                && windowSession.notify("米家", message))
            return
        toast.show(message, kind)
    }

    function showSchedules(): void {
        utilitiesOpen = false
        scheduleDialog.begin()
    }

    function showSettings(): void {
        utilitiesOpen = false
        settingsDialog.begin()
    }

    function showSceneViewEditor(): void {
        settingsDialog.close_()
        win.requestPlanAction("manage", "")
    }

    Shortcut {
        sequence: "Ctrl+,"
        enabled: App.loggedIn && !deviceDialog.visible && !homeDashboard.modalActive
        onActivated: win.showSettings()
    }
    Shortcut {
        sequence: "Ctrl+D"
        enabled: App.loggedIn && !deviceDialog.visible && !homeDashboard.modalActive
        onActivated: win.requestPlanAction("devices", "")
    }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: App.loggedIn && !deviceDialog.visible && !homeDashboard.modalActive
        onActivated: win.showSchedules()
    }
    Shortcut {
        sequence: "Ctrl+3"
        enabled: App.loggedIn && !deviceDialog.visible && !homeDashboard.modalActive
        onActivated: win.requestPlanAction("manage", "")
    }
    Shortcut {
        sequence: "Escape"
        enabled: !viewDialog.visible && !draftDialog.visible && !deviceDialog.visible
                 && !homeDashboard.modalActive && !voiceFab.composerOpen
                 && (!floorPlanEditorLoader.item || !floorPlanEditorLoader.item.interactionDialogOpen)
        onActivated: {
            if (settingsDialog.open) settingsDialog.close_()
            else if (scheduleDialog.open) scheduleDialog.close_()
            else if (renameDialog.open) renameDialog.close_()
            else if (win.floorPlanEditorOpen) {
                if (!floorPlanEditorLoader.item || !floorPlanEditorLoader.item.cancelInteraction())
                    win.requestPlanAction("close", "")
            }
            else if (win.utilitiesOpen) {
                win.utilitiesOpen = false
                utilitiesEntry.forceActiveFocus()
            } else if (win.currentPage === "automation") {
                if (automationLoader.item && automationLoader.item.connectingSource)
                    automationLoader.item.cancelConnection()
                else win.currentPage = "home"
            }
            else if (win.currentPage !== "home") win.currentPage = "home"
        }
    }

    Connections {
        target: App
        ignoreUnknownSignals: true
        function onToastRequested(message: string, kind: string): void {
            win.routeToast(message, kind)
        }
        function onDetailOpened(did: string): void {
            // 详情在发起它的窗口里呈现：只有分出设备窗口里点开的留在那边，
            // 首页、3D 面板、挂件和托盘打开的都回主窗口
            if (win.roomDevicesDetached && App.detailOrigin === "detached") {
                deviceDialog.handOff()
                detachedDevices.presentDevice()
                return
            }
            detachedDevices.handOffDetail()
            win.utilitiesOpen = false
            deviceDialog.present()
            win.bringToFront()
        }
        function onDetailClosed(): void { deviceDialog.close() }
        function onCurrentHomeChanged(): void { deviceDialog.close() }
        function onLoginStateChanged(): void { if (!App.loggedIn) deviceDialog.close() }
        function onRenameRequested(did: string): void {
            if (win.roomDevicesDetached) detachedDevices.renameDevice(did)
            else renameDialog.begin(App.rename_info(did))
        }
        function onLoginRequired(): void {
            // 静默启动时窗口还藏在托盘里，二维码必须显示在看得见的地方
            if (typeof windowSession !== "undefined" && windowSession)
                windowSession.activate_main()
            else
                win.bringToFront()
            loginDialog.begin()
        }
    }

    Connections {
        target: settingsDialog
        function onEdit3DViewRequested() { win.showSceneViewEditor() }
    }

    component QuietAction: Button {
        id: action
        property string glyph: ""
        implicitWidth: labelRow.implicitWidth + 16 * win.uiScale
        implicitHeight: 40 * win.uiScale
        padding: 0
        focusPolicy: Qt.StrongFocus
        Accessible.name: text
        contentItem: Row {
            id: labelRow
            spacing: 8 * win.uiScale
            anchors.centerIn: parent
            AppIcon {
                name: action.glyph
                visible: name.length > 0
                width: 19 * win.uiScale
                height: width
                color: "#ffffff"
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: action.text
                color: "#ffffff"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: Math.max(12, 15 * win.uiScale)
                font.weight: Font.Medium
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        background: Rectangle {
            color: action.down ? "#20ffffff" : action.hovered ? "#10ffffff" : "transparent"
            radius: 20 * win.uiScale
            border.width: action.activeFocus ? 1 : 0
            border.color: "#a6ffffff"
            Behavior on color { ColorAnimation { duration: 120 } }
        }
    }

    QuietAction {
        objectName: "floorPlanEditorEntry"
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 24 * win.uiScale
        z: 8
        visible: win.currentPage === "3d" && !win.floorPlanEditorOpen
        glyph: "border-outer"
        text: "2D 户型设计"
        Accessible.name: "打开 2D 户型编辑器"
        onClicked: win.floorPlanEditorOpen = true
    }

    Loader {
        id: floorPlanEditorLoader
        objectName: "floorPlanEditorLoader"
        anchors.fill: parent
        z: 12
        active: win.floorPlanEditorOpen
        source: "../scene/FloorPlanEditor.qml"
        onLoaded: {
            item.escapeShortcutEnabled = false
            item.planValidator = FloorPlanStore
            item.roomBindingSource = App
            item.viewManagementEnabled = true
            item.loadPlan(win.buildingPlan)
            item.switchFloor(win.sceneFloorIndex)
        }
    }

    Connections {
        target: floorPlanEditorLoader.item
        function onSaveRequested(plan) {
            win.saveEditorPlan(plan)
        }
        function onGenerateRequested(plan) {
            var index = floorPlanEditorLoader.item.activeFloor
            if (win.saveEditorPlan(plan)) {
                win.sceneFloorIndex = index
                win.floorPlanEditorOpen = false
            }
        }
        function onCloseRequested() { win.requestPlanAction("close", "") }
        function onManageViewsRequested() { win.requestPlanAction("manage", "") }
    }

    Shortcut {
        sequence: "Ctrl+E"
        enabled: win.currentPage === "3d" && !win.floorPlanEditorOpen
        onActivated: win.floorPlanEditorOpen = true
    }

    Shortcut {
        sequence: "Ctrl+1"
        enabled: App.loggedIn
        onActivated: win.requestPlanAction("home", "")
    }
    Shortcut {
        sequence: "Ctrl+2"
        enabled: App.loggedIn
        onActivated: win.requestPlanAction("3d", "")
    }
}
