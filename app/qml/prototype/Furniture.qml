import QtQuick
import QtQuick3D

// 组合家具（对齐 3D 参考图）：按 type 用 #Cube / #Cylinder 拼出多部件造型。
// 全部单色无纹理；color 由数据给，部件按 role 稍作明暗区分增加体积感。
//
// 坐标约定：1 单位 = 1 厘米，#Cube 边长 100 → scale 直接等于米数。
// 节点原点在家具包围盒中心的地面处（y=0）。
Node {
    id: furni

    property string type: "box"
    property real w: 1.0
    property real d: 1.0
    property real h: 0.5
    property color color: "#c8c4bd"

    // 派生色：靠调整明度做层次，不引入第二种色相
    readonly property color cMain: color
    readonly property color cDark: Qt.darker(color, 1.18)
    readonly property color cLight: Qt.lighter(color, 1.08)

    // 一个部件 = 一个缩放过的 Cube；局部坐标 (x, y, z) 为中心，单位米
    component Part: Model {
        source: "#Cube"
        property color col: furni.cMain
        materials: PrincipledMaterial {
            baseColor: col
            roughness: 0.95
            metalness: 0.0
        }
    }

    // 圆柱部件（桌腿、五星脚等）
    component Rod: Model {
        source: "#Cylinder"
        property color col: furni.cDark
        materials: PrincipledMaterial {
            baseColor: col
            roughness: 0.9
            metalness: 0.0
        }
    }

    // ---- 按 type 分派 ----
    Loader3D {
        active: furni.type === "sofa"
        Node {
            // 沙发：底座 + 坐垫 ×3 + 靠背 + 两侧扶手
            Part { x: 0; y: 0.20; z: 0; scale: Qt.vector3d(furni.w, 0.22, furni.d); col: furni.cMain }
            Repeater3D {
                model: 3
                delegate: Part {
                    required property int index
                    readonly property real cw: (furni.w - 0.3) / 3
                    x: -furni.w / 2 + 0.15 + cw * (index + 0.5)
                    y: 0.36; z: 0.05
                    scale: Qt.vector3d(cw - 0.03, 0.12, furni.d - 0.3)
                    col: furni.cLight
                }
            }
            // 靠背
            Part { x: 0; y: 0.52; z: -furni.d / 2 + 0.12; scale: Qt.vector3d(furni.w, furni.h - 0.22, 0.22); col: furni.cMain }
            // 扶手
            Part { x: -furni.w / 2 + 0.14; y: 0.36; z: 0; scale: Qt.vector3d(0.22, furni.h - 0.2, furni.d); col: furni.cDark }
            Part { x: furni.w / 2 - 0.14; y: 0.36; z: 0; scale: Qt.vector3d(0.22, furni.h - 0.2, furni.d); col: furni.cDark }
        }
    }

    Loader3D {
        active: furni.type === "bed"
        Node {
            // 床：床架 + 床垫 + 床头板 + 枕头 ×2 + 被子
            Part { x: 0; y: 0.15; z: 0; scale: Qt.vector3d(furni.w, 0.30, furni.d); col: furni.cDark }
            Part { x: 0; y: 0.36; z: 0.04; scale: Qt.vector3d(furni.w - 0.08, 0.16, furni.d - 0.08); col: furni.cLight }
            // 床头板
            Part { x: 0; y: furni.h / 2; z: -furni.d / 2 + 0.06; scale: Qt.vector3d(furni.w, furni.h, 0.12); col: furni.cMain }
            // 枕头
            Part { x: -furni.w / 4 - 0.05; y: 0.50; z: -furni.d / 2 + 0.40; scale: Qt.vector3d(furni.w / 2 - 0.15, 0.10, 0.42); col: furni.cMain }
            Part { x: furni.w / 4 + 0.05; y: 0.50; z: -furni.d / 2 + 0.40; scale: Qt.vector3d(furni.w / 2 - 0.15, 0.10, 0.42); col: furni.cMain }
            // 被子（盖住下半段）
            Part { x: 0; y: 0.47; z: 0.30; scale: Qt.vector3d(furni.w - 0.10, 0.08, furni.d - 0.70); col: furni.cDark }
        }
    }

    Loader3D {
        active: furni.type === "nightstand"
        Node {
            Part { x: 0; y: furni.h / 2; z: 0; scale: Qt.vector3d(furni.w, furni.h, furni.d); col: furni.cMain }
            // 抽屉缝
            Part { x: 0; y: furni.h * 0.55; z: furni.d / 2 + 0.005; scale: Qt.vector3d(furni.w - 0.08, 0.015, 0.01); col: furni.cDark }
        }
    }

    Loader3D {
        active: furni.type === "wardrobe" || furni.type === "cabinet"
        Node {
            Part { x: 0; y: furni.h / 2; z: 0; scale: Qt.vector3d(furni.w, furni.h, furni.d); col: furni.cMain }
            // 门缝（两门）
            Part { x: 0; y: furni.h / 2; z: furni.d / 2 + 0.005; scale: Qt.vector3d(0.012, furni.h - 0.1, 0.01); col: furni.cDark }
            // 把手
            Part { x: -0.05; y: furni.h * 0.5; z: furni.d / 2 + 0.02; scale: Qt.vector3d(0.02, 0.12, 0.02); col: furni.cDark }
            Part { x: 0.05; y: furni.h * 0.5; z: furni.d / 2 + 0.02; scale: Qt.vector3d(0.02, 0.12, 0.02); col: furni.cDark }
        }
    }

    Loader3D {
        active: furni.type === "desk" || furni.type === "dining_table"
        Node {
            readonly property bool isDining: furni.type === "dining_table"
            // 桌面
            Part { x: 0; y: furni.h - 0.02; z: 0; scale: Qt.vector3d(furni.w, 0.04, furni.d); col: furni.cMain }
            // 四条腿（桌类用细方腿）
            Repeater3D {
                model: 4
                delegate: Part {
                    required property int index
                    readonly property real sx: index % 2 === 0 ? -1 : 1
                    readonly property real sz: index < 2 ? -1 : 1
                    x: sx * (furni.w / 2 - 0.06); y: (furni.h - 0.04) / 2; z: sz * (furni.d / 2 - 0.06)
                    scale: Qt.vector3d(0.05, furni.h - 0.04, 0.05); col: furni.cDark
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "chair"
        Node {
            // 座面
            Part { x: 0; y: 0.45; z: 0; scale: Qt.vector3d(furni.w, 0.05, furni.d); col: furni.cMain }
            // 靠背（在 -z 侧）
            Part { x: 0; y: 0.68; z: -furni.d / 2 + 0.03; scale: Qt.vector3d(furni.w, furni.h - 0.45, 0.04); col: furni.cMain }
            // 四腿
            Repeater3D {
                model: 4
                delegate: Part {
                    required property int index
                    readonly property real sx: index % 2 === 0 ? -1 : 1
                    readonly property real sz: index < 2 ? -1 : 1
                    x: sx * (furni.w / 2 - 0.04); y: 0.225; z: sz * (furni.d / 2 - 0.04)
                    scale: Qt.vector3d(0.04, 0.45, 0.04); col: furni.cDark
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "office_chair"
        Node {
            // 五星脚（中心柱 + 5 根辐条）
            Rod { x: 0; y: 0.15; z: 0; scale: Qt.vector3d(0.05, 0.3, 0.05); col: furni.cDark }
            Repeater3D {
                model: 5
                delegate: Part {
                    required property int index
                    readonly property real a: index * 72 * Math.PI / 180
                    x: Math.cos(a) * 0.22; y: 0.03; z: Math.sin(a) * 0.22
                    rotation: Qt.vector3d(0, -index * 72, 0)
                    scale: Qt.vector3d(0.44, 0.03, 0.05); col: furni.cDark
                }
            }
            // 座面 + 靠背
            Part { x: 0; y: 0.48; z: 0; scale: Qt.vector3d(furni.w, 0.08, furni.d); col: furni.cMain }
            Part { x: 0; y: 0.78; z: -furni.d / 2 + 0.04; scale: Qt.vector3d(furni.w - 0.06, 0.42, 0.06); col: furni.cMain }
        }
    }

    Loader3D {
        active: furni.type === "coffee_table"
        Node {
            // 圆茶几：参考图里是一个扁圆柱
            Rod { x: 0; y: 0.18; z: 0; scale: Qt.vector3d(furni.w / 2, 0.36, furni.d / 2); col: furni.cMain }
        }
    }

    Loader3D {
        active: furni.type === "tv_stand" || furni.type === "kitchen_counter" || furni.type === "stove"
        Node {
            Part { x: 0; y: furni.h / 2; z: 0; scale: Qt.vector3d(furni.w, furni.h, furni.d); col: furni.cMain }
            // 台面略深
            Part { x: 0; y: furni.h + 0.01; z: 0; scale: Qt.vector3d(furni.w + 0.02, 0.02, furni.d + 0.02); col: furni.cDark }
        }
    }

    Loader3D {
        active: furni.type === "fridge"
        Node {
            Part { x: 0; y: furni.h / 2; z: 0; scale: Qt.vector3d(furni.w, furni.h, furni.d); col: furni.cLight }
            // 门缝
            Part { x: 0; y: furni.h * 0.62; z: furni.d / 2 + 0.005; scale: Qt.vector3d(furni.w - 0.04, 0.012, 0.01); col: furni.cDark }
            // 把手
            Part { x: furni.w / 2 - 0.08; y: furni.h * 0.75; z: furni.d / 2 + 0.02; scale: Qt.vector3d(0.025, 0.30, 0.025); col: furni.cDark }
        }
    }

    // 未识别类型：退化为单个方块
    Loader3D {
        active: !["sofa","bed","nightstand","wardrobe","cabinet","desk","dining_table",
                   "chair","office_chair","coffee_table","tv_stand","kitchen_counter",
                   "stove","fridge"].includes(furni.type)
        Part { x: 0; y: furni.h / 2; z: 0; scale: Qt.vector3d(furni.w, furni.h, furni.d); col: furni.cMain }
    }
}
