import QtQuick
import QtQuick.Controls

ModalSurface {
    id: dialog
    objectName: "deviceControlDialog"
    property var vm: Detail
    signal renameRequested(string did, string currentName)
    x: (parent.width - width) / 2
    y: (parent.height - height) / 2
    width: Math.max(280, Math.min(vm.isClimate ? 960 : vm.isLight ? 620 : 900, parent.width - 48))
    height: Math.max(260, Math.min(760, parent.height - 48, contentHost.implicitHeight))
    padding: 0
    cornerRadius: vm.isLight ? 32 : 22
    clip: true
    closePolicy: Popup.CloseOnEscape

    function present() { open() }
    // 详情改由另一个窗口呈现：只收起本窗口的弹层，不关闭共享的详情 VM
    property bool handingOff: false
    function handOff() {
        if (!visible)
            return
        handingOff = true
        close()
    }
    onClosed: {
        if (!handingOff && vm.did.length)
            vm.close()
        handingOff = false
    }
    Connections {
        target: dialog.vm
        function onPropsChanged() { if (!dialog.vm.did.length) dialog.close() }
    }
    Timer {
        interval: 30000
        running: dialog.visible && dialog.vm.did.length > 0
        repeat: true
        onTriggered: dialog.vm.refresh()
    }
    // Device details are relatively expensive (and can contain a large
    // property tree).  A dialog instance exists for both the main and
    // detached windows, so constructing the page eagerly doubled that cost
    // even while both popups were closed.  Keep a stable content host for
    // Popup sizing, and create the actual page only after the popup opens.
    contentItem: Item {
        id: contentHost
        implicitHeight: pageLoader.item ? pageLoader.item.implicitHeight : 260
        implicitWidth: pageLoader.item ? pageLoader.item.implicitWidth : 280
        Loader {
            id: pageLoader
            anchors.fill: parent
            active: dialog.visible
            sourceComponent: DeviceControlPage {
                vm: dialog.vm
                surfaceRadius: dialog.cornerRadius
                onBackRequested: dialog.close()
                onRenameRequested: (did, currentName) => dialog.renameRequested(did, currentName)
            }
        }
    }
}
