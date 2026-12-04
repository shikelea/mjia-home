# 阶段 4：动态控件工厂

状态：**通过**。点击设备卡片打开详情抽屉，按 spec 元数据动态生成控件，真实值回填。

## 产出

```
app/qmlbridge/detail_vm.py     PropVM（单属性）+ DeviceDetailVM（面板）
app/qml/app/components/
  PropControl.qml              按 kind 分派的控件工厂
  DeviceDetailDrawer.qml       遮罩 + 右侧面板抽屉
app/qml_app.py                 --open-did <did> 调试参数（截图验证用）
```

## 分派规则（镜像 prop_widgets.build_prop_section）

| kind | 条件 | 控件 |
| --- | --- | --- |
| switch | bool 且可写 | 开关行（名称 + 状态文字 + 胶囊开关） |
| enum | 可写且有 value_list | 枚举网格（选中态用主题色高亮） |
| slider | 可写且有 range（int/uint/float） | 滑块，松手才写入 |
| text | 可写字符串 | 输入行 |
| pill | 可写但无语义（mode/flow） | 状态胶囊，避免暴露无意义输入框 |
| readonly | 不可读 / 只读枚举 | 只读展示 |

主滑块（亮度/色温，`is_primary_slider` 规则）排序置顶。

## 关键坑

### 1. lambda 闭包捕获——`did` 不存在

`_on_loaded(detail)` 里写 `lambda: self._service.read_props(did, names)`，
但 `did` 不是这个作用域的名字（参数叫 `detail`），抛 `NameError` 被 JobExecutor
的回调异常保护吞掉，表现为「控件出来了但值全是 —」。修成 `detail.did`。
**教训：JobExecutor 吞回调异常是特性（防拖垮投递），调试时要主动看 warning 日志。**

### 2. PySide6 的 `Property("QObject")` 返回 undefined

`detail = Property("QObject", _get_detail)` 在 QML 侧拿到 undefined。
改为直接把 `DeviceDetailVM` 实例作为第二个 context property `"Detail"` 注入。
QObject 类型 Property 在 PySide6 6.12 的转换不可靠，**跨 VM 引用一律用 context property**。

### 3. Qt 6 的 Slider 没有 `released` 信号

用 `onPressedChanged`（pressed 变 false 时写入）代替，同样实现「拖动中不连发」。

### 4. 实体面板不能用玻璃色

抽屉面板底色是浅色主题的 `#f2f3f5`，而玻璃文字是白色——白字压浅底完全不可见。
**约定**：`glass*` 系列只用于 3D 蓝色背景上的浮层（那种背景恒为中深蓝）；
`panel*` 系列（windowBg/surface/textPrimary）用于抽屉、对话框等实体面板。
ThemeBridge 现在暴露两套语义色，QML 侧按场景选择。

### 5. 属性标签的三级兜底

spec 的 desc 常是「lowest-brightness / 最低亮度千分比-0恢复默认」长串：
先查内置短名表 → 再查 `spec_zh.prop_desc_zh` 兜底表 → 最后取 desc 中「/」后的中文段。

## 验收证据

`.shots/stage4_detail4.png`：大灯（lemesh.light.wy0c15）详情——
亮度 100 / 色温 6500 滑块位置正确、电源「开启」、模式「色温模式」枚举高亮、
默认上电状态「上电打开」高亮，全部来自真实设备状态。

## 后续进度

阶段 5 的设置、定时、改名与场景流程已完成，见 [阶段 5：对话框](stage5-dialogs.md)。
