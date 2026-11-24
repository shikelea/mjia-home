# 阶段 5：对话框（改名 / 详情已完成）

状态：**进行中**。详情抽屉（阶段 4 提前完成）与改名对话框已完成并验证。

## 产出

```
app/qmlbridge/app_vm.py       rename_info / rename_device / renameRequested 信号
app/qml/app/components/
  ModalDialog.qml             居中模态底座：遮罩 + 实体面板 + 缩放淡入
  ModalTitle/Hint/Input/Button.qml  对话框通用控件（独立文件，内联 component 跨文件不可见）
  RenameDialog.qml            改名：留空或「恢复默认」还原云端名
app/qml_app.py                --rename-did <did> 调试参数
```

## 改名的数据流（与 QtWidgets 版一致）

1. `rename_info(did)` 返回 `{did, current, cloud, custom}`（对话框初始化）
2. 用户提交 → `rename_device(did, name)`：空串 = 删除本地覆盖
3. `name_override_store.set_name` 只写本地，**不回写云端**（设备名属账号数据）
4. VM 用 `cloud_name` 回填显示名，`devicesChanged` 广播

## 关键坑

### 1. QML 内联 `component` 跨文件不可见

`ModalDialog.qml` 里 `component ModalInput: Rectangle {...}` 在 `RenameDialog.qml`
里报 `ModalInput is not a type`。拆成同目录独立文件即可（同目录自动可见，
无需 import）。**通用控件一律独立文件。**

### 2. 子文件缺 `import QtQuick` 连锁失败

`RenameDialog.qml` 只写了 `import "."`，文件内的 `Item` 报 not a type，
整条加载链挂掉。每个 QML 文件都要自带完整的 import。

### 3. 自定义组件上调用 `selectAll()` 不存在

`ModalInput` 是包着 `TextInput` 的 Rectangle，外部调 `selectAll` 需要在
组件里显式 `function selectAll(): void { input.selectAll() }` 转发。

### 4. 调试入口与 UI 走同一信号链

`--rename-did` 不直接操纵 QML 对象，而是 emit `App.renameRequested(did)`，
由 main.qml 的 Connections 弹对话框——保证测试路径 = 用户路径。

## 验收证据

`.shots/stage5_rename.png`：改名对话框——提示「留空或点『恢复默认』可还原为『大灯』」、
输入框全选态、恢复默认/取消/确定三按钮。

## 待办（阶段 5 剩余）

- 定时任务对话框（schedule_store + scheduler 已有，QML 侧待接）
- 设置对话框（settings_store 的十几个设置项）
## 进度更新

- 设置对话框已完成（第一版）：主题模式三选一、隐藏离线/无功能、最小化到托盘、
  启动静默、检查更新。全部 Property 直读 + Slot 写回 + settingsChanged 广播；
  「跟随系统」选中态用主题色高亮。界面缩放/托盘列数/主题色选择等多重启项后续补。
- 场景执行已完成：AppVM.load_scenes / run_scene（执行中忙碌态 + 完成失败 Toast），
  SceneButtons 用真实云端场景（本账号验证：单场景「灯全关」正常显示）。
  设备列表落地后自动预取，与主前端一致。
- 定时任务对话框已完成：列表（启停开关 + 删除 + 设备已移除标注）+
  新增行（设备下拉 / HH:MM 输入校验 / 开关切换）。Scheduler 每 10s tick，
  执行语义镜像 main_window（防同日重复、错过不补执行、设备移除跳过）。

状态：**通过**。

## 定时对话框的关键坑

### Slot 调用作 model 只求值一次

`Repeater { model: App.list_schedules() }` 在绑定时求值一次后**永远不更新**——
插入规则后列表仍然空白。必须改成 `Property("QVariantList", getter, notify=Signal)`，
CRUD 后 emit 信号。这与 DeviceVM 的设计一致：**凡是会变的列表一律 Property + Signal，
Slot 只用于动作和一次性查询。**

### DeviceVM 缺 did Property

QML 侧 `App.devices[0].did` 返回 undefined——`did` 原来只是 Python `@property`，
不是 Qt Property。暴露 `did = Property(str, ..., constant=True)` 后正常。
**凡是 QML 要读的属性都必须是 Qt Property，Python property 不映射。**

### 调试钩子必须走产品路径

直接调 `schedule_store.add()` 绕过了 VM 的信号发射，QML 不刷新；
改成调 `vm.add_schedule(...)`（与 UI 点击完全同一条路径）后正常。
