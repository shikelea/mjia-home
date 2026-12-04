import QtQuick
import QtQuick.Controls
import "../../icons"

// 右侧场景按钮列：真实手动场景（米家「智能 → 手动控制」）。
// 执行中显示忙碌态；图标按序取一组中性符号。
Column {
    id: col
    spacing: 14

    readonly property var glyphs: ["poweroff", "home", "moon", "bulb", "sun", "moon", "play-circle", "clock-circle"]

    Repeater {
        model: App.scenes

        GlassCard {
            id: btn
            objectName: "sceneButton_" + modelData.scene_id
            required property var modelData
            required property int index

            readonly property bool running: App.scene_running(modelData.scene_id)

            width: 132
            height: 44
            radiusPx: 22
            hoverable: !running
            opacity: running ? 0.6 : 1.0
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: "执行场景：" + modelData.name
            Accessible.description: running ? "正在执行" : ""
            Accessible.onPressAction: App.run_scene(modelData.scene_id)
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                    App.run_scene(btn.modelData.scene_id)
                    event.accepted = true
                }
            }
            FocusRing { radius: 25 }

            Row {
                anchors.centerIn: parent
                spacing: 10

                BusyIndicator {
                    width: 14
                    height: 14
                    running: btn.running
                    visible: running
                    anchors.verticalCenter: parent.verticalCenter
                }
                AppIcon {
                    visible: !btn.running
                    name: col.glyphs[btn.index % col.glyphs.length]
                    color: Theme.glassText
                    width: 18; height: 18
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: btn.modelData.name
                    color: Theme.glassText
                    font.pixelSize: 14
                    elide: Text.ElideRight
                    width: Math.min(84, implicitWidth)
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            TapHandler {
                onTapped: App.run_scene(btn.modelData.scene_id)
            }

            Behavior on opacity { NumberAnimation { duration: 150 } }
        }
    }

    // 没有场景按钮时的占位：加载中、加载失败（可重试）、确认没有场景各不相同。
    // 以前三种情况都显示「暂无场景」，断网时会被误认为账号下没有场景
    GlassCard {
        id: scenePlaceholder
        objectName: "scenePlaceholder"
        readonly property string status: App.scenesStatus || "ready"
        readonly property bool failed: status === "error"
        visible: App.scenes.length === 0
        width: 132
        height: 44
        radiusPx: 22
        hoverable: failed
        activeFocusOnTab: failed
        Accessible.role: failed ? Accessible.Button : Accessible.StaticText
        Accessible.name: placeholderText.text
        Accessible.description: failed ? App.scenesError : ""
        Accessible.onPressAction: if (failed) App.load_scenes()
        Keys.onPressed: event => {
            if (scenePlaceholder.failed && (event.key === Qt.Key_Space || event.key === Qt.Key_Return
                                            || event.key === Qt.Key_Enter)) {
                App.load_scenes()
                event.accepted = true
            }
        }
        FocusRing { radius: 25 }

        Row {
            anchors.centerIn: parent
            spacing: 8
            BusyIndicator {
                width: 14; height: 14
                running: scenePlaceholder.visible && scenePlaceholder.status === "loading"
                visible: running
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                id: placeholderText
                objectName: "scenePlaceholderText"
                text: scenePlaceholder.status === "loading" ? "正在加载…"
                    : scenePlaceholder.failed ? "加载失败 · 重试" : "暂无场景"
                color: scenePlaceholder.failed ? Theme.glassText : Theme.glassTextDim
                font.pixelSize: 13
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        TapHandler {
            enabled: scenePlaceholder.failed
            onTapped: App.load_scenes()
        }
    }

    // 定时开关入口
    GlassCard {
        id: scheduleEntry
        width: 132
        height: 44
        radiusPx: 22
        hoverable: true
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: "定时任务"
        Accessible.onPressAction: scheduleEntry.openSchedules()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                scheduleEntry.openSchedules()
                event.accepted = true
            }
        }
        FocusRing { radius: 25 }

        function openSchedules(): void {
            // main.qml 的 showSchedules 由 Window 上下文解析
            const win = col.Window.window
            if (win && win.showSchedules) win.showSchedules()
        }

        Row {
            anchors.centerIn: parent
            spacing: 10
            AppIcon {
                name: "clock-circle"
                color: Theme.glassText
                width: 18; height: 18
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: "定时任务"
                color: Theme.glassText
                font.pixelSize: 14
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        TapHandler {
            onTapped: scheduleEntry.openSchedules()
        }
    }
}
