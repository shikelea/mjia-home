import QtQuick

MouseArea {
    id: area
    property bool editingEnabled: false
    property bool held: false
    property bool suppressClick: false
    property real pressX: 0
    property real pressY: 0
    signal tapped()
    signal holdStarted(real x, real y)
    signal holdMoved(real x, real y)
    signal holdFinished(bool canceled)
    acceptedButtons: Qt.LeftButton
    cursorShape: held ? Qt.ClosedHandCursor : Qt.PointingHandCursor
    pressAndHoldInterval: 450
    preventStealing: held
    onPressed: mouse => {
        held = false
        suppressClick = false
        pressX = mouse.x
        pressY = mouse.y
    }
    onPressAndHold: mouse => {
        if (editingEnabled && !suppressClick) {
            held = true
            suppressClick = true
            mouse.accepted = true
            holdStarted(mouse.x, mouse.y)
        } else {
            // 不进入编辑：把长按还给普通点击。连接了 pressAndHold 而事件保持
            // accepted 时，MouseArea 松开后不再发出 clicked，慢点击会被吞掉
            mouse.accepted = false
        }
    }
    onPositionChanged: mouse => {
        if (held) holdMoved(mouse.x, mouse.y)
        else if (pressed && Math.hypot(mouse.x-pressX, mouse.y-pressY) > Qt.styleHints.startDragDistance)
            suppressClick = true
    }
    onReleased: { if (held) { held = false; holdFinished(false) } }
    onCanceled: { if (held) { held = false; holdFinished(true) } }
    onClicked: { if (!suppressClick) tapped() }
}
