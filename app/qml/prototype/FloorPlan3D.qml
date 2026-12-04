import QtQuick
import QtQuick3D
import MiHome.Scene 1.0
import "data/FloorPlan.js" as Plan
import "../scene/FloorPlanGeometry.js" as PlanGeometry

// Dimensions are metres; Quick 3D positions use centimetres. Another floorPlan
// can be injected without coupling this renderer to the account view model.
Item {
    id: root
    property var floorPlan: Plan.plan
    property bool autoRotate: false
    property real lightWarmth: 0.55
    property string sceneStyle: "day"
    property string sceneQuality: "medium"
    property string projectionMode: "standard"
    property real perspectiveFieldOfView: 38
    property real zoom: 1.0
    property real yawOffset: 0
    property real spin: 0
    property bool showBackground: true
    property bool showMarkers: false
    property bool interactive: true
    property string selectedRegionId: ""
    signal regionSelected(string regionId)

    // Only evaluate on a click: project the actual concave floor polygons.
    // This also permits choosing a room through its non-interactive furniture.
    function projectFloorPoint(x, z) {
        // Mirror the camera's inverse yaw/pitch and projection. Unlike backend
        // picking this works before a GPU frame and on the software test host.
        var yaw = root.camYaw * Math.PI / 180
        var pitch = -root.camPitch * Math.PI / 180
        var dx = x * 100 - root.sceneCenter.x
        var dy = 0.2 - root.sceneCenter.y
        var dz = z * 100 - root.sceneCenter.z
        var rx = dx * Math.cos(yaw) - dz * Math.sin(yaw)
        var rz = dx * Math.sin(yaw) + dz * Math.cos(yaw)
        var ry = dy * Math.cos(pitch) - rz * Math.sin(pitch)
        rz = dy * Math.sin(pitch) + rz * Math.cos(pitch)
        var cameraPosition = view.camera.position
        var depth = cameraPosition.z - rz
        var scale = root.projectionMode === "perspective"
                ? view.height / (2 * Math.tan(root.perspectiveFieldOfView * Math.PI / 360) * depth)
                : camera.magnification
        return {x: view.width / 2 + (rx - cameraPosition.x) * scale,
                y: view.height / 2 - (ry - cameraPosition.y) * scale, depth: depth}
    }

    function regionAt(screenX, screenY) {
        var regions = root.floorPlan.floor.regions || []
        for (var i = 0; i < regions.length; ++i) {
            var polygon = regions[i].outline || []
            var projected = []
            for (var j = 0; j < polygon.length; ++j) {
                var point = projectFloorPoint(polygon[j].x, polygon[j].z)
                if (point.depth <= view.camera.clipNear || point.depth >= view.camera.clipFar) {
                    projected = []
                    break
                }
                projected.push({x: point.x, z: point.y})
            }
            if (projected.length >= 3
                    && PlanGeometry.pointInOrOnRing({x: screenX, z: screenY}, projected))
                return regions[i].id || ""
        }
        return ""
    }
    // The reference uses soft, rounded furnishings. Keep recognizable GLB
    // detail for appliances and use the maintained procedural set for soft
    // goods/casework; callers may override this list for an asset gallery.
    property var assetTypes: ["stove", "fridge", "washing_machine", "toilet"]
    property real viewportBaseHeight: 0
    property real camPitch: -39.5
    property real camYawBase: 45
    property real magOverride: 0
    property bool dragging: false
    property real frameYaw: camYaw
    property real framePitch: camPitch

    readonly property real sceneW: floorPlan.floor.w
    readonly property real sceneD: floorPlan.floor.d
    readonly property real wallH: floorPlan.wallHeight
    readonly property real wallT: floorPlan.wallThickness
    readonly property real camYaw: camYawBase + spin + yawOffset
    readonly property var outline: floorPlan.floor.outline || [
        { x: 0, z: 0 }, { x: sceneW, z: 0 },
        { x: sceneW, z: sceneD }, { x: 0, z: sceneD }
    ]
    // Orbit around what is drawn, not the floor's w/d: blank floors start at
    // 10 x 10 m and only grow, so a small home drawn in a corner would swing
    // out of view. Open wall drafts have no outline yet; use their walls.
    readonly property var contentBounds: {
        const points = outline.slice()
        if (!points.length)
            for (const wall of floorPlan.walls || [])
                points.push({x: wall.x1, z: wall.z1}, {x: wall.x2, z: wall.z2})
        if (!points.length)
            return {x0: 0, z0: 0, x1: sceneW, z1: sceneD}
        const bounds = {x0: Infinity, z0: Infinity, x1: -Infinity, z1: -Infinity}
        for (const point of points) {
            bounds.x0 = Math.min(bounds.x0, point.x); bounds.x1 = Math.max(bounds.x1, point.x)
            bounds.z0 = Math.min(bounds.z0, point.z); bounds.z1 = Math.max(bounds.z1, point.z)
        }
        return bounds
    }
    readonly property vector3d sceneCenter: Qt.vector3d((contentBounds.x0 + contentBounds.x1) * 50,
                                                        wallH * 35,
                                                        (contentBounds.z0 + contentBounds.z1) * 50)

    // Include wall tops when fitting the actual stepped perimeter. These local
    // camera coordinates keep both large and small windows free of cropping.
    readonly property var projectedBounds: {
        const yaw = frameYaw * Math.PI / 180
        const pitch = -framePitch * Math.PI / 180
        const cy = Math.cos(yaw), sy = Math.sin(yaw)
        const cp = Math.cos(pitch), sp = Math.sin(pitch)
        let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity
        const b = contentBounds
        const fittingOutline = outline.length ? outline
            : (floorPlan.walls || []).length
              ? [{x: b.x0, z: b.z0}, {x: b.x1, z: b.z0}, {x: b.x1, z: b.z1}, {x: b.x0, z: b.z1}]
              : [{x: 0, z: 0}, {x: sceneW, z: sceneD}]
        for (const point of fittingOutline) {
            const x = point.x * 100 - sceneCenter.x
            const z = point.z * 100 - sceneCenter.z
            const px = x * cy - z * sy
            for (const level of [-22, wallH * 100]) {
                const py = (level - sceneCenter.y) * cp - (x * sy + z * cy) * sp
                left = Math.min(left, px); right = Math.max(right, px)
                bottom = Math.min(bottom, py); top = Math.max(top, py)
            }
        }
        return { left: left, right: right, bottom: bottom, top: top }
    }
    readonly property real fittedMagnification: Math.min(
        width * 0.642 / Math.max(1, projectedBounds.right - projectedBounds.left),
        (viewportBaseHeight > 0 ? viewportBaseHeight : height) * 0.807
            / Math.max(1, projectedBounds.top - projectedBounds.bottom))
    readonly property real perspectiveDistance: {
        const tangent = Math.tan(perspectiveFieldOfView * Math.PI / 360)
        const aspect = Math.max(0.1, width / Math.max(1, height))
        const horizontal = (projectedBounds.right - projectedBounds.left)
                          / (2 * tangent * aspect)
        const vertical = (projectedBounds.top - projectedBounds.bottom)
                        / (2 * tangent)
        return Math.max(horizontal, vertical) * 1.12
    }

    function resetView(): void {
        autoRotate = false
        spin = 0
        yawOffset = 0
        camPitch = -39.5
        camYawBase = 45
        zoom = 1
        syncFrame()
    }

    function syncFrame(): void {
        frameYaw = camYaw
        framePitch = camPitch
    }

    function orbitFromDrag(deltaX: real, deltaY: real): void {
        yawOffset -= deltaX * 180 / Math.max(1, width)
        camPitch = Math.max(-70, Math.min(-20,
            camPitch - deltaY * 90 / Math.max(1, height)))
    }

    onWidthChanged: if (!dragging) syncFrame()
    onHeightChanged: if (!dragging) syncFrame()
    onFloorPlanChanged: if (!dragging) syncFrame()
    onViewportBaseHeightChanged: if (!dragging) syncFrame()
    onCamPitchChanged: if (!dragging) syncFrame()
    onCamYawBaseChanged: if (!dragging) syncFrame()
    Component.onCompleted: syncFrame()

    Rectangle {
        objectName: "sceneBackground"
        anchors.fill: parent
        visible: root.showBackground
        gradient: Gradient {
            GradientStop { position: 0.0; color: root.sceneStyle === "night" ? "#101a32" : "#315393" }
            GradientStop { position: 0.11; color: root.sceneStyle === "night" ? "#15223d" : "#365897" }
            GradientStop { position: 0.27; color: root.sceneStyle === "night" ? "#1b2b49" : "#395b98" }
            GradientStop { position: 0.50; color: root.sceneStyle === "night" ? "#243858" : "#4d6da8" }
            GradientStop { position: 0.76; color: root.sceneStyle === "night" ? "#2b4265" : "#607eb4" }
            GradientStop { position: 1.0; color: root.sceneStyle === "night" ? "#263b5d" : "#5b79af" }
        }
        Canvas {
            id: sceneGlowCanvas
            objectName: "sceneGlowCanvas"
            property int paintRequestCount: 0
            anchors.fill: parent
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                const glow = ctx.createLinearGradient(0, 0, 0, height)
                const night = root.sceneStyle === "night"
                glow.addColorStop(0, night ? "rgba(90,112,158,0.04)" : "rgba(193,220,255,0.065)")
                glow.addColorStop(0.45, night ? "rgba(96,118,164,0.08)" : "rgba(181,206,245,0.14)")
                glow.addColorStop(0.85, night ? "rgba(104,126,172,0.12)" : "rgba(193,214,245,0.22)")
                glow.addColorStop(1, night ? "rgba(104,126,172,0.12)" : "rgba(193,214,245,0.20)")
                ctx.fillStyle = glow
                ctx.fillRect(0, 0, width, height)
                const falloff = ctx.createLinearGradient(0, 0, width, 0)
                falloff.addColorStop(0, "rgba(255,255,255,0)")
                falloff.addColorStop(0.15, "rgba(255,255,255,0.20)")
                falloff.addColorStop(0.5, "rgba(255,255,255,1)")
                falloff.addColorStop(0.85, "rgba(255,255,255,0.20)")
                falloff.addColorStop(1, "rgba(255,255,255,0)")
                ctx.globalCompositeOperation = "destination-in"
                ctx.fillStyle = falloff
                ctx.fillRect(0, 0, width, height)
            }
            Connections {
                target: root
                function onSceneStyleChanged() {
                    sceneGlowCanvas.paintRequestCount++
                    sceneGlowCanvas.requestPaint()
                }
            }
        }
    }

    NumberAnimation on spin {
        running: root.autoRotate && root.visible
        loops: Animation.Infinite
        from: 0
        to: 360
        duration: 120000
    }

    View3D {
        id: view
        objectName: "homeView3D"
        anchors.fill: parent
        camera: root.projectionMode === "perspective" ? perspectiveCamera : camera
        environment: SceneEnvironment {
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: root.sceneQuality === "low"
                              ? SceneEnvironment.NoAA : SceneEnvironment.MSAA
            antialiasingQuality: root.sceneQuality === "high"
                                 ? SceneEnvironment.VeryHigh : SceneEnvironment.Medium
            aoStrength: root.sceneQuality === "low" ? 0
                        : root.sceneQuality === "high" ? 30 : 18
            aoDistance: 40
            aoSoftness: 50
            aoBias: 0.5
            aoDither: false
            aoSampleRate: root.sceneQuality === "high" ? 4 : 2
            tonemapMode: SceneEnvironment.TonemapModeLinear
        }
        Node {
            id: pivot
            position: root.sceneCenter
            eulerRotation.y: root.camYaw
            Node {
                eulerRotation.x: root.camPitch
                OrthographicCamera {
                    id: camera
                    objectName: "orthographicSceneCamera"
                    readonly property real magnification: Math.max(0.01,
                        root.magOverride > 0 ? root.magOverride : root.fittedMagnification * root.zoom)
                    horizontalMagnification: magnification
                    verticalMagnification: magnification
                    position: Qt.vector3d(
                        (root.projectedBounds.left + root.projectedBounds.right) / 2
                            - (0.493 - 0.5) * view.width / magnification,
                        (root.projectedBounds.bottom + root.projectedBounds.top) / 2
                            + (0.519 - 0.5) * view.height / magnification,
                        3000)
                    clipNear: 1
                    clipFar: 10000
                }
                PerspectiveCamera {
                    id: perspectiveCamera
                    objectName: "perspectiveSceneCamera"
                    fieldOfView: root.perspectiveFieldOfView
                    position: Qt.vector3d(
                        (root.projectedBounds.left + root.projectedBounds.right) / 2,
                        (root.projectedBounds.bottom + root.projectedBounds.top) / 2,
                        root.perspectiveDistance)
                    clipNear: 1
                    clipFar: 10000
                }
            }
        }

        DirectionalLight {
            objectName: "sceneKeyLight"
            eulerRotation: Qt.vector3d(-52, 45, 0)
            brightness: root.sceneStyle === "night" ? 0.38 : 0.58
            ambientColor: "#7b7c90"
            color: Qt.tint("#dae5ff", Qt.rgba(1, 0.90, 0.77, root.lightWarmth * 0.30))
            castsShadow: root.sceneQuality !== "low"
            shadowFactor: 28
            shadowFilter: 12
            shadowMapQuality: root.sceneQuality === "low" ? Light.ShadowMapQualityLow
                              : root.sceneQuality === "high" ? Light.ShadowMapQualityHigh
                              : Light.ShadowMapQualityMedium
            shadowBias: 0.02
        }
        DirectionalLight {
            eulerRotation: Qt.vector3d(-28, 135, 0)
            brightness: root.sceneStyle === "night" ? 0.12 : 0.18
            color: "#b5c8ee"
        }
        DirectionalLight {
            eulerRotation: Qt.vector3d(90, 0, 0)
            brightness: root.sceneStyle === "night" ? 0.08 : 0.12
            color: "#a9bcdf"
        }
        PointLight {
            position: Qt.vector3d(root.sceneW * 40, root.wallH * 110, root.sceneD * 35)
            brightness: (root.sceneStyle === "night" ? 0.08 : 0.15)
                        + root.lightWarmth * (root.sceneStyle === "night" ? 0.19 : 0.25)
            color: "#ffe9ce"
            constantFade: 1
            linearFade: 0.003
            quadraticFade: 0.00004
        }

        Model {
            visible: !root.floorPlan.floor.wallLayout
            geometry: FloorGeometry { outline: root.outline; thickness: 0.22 }
            materials: PrincipledMaterial {
                baseColor: root.floorPlan.floor.color
                roughness: 1
                metalness: 0
            }
        }
        // 以下三组都以条数为 model、按下标取数据。户型每次保存、「前往生成」、
        // 切换楼层都会整份换新；以整个数组为 model 时，数组里任何一项变了，
        // 这一组委托就全部销毁重建，家具还要重建网格、重新导入 GLB。按条数
        // 绑定后条数不变就保留委托，只有值真的变了的属性才更新；增删时条数
        // 变化，这一组仍整体重建。
        Repeater3D {
            model: (root.floorPlan.floor.regions || []).length
            delegate: Model {
                required property int index
                readonly property var modelData: (root.floorPlan.floor.regions || [])[index] || ({})
                y: 0.2
                geometry: FloorGeometry { outline: modelData.outline; thickness: root.floorPlan.floor.wallLayout ? 0.22 : 0 }
                materials: PrincipledMaterial {
                    baseColor: modelData.id === root.selectedRegionId
                               ? Qt.lighter(modelData.color, 1.22) : modelData.color
                    roughness: 1
                    metalness: 0
                }
            }
        }
        Repeater3D {
            model: (root.floorPlan.walls || []).length
            delegate: GlassWall {
                required property int index
                readonly property var modelData: (root.floorPlan.walls || [])[index] || ({})
                x1: modelData.x1
                z1: modelData.z1
                x2: modelData.x2
                z2: modelData.z2
                kind: modelData.kind || "exterior"
                openings: modelData.openings || []
                color: modelData.color || (kind === "solid" ? "#d9d3cc" : "#c4d3e8")
                alpha: modelData.alpha !== undefined ? modelData.alpha : -1
                edgeAlpha: modelData.edgeAlpha !== undefined ? modelData.edgeAlpha : -1
                mullions: modelData.mullions !== undefined ? modelData.mullions : 1
                nearFade: modelData.nearFade !== undefined ? modelData.nearFade : true
                panels: modelData.panels || 0
                wallHeight: modelData.height || root.wallH
                thickness: modelData.thickness || root.wallT
                camYaw: root.camYaw
                camPitch: root.camPitch
                sceneCenterM: Qt.vector3d(root.sceneCenter.x / 100, 0, root.sceneCenter.z / 100)
            }
        }
        Repeater3D {
            model: (root.floorPlan.furniture || []).length
            delegate: Node {
                required property int index
                readonly property var modelData: (root.floorPlan.furniture || [])[index] || ({})
                position: Qt.vector3d(modelData.cx * 100, 0, modelData.cz * 100)
                eulerRotation.y: modelData.rot || 0
                AssetFurniture {
                    type: modelData.type || "box"
                    w: modelData.w
                    d: modelData.d
                    h: modelData.h
                    color: modelData.color || "#afbbcf"
                    preferAsset: root.assetTypes.indexOf(modelData.type || "box") >= 0
                }
            }
        }
    }

    MouseArea {
        objectName: "sceneOrbitMouseArea"
        anchors.fill: parent
        enabled: root.interactive
        acceptedButtons: Qt.LeftButton
        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.ArrowCursor
        property real pressX: 0
        property real pressY: 0
        property real startYaw: 0
        property real startPitch: 0
        property bool orbitMoved: false
        onPressed: mouse => {
            pressX = mouse.x; pressY = mouse.y
            startYaw = root.yawOffset; startPitch = root.camPitch
            root.autoRotate = false
            root.dragging = true
            orbitMoved = false
        }
        onPositionChanged: mouse => {
            if (!pressed) return
            if (!orbitMoved && Math.hypot(mouse.x - pressX, mouse.y - pressY)
                    < Qt.styleHints.startDragDistance)
                return
            orbitMoved = true
            root.yawOffset = startYaw
            root.camPitch = startPitch
            root.orbitFromDrag(mouse.x - pressX, mouse.y - pressY)
        }
        onReleased: mouse => {
            root.dragging = false
            if (!orbitMoved) {
                var regionId = root.regionAt(mouse.x, mouse.y)
                if (regionId.length)
                    root.regionSelected(regionId)
            }
        }
        onCanceled: root.dragging = false
        onWheel: wheel => {
            root.zoom = Math.max(0.5, Math.min(2.2, root.zoom * Math.pow(1.12, wheel.angleDelta.y / 120)))
            wheel.accepted = true
        }
        onDoubleClicked: root.resetView()
    }

    Text {
        objectName: "emptyFloorHint"
        anchors.centerIn: parent
        // An open wall draft has no outline yet but its walls are rendered.
        visible: root.outline.length === 0 && !(root.floorPlan.walls || []).length
        text: "当前楼层尚未设计\n进入户型设计，绘制外轮廓开始"
        horizontalAlignment: Text.AlignHCenter
        color: "#dbe9f8"
        font.family: "Microsoft YaHei UI"
        font.pixelSize: 18
        lineHeight: 1.6
    }

    // Hidden sample markers do not keep an idle frame loop running.
    property int projTick: 0
    FrameAnimation {
        running: root.showMarkers && root.visible
        onTriggered: root.projTick++
    }
    Item {
        id: markerLayer
        anchors.fill: parent
        visible: root.showMarkers
        Repeater {
            model: root.showMarkers ? (root.floorPlan.devices || []) : []
            delegate: Rectangle {
                required property var modelData
                readonly property vector3d vp: {
                    root.projTick
                    return camera.mapToViewport(Qt.vector3d(
                        modelData.x * 100, modelData.y * 100, modelData.z * 100))
                }
                width: 22
                height: 22
                radius: 11
                x: vp.x * markerLayer.width - width / 2
                y: vp.y * markerLayer.height - height / 2
                visible: vp.z > camera.clipNear && vp.z < camera.clipFar
                color: "#ebffffff"
                border.color: "#bb8cb8f2"
                Rectangle {
                    anchors.centerIn: parent
                    width: 6; height: 6; radius: 3
                    color: "#698fe0"
                }
            }
        }
    }
}
