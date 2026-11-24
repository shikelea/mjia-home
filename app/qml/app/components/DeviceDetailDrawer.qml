import QtQuick
import QtQuick.Controls
import "."

// 设备详情抽屉：遮罩 + 右侧面板 + 淡入。
// 镜像 app/ui/overlay_dialog.py 的观感；内容由 PropControl 按 spec 动态生成。
//
// 配色约定：抽屉是**实体面板**，用 panel* 系列（跟随深浅主题），
// 不能用 glass* 系列（那是白字，只适用于 3D 蓝色背景上的浮层）。
Item {
    id: drawer

    property bool open: false
    readonly property var vm: Detail
    // 改名请求转发给宿主（main.qml 的 RenameDialog）
    signal renameRequested(string did, string currentName)

    anchors.fill: parent
    visible: open || mask.opacity > 0

    onOpenChanged: {
        if (open) {
            mask.opacity = 1
            panel.x = 0
        } else {
            mask.opacity = 0
            panel.x = panel.width
        }
    }

    // ---- 遮罩 ----
    Rectangle {
        id: mask
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.35)
        opacity: 0
        MouseArea {
            anchors.fill: parent
            onClicked: closeDrawer()
        }
        Behavior on opacity { NumberAnimation { duration: 200 } }
    }

    // ---- 右侧面板 ----
    Rectangle {
        id: panel
        width: Math.min(420, parent.width - 40)
        height: parent.height
        anchors.right: parent.right
        x: width
        color: Theme.panelBg
        border.width: 1
        border.color: Theme.panelBorder

        Behavior on x {
            NumberAnimation { duration: 260; easing.type: Easing.OutCubic }
        }

        Column {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 12

            // ---- 头部 ----
            Row {
                width: parent.width
                spacing: 10

                Column {
                    width: parent.width - 80
                    spacing: 2
                    Text {
                        text: drawer.vm.name || "设备"
                        color: Theme.panelText
                        font.pixelSize: 17
                        font.bold: true
                        elide: Text.ElideRight
                        width: parent.width
                    }
                    Text {
                        text: drawer.vm.model
                        color: Theme.panelTextDim
                        font.pixelSize: 11
                        elide: Text.ElideRight
                        width: parent.width
                    }
                }
                // 改名入口
                Rectangle {
                    width: 32; height: 32; radius: 16
                    color: renameHover.hovered ? Theme.panelCard : "transparent"
                    border.width: 1
                    border.color: Theme.panelBorder
                    Text {
                        anchors.centerIn: parent
                        text: "✎"
                        color: Theme.panelText
                        font.pixelSize: 14
                    }
                    HoverHandler { id: renameHover }
                    TapHandler {
                        onTapped: {
                            drawer.open = false
                            App.renameRequested(drawer.vm.did)
                        }
                    }
                }
                Rectangle {
                    width: 32; height: 32; radius: 16
                    color: closeHover.hovered ? Theme.panelCard : "transparent"
                    border.width: 1
                    border.color: Theme.panelBorder
                    Text {
                        anchors.centerIn: parent
                        text: "✕"
                        color: Theme.panelText
                        font.pixelSize: 13
                    }
                    HoverHandler { id: closeHover }
                    TapHandler { onTapped: closeDrawer() }
                }
            }

            // ---- 加载 / 错误 ----
            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 28; height: 28
                running: drawer.vm.loading
                visible: running
            }
            Text {
                visible: drawer.vm.error.length > 0
                text: drawer.vm.error
                color: Theme.palette.errorText
                font.pixelSize: 12
                wrapMode: Text.Wrap
                width: parent.width
            }

            // ---- 属性列表 ----
            Flickable {
                width: parent.width
                height: parent.height - 72
                contentHeight: propCol.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                    width: 6
                    contentItem: Rectangle {
                        implicitWidth: 6
                        radius: 3
                        color: Theme.panelTextDim
                        opacity: parent.active ? 0.6 : 0.3
                    }
                    background: Item {}
                }

                Column {
                    id: propCol
                    width: parent.width
                    spacing: 10

                    Repeater {
                        model: drawer.vm.props
                        PropControl {
                            required property var modelData
                            width: propCol.width
                            prop: modelData
                            detail: drawer.vm
                        }
                    }

                    Text {
                        visible: !drawer.vm.loading && drawer.vm.props.length === 0
                                && drawer.vm.error.length === 0
                        text: "这台设备没有可控制的功能"
                        color: Theme.panelTextDim
                        font.pixelSize: 12
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        topPadding: 40
                    }
                }
            }
        }
    }

    function closeDrawer(): void {
        drawer.open = false
        Detail.close()
        App.detailClosed()
    }
}
