// 参考图的程序化户型。所有坐标、尺寸均为米，不使用背景图片或贴图。
// 不加 .pragma library：Repeater3D 直接消费当前脚本实例中的对象数组。
//
// 平面坐标：+X 在默认 45° 相机下指向屏幕右下，+Z 指向屏幕左下。
// 房子不是一个大矩形：后方主卧与左卧错开，客厅向 +X 外扩；厨房前端
// 比餐厅多伸出 0.8m，形成入口凹口。outline 从主卧后左角起顺时针。
//
// floor.outline / regions[].outline 都使用 {x,z} 顶点；regions 只铺面层，
// 不代替外轮廓的整块厚底板。墙端点和家具中心使用相同坐标系。
var plan = {
    wallHeight: 2.15,
    wallThickness: 0.028,

    floor: {
        w: 6.65,
        d: 10.0,
        color: "#7b90b9",
        outline: [
            { x: 1.12, z: 0.00 }, { x: 4.42, z: 0.00 },
            { x: 4.42, z: 1.45 }, { x: 6.65, z: 1.45 },
            { x: 6.65, z: 9.20 }, { x: 4.42, z: 9.20 },
            { x: 4.42, z: 10.0 }, { x: 1.12, z: 10.0 },
            { x: 1.12, z: 7.40 }, { x: 0.00, z: 7.40 },
            { x: 0.00, z: 3.00 }, { x: 1.12, z: 3.00 }
        ],
        regions: [
            // 后侧主卧与左侧书桌/次卧是暖米色地面，公共空间为蓝灰。
            { id: "main_bedroom", color: "#ded5d1", outline: [
                { x: 1.12, z: 0.00 }, { x: 4.42, z: 0.00 },
                { x: 4.42, z: 3.00 }, { x: 3.30, z: 3.00 },
                { x: 1.12, z: 3.00 }
            ] },
            { id: "study_bedroom", color: "#d6cdc8", outline: [
                { x: 0.00, z: 3.00 }, { x: 3.30, z: 3.00 },
                { x: 3.30, z: 6.00 }, { x: 0.00, z: 6.00 }
            ] },
            { id: "bathroom", color: "#9eabbc", outline: [
                { x: 0.00, z: 6.00 }, { x: 3.30, z: 6.00 },
                { x: 3.30, z: 7.40 }, { x: 0.00, z: 7.40 }
            ] },
            { id: "kitchen", color: "#a0abbc", outline: [
                { x: 1.12, z: 7.40 }, { x: 3.30, z: 7.40 },
                { x: 3.30, z: 10.0 }, { x: 1.12, z: 10.0 }
            ] },
            { id: "living_dining", color: "#8194bc", outline: [
                { x: 4.42, z: 3.00 }, { x: 6.65, z: 3.00 },
                { x: 6.65, z: 9.20 }, { x: 4.42, z: 9.20 },
                { x: 4.42, z: 10.0 }, { x: 3.30, z: 10.0 },
                { x: 3.30, z: 3.00 }
            ] },
            // The stepped outline already includes this balcony; make it a
            // first-class room so the 2D editor can label and match it.
            { id: "balcony", color: "#c8d9e6", outline: [
                { x: 4.42, z: 1.45 }, { x: 6.65, z: 1.45 },
                { x: 6.65, z: 3.00 }, { x: 4.42, z: 3.00 }
            ] }
        ]
    },

    // 每个开口 at 是沿墙端点方向的中心比例；w/h/sill 单位米。
    // 周边用蓝灰半透面板与连续细顶线，中央 L 形立面为暖白不透明墙。
    // 窄窗不需要中梃：用 opening.mullions=0，不再一律画成双扇窗。
    walls: [
        // 主卧后墙：两扇狭长的独立窗。
        { x1: 1.12, z1: 0.00, x2: 4.42, z2: 0.00,
          kind: "exterior", color: "#c8d4e9", alpha: 0.22, edgeAlpha: 0.78,
          openings: [
              { type: "window", at: 0.36, w: 0.52, h: 1.23, sill: 0.53, mullions: 0 },
              { type: "window", at: 0.73, w: 0.52, h: 1.23, sill: 0.53, mullions: 0 }
          ] },
        { x1: 4.42, z1: 0.00, x2: 4.42, z2: 1.45,
          kind: "exterior", color: "#c8d4e9", alpha: 0.17, edgeAlpha: 0.62 },
        // 右侧外扩的短墙与长窗；长窗朝客厅，不切进卧室。
        { x1: 4.42, z1: 1.45, x2: 6.65, z2: 1.45,
          kind: "exterior", color: "#c7d6ed", alpha: 0.14, edgeAlpha: 0.58,
          openings: [
              { type: "window", at: 0.58, w: 1.32, h: 1.22, sill: 0.50, mullions: 0 }
          ] },
        // 主卧与公共区的共享竖向边；门洞在西端靠近房间下沿。
        { x1: 4.42, z1: 1.45, x2: 4.42, z2: 3.00,
          kind: "interior", color: "#d1c9c4", alpha: 0.48, edgeAlpha: 0.72,
          openings: [ { type: "door", at: 0.74, w: 0.76, h: 1.69, mullions: 0 } ] },
        { x1: 6.65, z1: 1.45, x2: 6.65, z2: 9.20,
          kind: "exterior", color: "#c1cfe4", alpha: 0.10, edgeAlpha: 0.58,
          openings: [
              { type: "window", at: 0.21, w: 1.65, h: 1.16, sill: 0.54, mullions: 1 }
          ] },
        { x1: 6.65, z1: 9.20, x2: 4.42, z2: 9.20,
          kind: "exterior", color: "#c2d1e8", alpha: 0.13, edgeAlpha: 0.65 },
        // 入口为真实凹口：门开在短折墙上，底板也沿此折回。
        { x1: 4.42, z1: 9.20, x2: 4.42, z2: 10.0,
          kind: "exterior", color: "#c4d0e3", alpha: 0.13, edgeAlpha: 0.56,
          openings: [ { type: "door", at: 0.5, w: 0.72, h: 1.64, mullions: 0 } ] },
        { x1: 4.42, z1: 10.0, x2: 1.12, z2: 10.0,
          kind: "exterior", color: "#c2cee2", alpha: 0.16, edgeAlpha: 0.55 },
        // 厨房左窗与后侧卫浴的两次退台。
        { x1: 1.12, z1: 10.0, x2: 1.12, z2: 7.40,
          kind: "exterior", color: "#c6d5e9", alpha: 0.15, edgeAlpha: 0.70,
          openings: [
              { type: "window", at: 0.48, w: 1.12, h: 1.01, sill: 0.65, mullions: 1 }
          ] },
        { x1: 1.12, z1: 7.40, x2: 0.00, z2: 7.40,
          kind: "exterior", color: "#c4d5ea", alpha: 0.14, edgeAlpha: 0.58 },
        { x1: 0.00, z1: 7.40, x2: 0.00, z2: 3.00,
          kind: "exterior", color: "#bfd0e8", alpha: 0.15, edgeAlpha: 0.72 },
        { x1: 0.00, z1: 3.00, x2: 1.12, z2: 3.00,
          kind: "exterior", color: "#c3d0e6", alpha: 0.21, edgeAlpha: 0.77 },
        { x1: 1.12, z1: 3.00, x2: 1.12, z2: 0.00,
          kind: "exterior", color: "#c5d2e6", alpha: 0.20, edgeAlpha: 0.75 },

        // 中央高柜背墙与朝客厅的 L 形暖白立面，不是贯穿全屋的十字。
        { x1: 1.12, z1: 3.00, x2: 3.30, z2: 3.00,
          kind: "solid", color: "#fffafa", alpha: 1.0, edgeAlpha: 0.87,
          thickness: 0.08, panels: 3 },
        { x1: 3.30, z1: 3.00, x2: 3.30, z2: 6.00,
          kind: "solid", color: "#f0e2dc", alpha: 1.0, edgeAlpha: 0.89,
          thickness: 0.08, panels: 5,
          openings: [ { type: "door", at: 0.36, w: 0.82, h: 1.69, mullions: 0 } ] },
        // 主卧朝公共区的短墙与左侧隔墙共线，闭合右上房间下沿。
        { x1: 3.30, z1: 3.00, x2: 4.42, z2: 3.00,
          kind: "interior", color: "#e1dbd3", alpha: 0.46, edgeAlpha: 0.70,
          openings: [ { type: "door", at: 0.53, w: 0.76, h: 1.69, mullions: 0 } ] },
        // Balcony and living room share a light threshold at the end of the
        // stepped facade, matching the distinct room shown in the 2D reference.
        { x1: 4.42, z1: 3.00, x2: 6.65, z2: 3.00,
          kind: "interior", color: "#c9d5e8", alpha: 0.16, edgeAlpha: 0.62 },
        // 次卧 / 卫浴 / 厨房用玻璃分隔，保留前景可读性。
        { x1: 0.00, z1: 6.00, x2: 3.30, z2: 6.00,
          kind: "interior", color: "#c9d9ed", alpha: 0.15, edgeAlpha: 0.62,
          openings: [ { type: "door", at: 0.78, w: 0.74, h: 1.66, mullions: 0 } ] },
        { x1: 1.12, z1: 7.40, x2: 3.30, z2: 7.40,
          kind: "interior", color: "#c4d2e9", alpha: 0.12, edgeAlpha: 0.48,
          openings: [ { type: "door", at: 0.72, w: 0.76, h: 1.65, mullions: 0 } ] },
        { x1: 3.30, z1: 7.40, x2: 3.30, z2: 10.0,
          kind: "interior", color: "#c3d2e7", alpha: 0.12, edgeAlpha: 0.50,
          openings: [ { type: "door", at: 0.75, w: 0.80, h: 1.66, mullions: 0 } ] }
    ],

    // 家具默认正面 +Z、床头/靠背 -Z。两张床沿 +X 放置，rot=90；
    // 沙发背靠 +X 外墙，rot=-90；茶几与电视矮柜的长边沿 Z。
    furniture: [
        // 后方右主卧：双人床、床头柜、共用分隔处的高柜。
        { type: "bed", cx: 2.15, cz: 1.05, w: 1.70, d: 2.00, h: 0.64, rot: 90, color: "#b7b0b6" },
        { type: "nightstand", cx: 1.52, cz: 0.24, w: 0.42, d: 0.44, h: 0.47, rot: 90, color: "#b8b6b9" },
        { type: "wardrobe", cx: 2.21, cz: 2.76, w: 2.12, d: 0.36, h: 2.08, rot: 0, color: "#c8c1bd" },

        // 左卧：书桌靠后墙，椅子朝桌，床头贴左侧玻璃墙。
        { type: "desk", cx: 1.00, cz: 3.45, w: 1.84, d: 0.72, h: 0.78, rot: 0, color: "#b5aeb8" },
        { type: "office_chair", cx: 1.08, cz: 3.75, w: 0.56, d: 0.55, h: 0.94, rot: 180, color: "#b0abb7" },
        { type: "bed", cx: 1.03, cz: 5.02, w: 1.43, d: 2.00, h: 0.62, rot: 90, color: "#b9b5bf" },
        { type: "nightstand", cx: 0.38, cz: 4.20, w: 0.38, d: 0.40, h: 0.43, rot: 90, color: "#aebcd0" },

        // 左中卫浴：马桶与洗衣机分列，避免合成一个高冰箱造型。
        { type: "toilet", cx: 0.96, cz: 6.45, w: 0.54, d: 0.79, h: 0.78, rot: 0, color: "#c1cbda" },
        { type: "washing_machine", cx: 2.52, cz: 6.45, w: 0.68, d: 0.69, h: 0.92, rot: 0, color: "#97a6bf" },

        // 左前厨房：短工作台和双灶，不让高物件遮住次卧。
        { type: "kitchen_counter", cx: 2.78, cz: 7.82, w: 0.88, d: 0.64, h: 0.86, rot: 0, color: "#a6b1c4" },
        { type: "stove", cx: 2.03, cz: 7.82, w: 0.62, d: 0.64, h: 0.86, rot: 0, color: "#aab5c8" },

        // 右侧客厅：矮柜贴中央立面，胶囊茶几，三人位沙发背靠外墙。
        { type: "tv_stand", cx: 3.61, cz: 4.83, w: 1.82, d: 0.43, h: 0.44, rot: 90, color: "#91a2bc" },
        { type: "coffee_table", cx: 4.95, cz: 4.87, w: 1.72, d: 0.68, h: 0.39, rot: 90, color: "#a5b2ca" },
        { type: "sofa", cx: 6.14, cz: 4.93, w: 2.42, d: 0.91, h: 0.83, rot: -90, color: "#a2aec5" },

        // 前下餐区：长桌两侧各三椅，保持六个独立椅背轮廓。
        { type: "dining_table", cx: 5.61, cz: 7.89, w: 1.95, d: 0.83, h: 0.75, rot: 0, color: "#a3b0c8" },
        { type: "chair", cx: 4.96, cz: 7.25, w: 0.43, d: 0.46, h: 0.84, rot: 0, color: "#9fadc5" },
        { type: "chair", cx: 5.61, cz: 7.25, w: 0.43, d: 0.46, h: 0.84, rot: 0, color: "#9fadc5" },
        { type: "chair", cx: 6.26, cz: 7.25, w: 0.43, d: 0.46, h: 0.84, rot: 0, color: "#9fadc5" },
        { type: "chair", cx: 4.96, cz: 8.53, w: 0.43, d: 0.46, h: 0.84, rot: 180, color: "#9fadc5" },
        { type: "chair", cx: 5.61, cz: 8.53, w: 0.43, d: 0.46, h: 0.84, rot: 180, color: "#9fadc5" },
        { type: "chair", cx: 6.26, cz: 8.53, w: 0.43, d: 0.46, h: 0.84, rot: 180, color: "#9fadc5" }
    ],

    // 设备锚点仍为原型占位；主参考画面默认不显示，不伪造真实账号绑定。
    devices: [
        { did: "1001", name: "客厅灯", x: 4.75, y: 1.60, z: 5.82 },
        { did: "1002", name: "主卧灯", x: 2.45, y: 1.60, z: 1.35 },
        { did: "1003", name: "餐厅灯", x: 4.91, y: 1.60, z: 8.29 },
        { did: "1004", name: "温湿度计", x: 3.30, y: 1.25, z: 6.05 }
    ]
}
