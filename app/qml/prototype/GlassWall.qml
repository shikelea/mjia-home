import QtQuick
import QtQuick3D

// 薄玻璃墙与暖白实体隔墙共用相同的真实开口几何。
// 每墙可覆盖 color/alpha/edgeAlpha；窄窗用 opening.mullions: 0。
// exterior/interior 旧数据仍可用，kind: "solid" 是不随相机淡出的实体立面。
Node {
    id: wall

    property real x1: 0
    property real z1: 0
    property real x2: 0
    property real z2: 0
    property real wallHeight: 2.65
    property real thickness: 0.055
    property string kind: "exterior"
    property var openings: []
    property real camYaw: 45
    property real camPitch: -35
    required property vector3d sceneCenterM

    property color color: kind === "solid" ? "#d9d3cc" : "#c4d3e8"
    property real alpha: -1
    property real edgeAlpha: -1
    property int mullions: 1
    property bool nearFade: true
    property real frameThickness: 0.028
    property int panels: 0

    readonly property real len: Math.hypot(x2 - x1, z2 - z1)
    readonly property real midX: (x1 + x2) / 2
    readonly property real midZ: (z1 + z2) / 2
    readonly property real angDeg: Math.atan2(z2 - z1, x2 - x1) * 180 / Math.PI
    readonly property real toWallDeg: Math.atan2(midZ - sceneCenterM.z,
                                                midX - sceneCenterM.x) * 180 / Math.PI
    readonly property real facing: Math.cos((toWallDeg - (90 - camYaw)) * Math.PI / 180)
    // 近侧只轻微淡出：仍要读得出轮廓，不把前墙直接消成空白。
    readonly property real fade: kind === "exterior" && nearFade && facing > 0
                                 ? Math.max(0.60, 1 - facing * 0.40) : 1
    readonly property real baseAlpha: alpha >= 0 ? Math.min(1, alpha)
                                      : kind === "solid" ? 1
                                      : kind === "exterior" ? 0.16 : 0.28
    readonly property real panelAlpha: baseAlpha * fade
    property color glassColor: Qt.rgba(color.r, color.g, color.b, panelAlpha)
    property color edgeColor: Qt.rgba(0.93, 0.95, 0.96,
                                      (edgeAlpha >= 0 ? Math.min(1, edgeAlpha)
                                                      : kind === "solid" ? 0.88 : 0.68) * fade)
    readonly property color frameColor: Qt.rgba(0.88, 0.92, 0.98,
                                                (kind === "solid" ? 0.84 : 0.70) * fade)

    position: Qt.vector3d(midX * 100, 0, midZ * 100)
    eulerRotation.y: -angDeg
    visible: len > 0.001 && wallHeight > 0.001

    // 先把开口裁到墙长、墙高内；中心与框宽使用裁后的真实尺寸。
    readonly property var sortedOpenings: {
        const result = []
        for (const opening of openings || []) {
            if (opening.type !== "window" && opening.type !== "door")
                continue
            const center = (Number(opening.at) - 0.5) * len
            const width = Math.max(0, Number(opening.w) || 0)
            const from = Math.max(-len / 2, center - width / 2)
            const to = Math.min(len / 2, center + width / 2)
            const bottom = opening.type === "window"
                         ? Math.max(0, Number(opening.sill) || 0) : 0
            const top = Math.min(wallHeight, bottom + Math.max(0, Number(opening.h) || 0))
            if (!Number.isFinite(center) || to - from < 0.001 || top - bottom < 0.001)
                continue
            const count = opening.mullions !== undefined ? Number(opening.mullions)
                        : opening.mullion === false ? 0 : wall.mullions
            result.push({
                type: opening.type, from: from, to: to,
                center: (from + to) / 2, w: to - from,
                sill: bottom, h: top - bottom, bottom: bottom, top: top,
                mullions: Math.min(8, Math.max(0, Math.floor(count) || 0)),
                frame: opening.frame !== false,
                hinge: opening.type === "door" ? Math.max(-1, Math.min(1,
                    Number(opening.hinge) || 0)) : 0
            })
        }
        result.sort((a, b) => a.from - b.from)
        return result
    }

    // 将墙按开口左右边界切片，再从每片减去开口的纵向并集。
    // 因而越界、相接、重叠的门窗也不会留下遮住开口的玻璃矩形。
    readonly property var segments: {
        const edges = [-len / 2, len / 2]
        for (const opening of sortedOpenings)
            edges.push(opening.from, opening.to)
        edges.sort((a, b) => a - b)
        const unique = edges.filter((edge, index) => index === 0 || edge - edges[index - 1] > 0.0001)
        const result = []
        for (let i = 0; i + 1 < unique.length; i++) {
            const from = unique[i]
            const to = unique[i + 1]
            const center = (from + to) / 2
            const cuts = sortedOpenings.filter(opening => opening.from < center && opening.to > center)
            cuts.sort((a, b) => a.bottom - b.bottom)
            let cursor = 0
            for (const cut of cuts) {
                if (cut.bottom > cursor + 0.0001)
                    result.push({ from: from, to: to, bottom: cursor, top: cut.bottom })
                cursor = Math.max(cursor, cut.top)
            }
            if (cursor < wallHeight - 0.0001)
                result.push({ from: from, to: to, bottom: cursor, top: wallHeight })
        }
        return result
    }

    Repeater3D {
        model: wall.segments
        delegate: Model {
            required property var modelData
            castsShadows: wall.kind === "solid"
            source: "#Cube"
            position: Qt.vector3d((modelData.from + modelData.to) * 50,
                                 (modelData.bottom + modelData.top) * 50, 0)
            scale: Qt.vector3d(modelData.to - modelData.from,
                              modelData.top - modelData.bottom, wall.thickness)
            materials: PrincipledMaterial {
                baseColor: wall.glassColor
                alphaMode: wall.panelAlpha >= 0.999 ? PrincipledMaterial.Opaque
                                                    : PrincipledMaterial.Blend
                roughness: wall.kind === "solid" ? 0.95 : 0.45
                metalness: 0
                cullMode: Material.NoCulling
            }
        }
    }

    // 连续细白顶线是参考图的主要结构线，实体隔墙也沿用。
    Model {
        source: "#Cube"
        castsShadows: false
        position: Qt.vector3d(0, wall.wallHeight * 100 + 0.5, 0)
        scale: Qt.vector3d(wall.len, 0.026, Math.max(0.028, wall.thickness * 1.05))
        materials: PrincipledMaterial {
            lighting: PrincipledMaterial.NoLighting
            baseColor: wall.edgeColor
            alphaMode: PrincipledMaterial.Blend
            roughness: 0.8
        }
    }

    Repeater3D {
        model: wall.sortedOpenings
        delegate: Node {
            id: openingFrame
            required property var modelData
            position: Qt.vector3d(modelData.center * 100, 0, 0)
            visible: modelData.frame
            readonly property real bottom: modelData.bottom
            readonly property real top: modelData.top
            readonly property real frameWidth: wall.frameThickness
            readonly property real depth: Math.max(0.045, wall.thickness * 1.12)

            component Frame: Model {
                source: "#Cube"
                castsShadows: false
                materials: PrincipledMaterial {
                    lighting: PrincipledMaterial.NoLighting
                    baseColor: wall.frameColor
                    alphaMode: PrincipledMaterial.Blend
                    roughness: 0.9
                }
            }

            Frame {
                position: Qt.vector3d(-modelData.w * 50, (bottom + top) * 50, 0)
                scale: Qt.vector3d(frameWidth, top - bottom, depth)
            }
            Frame {
                position: Qt.vector3d(modelData.w * 50, (bottom + top) * 50, 0)
                scale: Qt.vector3d(frameWidth, top - bottom, depth)
            }
            Frame {
                position: Qt.vector3d(0, top * 100, 0)
                scale: Qt.vector3d(modelData.w, frameWidth, depth)
            }
            Frame {
                visible: modelData.type === "window"
                position: Qt.vector3d(0, bottom * 100, 0)
                scale: Qt.vector3d(modelData.w, frameWidth, depth)
            }
            Node {
                id: doorLeafPivot
                objectName: "doorLeafPivot"
                visible: openingFrame.modelData.type === "door"
                         && Math.abs(openingFrame.modelData.hinge) > 0
                x: openingFrame.modelData.hinge < 0
                   ? -openingFrame.modelData.w * 50 : openingFrame.modelData.w * 50
                y: (openingFrame.bottom + openingFrame.top) * 50
                eulerRotation.y: openingFrame.modelData.hinge < 0 ? -65 : 65
                Model {
                    source: "#Cube"
                    castsShadows: false
                    x: openingFrame.modelData.hinge < 0
                       ? openingFrame.modelData.w * 50 : -openingFrame.modelData.w * 50
                    scale: Qt.vector3d(openingFrame.modelData.w,
                                       openingFrame.modelData.h, 0.018)
                    materials: PrincipledMaterial {
                        baseColor: "#cdbfae"
                        alphaMode: PrincipledMaterial.Opaque
                        roughness: 0.72
                        cullMode: Material.NoCulling
                    }
                }
            }
            Repeater3D {
                model: openingFrame.modelData.type === "window" ? openingFrame.modelData.mullions : 0
                delegate: Frame {
                    required property int index
                    position: Qt.vector3d(
                        (-openingFrame.modelData.w / 2
                         + openingFrame.modelData.w * (index + 1)
                         / (openingFrame.modelData.mullions + 1)) * 100,
                        (openingFrame.bottom + openingFrame.top) * 50, 0)
                    scale: Qt.vector3d(openingFrame.frameWidth * 0.8,
                                      openingFrame.top - openingFrame.bottom, openingFrame.depth)
                }
            }
        }
    }

    // Optional cabinet-like joints on solid partitions. Omit joints near real
    // openings so the panel treatment never draws a line across a doorway.
    Repeater3D {
        model: {
            const positions = []
            if (wall.kind !== "solid" || wall.panels < 2) return positions
            for (let i = 1; i < wall.panels; i++) {
                const p = wall.len * (i / wall.panels - 0.5)
                if (!wall.sortedOpenings.some(o => p >= o.from - 0.12 && p <= o.to + 0.12))
                    positions.push(p)
            }
            return positions
        }
        delegate: Node {
            required property real modelData
            x: modelData * 100
            Repeater3D {
                model: 2
                delegate: Model {
                    required property int index
                    source: "#Cube"
                    castsShadows: false
                    position: Qt.vector3d(0, wall.wallHeight * 50,
                        (index === 0 ? -1 : 1) * (wall.thickness * 50 + 0.25))
                    scale: Qt.vector3d(0.010, wall.wallHeight - 0.04, 0.003)
                    materials: PrincipledMaterial {
                        lighting: PrincipledMaterial.NoLighting
                        baseColor: "#303d3e48"
                        alphaMode: PrincipledMaterial.Blend
                    }
                }
            }
        }
    }
}
