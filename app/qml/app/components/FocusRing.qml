import QtQuick

// 键盘焦点框：放进自绘按钮里，父项拿到 Tab 焦点时画一圈外描边。
// 控件（Button 等）按 visualFocus 判断，鼠标点击不会留下框；普通 Item 按 activeFocus。
Rectangle {
    property Item target: parent
    property real gap: 3
    anchors.fill: target
    anchors.margins: -gap
    radius: target && target.radius !== undefined ? target.radius + gap : gap
    color: "transparent"
    border.width: 2
    border.color: Theme.accent
    visible: !!target && (target.visualFocus !== undefined ? target.visualFocus
                                                           : target.activeFocus)
    z: 100
}
