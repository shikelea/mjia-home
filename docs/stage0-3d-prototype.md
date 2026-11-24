# 阶段 0 结论：3D 户型视觉原型

状态：**通过，并按 3D 参考图（磨砂玻璃 + 组合家具）重做了一轮**。原型代码在 `app/qml/prototype/`，独立于主程序运行，不接 `app/core`。

```
.venv\Scripts\python.exe app/qml/prototype/main.py
```

## 四项验收结果

| 验证项 | 结果 | 证据 |
| --- | --- | --- |
| 玻璃墙重叠时的透明排序 | 可接受 | 默认视角与 135°/225° 反向视角下均无闪错、无错位 |
| 全屏 3D + 浮层性能 | 100 FPS | 1280×720、D3D11、MSAA High |
| 保存 .qml 热更新 | 生效 | 进程内实测 `_reload` 被调用 1 次，延迟约 0.18s |
| 观感是否接近参考图 | 是 | 磨砂墙 + 开口 + 组合家具 + 近侧淡出，见 `.shots/ref3d_02.png` |

## 视觉语言（对齐参考图）

参考图的核心是**「剖开的玻璃盒子」**：墙体是磨砂半透明面板、没有竖挺，只有顶边一条亮白线；
近相机一侧的墙几乎消失，让视线直接进屋；窗和门是真正的开口，用白色细框勾出；
家具是多部件组合（沙发有坐垫/靠背/扶手，床有床垫/枕头/被子，桌有腿，椅有靠背）；
光照是冷蓝环境光 + 室内暖光，无硬阴影。

### 数据模型

```
walls[]:      { x1, z1, x2, z2, kind: "exterior"|"interior",
                openings: [{ type: "window"|"door", at: 0~1, w, h, sill? }] }
furniture[]:  { type, cx, cz, w, d, h, rot, color }
```

`openings.at` 是开口中心在墙长上的比例，这样墙段长度改了开口位置不会漂。
`furniture.type` 决定用哪些基元组合；未识别类型退化为单方块。
**阶段 7 编辑器必须支持 `openings` 和 `type`**——这是参考图带来的新要求。

### 组件

- `GlassWall.qml`：把墙沿长度切成若干实心段，窗段再拆成窗台下方 + 窗楣上方；
  顶边亮线整条画；窗/门框用细 Cube 拼成。段数 = 开口数 × 2 + 1，性能无压力。
- `Furniture.qml`：`Loader3D` 按 type 分派，`Part`/`Rod` 两个内联组件分别生成 Cube/Cylinder。
  部件按 role 用 `Qt.darker`/`Qt.lighter` 做明暗，不引入第二种色相。

### 近侧淡出的坐标约定（踩过坑）

相机在 pivot 的局部 +Z 处，pivot 绕 Y 转 `camYaw`，所以「中心→相机」的方向角是
`atan2(cos yaw, sin yaw) = 90° − yaw`，**不是 yaw**。用墙中点相对中心的方向角与它做夹角余弦，
`>0` 即近侧。第一版用 `angDeg + 90` 当法线判近侧，把远侧墙淡了、近侧墙留着。

只淡外墙：内墙淡了房间分界会消失。

## 关键技术结论（后续阶段直接复用，不要重新试错）

### 1. 相机：正交 magnification 是「放大倍数」，不是视锥尺寸

`OrthographicCamera` 的正交视锥高度 = `2 / magnification`。1 单位 = 1 厘米。

- 视口高 720px 时 `mag = 0.7` 让 10×7m 户型充满画面且留边（0.8 略溢出、0.5 只占一半）；
- 嵌入主界面后视口变矮，必须按 `mag = 0.7 × (effHeight / 720) / zoom` 缩放，
  否则场景被裁掉一半。`effHeight` 由宿主通过 `viewportBaseHeight` 显式传入
  （`view.height` 首帧为 0，直接用会报 `magnification must be greater than zero`）。

### 2. 相机装配：pivot → camera，不要用 `lookAt()`

`lookAt()` 是方法调用，QML 的 `eulerRotation` 绑定无法使用方法返回值。
正确做法是把相机作为 pivot 的子节点放在 +Z 轴，pivot 绕 X 轴转俯角、绕 Y 轴转偏航。

另一处早期 bug：写成 `eulerRotation.x: -root.camPitch`，而 `camPitch` 本身已是负数，
负负得正导致相机抬头看天、3D 一片空白。

### 3. `#Cube` 基元：1 单位 = 1 厘米，scale 直接等于米数

`#Cube` 边长 100 单位。因此 `scale: 1.0` 就是 1 米，`position` 要乘 100。
早期写成 `scale: sceneW * 100`，地板被放大成 1000 米，相机为装下它缩到极小，
正常尺寸的家具全部变成亚像素。

### 4. `data/FloorPlan.js` 不能加 `.pragma library`

加了 pragma 后，JS 返回的对象数组传给 `Repeater3D` 的 `model` **不会实例化任何委托**
（数据能读到，但 3D 里一片空白）。去掉 pragma 后正常。
后续由 Python 侧 `floorplan_store.py` 提供同结构数据时，这个坑自然消失。

### 5. `Camera.mapToViewport()` 有两个坑

- 返回的 `z` 是**相机到点的距离**（世界单位），不是 0~1 的归一化深度。
  写成 `vp.z < 1.0` 会让设备标记永远不可见。
- 它是普通函数调用，QML 无法据此建立依赖，相机一转动绑定就过期。
  必须用一个每帧递增的属性（`projTick`）手动驱动重算。

### 6. 家具与墙体完全程序化，不需要 glTF 管线

单色无纹理 → 全部用 `#Cube`/`#Cylinder` 拼出来。一个户型约 150~250 个方块，QtQuick3D 轻松处理。
改家具尺寸、颜色只改一个数字，热更新即可见。第一版不引入任何模型文件。

## 对后续阶段的影响

- **阶段 8（3D 数据驱动）** 的渲染层可以直接沿用 `FloorPlan3D.qml` + `GlassWall.qml` + `Furniture.qml`，
  只需把 `Plan.plan` 换成从 Python 注入的属性。
- **阶段 7（2D 编辑器）** 的范围要加两项：墙上开窗/开门（`openings`），家具从目录选类型（`type`）。
  这是参考图带来的硬要求，不是可选项。
- 透明排序没有成为问题，因此**不需要**为此降级为不模糊的半透明方案。

## 遗留问题

- 玻璃墙无真实模糊。参考图那种磨砂质感目前靠低不透明度 + 高 roughness 近似，
  要做真正的毛玻璃需要 `MultiEffect` 叠在 `View3D` 上，性能尚未测量。
- `.shots/` 目录曾出现工作区写入被拒（Windows 文件权限），已用 DSH 诊断脚本修复并验证。
