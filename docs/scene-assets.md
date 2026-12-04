# 3D 场景资产库

首批场景资源来自 [Kenney Furniture Kit](https://kenney.nl/assets/furniture-kit)。官方页面列出 140 个文件并标记 CC0；下载包内 `License.txt` 也注明 Creative Commons Zero 1.0，允许个人、教育与商业项目使用。模型作为本应用的场景组成部分随程序分发，不提供独立素材下载入口。

`app/qml/assets/kenney_furniture/` 保存 140 个原始 GLB、原始许可证文本和 `manifest.json`。原件共 1,960,832 字节，约 1.9 MB；每项记录来源文件名、字节数、SHA-256 和完整场景的包围盒，manifest 同时记录下载包 SHA-256。下载原包仅留在本机 `.tmp/`，不会进入版本库。

2026-11-26 已完成运行接入：目录映射 16 类家具，另在 `themed/` 生成 16 个蓝灰配色变体；样板户型使用 14 类、21 个实例，其中默认仅 `stove`、`washing_machine`、`toilet` 这 3 个家电实例加载 GLB，另外 18 个软装和柜体使用圆角程序化家具。`fridge` 保留在默认资产类型列表中供图库或户型覆盖，但样板当前没有其实例。沙发选用直排 `loungeDesignSofa.glb`。140 是入库原件数量，16 是当前可按类型选择的资源数量；重复摆放不会增加原始模型种类。

## 导入与运行边界

- `app/scene_assets.py` 是家具类型、原始文件和正面朝向修正的唯一手工选型表，不依赖 Qt；户型数据只保存 `type`、尺寸、位置与旋转。
- `tools/import_scene_assets.py` 离线校验原件哈希，调用 `tools/scene_glb.py` 遍历默认场景的节点层级，组合 TRS 或矩阵后按实际顶点计算整体包围盒。它为全部原件写入 `models[].bounds.min/max`，为选用模型生成配色变体，并把运行文件和朝向写入 `furniture_types`。
- 原始 GLB 的字节保持不变。配色只调整材质，十六进制 sRGB 转为 glTF 的线性 RGB，保留透明度、网格与节点变换；变体单独记录路径、字节数和 SHA-256。
- `AssetCatalog` 启动时读取 manifest，校验路径、文件存在性及有限、非退化的包围盒；不在启动时重新解析 140 个模型。`AssetFurniture.qml` 先居中并贴地，再修正朝向，最后按户型的米制尺寸换算到 Quick 3D 厘米；90° 修正会交换宽深的适配依据。`FloorPlan3D.assetTypes` 默认选择四类家电，`AssetFurniture.preferAsset` 可由图库或户型覆盖；默认样板因此保留柔和、连续的圆角软装轮廓。
- 无映射、缺文件、无效元数据或导入失败时使用 `Furniture.qml` 程序化回退；GLB 成功后释放回退几何。真实模型使用离线固定配色，户型中的 `color` 当前仅影响程序化回退。

整体包围盒必须来自离线场景解析。此前直接使用 `RuntimeLoader.bounds`，在多节点高柜上读到了局部范围，导致整柜被放大；`bookcaseClosedDoors.glb` 的回归固定检查整体范围 `[0, 0, -0.25]` 至 `[0.4, 0.85, 0]`。运行期不依赖 Qt 新版本的动态材质查询接口。

## 扩展与验证

从已有 140 个原件中扩展映射时，在 `app/scene_assets.py` 添加或更换选型，再运行以下离线命令。源和输出可以是同一目录，工具会校验现有原件、重算元数据和配色变体：

```powershell
.venv\Scripts\python.exe -X utf8 -m tools.import_scene_assets --source app/qml/assets/kenney_furniture
.venv\Scripts\python.exe -X utf8 -m tests.scene_glb_test
.venv\Scripts\python.exe -X utf8 -m tests.scene_assets_test
.venv\Scripts\python.exe -X utf8 -m tests
.venv\Scripts\python.exe app/qml/prototype/main.py --shot .shots/home-3d-assets-final.png
```

若增加新的家具类型，还需为缺资源时的表现扩展 `Furniture.qml`；当前未知类型仍可显示基础方块。引入另一套素材时应先独立保存一手来源、包内许可和原件校验值，再调整目录契约；不要覆盖 Kenney 的来源记录。

资产专项覆盖全部原件和变体的哈希、整体包围盒、多节点高柜、层级变换、导入可重复性、0/±90/180° 适配，以及缺文件、坏元数据、损坏 GLB 和回退释放。2026-11-26 全部 21 个隔离回归脚本通过；源码在 PySide6 6.12 / D3D11 下完成 1400×920 整屋截图 `.shots/home-3d-soft-furniture-final.png`，CLI 确认 `loaded=3/21 errors=[]`，无 QML 告警、退出码 0。独立图库/资产 wrapper 仍可验证完整目录的 21/21 加载合同；它不代表样板默认场景要把全部家具替换为 GLB。

此前 wheel 验证的 `21/21 个实例使用模型、0 回退` 属于视觉修复前的包，不能作为当前样板行为证据；待新的 soft-furniture wheel 重建后再记录其清洁解包结果。Nuitka 完整构建与产物启动尚未验证；上述结果也不代表最低声明版本 PySide6 6.7 已完成实机验收。

## 来源与后续素材

Kenney 包已核验的来源与许可证：

- [官方素材页](https://kenney.nl/assets/furniture-kit)
- [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)

KayKit 的 [Furniture Bits](https://kaylousberg.itch.io/furniture-bits) 和 [Restaurant Bits](https://kaylousberg.itch.io/restaurant-bits) 可作为未来的家具与厨房扩展来源；商品页分别列出 50+ 与 140+ 个模型并标注 CC0。当前尚未把这两包加入项目，下载地址需通过 itch.io 商品页获取。

Quaternius 的多个具体套件仍标记 CC0，但其[当前全站许可](https://quaternius.com/license.html)另有独立资产再分发限制；加入项目之前应核对具体下载包内许可证及获取日期，不能仅按素材页的 CC0 标签假设当前下载许可。

新素材仍须用 Qt Quick 3D 的 `RuntimeLoader` 在本机验证实际渲染。当前导入工具面向自包含的静态 glTF 2.0 GLB，不支持动画、骨骼、形变或外部纹理；它是本家具包的可重复构建步骤，尚不是通用模型导入器。
