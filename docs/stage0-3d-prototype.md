# 阶段 0 结论：3D 户型视觉原型

状态：**2026-11-25 按用户提供的 2800×1840 参考图重建；2026-11-26 完成成套 GLB 家具接入及实际 D3D11 整屋渲染验证**。
默认窗口为 1400×920，使用真实 QtQuick3D 几何；附件不参与运行，不作为背景贴图。
这是固定样板户型的视觉实现。阶段 7 已接入本地编辑器和存储，但真实家庭户型数据及房间/设备映射仍未完成。

```
.venv\Scripts\python.exe app/qml/prototype/main.py
```

独立预览不加载业务服务、账号或网络；完整应用使用 `run.py --frontend qml`，登录后显示同一个场景。
拖拽旋转、滚轮缩放、双击复位，左下设置或 `Ctrl+,` 展开视图工具；默认静止且隐藏样例设备标记。

可重复截图：

```powershell
.venv\Scripts\python.exe app/qml/prototype/main.py --shot .shots/home-3d-assets-final.png
# 可覆盖窗口与相机，用于对照标定
.venv\Scripts\python.exe app/qml/prototype/main.py --width 1400 --height 920 --pitch -39.5 --yaw 45 --shot .shots/home-3d-check.png
```

`--mag` 可覆盖自动取景。截图入口等待选用模型加载，输出 `[assets] loaded=...` 诊断；加载超时、导入错误、截图保存失败或 QML 告警均返回非零。非法输出目录在启动窗口前报错。

## 2026-11-26 家具资产接入结果

140 个 CC0 原始 GLB 已入库，16 类映射生成独立蓝灰材质变体，样板实际摆放 14 类、21 个家具实例。默认 `FloorPlan3D.assetTypes` 选择四类家电，样板实际加载 `stove`、`washing_machine`、`toilet` 3 个 GLB 实例；其余 18 个软装和柜体使用圆角程序化 `Furniture.qml`，保证床、沙发和柜体轮廓连续。`AssetFurniture.preferAsset` 可由图库或户型覆盖为模型。原件保留不改，包围盒在离线导入时按完整场景计算，运行时读取 manifest 并适配尺寸；缺文件、坏元数据和导入错误均回退到程序化组件。

| 验证项 | 结果 | 证据 |
| --- | --- | --- |
| 源码原生整屋渲染 | 通过 | PySide6 6.12、1400×920、D3D11；`.shots/home-3d-soft-furniture-final.png`，CLI `loaded=3/21 errors=[]`，无 QML 告警、退出码 0；production 假服务 smoke 的 header `opacity=1`、3/21 catalog preferred、18 soft fallback |
| 资产导入与运行合同 | 通过 | `scene_glb_test`、`scene_assets_test`；140 个原件及变体哈希、层级整体包围盒、高柜尺寸、旋转后贴地居中与回退释放 |
| 完整回归（2026-11-26 家具接入时） | 通过 | 当时 21 个隔离脚本全部通过，不访问真实账号或配置；阶段 7 后续新增用例，当前全套为 24 个 |
| 本轮 wheel 分发 | 待重建 | 旧 wheel 的 `21/21 模型、0 回退` 证据来自视觉修复前版本；需按 soft-furniture 默认策略重建后再核验资源字节与清洁解包 D3D11 渲染 |

本轮没有执行 Nuitka 完整构建，也没有重新做 FPS 基准；项目最低声明 PySide6 6.7 尚未单独实机验收。

## 2026-11-25 视觉基线验证记录

| 验证项 | 结果 | 证据 |
| --- | --- | --- |
| 原生渲染与构图 | 通过 | 1400×920、D3D11、MSAA VeryHigh，实际截图 `.shots/home-3d-reference.png`，无 QML 告警 |
| 输入与窗口适配 | 通过 | 原生窗口实测拖拽、滚轮正向缩放、双击复位、设置/Escape；1000×720 重新取景 |
| 场景与几何合同 | 通过 | `scene_geometry_test`、`scene_furniture_test`、`scene_runtime_test`；不访问真实配置或账号 |
| 热更新 | 通过 | 主窗口/独立预览监听 `prototype` 与共享 `scene`；保存仅替换一个窗口，独立桌面组件不受影响 |
| 历史分发基线（视觉修复前） | 通过 wheel 验证 | 28 个 QML/JS 与源码逐字节一致，含 Python 几何模块；解包后实际 D3D11 截图成功；该包不含当前 soft-furniture 默认策略 |

该次视觉基线未重做 FPS 基准或 Nuitka 完整产物验证。早期原型的 1280×720 / 100 FPS 记录不能代表当前圆角网格、AO 和阴影配置。

## 视觉语言（对齐参考图）

参考图的核心是**「剖开的玻璃盒子」**：墙体是磨砂半透明面板、没有竖挺，只有顶边一条亮白线；
近相机一侧的墙温和淡出，让视线直接进屋；窗和门是真正的开口，用白色细框勾出；
家具是多部件组合（沙发有坐垫/靠背/扶手，床有床垫/枕头/被子，桌有腿，椅有靠背）；
光照是冷蓝环境光 + 室内暖光、低强度软阴影与 AO。背景按参考采样绘制纵向蓝渐变和中央亮度分布。

### 数据模型

```
floor:        { w, d, color, outline?: [{x,z}],
                regions?: [{id, color, outline: [{x,z}]}] }
walls[]:      { x1, z1, x2, z2, kind: "exterior"|"interior"|"solid",
                color?, alpha?, edgeAlpha?, thickness?, height?, mullions?, nearFade?, panels?,
                openings: [{ type: "window"|"door", at: 0~1, w, h, sill?, mullions? }] }
furniture[]:  { type, cx, cz, w, d, h, rot, color }
```

`openings.at` 是开口中心在墙长上的比例，这样墙段长度改了开口位置不会漂。
`furniture.type` 在 `assetTypes` 命中时选择 GLB，或在 `preferAsset` 为假时选择程序化圆角家具；未识别类型退化为单方块。真实 GLB 使用离线固定配色，`color` 当前只影响回退家具。默认样板只将家电作为模型展示；阶段 7 编辑器能选择家具类型，但还没有提供 GLB/程序化模型的实例切换或材质编辑。
**阶段 7 的数据合同已覆盖 `openings` 和家具 `type`**——这是参考图带来的新要求。当前编辑器可添加开口并从类型目录放置家具，但还不能编辑单个开口或任意户型轮廓。

### 组件

- `FloorPlan3D.qml`：接收可注入的 `floorPlan`，管理视角、取景、光照与交互；默认使用样板 JS。
- `GlassWall.qml`：把墙按开口左右边界切片，再减去纵向开口并集，处理越界和相交开口；
  顶边与窗框使用细 Cube，不受光照影响，玻璃不投实心阴影。
- `AssetFurniture.qml`：按目录加载 GLB，使用离线整体包围盒居中、贴地、修正朝向并适配尺寸；`preferAsset` 允许场景按实例覆盖，成功加载后释放程序化回退。
- `app.scene_assets` / `app.qmlbridge.asset_catalog`：前者是无 Qt 的单一选型表，后者校验 manifest 并为 QML 提供本地路径、包围盒和朝向。
- `Furniture.qml`：资源缺失、元数据无效或 GLB 失败时，`Loader3D.sourceComponent` 按 type 懒加载 16 类程序化家具；
  `MetricModel` 统一局部坐标换算，`RoundedPart`/`Rod`/`Ellipsoid`/`FourLegs` 共用几何与材质约定。
- `app.qmlbridge.scene_geometry`：`FloorGeometry` 用耳切法生成凹轮廓厚底板并拒绝自交/自接触，
  `RoundedBoxGeometry` 生成家具圆角；薄桌面各轴单独限制半径，能保留水平胶囊轮廓。
- `app/qml/scene`：共享无业务依赖的头部与视图工具。主应用的温度来自真实设备，未知天气/空气等显示 `--`；
  参考中的 7°/27.5/50%/优仅用于独立演示。

### 近侧淡出的坐标约定（踩过坑）

相机在 pivot 的局部 +Z 处，pivot 绕 Y 转 `camYaw`，所以「中心→相机」的方向角是
`atan2(cos yaw, sin yaw) = 90° − yaw`，**不是 yaw**。用墙中点相对中心的方向角与它做夹角余弦，
`>0` 即近侧。第一版用 `angDeg + 90` 当法线判近侧，把远侧墙淡了、近侧墙留着。

只淡外墙：内墙淡了房间分界会消失。

## 关键技术结论（后续阶段直接复用，不要重新试错）

### 1. 相机：正交 magnification 是「放大倍数」，不是视锥尺寸

本项目 1 世界单位 = 1 厘米。当前 Qt/D3D11 的截图标定表明，投影长度近似为
`世界厘米 × magnification` 个逻辑像素，不能把早期文档的 `2 / magnification` 当作世界视锥高度。

现在先投影轮廓的地板底部及墙顶，按视口宽高同时约束倍率；`zoom` 乘以自动倍率，值越大画面越大。
首帧最小倍率限制为 0.01，避免零尺寸告警；不再使用原先反向的 `/ zoom`。

### 2. 相机装配：yaw pivot → pitch node → camera

`lookAt()` 是方法调用，QML 的 `eulerRotation` 绑定无法使用方法返回值。
相机放在局部 +Z，分别用父节点绕 Y 转偏航、子节点绕 X 转俯角。不能把两个旋转写在同一个节点后
假定其顺序：Qt 的 Euler 顺序会让左右等轴边产生不对称斜率，与参考图不符。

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

### 6. Python 圆角几何与 Qt 渲染线程

底板、墙和回退家具由程序化几何生成，正式家具加载随程序分发的本地 GLB；无需外部纹理或附件路径。自定义几何的公开尺寸为米，顶点输出已是厘米，
模型 `scale` 必须保持 1；内置 `#Cube`/`#Cylinder` 仍按基元规则缩放。

主应用和独立预览加载任何场景前必须调用 `register_scene_types()`。Python `QQuick3DGeometry` 与
threaded render loop 曾在实际 D3D11 渲染中发生同步等待，因此两个入口默认使用 `QSG_RENDER_LOOP=basic`，
保留硬件渲染。只做组件测试不能替代原生窗口截图验收。

## 对后续阶段的影响

- **阶段 8（3D 数据驱动）** 的渲染层可以直接沿用 `FloorPlan3D.qml` + `GlassWall.qml` + `AssetFurniture.qml`，
  已提供 `floorPlan` 注入口，后续仍需定义持久化格式、迁移规则与真实设备锚点。
- **阶段 7（2D 编辑器）** 已沿用此数据合同并接入本地 v1 存储；现阶段仍需完善开口/轮廓编辑、稳定对象 ID 和真实家庭户型映射，详见[阶段 7](stage7-floor-plan-editor.md)。
- 当前默认视角已实际验收；更多硬件、任意旋转角和透明叠层仍需持续验证。

## 外部家具模型

首批 140 个官方 Kenney Furniture Kit GLB 已随源码加入 `app/qml/assets/kenney_furniture/`，包内许可证明确为 CC0 1.0。原件总量约 1.9 MB，manifest 为每个文件记录 SHA-256 与默认场景整体包围盒，16 个选用模型另生成蓝灰材质变体。家具类型映射和统一包装已接入完整样板场景，程序化组件保留作异常/未映射类型回退。

不能用 `RuntimeLoader.bounds` 的局部结果直接推导多节点家具比例：高柜曾因此放大。当前离线工具组合节点层级的 TRS 或矩阵、遍历实际顶点计算整体范围；运行时先居中落地，再修正朝向，最后缩放到户型米制尺寸。完整场景包围盒、0/±90/180° 朝向修正及贴地居中已有回归覆盖。

来源和再加入模型的许可核查见 [场景资产库](scene-assets.md)。

## 遗留问题

- 玻璃墙无真实模糊。参考图那种磨砂质感目前靠低不透明度 + 高 roughness 近似，
  玻璃的空间折射/模糊尚未实现，不能用整幅 `View3D` 后处理模糊冒充逐墙毛玻璃。
- 家具使用成套低多边形模型，与参考图的软包曲面、胶囊茶几、局部阴影和细微材质仍有差异，不宣称逐像素完全相同。
- 真实家庭户型导入、账号/房间/设备映射尚未实现；当前本地存储使用静态样板的数据合同，默认不显示样例设备锚点。
