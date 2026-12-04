import QtQuick

Rectangle {
    id: splash
    objectName: "startupOverlay"
    color: Theme.panelBg
    property bool framePresented: false
    property bool started: false
    readonly property bool foreground: !!splash.Window.window && splash.Window.window.active
    signal finished()
    function presentFrame(): void {
        framePresented = true
        startWhenReady()
    }
    function startWhenReady(): void {
        if (started || !framePresented)
            return
        if (logo.failed) {
            skip()
            return
        }
        if (foreground && logo.ready) {
            started = true
            logo.replay()
        }
    }
    // 不播动画直接淡出：遮罩带全屏 MouseArea、层级在登录层之上，
    // Logo 起不来时不能让它一直挡住主窗口
    function skip(): void {
        if (started)
            return
        started = true
        exitAnimation.start()
    }
    onForegroundChanged: startWhenReady()
    Connections {
        target: logo
        function onReadyChanged() { splash.startWhenReady() }
        function onFailedChanged() { splash.startWhenReady() }
    }
    // 兜底：窗口已在前台、画面已呈现，Logo 却迟迟没有就绪（画布没载入图片等），
    // 等这么久后直接淡出。后台等待不计时，回到前台再播放。
    Timer {
        id: readyTimeout
        objectName: "startupReadyTimeout"
        interval: 1500
        running: splash.framePresented && splash.foreground && !splash.started
        onTriggered: splash.skip()
    }
    // Blocking belongs only to the short opening sequence. Loading/login keep
    // their own real states after this animation and never depend on its timer.
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: wheel => { wheel.accepted=true } }
    Column {
        anchors.centerIn: parent
        spacing: 20
        MiHomeLogo {
            id: logo
            objectName: "startupLogo"
            width: 132; height: 132
            anchors.horizontalCenter: parent.horizontalCenter
            progress: 0
            animationPaused: !splash.foreground
            onFinished: exitAnimation.start()
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "米家"; color: Theme.panelText
            font.family: "Microsoft YaHei UI"; font.pixelSize: 27; font.weight: Font.DemiBold
        }
    }
    NumberAnimation { id: exitAnimation; target: splash; property: "opacity"; to: 0; duration: 200; onFinished: splash.finished() }
}
