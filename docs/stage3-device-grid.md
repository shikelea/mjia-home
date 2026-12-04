# 阶段 3：设备网格 + 完整卡片

状态：**通过**。主界面已能按房间浏览全部真实设备，开关可控。

## 产出

```
app/qml/app/components/
  DeviceCard.qml    单台设备：图标 + 名称 + 副标题 + 圆形电源钮
  DeviceGrid.qml    房间筛选条 + GridView + 自定义滚动条
app/qmlbridge/app_vm.py
  visibleDevices    房间筛选 + 设置过滤 + 排序后的列表（GridView 直接绑）
```

## 镜像 QtWidgets 前端的规则

从 `MainWindow._visible_devices / _ordered_devices` 照搬，一条不少：

| 规则 | 实现 |
| --- | --- |
| 房间筛选（空 = 全部） | `current_room` 为空串时不按房间过滤 |
| 隐藏离线设备 | `settings_store.get_hide_offline_devices()` |
| 隐藏无功能设备 | `spec_has_published_functions()` 返回 `False` 才隐藏；`None`（spec 未拉取）视为有 |
| 在线优先 | 排序第一键 `(0 if online else 1)`，掉线自动沉底 |
| 手动拖拽顺序 | 第二键取 `get_device_order()` 的 rank；未记入的排已记入的之后 |
| 电源钮只给有开关能力的设备 | `DeviceVM.hasPower`，`None` = 确认无开关 |

## 卡片尺寸

**200×92**，与 `device_card.py` 的 `_CARD_FIXED_WIDTH/_CARD_FIXED_HEIGHT` 对齐。
一开始做成 150×84，名字被截成「Mi S…」——算下来文字区只有 32px。
`labels.width` 的算式要把图标、两侧留白、电源钮全扣掉，窄卡片放不下。

## 关键坑

### GridView 的 delegate 宽度就是 `width`，不是 `cellWidth`

`cellWidth` 只是格子尺寸（卡片 + 间隔），delegate 的 `width: 200` 不会被覆盖。
`labels.width` 里引用 `card.width` 是安全的，不需要 `onWidthChanged` 命令式重算。

### `ScrollBar` 默认样式在蓝色背景上很突兀

要自定义 `contentItem` + `background`：6px 宽、圆角、半透白。
不自定义时是一条白色竖条，和玻璃浮层完全不搭。

### `BusyIndicator` 需要 `import QtQuick.Controls`

`DeviceCard.qml` 一开始只 import 了 QtQuick，报 `BusyIndicator is not a type`，
连带 `DeviceGrid unavailable`、`main.qml` 加载失败——**一个组件缺 import 会让整条链挂掉**。

### `App` 为 null 的瞬态警告

QML 组件在 context property 注入前被预热时会报 `Cannot read property 'xxx' of null`。
不影响最终渲染，但会刷日志。`Connections` 加 `ignoreUnknownSignals: true` 可消掉
信号那条；属性访问的警告目前没消，是 Qt 的加载时序，暂时接受。

## 后续进度

阶段 4 的详情抽屉和动态属性控件已完成，见 [阶段 4：动态控件工厂](stage4-control-factory.md)。
