import QtQuick
import QtQuick.Controls

// 右侧场景按钮列：真实手动场景（米家「智能 → 手动控制」）。
// 执行中显示忙碌态；图标按序取一组中性符号。
Column {
    id: col
    spacing: 14

    readonly property var glyphs: ["⏻", "⌂", "☾", "✦", "☀", "☾", "▶", "⏱"]

    Repeater {
        model: App.scenes

        GlassCard {
            id: btn
            required property var modelData
            required property int index

            readonly property bool running: App.scene_running(modelData.scene_id)

            width: 132
            height: 44
            radiusPx: 22
            hoverable: !running
            opacity: running ? 0.6 : 1.0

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
                Text {
                    visible: !btn.running
                    text: col.glyphs[btn.index % col.glyphs.length]
                    color: Theme.glassText
                    font.pixelSize: 14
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

    // 无场景时的占位
    GlassCard {
        visible: App.scenes.length === 0
        width: 132
        height: 44
        radiusPx: 22

        Text {
            anchors.centerIn: parent
            text: "暂无场景"
            color: Theme.glassTextDim
            font.pixelSize: 13
        }
    }

    // 定时开关入口
    GlassCard {
        width: 132
        height: 44
        radiusPx: 22
        hoverable: true

        Row {
            anchors.centerIn: parent
            spacing: 10
            Text {
                text: "⏱"
                color: Theme.glassText
                font.pixelSize: 14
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
            onTapped: {
                // main.qml 的 showSchedules 由 Window 上下文解析
                const win = col.Window.window
                if (win && win.showSchedules) win.showSchedules()
            }
        }
    }
}
