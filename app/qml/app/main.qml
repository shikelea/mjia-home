import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

// QML 前端主窗口骨架（阶段 1）。
// 结构：蓝色渐变底 → 3D 户型 → 2D 浮层（信息卡 / 场景按钮 / 设备网格 / 控制条）
// 所有数据来自 context property "App"（AppVM）。

ApplicationWindow {
    id: win
    width: 1280
    height: 720
    minimumWidth: 960
    minimumHeight: 600
    visible: true
    title: "米家"
    color: Theme.palette.windowBg

    // 3D 场景：阶段 8 接数据，现在用原型组件
    property bool showFloorPlan: true
    // 场景在网格上方：筛选条 + 一行卡片 + 控制条 + 间距
    readonly property int gridHeight: 260

    // ---- 背景 ----
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.dark ? "#5b86bd" : "#7fa6d6" }
            GradientStop { position: 0.55; color: Theme.dark ? "#4f7cb4" : "#6d98cc" }
            GradientStop { position: 1.0; color: Theme.dark ? "#3f6496" : "#5a84b8" }
        }
    }

    // ---- 3D 户型 ----
    Loader {
        id: floorPlanLoader
        anchors.fill: parent
        // 底部给设备网格和控制条让位，场景居中在剩余区域
        anchors.bottomMargin: win.gridHeight + 110
        active: win.showFloorPlan && App.loggedIn
        source: "../prototype/FloorPlan3D.qml"
        // 背景由本窗口统一画，场景只渲染 3D 层；
        // 相机按 Loader 实际高度缩放（FloorPlan3D 内部 view.height 首帧为 0）
        onLoaded: {
            item.showBackground = false
            item.autoRotate = false
            item.viewportBaseHeight = Qt.binding(() => floorPlanLoader.height)
        }
    }

    // ---- 加载态遮罩 ----
    Rectangle {
        anchors.fill: parent
        color: Theme.palette.windowBg
        visible: !App.loggedIn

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
                color: Theme.palette.textPrimary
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

    // ---- 主内容（登录后）----
    Item {
        anchors.fill: parent
        visible: App.loggedIn

        InfoCard {
            x: 28
            y: 24
        }

        SceneButtons {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 24
        }

        // 底部设备网格
        DeviceGrid {
            id: grid
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: controlBar.top
            anchors.bottomMargin: 16
            anchors.leftMargin: 28
            anchors.rightMargin: 28
            height: win.gridHeight
        }

        ControlBar {
            id: controlBar
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 26
            scene: floorPlanLoader.item
        }
    }

    // ---- Toast ----
    Toast {
        id: toast
    }

    // ---- 设备详情抽屉 ----
    DeviceDetailDrawer {
        id: detailDrawer
        open: false
        onRenameRequested: (did, currentName) => {
            renameDialog.begin(App.rename_info(did))
        }
    }

    // ---- 改名对话框 ----
    RenameDialog {
        id: renameDialog
    }

    // ---- 定时任务对话框 ----
    ScheduleDialog {
        id: scheduleDialog
    }

    // ---- 设置对话框 ----
    SettingsDialog {
        id: settingsDialog
    }

    // 打开定时的统一入口（场景按钮列最下方 + 调试参数共用）
    function showSchedules(): void {
        scheduleDialog.begin()
    }

    function showSettings(): void {
        settingsDialog.begin()
    }

    // 热重载时根对象重建的瞬间 App 可能尚未就绪，忽略未知信号避免刷警告
    Connections {
        target: App
        ignoreUnknownSignals: true
        function onToastRequested(message: string, kind: string): void {
            toast.show(message, kind)
        }
        function onDetailOpened(did: string): void {
            detailDrawer.open = true
        }
        function onDetailClosed(): void {
            detailDrawer.open = false
        }
        function onRenameRequested(did: string): void {
            renameDialog.begin(App.rename_info(did))
        }
    }
}
