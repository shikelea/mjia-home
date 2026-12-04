import QtQuick

// Reveal the supplied mark along its two white strokes. Static and animated
// states share the same local image; no network, shaders or font dependencies.
Item {
    id: logo
    implicitWidth: 100
    implicitHeight: 100
    property real progress: 1
    property bool animationPaused: false
    readonly property bool ready: sourceImage.status === Image.Ready && drawing.imageReady
    // 图片缺失或解码失败：开屏动画据此直接跳过，不再等一个永远不会就绪的 Logo
    readonly property bool failed: sourceImage.status === Image.Error
    property url imageSource: "../../../ui/mihome-logo.png"
    readonly property real extent: Math.min(width, height)
    signal finished()
    Accessible.ignored: true

    function replay() { reveal.restart() }
    NumberAnimation {
        id: reveal
        target: logo
        property: "progress"
        from: 0; to: 1
        duration: 1100
        paused: reveal.running && logo.animationPaused
        easing.type: Easing.InOutCubic
        onFinished: logo.finished()
    }
    onProgressChanged: if (progress < 1) drawing.requestPaint()

    Image {
        id: sourceImage
        anchors.centerIn: parent
        width: logo.extent; height: width
        source: logo.imageSource
        fillMode: Image.PreserveAspectFit
    }
    Rectangle {
        // The original uses a flat fill behind the mark. Cover only that
        // central area while the transparent canvas reveals its exact pixels.
        x: (logo.width-logo.extent)/2 + logo.extent/4
        y: (logo.height-logo.extent)/2 + logo.extent*90/400
        width: logo.extent/2; height: logo.extent*220/400
        color: "#1ac987"
        visible: logo.progress < 1
    }
    Canvas {
        id: drawing
        anchors.centerIn: parent
        width: logo.extent; height: width
        visible: logo.progress < 1
        property var strokes: []
        property bool imageReady: false
        Component.onCompleted: {
            const top = [[127,211],[127,119],[145,119],[199,141],[251,119],[273,119],[273,158]]
            const bottom = [[273,180],[273,208]]
            function curve(a,b,c,d) {
                for (let i=1;i<=36;i++) {
                    const t=i/36, u=1-t
                    bottom.push([u*u*u*a[0]+3*u*u*t*b[0]+3*u*t*t*c[0]+t*t*t*d[0],
                                 u*u*u*a[1]+3*u*u*t*b[1]+3*u*t*t*c[1]+t*t*t*d[1]])
                }
            }
            curve([273,208],[273,249],[240,281],[199,281])
            curve([199,281],[169,281],[143,264],[132,234])
            strokes = [top,bottom]
            loadImage(logo.imageSource)
            imageReady = isImageLoaded(logo.imageSource)
        }
        onImageLoaded: {
            imageReady = isImageLoaded(logo.imageSource)
            requestPaint()
        }
        onWidthChanged: requestPaint()
        onPaint: {
            const ctx=getContext("2d")
            ctx.reset()
            ctx.scale(width/400,height/400)
            if (!isImageLoaded(logo.imageSource) || !strokes.length) return
            if (logo.progress <= 0) return
            let length=0
            for (const stroke of strokes)
                for (let i=1;i<stroke.length;i++)
                    length+=Math.hypot(stroke[i][0]-stroke[i-1][0],stroke[i][1]-stroke[i-1][1])
            let remaining=length*Math.max(0,Math.min(1,logo.progress))
            ctx.strokeStyle="#ffffff"
            ctx.lineWidth=56; ctx.lineCap="round"; ctx.lineJoin="round"
            for (let strokeIndex=0;strokeIndex<strokes.length;strokeIndex++) {
                const stroke=strokes[strokeIndex]
                // A divider through the two diagonal gaps keeps the round
                // reveal cap from exposing the other stroke ahead of time.
                ctx.save(); ctx.beginPath()
                ctx.moveTo(0,269); ctx.lineTo(400,117)
                ctx.lineTo(400,strokeIndex===0 ? 0 : 400)
                ctx.lineTo(0,strokeIndex===0 ? 0 : 400)
                ctx.closePath(); ctx.clip(); ctx.beginPath()
                if (remaining > 0) ctx.moveTo(stroke[0][0],stroke[0][1])
                for (let i=1;i<stroke.length && remaining>0;i++) {
                    const a=stroke[i-1], target=stroke[i]
                    const dx=target[0]-a[0], dy=target[1]-a[1], distance=Math.hypot(dx,dy)
                    const t=Math.min(1,remaining/distance), b=[a[0]+dx*t,a[1]+dy*t]
                    ctx.lineTo(b[0],b[1])
                    remaining-=distance
                }
                ctx.stroke(); ctx.restore()
            }
            // A stroked alpha mask avoids overlapping clip subpaths punching
            // holes through each other under the Canvas odd-even fill rule.
            ctx.globalCompositeOperation="source-in"
            ctx.drawImage(logo.imageSource,0,0,400,400)
        }
    }
}
