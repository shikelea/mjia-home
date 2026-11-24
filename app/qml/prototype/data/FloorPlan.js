// 第 0 阶段 3D 原型用的写死户型：两室一厅一厨一卫，坐标单位统一为米。
//
// 注意：这里刻意不使用 .pragma library。
// 使用 .pragma library 时，JS 返回的对象数组传给 Repeater3D 的 model
// 不会实例化任何委托（实测：数据能读到，但 3D 里一片空白）。
// 去掉 pragma 后每个引用方各拿一份副本，对只读数据完全够用。
//
// 数据模型对齐 3D 参考图（磨砂玻璃墙 + 开口 + 组合家具）：
//   walls[].kind      "exterior" 外墙（更透明）| "interior" 内墙（更实）
//   walls[].openings  墙上的开口：窗（有窗台）或门（落地）
//   furniture[].type  决定用哪些基元组合：sofa / bed / dining_table / chair ...
//
// 后续阶段由 app/core/floorplan_store.py 从 JSON 提供同结构的数据，
// 3D 视图只消费数据，不关心来源。
var plan = {
    wallHeight: 2.8,
    wallThickness: 0.08,

    floor: {
        w: 10.0,
        d: 7.0,
        // 蓝灰，与参考图地板一致（暖光只照家具，不染地板）
        color: "#98a2b3"
    },

    // 轴对齐墙段：从 (x1,z1) 到 (x2,z2)
    // at = 开口中心在墙长上的比例（0~1），w/h 单位米，sill 为窗台高
    walls: [
        { x1: 0.0,  z1: 0.0,  x2: 10.0, z2: 0.0,  kind: "exterior",
          openings: [
              { type: "window", at: 0.28, w: 1.4, h: 1.3, sill: 0.9 },
              { type: "window", at: 0.76, w: 1.4, h: 1.3, sill: 0.9 } ] },
        { x1: 10.0, z1: 0.0,  x2: 10.0, z2: 7.0,  kind: "exterior",
          openings: [
              { type: "window", at: 0.25, w: 1.2, h: 1.3, sill: 0.9 },
              { type: "window", at: 0.72, w: 1.2, h: 1.3, sill: 0.9 } ] },
        { x1: 10.0, z1: 7.0,  x2: 0.0,  z2: 7.0,  kind: "exterior",
          openings: [ { type: "window", at: 0.70, w: 1.6, h: 1.3, sill: 0.9 } ] },
        { x1: 0.0,  z1: 7.0,  x2: 0.0,  z2: 0.0,  kind: "exterior",
          openings: [ { type: "window", at: 0.30, w: 1.2, h: 1.3, sill: 0.9 } ] },

        // 客厅/卧室隔断：两扇门
        { x1: 5.5,  z1: 0.0,  x2: 5.5,  z2: 7.0,  kind: "interior",
          openings: [
              { type: "door", at: 0.22, w: 0.9, h: 2.1 },
              { type: "door", at: 0.70, w: 0.9, h: 2.1 } ] },
        // 上下分区：两扇门
        { x1: 0.0,  z1: 3.5,  x2: 10.0, z2: 3.5,  kind: "interior",
          openings: [
              { type: "door", at: 0.30, w: 0.9, h: 2.1 },
              { type: "door", at: 0.80, w: 0.9, h: 2.1 } ] }
    ],

    // 家具：单色无纹理，按 type 用 #Cube/#Cylinder 组合。
    // (cx, cz) 为中心，w/d/h 为包围盒，rot 为绕 Y 角度（度）。
    furniture: [
        // ---- 卧室（右上）----
        { type: "bed",         cx: 8.30, cz: 1.50, w: 1.80, d: 2.10, h: 0.55, rot: 0,   color: "#cfd3dc" },
        { type: "nightstand",  cx: 9.55, cz: 0.50, w: 0.45, d: 0.45, h: 0.50, rot: 0,   color: "#c5c9d2" },
        { type: "wardrobe",    cx: 6.10, cz: 1.10, w: 1.40, d: 0.60, h: 2.10, rot: 90,  color: "#c9cdd6" },

        // ---- 客厅（右下）----
        // 沙发靠背贴右墙（+X）：模型靠背在 -Z，绕 Y 转 -90 让 -Z 指向 +X
        { type: "sofa",        cx: 9.30, cz: 5.60, w: 2.20, d: 0.90, h: 0.78, rot: -90, color: "#c3c8d2" },
        { type: "coffee_table",cx: 8.20, cz: 5.60, w: 1.20, d: 0.60, h: 0.35, rot: 0,   color: "#b9bec9" },
        { type: "tv_stand",    cx: 6.00, cz: 5.30, w: 1.60, d: 0.40, h: 0.45, rot: 90,  color: "#bfc4ce" },

        // ---- 办公区（左上）----
        { type: "desk",        cx: 2.20, cz: 1.00, w: 1.40, d: 0.70, h: 0.75, rot: 0,   color: "#c5c9d2" },
        { type: "office_chair",cx: 2.20, cz: 1.85, w: 0.55, d: 0.55, h: 0.95, rot: 0,   color: "#b4b9c4" },
        { type: "cabinet",     cx: 4.85, cz: 1.00, w: 1.00, d: 0.50, h: 1.80, rot: 90,  color: "#c9cdd6" },

        // ---- 厨房（左中）----
        { type: "kitchen_counter", cx: 0.55, cz: 2.70, w: 1.20, d: 0.60, h: 0.85, rot: 90, color: "#c1c6d0" },
        { type: "stove",           cx: 0.55, cz: 1.75, w: 0.60, d: 0.60, h: 0.85, rot: 90, color: "#b8bdc8" },
        { type: "fridge",          cx: 4.90, cz: 3.05, w: 0.65, d: 0.70, h: 1.80, rot: 0,  color: "#d2d6de" },

        // ---- 餐厅（左下）----
        { type: "dining_table",cx: 2.50, cz: 5.30, w: 1.60, d: 0.90, h: 0.75, rot: 0,   color: "#c5c9d2" },
        { type: "chair",       cx: 1.90, cz: 4.70, w: 0.45, d: 0.45, h: 0.85, rot: 180, color: "#bcc1cc" },
        { type: "chair",       cx: 2.50, cz: 4.70, w: 0.45, d: 0.45, h: 0.85, rot: 180, color: "#bcc1cc" },
        { type: "chair",       cx: 3.10, cz: 4.70, w: 0.45, d: 0.45, h: 0.85, rot: 180, color: "#bcc1cc" },
        { type: "chair",       cx: 1.90, cz: 5.90, w: 0.45, d: 0.45, h: 0.85, rot: 0,   color: "#bcc1cc" },
        { type: "chair",       cx: 2.50, cz: 5.90, w: 0.45, d: 0.45, h: 0.85, rot: 0,   color: "#bcc1cc" },
        { type: "chair",       cx: 3.10, cz: 5.90, w: 0.45, d: 0.45, h: 0.85, rot: 0,   color: "#bcc1cc" }
    ],

    // 设备标记：绑定 did 后由米家数据驱动，原型里写死
    devices: [
        { did: "1001", name: "客厅灯",   x: 8.10, y: 1.60, z: 5.20 },
        { did: "1002", name: "主卧灯",   x: 8.30, y: 1.60, z: 1.50 },
        { did: "1003", name: "餐厅灯",   x: 2.50, y: 1.60, z: 5.30 },
        { did: "1004", name: "温湿度计", x: 4.90, y: 1.30, z: 3.40 }
    ]
}
