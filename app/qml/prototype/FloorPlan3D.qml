import QtQuick
import QtQuick3D
import "data/FloorPlan.js" as Plan

// 3D 户型视图（对齐 3D 参考图）。
//   - 磨砂玻璃墙 + 开口 + 顶边亮线，近相机侧墙淡出
//   - 组合家具（沙发有坐垫靠背扶手，床有床垫枕头…）
//   - 厚地板、冷蓝环境光 + 暖色室内光
//   - 设备标记投影到 2D
Item {
    id: root

    // ---- 由外部（宿主）控制的状态 ----
    property bool autoRotate: true
    property real lightWarmth: 0.55   // 0 = 全冷 / 1 = 全暖
    property real zoom: 1.0
    property real yawOffset: 0        // 鼠标拖拽累加的角度
    property real spin: 0             // 自动旋转角度
    property bool showBackground: true
    property real viewportBaseHeight: 0

    property real camPitch: -35
    property real camYawBase: 45

    // 标定用：>0 时直接覆盖正交相机的 magnification
    property real magOverride: 0

    readonly property real sceneW: Plan.plan.floor.w      // 米
    readonly property real sceneD: Plan.plan.floor.d      // 米
    readonly property real wallH: Plan.plan.wallHeight
    readonly property real wallT: Plan.plan.wallThickness

    // 当前相机实际偏航（度）：墙的近侧淡出要用
    readonly property real camYaw: camYawBase + spin + yawOffset

    // 相机看的世界中心（厘米）
    readonly property vector3d sceneCenter:
        Qt.vector3d(sceneW * 50, wallH * 35, sceneD * 50)

    // ---- 背景（独立运行原型时画；嵌入主界面时宿主关掉）----
    Rectangle {
        anchors.fill: parent
        visible: root.showBackground
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#5b86bd" }
            GradientStop { position: 0.55; color: "#4f7cb4" }
            GradientStop { position: 1.0; color: "#3f6496" }
        }
    }

    // ---- 自动旋转驱动 ----
    NumberAnimation on spin {
        running: root.autoRotate
        loops: Animation.Infinite
        from: 0
        to: 360
        duration: 120000
    }

    // ---- 3D 场景 ----
    View3D {
        id: view
        anchors.fill: parent
        camera: camera

        environment: SceneEnvironment {
            clearColor: "#00000000"
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
        }

        // ---- 轨道相机装配 ----
        // pivot 位于场景中心，绕 Y 转 yaw、绕 X 转 pitch；
        // 相机作为子节点放在 +Z，默认朝向 -Z 正好回看 pivot。
        Node {
            id: pivot
            position: root.sceneCenter
            eulerRotation.y: root.camYaw
            eulerRotation.x: root.camPitch

            OrthographicCamera {
                id: camera
                // magnification 是"放大倍数"：正交视锥高度 = 2 / magnification。
                // 标定：视口高 720px 时 mag=0.7 让 10x7m 户型充满画面且留边。
                // 视口变矮时按比例缩小，保证场景完整可见。
                readonly property real effHeight: Math.max(
                    1, root.viewportBaseHeight > 0 ? root.viewportBaseHeight : view.height)
                readonly property real autoMag: 0.7 * (effHeight / 720) / root.zoom
                horizontalMagnification: root.magOverride > 0 ? root.magOverride : autoMag
                verticalMagnification: root.magOverride > 0 ? root.magOverride : autoMag
                position: Qt.vector3d(0, 0, 3000)
                clipNear: 1
                clipFar: 20000
            }
        }

        // ---- 光照（对齐参考图：冷蓝环境 + 柔和、无硬阴影）----
        DirectionalLight {
            eulerRotation.x: -55
            eulerRotation.y: -30
            brightness: 1.15
            color: Qt.tint("#e6eeff", Qt.rgba(1, 0.85, 0.6, root.lightWarmth * 0.5))
        }
        DirectionalLight {
            eulerRotation.x: -25
            eulerRotation.y: 140
            brightness: 0.55
            color: "#c9d8ff"
        }
        DirectionalLight {
            eulerRotation.x: 90
            brightness: 0.35
            color: "#b9cbe8"
        }
        // 室内暖光：让家具和地板有参考图那种"屋里有灯"的暖调。
        // 抬高到接近天花板，避免把地板染成紫色；衰减调快让它只照顾家具上半部
        PointLight {
            position: Qt.vector3d(root.sceneW * 55, root.wallH * 95, root.sceneD * 45)
            brightness: 0.35 + root.lightWarmth * 0.45
            color: "#ffe2bc"
            constantFade: 1.0
            linearFade: 0.004
            quadraticFade: 0.0008
        }

        // ---- 地板（厚实心板，参考图地板有可见的厚度）----
        Model {
            source: "#Cube"
            position: Qt.vector3d(root.sceneW * 50, -12, root.sceneD * 50)
            scale: Qt.vector3d(root.sceneW + 0.3, 0.24, root.sceneD + 0.3)
            materials: PrincipledMaterial {
                baseColor: Plan.plan.floor.color
                roughness: 1.0
                metalness: 0.0
            }
        }

        // ---- 玻璃墙 ----
        Repeater3D {
            model: Plan.plan.walls
            delegate: GlassWall {
                required property var modelData
                x1: modelData.x1
                z1: modelData.z1
                x2: modelData.x2
                z2: modelData.z2
                kind: modelData.kind || "exterior"
                openings: modelData.openings || []
                wallHeight: root.wallH
                thickness: root.wallT
                camYaw: root.camYaw
                sceneCenterM: Qt.vector3d(root.sceneW / 2, 0, root.sceneD / 2)
            }
        }

        // ---- 家具 ----
        Repeater3D {
            model: Plan.plan.furniture
            delegate: Node {
                required property var modelData
                position: Qt.vector3d(modelData.cx * 100, 0, modelData.cz * 100)
                eulerRotation.y: modelData.rot || 0
                Furniture {
                    type: modelData.type || "box"
                    w: modelData.w
                    d: modelData.d
                    h: modelData.h
                    color: modelData.color
                }
            }
        }
    }

    // ---- 设备标记：把 3D 坐标投影回 2D，浮在场景上 ----
    //
    // mapToViewport 有两个坑，都在这里绕开：
    //  1) 返回的 z 是"相机到点的距离"（世界单位，这里约 2700~3300），
    //     不是 0~1 的归一化深度。早期写成 vp.z < 1.0 会让标记永远不可见。
    //  2) 它是普通函数调用，QML 无法据此建立依赖，相机一转动绑定就过期。
    //     因此由 projTick 这个每帧递增的属性"手动"驱动重算。
    property int projTick: 0

    FrameAnimation {
        running: true
        onTriggered: root.projTick++
    }

    Item {
        id: markerLayer
        anchors.fill: parent

        Repeater {
            model: Plan.plan.devices
            delegate: Item {
                id: marker
                required property var modelData

                readonly property vector3d vp: {
                    root.projTick
                    return camera.mapToViewport(
                        Qt.vector3d(modelData.x * 100, modelData.y * 100, modelData.z * 100))
                }

                width: 26
                height: 26
                x: vp.x * markerLayer.width - width / 2
                y: vp.y * markerLayer.height - height / 2
                visible: vp.z > camera.clipNear && vp.z < camera.clipFar
                opacity: Math.max(0.35, Math.min(1.0, 3200 / vp.z))

                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: Qt.rgba(1, 1, 1, 0.92)
                    border.color: Qt.rgba(0.55, 0.72, 0.95, 0.9)
                    border.width: 1

                    Rectangle {
                        anchors.centerIn: parent
                        width: 7
                        height: 7
                        radius: width / 2
                        color: Qt.rgba(0.35, 0.55, 0.90, 0.95)
                    }
                }
            }
        }
    }
}
