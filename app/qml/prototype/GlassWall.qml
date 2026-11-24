import QtQuick
import QtQuick3D

// 磨砂玻璃墙（对齐 3D 参考图）：
//   - 整面半透明面板，无竖挺；只有顶边一条亮白线勾出结构
//   - 墙上可开窗/门：窗留窗台与窗楣，门落地留门楣
//   - 近相机一侧的墙更淡（剖切感），让视线能进屋
//
// 开口的实现：把墙沿长度切成若干段，每段一块面板；窗段再拆成
// 窗台下方 + 窗楣上方两块。段数 = 开口数 × 2 + 1，数量很少，性能无压力。
Node {
    id: wall

    property real x1: 0
    property real z1: 0
    property real x2: 0
    property real z2: 0
    property real wallHeight: 2.8
    property real thickness: 0.08
    property string kind: "exterior"       // exterior | interior
    property var openings: []               // [{type, at, w, h, sill}]
    property real camYaw: 0                 // 相机当前偏航，用于近侧淡出
    property real camPitch: -35

    readonly property real len: Math.hypot(x2 - x1, z2 - z1)
    readonly property real midX: (x1 + x2) / 2
    readonly property real midZ: (z1 + z2) / 2
    readonly property real angDeg: Math.atan2(z2 - z1, x2 - x1) * 180 / Math.PI

    // 近侧判定：墙中点相对场景中心的方向，与「中心→相机」方向的夹角。
    // 相机在 pivot 的局部 +Z 处，pivot 绕 Y 转 camYaw 后，
    // 中心→相机 的 (x,z) 方向角 = atan2(cos yaw, sin yaw) = 90° − yaw。
    // 墙在相机那一侧 → facing>0 → 淡出，让视线能进屋（参考图的剖切感）。
    // 用位置而不是法线：外墙法线朝外、内墙法线任意，位置判断对两者都成立。
    required property vector3d sceneCenterM   // 场景中心（米）
    readonly property real toWallDeg: Math.atan2(midZ - sceneCenterM.z, midX - sceneCenterM.x) * 180 / Math.PI
    readonly property real toCamDeg: 90 - camYaw
    readonly property real facing: Math.cos((toWallDeg - toCamDeg) * Math.PI / 180)

    // 外墙更透，内墙更实；近侧墙再乘一层淡出（内墙不淡，否则房间分界会消失）
    readonly property real baseAlpha: kind === "exterior" ? 0.22 : 0.34
    readonly property real fade: kind === "exterior" && facing > 0
                                 ? Math.max(0.12, 1 - facing * 1.1) : 1
    readonly property real panelAlpha: baseAlpha * fade

    property color glassColor: Qt.rgba(0.85, 0.91, 1.0, panelAlpha)
    // 顶边亮线：参考图里墙顶那条白边（近侧也跟着淡）
    property color edgeColor: Qt.rgba(1, 1, 1, 0.55 * fade + 0.15)

    // 开口按位置排序，并把 at（0~1）换算成沿墙米的中心偏移
    readonly property var sortedOpenings: {
        const list = (openings || []).slice()
        list.sort((a, b) => a.at - b.at)
        return list.map(o => ({
            type: o.type, w: o.w, h: o.h,
            sill: o.sill !== undefined ? o.sill : 0,
            center: (o.at - 0.5) * len
        }))
    }

    position: Qt.vector3d(midX * 100, 0, midZ * 100)
    eulerRotation.y: -angDeg
    visible: len > 0.001

    // 沿墙长的实心区间 [start, end]（相对墙中心，米），以及区间上方/下方是否有开口
    readonly property var segments: {
        const ops = sortedOpenings
        const out = []
        let cursor = -len / 2
        for (let i = 0; i < ops.length; i++) {
            const o = ops[i]
            const s = o.center - o.w / 2
            const e = o.center + o.w / 2
            if (s > cursor + 0.01) out.push({ from: cursor, to: s, kind: "solid" })
            if (o.type === "window") {
                // 窗：下方窗台段 + 上方窗楣段
                if (o.sill > 0.01) out.push({ from: s, to: e, kind: "below", h: o.sill })
                const top = o.sill + o.h
                if (top < wallHeight - 0.01)
                    out.push({ from: s, to: e, kind: "above", fromH: top })
            } else if (o.type === "door") {
                const top = o.h
                if (top < wallHeight - 0.01)
                    out.push({ from: s, to: e, kind: "above", fromH: top })
            }
            cursor = e
        }
        if (cursor < len / 2 - 0.01) out.push({ from: cursor, to: len / 2, kind: "solid" })
        return out
    }

    // ---- 面板段 ----
    Repeater3D {
        model: wall.segments
        delegate: Model {
            required property var modelData
            readonly property real segLen: modelData.to - modelData.from
            readonly property real segCenter: (modelData.from + modelData.to) / 2
            // 段的纵向范围
            readonly property real y0: modelData.kind === "above" ? modelData.fromH : 0
            readonly property real y1: modelData.kind === "below" ? modelData.h : wall.wallHeight

            source: "#Cube"
            position: Qt.vector3d(segCenter * 100, (y0 + y1) / 2 * 100, 0)
            scale: Qt.vector3d(segLen, (y1 - y0), wall.thickness)
            materials: PrincipledMaterial {
                baseColor: wall.glassColor
                alphaMode: PrincipledMaterial.Blend
                roughness: 0.35
                metalness: 0.0
            }
        }
    }

    // ---- 顶边亮线（整条墙长，参考图的白色描边）----
    Model {
        source: "#Cube"
        position: Qt.vector3d(0, wall.wallHeight * 100 + 1, 0)
        scale: Qt.vector3d(wall.len, 0.03, wall.thickness * 1.2)
        materials: PrincipledMaterial {
            baseColor: wall.edgeColor
            alphaMode: PrincipledMaterial.Blend
            roughness: 0.5
        }
    }

    // ---- 窗框 / 门框（白色细框勾出开口）----
    Repeater3D {
        model: wall.sortedOpenings
        delegate: Node {
            required property var modelData
            position: Qt.vector3d(modelData.center * 100, 0, 0)

            readonly property real y0: modelData.type === "window" ? modelData.sill : 0
            readonly property real y1: modelData.type === "window" ? modelData.sill + modelData.h : modelData.h
            readonly property real fh: y1 - y0
            readonly property real fr: 0.04    // 框料厚度
            readonly property real fd: wall.thickness * 1.3

            component Frame: Model {
                source: "#Cube"
                materials: PrincipledMaterial {
                    baseColor: Qt.rgba(1, 1, 1, 0.85 * wall.fade + 0.1)
                    alphaMode: PrincipledMaterial.Blend
                    roughness: 0.5
                }
            }

            // 左竖框
            Frame { position: Qt.vector3d(-modelData.w * 50, (y0 + y1) / 2 * 100, 0); scale: Qt.vector3d(fr, fh, fd) }
            // 右竖框
            Frame { position: Qt.vector3d(modelData.w * 50, (y0 + y1) / 2 * 100, 0); scale: Qt.vector3d(fr, fh, fd) }
            // 顶横框
            Frame { position: Qt.vector3d(0, y1 * 100, 0); scale: Qt.vector3d(modelData.w, fr, fd) }
            // 窗台横框（窗才有）
            Frame {
                visible: modelData.type === "window"
                position: Qt.vector3d(0, y0 * 100, 0); scale: Qt.vector3d(modelData.w, fr, fd)
            }
            // 窗中竖梃（参考图的窗是两扇）
            Frame {
                visible: modelData.type === "window"
                position: Qt.vector3d(0, (y0 + y1) / 2 * 100, 0); scale: Qt.vector3d(fr * 0.8, fh, fd)
            }
        }
    }
}
