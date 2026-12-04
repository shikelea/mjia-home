import QtQuick
import QtQuick.Controls
import QtQuick.Window

Window {
    id: deviceWindow
    objectName: "detachedDeviceWindow"
    width: 460; height: 800
    minimumWidth: 360; minimumHeight: 500
    flags: Qt.Window
    transientParent: null
    color: "#315d95"
    title: (typeof App.currentHomeName !== "undefined" ? App.currentHomeName : "我的家") + " · 设备"
    property string roomTitle: ""
    property bool showRoomDevices: true
    property bool detailPresented: false
    // 窗口内的卡片据此把详情留在本窗口呈现（见 DeviceCard 的 open_device_from）
    readonly property string detailHost: "detached"
    onVisibleChanged: {
        if (!visible && panelLoader.item) panelLoader.item.releaseView()
        if (!visible) { renameDialog.close_(); detailDialog.close() }
        panelLoader.active = visible
    }
    signal reattachRequested()
    signal roomFilterSelected()
    function renameDevice(did) {
        renameDialog.begin(App.rename_info(did))
    }
    function reattach() {
        reattachRequested()
        if (detailPresented) Detail.close()
        detailPresented = false
    }
    onClosing: reattach()
    function presentDevice() {
        detailPresented = true
        detailDialog.present()
        bringToFront()
    }
    // 主窗口接手了详情：收起本窗口的弹层，共享的详情 VM 保持打开
    function handOffDetail() {
        if (!detailPresented)
            return
        detailPresented = false
        detailDialog.handOff()
    }
    // 同主窗口：唤回时还原最小化前的形态，不把最大化的窗口缩回普通尺寸
    property int restoreVisibility: Window.Windowed
    onVisibilityChanged: {
        if (visibility === Window.Windowed || visibility === Window.Maximized
                || visibility === Window.FullScreen)
            restoreVisibility = visibility
    }
    function bringToFront() {
        if (visibility === Window.Minimized) {
            if (restoreVisibility === Window.Maximized) showMaximized()
            else if (restoreVisibility === Window.FullScreen) showFullScreen()
            else showNormal()
        } else if (!visible) {
            show()
        }
        raise()
        requestActivate()
    }
    Connections {
        target: App
        ignoreUnknownSignals: true
        function onCurrentHomeChanged() {
            renameDialog.close_()
            detailDialog.close()
            deviceWindow.detailPresented = false
        }
    }
    Row {
        id: header
        x: 16; y: 12; height: 40; spacing: 12
        Button {
            objectName: "reattachDevicesButton"
            text: "合回主窗口"
            onClicked: deviceWindow.reattach()
        }
        Text { text: "独立设备窗口"; color: "#deebfa"; height: 36; verticalAlignment: Text.AlignVCenter; font.pixelSize: 12 }
    }
    Loader {
        id: panelLoader
        objectName: "detachedRoomDevicePanelLoader"
        anchors.fill: parent
        anchors.topMargin: header.y + header.height + 8
        anchors.margins: 16
        // Keep the list (and its scroll position) while displaying details.
        // Only the visible window owns cards; reattachment releases them.
        active: false
        asynchronous: true
        source: "RoomDevicePanel.qml"
    }
    Binding {
        target: panelLoader.item
        property: "roomTitle"
        value: deviceWindow.roomTitle
        when: !!panelLoader.item
    }
    Binding {
        target: panelLoader.item
        property: "showRoomDevices"
        value: deviceWindow.showRoomDevices
        when: !!panelLoader.item
    }
    Connections {
        target: panelLoader.item
        function onRoomFilterSelected() { deviceWindow.roomFilterSelected() }
    }
    BusyIndicator {
        anchors.centerIn: parent
        running: panelLoader.status === Loader.Loading && !deviceWindow.detailPresented
        visible: running
    }
    DeviceControlDialog {
        id: detailDialog
        objectName: "detachedDeviceControlDialog"
        onClosed: deviceWindow.detailPresented = false
        onRenameRequested: (did, currentName) => deviceWindow.renameDevice(did)
    }
    RenameDialog { id: renameDialog; objectName: "detachedRenameDialog" }
    Toast { id: detachedToast; objectName: "detachedToast"; parent: Overlay.overlay; bottomOffset: 28 }
    function showToast(message, kind) { detachedToast.show(message, kind) }
}
