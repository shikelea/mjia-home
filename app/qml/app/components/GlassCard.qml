import QtQuick

// 玻璃拟态卡片：参考图里所有浮层（信息卡、场景按钮、控制条）的统一样式。
//
// 两种模式：
//   glass  —— 蓝色 3D 背景上的半透白（主界面）
//   solid  —— 普通主题色卡片（对话框、设置页）
// 不做真实模糊：MultiEffect 叠在 View3D 上的开销未测量，先用半透明 + 描边
// 达到参考图 90% 的观感。阶段 6 再评估要不要加模糊。
Rectangle {
    id: card

    property bool glass: true
    property bool hoverable: false
    property bool hovered: false
    property bool pressed: false
    property int radiusPx: Theme.radius

    readonly property color _fill: glass ? Theme.glassFill : Theme.palette.card
    readonly property color _fillHover: glass ? Theme.glassFillHover : Theme.palette.cardHover
    readonly property color _border: glass ? Theme.glassBorder : Theme.palette.line

    radius: radiusPx
    color: hovered ? _fillHover : _fill
    border.width: 1
    border.color: _border

    // 顶部内高光：玻璃质感的关键，一条 1px 的亮线。
    // 用 OpacityMask 而不是 clip：clip 会把圆角外的像素裁成直角。
    // 简化实现：高光线只画中间 70% 宽度，避开圆角区域。
    Rectangle {
        width: Math.round(parent.width * 0.7)
        height: 1
        anchors.top: parent.top
        anchors.topMargin: 1
        anchors.horizontalCenter: parent.horizontalCenter
        color: card.glass ? Qt.rgba(1, 1, 1, 0.35) : Qt.rgba(1, 1, 1, 0.06)
        visible: card.glass
    }

    HoverHandler {
        enabled: card.hoverable
        onHoveredChanged: card.hovered = hovered
    }

    Behavior on color { ColorAnimation { duration: 120 } }
    Behavior on border.color { ColorAnimation { duration: 120 } }
}
