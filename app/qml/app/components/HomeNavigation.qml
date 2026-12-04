import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../icons"

Item {
    id: navigation
    property real uiScale: 1
    readonly property var devices: App.devices || []
    property string mode: "list"
    property string editingKey: ""
    readonly property bool modalActive: menu.visible || editDialog.visible

    function countDevices(key) {
        return key ? devices.filter(device => device.roomKey === key).length : devices.length
    }
    function openMenu(anchor) {
        const point = anchor.mapToItem(menu.parent, anchor.width, anchor.height + 6)
        menu.x = Math.max(12, Math.min(menu.parent.width-menu.width-12, point.x-menu.width))
        menu.y = Math.max(12, Math.min(menu.parent.height-menu.height-12, point.y))
        menu.open()
    }
    function refreshDraft() {
        const hidden = App.navigationPreferences.hidden || []
        roomDraft.clear()
        for (const key of App.rooms)
            roomDraft.append({roomKey: key, label: App.room_label(key), excluded: hidden.indexOf(key) >= 0})
    }
    function openEditor() {
        menu.close(); mode = "list"; refreshDraft(); editDialog.open()
    }
    function moveRoom(from, to) {
        if (from >= 0 && to >= 0 && from < roomDraft.count && to < roomDraft.count && from !== to)
            roomDraft.move(from, to, 1)
    }
    function saveOrder() {
        const order = [], hidden = []
        for (let i = 0; i < roomDraft.count; ++i) {
            const row = roomDraft.get(i)
            order.push(row.roomKey)
            if (row.excluded) hidden.push(row.roomKey)
        }
        if (App.save_navigation(order, hidden)) { mode = "list"; refreshDraft() }
    }
    function editName(key) {
        editingKey = key
        roomName.text = key ? App.room_label(key) : ""
        mode = key ? "rename" : "add"
        roomName.forceActiveFocus()
    }
    function saveName() {
        if (App.name_navigation_room(roomName.text, editingKey)) {
            mode = "list"; refreshDraft()
        }
    }

    Connections {
        target: App
        function onCurrentHomeChanged() { menu.close(); editDialog.close() }
        function onLoginStateChanged() {
            if (!App.loggedIn) { menu.close(); editDialog.close() }
        }
        function onRoomsChanged() {
            if (editDialog.visible && navigation.mode === "list") navigation.refreshDraft()
        }
    }

    Popup {
        id: menu
        objectName: "homeRoomNavigationMenu"
        parent: Overlay.overlay
        width: Math.min(320 * navigation.uiScale, parent.width-24)
        height: Math.min((App.navigationRooms.length+1)*48+126, parent.height-64)
        padding: 16
        modal: true
        focus: true
        Overlay.modal: Rectangle { color: "#550e253e" }
        background: Rectangle { color: "#ffffff"; radius: 20 }
        ColumnLayout {
            anchors.fill: parent
            spacing: 2
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: [""].concat(App.navigationRooms)
                ScrollBar.vertical: ScrollBar { }
                delegate: Button {
                    id: choice
                    required property string modelData
                    required property int index
                    objectName: "homeNavigationRoom_" + index
                    width: ListView.view.width
                    height: 48
                    padding: 12
                    Accessible.name: App.room_label(modelData) + "，" + navigation.countDevices(modelData) + " 个设备"
                    background: Rectangle { radius: 9; color: choice.hovered ? "#edf5fb" : "transparent" }
                    contentItem: RowLayout {
                        Text { Layout.fillWidth: true; text: App.room_label(choice.modelData); elide: Text.ElideRight; color: App.currentRoom === choice.modelData ? "#168a73" : "#263441"; font.pixelSize: 17; font.bold: App.currentRoom === choice.modelData }
                        Text { text: navigation.countDevices(choice.modelData); color: "#929ba5"; font.pixelSize: 14 }
                    }
                    onClicked: { App.select_room(modelData); menu.close() }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: "#edf0f3" }
            MenuAction { objectName: "homeNavigationEditButton"; text: "导航编辑"; symbol: "setting"; onClicked: navigation.openEditor() }
            MenuAction { objectName: "homeAllDevicesButton"; text: "全部设备"; symbol: "search"; onClicked: { App.select_room(""); menu.close() } }
        }
    }

    ListModel { id: roomDraft }
    Popup {
        id: editDialog
        objectName: "homeNavigationEditor"
        parent: Overlay.overlay
        x: (parent.width-width)/2
        y: (parent.height-height)/2
        width: Math.min(680, parent.width-48)
        height: Math.min(720, parent.height-48)
        padding: 24
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { radius: 22; color: "#f5f7fa"; border.color: "#e2e7ee" }
        ColumnLayout {
            anchors.fill: parent
            spacing: 16
            RowLayout {
                Layout.fillWidth: true
                Button {
                    objectName: "navigationBackButton"
                    Layout.preferredWidth: navigation.mode === "list" ? 104 : 80
                    text: navigation.mode === "sort" ? "取消" : "‹ 返回"
                    flat: true
                    font.pixelSize: 14
                    onClicked: {
                        if (navigation.mode === "list") editDialog.close()
                        else { navigation.mode = "list"; navigation.refreshDraft() }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: navigation.mode === "sort" ? "导航排序" : navigation.mode === "add" ? "添加房间（本地）" : navigation.mode === "rename" ? "修改导航名称" : "导航编辑"
                    color: "#273546"; font.pixelSize: 22; font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                }
                AppIconButton {
                    objectName: "navigationSortButton"
                    Layout.preferredWidth: 48
                    visible: navigation.mode === "list"
                    text: "调整房间导航顺序"; iconName: "edit"; iconColor: "#607184"; enabled: App.navigationEditable
                    onClicked: { navigation.refreshDraft(); navigation.mode = "sort" }
                }
                AppIconButton {
                    objectName: "navigationAddButton"
                    Layout.preferredWidth: 48
                    visible: navigation.mode === "list"
                    text: "添加本地房间"; iconName: "plus"; iconColor: "#607184"; enabled: App.navigationEditable
                    onClicked: navigation.editName("")
                }
                Button {
                    objectName: "navigationSaveButton"
                    Layout.preferredWidth: 80
                    visible: navigation.mode !== "list"
                    text: "确定"; flat: true; font.pixelSize: 14
                    enabled: App.navigationEditable && (navigation.mode === "sort" || roomName.text.trim().length > 0)
                    onClicked: navigation.mode === "sort" ? navigation.saveOrder() : navigation.saveName()
                }
            }
            Text {
                Layout.fillWidth: true
                text: !App.navigationEditable ? "同步家庭信息后可编辑导航。" : navigation.mode === "sort"
                      ? "拖动左侧手柄排序，点减号移出导航，点加号恢复。全屋固定在首位。"
                      : "仅保存在此电脑，不修改米家云端房间或设备归属。"
                wrapMode: Text.WordWrap; color: "#788593"; font.pixelSize: 12
            }
            ColumnLayout {
                visible: navigation.mode === "add" || navigation.mode === "rename"
                Layout.fillWidth: true
                spacing: 20
                TextField {
                    id: roomName
                    objectName: "navigationRoomNameInput"
                    Layout.fillWidth: true
                    placeholderText: "请输入房间名称"
                    maximumLength: 30
                    selectByMouse: true
                    onAccepted: if (text.trim().length) navigation.saveName()
                }
                Text { text: "推荐房间名"; color: "#85909e"; font.pixelSize: 13 }
                Flow {
                    Layout.fillWidth: true
                    spacing: 10
                    Repeater {
                        model: ["客厅", "卧室", "主卧", "厨房", "餐厅", "卫生间", "儿童房", "办公室"]
                        Button {
                            required property string modelData
                            text: modelData
                            onClicked: roomName.text = modelData
                        }
                    }
                }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: navigation.mode === "add" ? "本地房间初始没有设备，不会自动绑定米家设备。云端房间请在手机米家中创建后同步。" : "这里只修改导航显示名称，米家云端房间名称保持原样。"; color: "#85909e"; font.pixelSize: 12 }
            }
            Rectangle {
                visible: navigation.mode === "list" || navigation.mode === "sort"
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 14; color: "white"
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 14
                    spacing: 0
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 54
                        Text { Layout.fillWidth: true; text: "全屋"; font.pixelSize: 16; color: "#273546" }
                        Text { text: navigation.mode === "sort" ? "固定" : navigation.devices.length + " 个设备"; color: "#96a0ab"; font.pixelSize: 13 }
                    }
                    ListView {
                        id: sortingList
                        objectName: "navigationRoomList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: roomDraft
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar { }
                        delegate: Item {
                            id: roomRow
                            required property int index
                            required property string roomKey
                            required property string label
                            required property bool excluded
                            width: ListView.view.width; height: 58
                            Rectangle { width: parent.width; height: 1; color: "#f0f2f5" }
                            RowLayout {
                                anchors.fill: parent
                                spacing: 12
                                Item {
                                    id: dragHandle
                                    objectName: "navigationDrag_" + roomRow.index
                                    visible: navigation.mode === "sort"
                                    Layout.preferredWidth: 48
                                    Layout.fillHeight: true
                                    activeFocusOnTab: true
                                    Accessible.role: Accessible.Button
                                    Accessible.name: "拖动排序：" + roomRow.label
                                    Keys.onUpPressed: navigation.moveRoom(roomRow.index, roomRow.index-1)
                                    Keys.onDownPressed: navigation.moveRoom(roomRow.index, roomRow.index+1)
                                    AppIcon { anchors.centerIn: parent; name: "drag"; width: 20; height: 20; color: dragHandle.activeFocus ? "#168a73" : "#788593" }
                                    MouseArea {
                                        objectName: "navigationDragInput_" + roomRow.index
                                        anchors.fill: parent
                                        preventStealing: true
                                        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                        function reorderAt(x, y) {
                                            const point = mapToItem(sortingList.contentItem, x, y)
                                            navigation.moveRoom(roomRow.index, Math.max(0, Math.min(roomDraft.count-1, Math.floor(point.y/58))))
                                        }
                                        onPressed: dragHandle.forceActiveFocus()
                                        onPositionChanged: mouse => {
                                            if (pressed) reorderAt(mouse.x, mouse.y)
                                        }
                                        // Qt may coalesce the final move before the next
                                        // frame. Always commit the actual release point.
                                        onReleased: mouse => reorderAt(mouse.x, mouse.y)
                                    }
                                }
                                Text { Layout.fillWidth: true; text: roomRow.label; elide: Text.ElideRight; color: roomRow.excluded ? "#9aa3ad" : "#273546"; font.pixelSize: 16 }
                                Text { text: roomRow.excluded ? "已移出导航" : navigation.countDevices(roomRow.roomKey) + " 个设备"; color: "#96a0ab"; font.pixelSize: 12 }
                                Button {
                                    objectName: "navigationRoomAction_" + roomRow.index
                                    text: navigation.mode === "sort" ? (roomRow.excluded ? "＋" : "−") : "›"
                                    flat: true; enabled: App.navigationEditable
                                    font.pixelSize: 22
                                    Accessible.name: navigation.mode === "sort" ? (roomRow.excluded ? "恢复导航：" : "移出导航：") + roomRow.label : "编辑导航名称：" + roomRow.label
                                    contentItem: AppIcon {
                                        name: navigation.mode === "sort" ? (roomRow.excluded ? "plus" : "minus") : "right"
                                        color: navigation.mode === "sort" ? (roomRow.excluded ? "#168a73" : "#df5a60") : "#788593"
                                        implicitWidth: 20; implicitHeight: 20
                                        scale: 0.65
                                    }
                                    onClicked: {
                                        if (navigation.mode === "sort") roomDraft.setProperty(roomRow.index, "excluded", !roomRow.excluded)
                                        else navigation.editName(roomRow.roomKey)
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Item { visible: navigation.mode === "add" || navigation.mode === "rename"; Layout.fillHeight: true }
        }
    }

    component MenuAction: Button {
        id: action
        property string symbol: ""
        Layout.fillWidth: true
        Layout.preferredHeight: 48
        padding: 12
        background: Rectangle { radius: 9; color: action.hovered ? "#edf5fb" : "transparent" }
        contentItem: RowLayout {
            Text { Layout.fillWidth: true; text: action.text; color: "#263441"; font.pixelSize: 16; font.bold: true }
            AppIcon { name: action.symbol; color: "#657383"; Layout.preferredWidth: 19; Layout.preferredHeight: 19 }
        }
    }
}
