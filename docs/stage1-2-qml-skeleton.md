# 阶段 1–2：QML 骨架 + VM 层

状态：**通过**。`run.py --frontend qml` 可启动，默认前端仍是 QtWidgets。

## 产出

```
app/qmlbridge/           Python ↔ QML 桥接层（新包）
  __init__.py
  theme.py               ThemeBridge：si_theme 调色板 → QML context property "Theme"
  device_vm.py           DeviceVM：单台设备，三态开关 + 乐观更新标记
  app_vm.py              AppVM：登录 / 设备列表 / 轮询 / 开关 / 读数 / 图标
app/qml_app.py           QML 前端启动入口（HotReloader 在这里）
app/qml/app/             QML 源码
  main.qml               主窗口骨架
  components/
    GlassCard.qml        玻璃拟态卡片（所有浮层的统一样式）
    InfoCard.qml         左上角家庭信息卡
    SceneButtons.qml     右侧场景按钮列
    DeviceGrid.qml       底部设备网格
    ControlBar.qml       旋转 / 光照 / 缩放
    Toast.qml            轻提示
run.py                   新增 --frontend 选择器
```

## 架构决定

### 1. VM 用 QObject + Property/Signal，不用 QVariantMap

QML 需要类型稳定的属性和 `NOTIFY` 信号才能正确更新绑定；裸 dict 没有 `NOTIFY`，
改了值界面不会刷新。`DeviceVM` 暴露 `name / room / online / power / hasPower /
busy / metrics / icon`，每个都带独立信号，开关翻转时只有 `powerChanged` 发出，
不会触发整列重建。

### 2. 主题不复制调色板

`ThemeBridge` 直接读 `app.ui.si_theme.PALETTES`，两套前端共用同一份颜色定义。
主题切换链路：`ThemeController.theme_changed → ThemeBridge.refresh() → changed →
QML 全部绑定重算`。玻璃拟态常量（半透白、描边、圆角）作为 Property 一并暴露，
不随主题变化。

### 3. `qmlRegisterSingletonInstance` 在 PySide6 6.12 下不可用

该 API 的绑定参数校验有误：文档签名是 `(type, uri, major, minor, bytes, callback)`，
但按此传参被 `ValueError` 拒绝。改用 `setContextProperty`，QML 侧直接写 `Theme.xxx`，
不需要 import。缺点是 `Theme` 不能跨组件文件隐式共享——但 context property 本身
就是全局的，实际没有影响。

### 4. VM 完整镜像 QtWidgets 前端的三条开关规则

从 `MainWindow._on_power_clicked / _refresh_power_states / _apply_power_states` 照搬：
- **乐观更新**：先翻转再发请求，失败回滚
- **generation 防竞态**：`DeviceVM.gen` 在本地操作时递增，轮询结果回来时比对
  快照，过期则丢弃（否则用户看到"绿一下又变灰"）
- **离线设备不落记忆**：云端返回的是最后一次在线时的缓存，不可信

### 5. `apply_theme` 兼容 QGuiApplication

本阶段的 QML 前端使用 `QGuiApplication`，没有 `setStyleSheet` / `QToolTip`。
`apply_theme` 加了 `hasattr(app, "setStyleSheet")` 守卫，纯 QGui 环境只做调色板部分，
避免每次启动在 debug.log 中留下 `AttributeError`。
2026-11-29 接入基础托盘后，生产入口改用 Python 的 `QApplication` 支持原生菜单，
主界面仍为 QtQuick/Basic；上述守卫继续兼容纯 QGui 测试。当前边界见[阶段 6](stage6-qml-board.md)。

## 验收

| 验证项 | 结果 | 证据 |
| --- | --- | --- |
| 真实数据流打通 | 通过 | `.shots/stage1_05.png`：11 台真实设备、3 台开启、温湿度外显值、真实图标 |
| 主题桥接 | 通过 | 调色板 84 键（42 驼峰 + 42 原名），`card=#2a2c32`，`accent=#3dbba4` |
| 开关控制 | 通过 | 点击卡片开关 → `App.toggle_power` → 乐观翻转 |
| 热更新 | 通过 | 进程内实测 `_reload` 触发 1 次，watcher 监听 12 文件 + 5 目录 |
| 主前端不受影响 | 通过 | `tests/smoke_test.py` 等套件全绿 |

## 关键坑（后续阶段直接复用）

### 相机 magnification 必须按视口高度缩放

`FloorPlan3D` 嵌入主界面后视口只有 410px 高，而原型标定的 mag=0.5 是在 720px 下做的。
嵌入后场景被裁掉一半。修法：`autoMag = 0.7 × (effHeight / 720) / zoom`，
`effHeight` 由宿主通过 `viewportBaseHeight` 显式传入（`view.height` 首帧为 0）。

**基准值 0.7** 是在 720px 高度下重新标定的（`.shots/cal_*.png`）：
0.8 略溢出、0.5 只占一半。之前文档里写的 0.5 是旧坐标系下的值，已作废。

### `Start-Process` 后台启动测不了热更新

`run.py` 的 `__main__` 块在异常时调 `input()` 等回车，后台进程会卡在那里，
根本走不到 `app.exec()`。测热更新必须用进程内方式或前台运行。

### `Flow` 布局的设备网格在窄窗口下会换行

当前 `DeviceGrid` 用 `Flow`，宽度不足时自动换到第二行。阶段 3 改成 `GridView`
并加房间筛选后，这个行为要重新确认。

## 后续进度

阶段 3 的设备网格、完整卡片、离线状态、外显值、图标、房间筛选和拖拽排序已完成，
详情见 [阶段 3：设备网格 + 完整卡片](stage3-device-grid.md)。
