# MiHome-Windows 全面审查（2026-12-01）

## 范围与方法

- 范围：当前工作区，包括 68 个已修改文件和 336 个未跟踪文件。覆盖 `app/core`、QML 前端与桥接层、户型编辑器与 3D、QtWidgets 前端、测试与构建。
- 只读审查：没有改动代码，没有读取 `auth.json` 等用户数据，没有向真实设备发送命令。
- 验证：逐条阅读调用链。部分结论另用离屏 QML、node 执行编辑器 JS 几何函数、直接调用 `validate_plan` 复现。P0 和多数 P1 已二次核对源码。
- 标注：「已确认」表示读码确认了调用链或已复现；「推断」表示触发条件未实测。性能数字来自隔离数据目录下的离屏合成测量，不代表真实网络或 GPU 帧率。
- 完整回归 `python -X utf8 -m tests` 当前 51/51 通过。下列问题大多落在测试没有覆盖的路径上。
- 文档里已记录的问题（普通动作无 pending、挂件超出屏幕、uiScale 下限、入口默认前端不一致、QML 检查更新开关无效、同步全量校验等）不再重复，除非代码与文档说法不符。

严重度：P0 崩溃、数据丢失或安全问题；P1 用户可见的错误行为；P2 有实际代价的债务或性能问题；P3 次要问题。

## 一、优先处理

| # | 问题 | 位置 | 级别 |
| --- | --- | --- | --- |
| 1 | 336 个文件未纳入 git（其中代码和文档约 2.9 万行），68 个文件有未提交修改，本地 main 还领先远端 2 个提交未推送。磁盘故障或误操作会丢失整个 QML 前端 | 仓库 | 流程风险 |
| 2 | 小型 JSON 存储读到损坏、带 BOM 或新版本的文件时静默回落默认值，下一次保存覆盖原文件 | [_json_store.py:115](../app/core/_json_store.py) | P0 |
| 3 | 认证文件读取失败（包括权限错误）时，第二次构造 `mijiaAPI` 没有保护，启动崩溃 | [service.py:175](../app/core/service.py) | P0 |
| 4 | 断网与未登录无法区分。开机自启网络未就绪时弹扫码；取消后提示「即将退出」，实际隐藏到托盘，且再无登录入口 | [service.py:202](../app/core/service.py)、[main_window.py:795](../app/ui/main_window.py) | P1 |
| 5 | `ThemeController` 启动时不读取已保存的主题，固定深色或浅色会被系统配色变化覆盖。两套前端都受影响 | [theme_service.py:85](../app/ui/theme_service.py) | P1 |
| 6 | QML 详情页的 `toastRequested` 没有任何连接，属性写入失败、动作执行成功或失败全部静默 | [detail_vm.py:548](../app/qmlbridge/detail_vm.py) | P1 |
| 7 | QML 每次开关或轮询都发出列表级 `devicesChanged`，多个视图整表重建：滚动归零，拖动中的亮度滑块被销毁 | [app_vm.py:1313](../app/qmlbridge/app_vm.py) | P1 |
| 8 | Widgets 定时任务按「设备名 · 房间」文本反查设备，同名设备会绑到第一台，每天操作错的实物 | [schedule_dialog.py:267](../app/ui/schedule_dialog.py) | P1 |
| 9 | Widgets 托盘的开关状态不回传、不被轮询，会被主窗轮询的旧值覆盖，可能从托盘重复发送同一状态 | [quick_window.py:643](../app/ui/tray/quick_window.py) | P1 |
| 10 | 户型编辑器接受、存储层拒绝：「暂不命名」写入空名称；家具贴墙判断的容差两边不一致。保存失败的提示又常在可视区外 | [FloorPlanEditor.qml:883](../app/qml/scene/FloorPlanEditor.qml) | P1 |

## 二、BUG

### 2.1 核心层（app/core）

**C1 [P0] 小型存储静默重置后覆盖原文件**（已确认）
[_json_store.py:115-119](../app/core/_json_store.py)，以及 `schedule_store`、`settings_store`、`board_store`、`tray_store`、`workbench_store` 的 `load`。
- 触发：JSON 解析失败（包括记事本另存为 UTF-8 BOM，`read_text(encoding="utf-8")` 保留 BOM 字符，`json.loads` 随即报错）、`version` 不是 1（旧版程序读新版文件）、devices 列表混入非字符串。
- 后果：整份文件按默认值处理，不写日志。用户随后任意改一次设置或新增一条定时，原文件就被整份替换。
- 对比：`floor_plan_store.py:737-743` 拒绝读取并保留原文件，五个小存储没有采用同一合同。
- 建议：解析失败时把原文件改名为 `*.corrupt-<时间>` 并记日志；版本更新时拒绝写入。

**C2 [P0] 认证文件隔离失败时启动崩溃**（已确认）
[service.py:175-189](../app/core/service.py)
- `except` 把 `OSError`（权限不足、文件被占用）也当作「文件损坏」。改名失败被 `pass` 吞掉后，又无保护地第二次构造 `mijiaAPI(...)`。文件仍不可读，异常穿出 `MijiaService.__init__`，正是注释想避免的「无声退出」。
- 反过来，改名成功时，一份有效、只是暂时读不了的凭据被挪成 `auth.json.corrupt`，用户被迫重新扫码。仓库里的 `acl-recovery/` 说明 ACL 问题真实出现过。

**C3 [P1] 断网被当作未登录**（已确认）
[service.py:202-207](../app/core/service.py)；上游 `mijiaAPI/apis.py:84-89`
- 上游 `available` 吞掉所有异常，服务层再统一返回 `False`。Widgets 在静默启动时也会弹出模态扫码窗（见 W3），QML 进入未登录状态。两端都不再启动轮询和定时任务。
- 建议：先判断网络错误（`requests.ConnectionError`/超时），走「离线，稍后重试」状态，而不是登录流程。
**C4 [P1] 一批读数失败，所有设备的副标题被清空并写进缓存**（已确认）
[service.py:887-893](../app/core/service.py)、[app_vm.py:1464-1475](../app/qmlbridge/app_vm.py)、[main_window.py:1796-1809](../app/ui/main_window.py)
- 任意一批请求异常，`read_metrics` 就返回全 `None` 的「成功」结果，同一次调用里前几批已经读到的值也一起丢掉。
- 两端随后都 pop 掉已有的温湿度副标题，Widgets 还会立即 `device_cache.save`。一次网络抖动会让副标题消失 5 分钟。

**C5 [P2] 定时任务按执行时刻复核分钟，排队跨过分钟就被丢弃**（机制已确认，频率推断）
[schedule_coordinator.py:59-71](../app/core/schedule_coordinator.py)
- tick 每 10 秒一次，在规则所在分钟内提交任务；真正执行时又要求 `HH:MM` 与规则时间完全相等。控制队列只要有一个在途请求跨过分钟边界（读超时 30 秒，加上上游每次 0.5 秒 sleep），任务就返回 `(False, None)`，之后只报「错过」。
- 执行器已经支持 `deadline`，这里没有用。建议改成「提交时间在该分钟内，且执行时距规则时刻不超过 N 秒」。

**C6 [P2] UpdateChecker 在裸线程里发 Qt 信号**（推断）
[update_checker.py:89-98](../app/core/update_checker.py)
- 这正是 `jobs.py:18-20` 注释里说的「退出阶段偶发访问越界」的写法。关于页把 checker 挂在对话框下，对话框关闭或退出时请求还在途（最长约 13 秒），worker 会对已销毁的对象 emit。

**C7 [P2] `_normalize_api_locale` 对已建立的会话不生效**（已确认）
[service.py:70-100](../app/core/service.py)
- `session.headers` 里的 User-Agent 和 locale Cookie 在上游构造时已经固定，这里只改了 `auth_data["ua"]` 和 `api.locale`，没有重建会话。docstring 写的「每次启动都重建一次请求头」不成立。
- 每次启动随机生成一个新 UA，并在下次刷新时落盘，设备指纹反复变化，可能触发风控。

**C8 [P3] 其他核心层缺陷**
- 设置写盘失败后，新值仍会被读到：版本不匹配时返回 `dict(_DEFAULTS)` 浅拷贝，缺键时 `setdefault` 塞入的是共享可变对象，`set_metrics_selection` 原地修改它（[settings_store.py:67-71](../app/core/settings_store.py)、`180-185`）。已确认。
- 用户选了 `humidity` 属性，副标题却为空：`humidity` 与兜底的 `relative-humidity` 映射到同一个 (siid, piid)，`key_to_metric` 被后者覆盖（[service.py:839-863](../app/core/service.py)）。已确认。
- 规格确认不存在（`GetDeviceInfoError`）与网络失败一样返回 `None`：这类设备每 60 秒请求一次 miot-spec.org，永不停止；「隐藏无功能设备」对它无效；点开关一直提示「规格暂不可用」（[service.py:754](../app/core/service.py)、`1019`）。已确认。
- 图标 URL 拉取失败后以 `None` 写入缓存，本次运行内不再重试；每个型号都整份重写 `device_icons.json` 并 fsync（[service.py:1124-1129](../app/core/service.py)）。已确认。
- 多路开关的 `.sN` 后缀匹配失败时兜底到 `props[0]`，会控制父设备的第 1 路（[service.py:790-799](../app/core/service.py)）。推断。
- 批量读开关按下标兜底对齐：云端少返回一项时结果整体错位，A 设备显示 B 设备的状态（[service.py:668-670](../app/core/service.py)）。推断。
- 源码模式的 `app.log` 不轮换（只给 `debug.log` 加了轮换），且上游 logger 的 StreamHandler 让每条日志重复写一份（[diagnostics.py:95-108](../app/diagnostics.py)）。已确认。

### 2.2 QML 前端与桥接层

**Q1 [P1] 详情页的写入、动作结果提示全部丢失**（已确认）
[detail_vm.py:259](../app/qmlbridge/detail_vm.py)、`548`、`568`、`572`；[main.qml:770-775](../app/qml/app/main.qml)
- `DeviceDetailVM.toastRequested` 在全仓库没有连接，`main.qml` 只监听 `App`。属性写入失败只是静默回滚，动作执行没有任何反馈。

**Q2 [P1] 打开任何设备详情都会取消主窗口最大化**（已确认）
[main.qml:780](../app/qml/app/main.qml)，同类还有 `main.qml:511`、[DetachedDeviceWindow.qml:36](../app/qml/app/components/DetachedDeviceWindow.qml)
- `onDetailOpened` 无条件调用 `win.showNormal()`。`single_instance.activate_window` 已经正确地只在最小化时才还原，这里没有复用它。

**Q3 [P1] 开关和轮询触发列表级重建**（已确认）
[app_vm.py:1313](../app/qmlbridge/app_vm.py)、`1327`、`1338`、`1370`、`1411`、`906`
- 每次乐观更新、请求完成、轮询变化都 emit `devicesChanged`。依赖它的视图（`DeviceGrid`、两份 `RoomDevicePanel`、挂件、挂件管理窗、定时对话框、灯光浮层）整表换 model。
- 后果：滚到底部点一下开关，列表跳回顶部，请求完成时再跳一次；拖动卡片亮度滑块期间任一设备状态变化，delegate 被销毁，松手时的写入丢失；每次重建都在 `Component.onCompleted` 里重新调用 `load_card_brightness`，读取失败的设备形成隐式重试循环。
- 定时对话框的设备下拉框模型被替换，若 currentIndex 被重置，规则可能建到错误设备上（推断）。
- `DeviceVM` 已有逐字段 notify；列表信号唯一的消费方 `deviceCount`/`onCount` 在 QML 里没有使用。文档说「设备状态通知不重建列表」，只对托盘和首页网格成立。
**Q4 [P2] 其他 QML 缺陷**
- 桌面挂件只会变大：`onHeightChanged` 把 `expandedHeight` 锁成当前高度，之后取 `max(contentHeight, expandedHeight)`；宽度也取 `max(列宽, 启动时保存的宽度)`。减少设备或列数后留下空白，并写回配置（[BoardWindow.qml:28-34](../app/qml/board/BoardWindow.qml)、`73-77`）。已确认。
- 启动动画没有超时兜底：遮罩 z=2000000、带全屏 `MouseArea`，只有 Logo 图片和 Canvas 都就绪才开始播放、播完才收起。缺图或加载失败时主窗口（含登录层）永远无法点击（[StartupOverlay.qml:16](../app/qml/app/components/StartupOverlay.qml)、[MiHomeLogo.qml:11-12](../app/qml/app/components/MiHomeLogo.qml)）。代码已确认，触发属推断。
- 普通设备的属性控件不检查离线和「未读到值」：`loaded=false` 时点开关会写入 `true`；文本框每次失焦都写入；滑块只点不拖，松开也写一次（[DeviceControlPage.qml:200-207](../app/qml/app/components/DeviceControlPage.qml)、[PropControl.qml:110](../app/qml/app/components/PropControl.qml)）。已确认。
- 3D 房间卡片的亮度只读一次：`_card_brightness_attempted` 命中后直接返回，详情里改亮度也不通知卡片。用户从旧值开始拖，会写入意外的亮度（[app_vm.py:1142](../app/qmlbridge/app_vm.py)）。已确认。
- 慢点击（按住超过 450ms）在不可编辑时被吞掉：连接了 `onPressAndHold` 却没有设置 `mouse.accepted = false`，松开不再发出 `clicked`（[HoldToEditArea.qml:24-31](../app/qml/app/components/HoldToEditArea.qml)）。推断，未运行验证。
- 静默启动且凭据失效时，`onLoginRequired` 只调用 `loginDialog.begin()`，不显示窗口。二维码在隐藏窗口里，`qr_login_wait` 还在共享控制队列上阻塞约两分钟（[main.qml:791](../app/qml/app/main.qml)）。已确认。

### 2.3 户型编辑器与 3D

**F1 [P1] 「暂不命名」写入空名称，保存和「前往生成」都失败**（已复现）
[FloorPlanEditor.qml:883](../app/qml/scene/FloorPlanEditor.qml)；[floor_plan_store.py:497](../app/core/floor_plan_store.py)、`69-72`
- 编辑器把空名称当成合法状态（`1017` 行显示为「未命名房间」），存储层却要求 `name` 非空。独立原型弹窗只有这一个按钮，给房间「命名」必然导致无法保存。
- `tests/floor_plan_editor_test.py:891-895` 只断言发出了保存信号，没有经过存储层。

**F2 [P1] 家具贴墙放置：编辑器接受，存储层拒绝**（已复现）
[FloorPlanGeometry.js:872-884](../app/qml/scene/FloorPlanGeometry.js) 与 [floor_plan_store.py:344-355](../app/core/floor_plan_store.py)
- JS 的平行轴判断没有容差，Python 有 ±1e-9。家具的放置、移动、旋转、改尺寸只走 JS 校验，不调用 `planValidator`。
- 复现：空白楼层（墙厚 0.08 m）、4×4 m 房间、0.72 m 宽的冰箱放在 cx=0.4（网格吸附可直接得到）。JS 判定不碰墙，`validate_plan` 报 `furniture[0] intersects walls[3]`；对侧 cx=3.6 时 JS 反而拒绝。
- 用户要到保存时才失败，看到的是英文加数组下标的错误。

**F3 [P1] 家具「移动中」改尺寸会弄乱撤销历史**（已确认）
[FloorPlanEditor.qml:2220](../app/qml/scene/FloorPlanEditor.qml)、`1163-1183`、`1132-1146`
- 点击家具必然进入跟随鼠标的移动模式，检查器里的宽、深、高 ± 按钮不会先结束移动。改尺寸的 `snapshot()` 把未确认的中间状态压进撤销栈，确认移动时又压一次移动前状态。
- 结果：第一次撤销同时撤掉移动和改尺寸，第二次撤销落到用户从未确认过的位置。改尺寸后按 Esc 取消移动，会连改尺寸一起回滚。

**F4 [P1] 拖动节点或共享墙回到起点时停在差一格的位置**（已确认）
[FloorPlanGeometry.js:365-366](../app/qml/scene/FloorPlanGeometry.js)、[FloorPlanEditor.qml:415-432](../app/qml/scene/FloorPlanEditor.qml)
- 目标等于起点时 `moveVertex` 返回 `null`，共享墙偏移为 0 时直接 `return false`，草稿不复位，停在上一帧。松手后这一格偏移被记为一步撤销。

**F5 [P2] 自由墙楼层分割房间会丢掉名称和米家绑定**（已复现）
[WallLayout.js:149-156](../app/qml/scene/WallLayout.js)
- 在已绑定房间中间画墙后，`rebuild` 按 ringKey 找不到匹配，两半都变成「未命名房间」，ID 是新的，绑定也没了。`docs/room-bindings.md` 说「分割时原区域保留绑定」，只对旧样板路径成立；新楼层和「清空楼层」后走的都是自由墙路径。

**F6 [P2] 其他编辑器缺陷**
- 拖门窗用光标的绝对投影作为新中心，按在门边缘时第一帧最多跳约 0.53 m；没有拖动阈值，单击的 1px 抖动也会记一步撤销并把草稿标记为未保存（[FloorPlanEditor.qml:2313-2316](../app/qml/scene/FloorPlanEditor.qml)、`639-661`）。
- 文件被外部改过之后无法保留草稿：「重新载入」会关闭编辑器并丢掉草稿，「另存为新视图」复制的是已保存版本而不是草稿（[floor_plan_controller.py:115](../app/qmlbridge/floor_plan_controller.py)）。
- 独立原型编辑器的「退出」直接丢弃未保存草稿：`onCloseRequested() { win.editorOpen = false }`（[prototype/main.qml:264](../app/qml/prototype/main.qml)）。它和主程序写同一个 `floor_plan.json`。
- 自由墙楼层的 2D 画布把所有墙端点的凸包画成地板，L 形户型的缺口在 2D 里显示为地面，却放不了家具；「编辑边界」在凸包顶点上画手柄（[WallLayout.js:160](../app/qml/scene/WallLayout.js)）。
- 未闭合墙稿时 outline 为 `[]`，3D 的「当前楼层尚未设计」提示叠在已渲染的墙上（[FloorPlan3D.qml:87-90](../app/qml/prototype/FloorPlan3D.qml)）。
- 3D 旋转中心取 floor 的 w/d 中心，而空白楼层从 10×10 起步只增不减。在角落画小户型时，旋转中心偏离数米，房子会甩出画面（推断，未在 GPU 窗口实测）。
### 2.4 QtWidgets 前端

**W1 [P1] 主题模式启动时没同步，系统配色变化会覆盖用户选择**（已确认）
[theme_service.py:83-87](../app/ui/theme_service.py)、`106-115`；[main_window.py:305](../app/ui/main_window.py)；[qml_app.py:84](../app/qml_app.py)
- 启动时 `apply_theme(get_theme_mode())` 应用了已保存的主题，但控制器内部仍是 `self._mode = MODE_SYSTEM`。系统深浅色切换时，`if self._mode != MODE_SYSTEM: return` 拦不住，应用跟着系统变。设置文件里仍是「深色」，重启后又切回来。QML 入口的构造方式相同。

**W2 [P1] 托盘快捷窗的开关状态与主窗不同步**（机制已确认，未实机复现）
[quick_window.py:643-673](../app/ui/tray/quick_window.py)、`264-274`；[main_window.py:1659-1675](../app/ui/main_window.py)、`1739`
- 托盘自存一份 `_known_power`，下发成功后只改副本，没有像挂件那样回传。主窗每 3 秒轮询后调用 `_update_tray_devices()`，用主窗的值覆盖托盘副本；而主窗只轮询当前房间和挂件的设备，不轮询托盘里的设备。
- 后果：托盘把设备打开，3 秒后副本被重置为「关」，按钮可能仍显示「开」。再点一次，计算出的目标是 `not False`，又发了一次「开」。

**W3 [P1] 扫码登录取消后提示「程序即将退出」，进程实际隐藏到托盘继续运行**（已确认）
[main_window.py:795-796](../app/ui/main_window.py)、`2686-2697`
- `self.close()` 进入 `closeEvent`，默认开启「关闭到托盘」，于是只执行了 `hide()`。之后轮询不会启动，从托盘打开是空列表，没有任何登录入口。`qr_login_wait` 还继续占用唯一的工作线程和服务锁，最长约 2 分钟。

**W4 [P1] 定时任务按文本反查设备，同名设备绑到第一台**（已确认）
[schedule_dialog.py:152](../app/ui/schedule_dialog.py)、`267-275`
- 下拉标签不带家庭，`_resolve_device` 不看 `currentIndex()`，按「设备名 · 房间」找到第一台就返回。同一房间两台同型号、默认中文名的设备很常见；跨家庭同名房间也一样。

**W5 [P1] 打开「管理桌面挂件」时在 GUI 线程同步请求云端**（已确认）
[main_window.py:1269-1275](../app/ui/main_window.py)
- `_scenes is None` 时直接调用 `self._service.scene_list(None)`。关闭了场景选项卡、切换家庭后、场景加载失败或进行中都会命中。这个调用要拿服务锁、等在途的后台任务，断网时界面冻结到请求超时。托盘管理窗做同样的事走的是 jobs 异步。

**W6 [P1] 详情面板写入失败时显示「加载失败」，控件不回滚**（已确认）
[workbench_panel.py:964-970](../app/ui/workbench_panel.py)、`1091-1104`
- 写入出错后调用的 `_show_error` 是给「详情加载失败」用的，会显示加载区和转圈指示器，弹窗打开期间不再隐藏。失败后不回读，`_last_written` 在 10 秒内忽略与写入值不同的读数，滑块停在失败的值上。

**W7 [P2] 其他 Widgets 缺陷**
- 状态明细面板的开关 lambda 捕获构造时的状态（`lambda did, c=card, s=state: ...`），第二次点击显示的状态是错的；没有忙碌保护，连点会排队交替的开关命令（[status_panel.py:197-212](../app/ui/status_panel.py)）。已确认。
- 首选音箱暂时离线时，语音指令执行 `set_default_speaker_did("")`，永久清空用户的默认音箱；主窗路径没有用 `persist` 包裹，写盘失败会让后面的 `submit` 不执行，指令丢失（[main_window.py:1481-1492](../app/ui/main_window.py)、[quick_window.py:362-369](../app/ui/tray/quick_window.py)）。与架构文档「离线回退不改偏好」矛盾。已确认。
- 从挂件打开详情并改名：`_BoardCard.mouseReleaseEvent` 先同步打开模态详情，改名触发挂件 `_rebuild()`，卡片在详情的事件循环里被删除，关闭详情后再调用 `super().mouseReleaseEvent` 抛 RuntimeError（[widgets_board.py:2124-2128](../app/ui/widgets_board.py)）。机制已确认，未运行复现。
- 从托盘打开的设备详情没有连接任何回传信号：改名、改外显值、开关后，主窗、挂件、托盘和缓存都不更新（[tray/controller.py:208-219](../app/ui/tray/controller.py)）。已确认。

## 三、UI 逻辑问题

### 3.1 多入口行为不一致

- **[P2] QML 分出设备窗口后，所有入口打开的详情都跑到分出窗口里**：`if (win.roomDevicesDetached) { detachedDevices.presentDevice(); return }` 不区分来源。在主窗首页点卡片，详情在另一块屏幕上弹出并抢焦点（[main.qml:777](../app/qml/app/main.qml)）。与文档「在所属窗口的 Overlay 中呈现」不符。
- **[P2] QML 挂件只显示主窗口当前家庭的设备**：主窗切换家庭后，挂件里其他家庭的设备全部消失，并提示「尚未选择设备」；管理窗也只能列出当前家庭的设备，「N 项已选」却把看不见的也算进去（[BoardWindow.qml:19-25](../app/qml/board/BoardWindow.qml)）。
- **[P2] Toast 只存在于主窗口**：QML 的 Toast 在 Overlay 下方，设备弹窗打开时提示被暗层挡住；挂件和分出窗口的失败提示出现在可能已隐藏的主窗口里；不换行，长错误文本被裁掉（[Toast.qml](../app/qml/app/components/Toast.qml)）。Widgets 同样：托盘常驻时定时任务的成功、失败、错过提示都看不到，`app/ui` 里没有任何 `QSystemTrayIcon.showMessage`（[main_window.py:895-917](../app/ui/main_window.py)）。
- **[P3] Widgets 四条开关路径的反馈各不一样**：主窗失败弹模态 QMessageBox，挂件用 Toast（状态未知路径失败不提示），托盘静默回滚，明细面板没有忙碌态。
- **[P2] Widgets 手动刷新或关闭设置窗（包括点取消）会把用户刚收起的挂件重新弹出**：两处都无条件调用 `_apply_board_enabled()`（[main_window.py:992](../app/ui/main_window.py)、`1424`），与 `hide_by_user`「只是本次收起」的承诺矛盾。
### 3.2 加载、错误与空状态

- **[P2] QML 首次加载没有真正的加载态**：`loggedIn` 包含 LOADING，全屏加载层的「正在获取设备列表…」分支永远走不到，首次登录无缓存时首页显示「还没有设备」（[main.qml:570](../app/qml/app/main.qml)、`585`）。
- **[P2] QML 后台刷新复用 LOADING 状态**：刷新期间托盘显示「请先在主窗口登录并加载设备」；首页网格 `editable` 变 false，触发 `resetInteraction()` 把滚动归零；3D 里未绑定区域的「空面板 + 绑定提示」被重置成全屋设备，违背文档「不沿用全屋设备」的约定（[app_vm.py:262](../app/qmlbridge/app_vm.py)、[main.qml:160-168](../app/qml/app/main.qml)）。
- **[P2] 场景加载中或失败都显示「暂无场景，可在米家 APP 中添加」**：两端都是。断网用户会被误导去 APP 里创建场景，也没有重试入口（[main_window.py:2170-2179](../app/ui/main_window.py)、[app_vm.py:129-133](../app/qmlbridge/app_vm.py)）。
- **[P3] QML 小问题**：耗材摘要每 5 分钟闪一次「耗材读取中」，不保留上次结果；扫码等待期间「重新获取二维码」按钮一直禁用（约 2 分钟）；天气失败提示「点击重试」，点击却打开地区对话框（[weather_controller.py:66](../app/qmlbridge/weather_controller.py)）；首页切到 3D 或「我的」再回来，网格回到顶部并重建全部卡片（[HomeCardGrid.qml:66-71](../app/qml/app/components/HomeCardGrid.qml)）。
- **[P2] Widgets 挂件右键「刷新设备」只刷新状态未知的设备**：`dids = [d for d in dids if ... self._known_power.get(d) is None]`，用户想刷新的那些不会被刷新，也没有反馈（[widgets_board.py:1980](../app/ui/widgets_board.py)）。
- **[P3] Widgets 设置保存是十几次独立的读改写**：中途失败提示「设置保存失败」，但前几项已经落盘（[settings_dialog.py:769-810](../app/ui/settings_dialog.py)）。「管理托盘项目」没有单实例保护，可以嵌套打开两个，外层保存覆盖内层（[main_window.py:1348-1368](../app/ui/main_window.py)）。

### 3.3 户型编辑器

- **[P1] 唯一的反馈区在默认窗口下看不到**：提示只显示在左栏最底部的 `editorHint`，选中墙、家具或房间时这一块还会隐藏。保存成功或失败、冲突、越界、拖动被还原都只写到这里。离屏实测 1400×920 下，结构模式可视区 612px，提示从 y=660 开始；960×630 最小窗口下可视区只有 262–322px。结合 F1、F2，用户点「保存」失败时看不到任何东西（[FloorPlanEditor.qml:1772-1777](../app/qml/scene/FloorPlanEditor.qml)）。
- **[P1] 「小餐桌/大餐桌」「单人床/双人床」放出来的是同一件家具**：四个目录条目只对应两个 type，尺寸按 type 查表，单人床也是 1.65×2.0 m；点一个会同时高亮两个（[FloorPlanEditor.qml:1485-1509](../app/qml/scene/FloorPlanEditor.qml)）。
- **[P2] 「点击即拿起」**：没有「只选中、不移动」的方式，误点就会移位；旋转圆环在移动中隐藏；旋转连续、没有 15°/90° 吸附，`rotateFurniture` 已经没有界面入口（`2218-2223`、`1148-1156`）。
- **[P2] 贴墙家具难以点中**：命中顺序是门窗、墙（固定 0.18 m）、家具。家具允许离墙线只有半个墙厚，贴墙衣柜靠墙的 14–17 cm 点下去选中的是墙；0.18 m 的米制容差随缩放变化，与节点手柄固定 14px 的屏幕容差不一致（`895-983`）。
- **[P3] 「矩形外墙」工具**：拖动时只画一条对角虚线，不吸附网格，校验失败直接 `return false` 不提示（`208-224`）。
- **[P3] 键盘与常用操作缺口**：只有 Esc、Delete、Ctrl+Z、Ctrl+Y；没有 Ctrl+S、方向键微移、工具快捷键；画墙不能连续画折线；Esc 取消待定墙段时顺带退出画墙工具；楼层只能新增，不能删除或改名（`2716-2745`）。

## 四、UI 设计问题

- **[P2] QML 共享按钮原语不能用键盘操作，读屏也看不到**：[ModalButton.qml](../app/qml/app/components/ModalButton.qml) 是 `Rectangle + TapHandler`，没有焦点和 `Accessible` 信息。设置、改名、定时三个对话框的全部按钮，主题选项、开关、场景按钮、首页卡片电源钮都受影响。修好 ModalButton 和 Toggle 两个原语，就能同时覆盖三个对话框。
- **[P2] Widgets 全局 QSS 的 `* { font-size: 10pt }` 覆盖了所有 `setFont` 字号**：卡片名意图是 15pt 半粗、副标题 11pt，实际都是 10pt，标题层级被压平（[si_theme.py:393-397](../app/ui/si_theme.py)）。`quick_window.py:627-630` 的注释已经承认这一点。
- **[P3] 深色主题下明暗混杂**：首页的灯光浮层、导航、天气、家庭选择硬编码 `#f2f4f7`、`#ffffff`、`#fcfcfe`；「我的」页写死 `#18c886`，忽略用户主题色（[HomeLightsDialog.qml:30](../app/qml/app/components/HomeLightsDialog.qml)、[HomeNavigation.qml:78](../app/qml/app/components/HomeNavigation.qml)、[MyPage.qml:76](../app/qml/app/components/MyPage.qml)）。户型编辑器整文件没有引用 Theme 或 uiScale，有 25 处 10–11px 字号。
- **[P3] 中文长名截断且没有 ToolTip**：QML 挂件卡片名称列固定 70px、字号 11px，约放 6 个汉字，副标题只有 9px（[BoardWindow.qml:228-264](../app/qml/board/BoardWindow.qml)）；场景名最多 84px；首页大卡片也单行截断。
- **[P3] 3D「设备与视图」面板的房间页签不能滚动**：页签是没有宽度限制的 Row，被 `clip: true` 裁掉，房间多时后面的页签点不到（[DeviceGrid.qml:13-50](../app/qml/app/components/DeviceGrid.qml)）。首页用的是可横向滚动的 ListView。
- **[P3] Widgets 无边框窗口偏离 Windows 惯例**：最大化按钮的命中测试返回 `HTCLIENT`，Win11 贴靠布局弹层不会出现；最大化图标只在 `_toggle_maximized` 里更新，双击标题栏或 Win+↑ 后图标不对（[main_window.py:641-646](../app/ui/main_window.py)、`718-723`）；`GetSystemMetrics(...) * dpi / 96` 在 DPI 感知进程里可能重复缩放，最大化后四周露缝（推断，应改用 `GetSystemMetricsForDpi`）；标题栏按钮只有 26×22。
- **[P3] Widgets 高 DPI 下最小尺寸放不下**（推断，基于计算）：760×520 乘以基准 1.25 和系统 175% 缩放，等于 1663×1138 物理像素，超过 1080p 屏幕的可用高度，底部落在屏幕外（[bootstrap.py:9](../app/bootstrap.py)、[main_window.py:211](../app/ui/main_window.py)）。
- **[P3] Widgets 细节**：设置项说明用 7pt；挂件工具按钮 22px、解锁按钮 18px；设置页滚动条颜色写死 `#35363f`，切换主题不重设；遮罩弹窗和挂件尺寸上限按 `primaryScreen()` 计算，多屏时位置或尺寸不对；托盘图标颜色跟随「应用」深浅色而不是任务栏的「系统」深浅色，Windows 设成「系统深色、应用浅色」时图标几乎看不见（推断）。

## 五、性能

### 5.1 网络与服务层

| 级别 | 问题 | 位置 |
| --- | --- | --- |
| P2 | 窗口隐藏在托盘时仍每 3 秒轮询云端，两端都只在 shutdown 时停止。默认「关闭到托盘」开启，常驻一天约 2.9 万轮；上游 `available` 另每 60 秒调一次 `check_new_msg`。有被云端限流的风险 | [app_vm.py:47](../app/qmlbridge/app_vm.py)、[main_window.py:93](../app/ui/main_window.py) |
| P2 | 上游 `get/set/run_action` 每次完成后 `time.sleep(0.5)`，而且发生在服务锁内、唯一的控制线程上。每次调音量、亮度、执行动作都让整个控制队列多停 0.5 秒；`_build_shared_device` 还显式设 `sleep_time = 0.5` | [service.py:515](../app/core/service.py)；上游 `devices.py:146` |
| P2 | 首次打开设备详情时，`mijiaDevice(api, did=...)` 的构造函数会再拉一遍完整设备列表（约 1+2H 次请求）。共享设备这一步必然失败再走手工组装，请求白发；这条路径还绕过了 `_fetch_spec_once` 的规格锁，上游缓存又是非原子写，可能读到半截文件（推断） | [service.py:439-469](../app/core/service.py) |
| P2 | 上游 `_get_home_owner` 每次都重新拉家庭列表。带缓存启动时，两个家庭约 24 次请求里有 14 次是 homes 列表；每次执行场景也多一次往返 | [service.py:1076](../app/core/service.py) |
| P2 | 文档说 `prepare_specs` 不占会话锁，实际带缓存启动时 `_device_index` 为空，资源线程调用 `@_serialized` 的 `_refresh_device_index`，在资源线程上做一次完整设备列表拉取，与控制线程的 `list_devices` 重复 | [service.py:974](../app/core/service.py)、`1027-1051` |
| P2 | 开关轮询要先在资源队列执行 `prepare_specs`，会被图标下载（15 秒超时）、天气、产品页抓取挡住，最长约 N×6 秒不刷新开关状态 | [power_poll.py:65-68](../app/core/power_poll.py) |
| P3 | `name_store.save` 带 fsync，在 `ExternalResourceClient._lock` 内执行，GUI 线程逐台调用 `has_product_page_name` 时被挡住 | [external_resources.py:109-115](../app/core/external_resources.py) |

建议：按窗口、托盘面板、挂件的可见性调整轮询频率（全部隐藏时降到 30–60 秒或只在定时任务前读）；构造设备对象时设 `sleep_time=0`；用服务层已有的 `_device_index` 直接组装 `mijiaDevice`；缓存 homes 列表。

### 5.2 QML 与 3D

- **[P2] 圆角家具几何每个实例重建 5 次**（离屏实测）：`RoundedBoxGeometry` 构造时按默认尺寸建一次网格，之后 width、height、depth、radius 各触发一次重建。样板户型 133 个实例共 665 次重建，主线程耗时 0.9–1.0 秒；生产环境强制 basic 渲染循环，这段时间画面停住（[scene_geometry.py:208-234](../app/qmlbridge/scene_geometry.py)）。建议推迟到 `componentComplete` 或用 `Qt.callLater` 合并重建。
- **[P2] 改一件家具，全部家具重建**（离屏实测）：Repeater3D 以整个数组为 model，移动一件家具 1 cm 触发 665 次重建、耗时 0.33 秒；改一面墙的颜色，所有墙重建。每次保存、「前往生成」、切换楼层都会触发，GLB 也重新导入（[FloorPlan3D.qml:328-366](../app/qml/prototype/FloorPlan3D.qml)）。建议改用以 id 为键的 ListModel 增量更新。
- **[P2] 隐藏的视图常驻并随设备变化重建**：3D 页的 DeviceGrid 不在 Loader 里；离开 3D 页后房间面板仍然存活，每次重建都对在线设备触发亮度读取；灯光浮层没打开就为所有灯具建好卡片；分出窗口即使从未显示，也持有第二个 `DeviceControlPage`，每次打开详情所有属性控件建两份（[main.qml:215-238](../app/qml/app/main.qml)、[DetachedDeviceWindow.qml:90-95](../app/qml/app/components/DetachedDeviceWindow.qml)）。
- **[P2] `visibleDevices` 每次求值读 3 次设置并排序**：每次设置读取是一次 stat 加整个 settings.json 的 deepcopy；DeviceGrid、两个 RoomDevicePanel 和 `homeCardDevices` 在每个 `devicesChanged` 上都会求值，与 Q3 叠加（[app_vm.py:344-381](../app/qmlbridge/app_vm.py)）。
- **[P3] 户型 `plan` 属性每次读取都深拷贝**，`main.qml` 每次 planChanged 读 3 次（其中 `previewPlan` 只有测试在用）；拖动时每帧 `JSON.parse(JSON.stringify(...))` 复制整个楼层，旋转手柄没有 16ms 合并；几何模式每次重绘对每面墙调用 `isSharedWallEditable`，复杂度 O(W·(ΣP+W))（[floor_plan_controller.py:42](../app/qmlbridge/floor_plan_controller.py)、[FloorPlanEditor.qml:1090](../app/qml/scene/FloorPlanEditor.qml)）。
### 5.3 QtWidgets

- **[P2] 无障碍桥每 800ms 扫描全部控件**（离屏实测）：每次遍历 `QApplication.allWidgets()`，每个控件做十多次父链查找；每次 Show、ChildAdded、Polish、EnabledChange 还额外触发一次全量扫描。642 个控件时每次中位 12.9ms，1603 个控件时 33.7ms。不判断有没有读屏软件，托盘常驻时照常运行（[a11y.py:1561](../app/ui/a11y.py)、`1963-1989`）。建议用 `QAccessible.isActive()` 作开关，只扫描有变化的子树。
- **[P2] 网格的任何变化都销毁并重建全部卡片**（离屏实测）：切房间、切家庭、刷新、主题切换（设置页每点一次主题色预览都算）、名称本地化、列数变化、拖拽落下都会触发。60 张卡片重建中位 123ms、最大 210ms，之后再触发一次 a11y 扫描（[main_window.py:2102-2152](../app/ui/main_window.py)）。
- **[P2] 轮询范围由主窗当前房间决定，与可见性无关**：主窗和挂件都隐藏时仍轮询它们的设备，唯一可见的托盘反而不被轮询（与 W2 同源）。
- **[P3] 空闲唤醒**：两个执行器各有一个 16ms 结果投递定时器，加上 a11y、tooltip、smooth_scroll 三个应用级 Python 事件过滤器，空闲时约每秒 750 次 Python 回调（事件次数实测，CPU 占用未测）。

## 六、安全与隐私

- **[P3] 认证文件**：`auth.json` 明文保存 passToken、serviceToken、ssecurity，上游用非原子的 `open("w")` 写入，进程中途被杀会截断文件；隔离出的 `auth.json.corrupt` 一直保留其中的 token（上游 `apis.py:148-154`）。可考虑用 Windows DPAPI 加密，或至少收紧文件 ACL。
- **[P3] 日志**：上游异常文本原样以 WARNING 写入 `debug.log`，README 鼓励用户分享这个文件。token 刷新这类 GET 请求断网时，requests 的异常信息里带有含查询参数的 STS 回调 URL（推断）。没有发现 `verify=False`。
- **[P3] `account_scope` 可逆**：对约 10 位的数字 userId 做无盐 SHA-256，可以穷举还原，与注释「never the raw account ID」的意图不符（[room_bindings.py:12-17](../app/core/room_bindings.py)）。
- **[P3] 外部数据未校验**：`spec_type` 直接拼成文件名并 `unlink`，不过滤路径分隔符；图标下载的重定向不校验协议，也不限制大小；耗材里单条坏数据会让整个列表失败（[service.py:746](../app/core/service.py)、[external_resources.py:46-53](../app/core/external_resources.py)）。推断，风险低。
- **[P3] 生产入口里的截图调试代码会写真实数据**：`--rename-did` 写死了一个看起来像真实设备的 DID `"1187779278"`；`--schedules` 往真实定时存储插入一条规则，截图后才还原，中途崩溃会留下一条会真实执行的规则（[qml_app.py:180](../app/qml_app.py)、`195-213`）。建议移到 tests 或 tools。

## 七、耦合与技术债

### 7.1 结构性问题

1. **两套前端并行维护**。每个功能实现两遍，同一个缺陷（主题同步、场景空状态、轮询不看可见性）在两端分别出现。`run.py` 默认 Widgets、便携包默认 QML，这一点文档已记录，但真正的成本是持续的双倍维护。建议明确 Widgets 前端的退场时间点，之后只修 P0/P1。
2. **`MijiaService` 过重**：同时负责认证会话、设备索引、规格缓存、私有签名接口、场景、耗材、历史数据，甚至展示格式化（`format_metric`）。一把 RLock 把上游的 0.5 秒 sleep 和重复的 homes 请求一起串行化，实际延迟主要来自上游的低效，而不是队列设计。
3. **错误合同不统一**：登录用 bool，读数用全 `None`，规格对「确定没有」和「网络失败」都返回 `None`，其余地方抛异常。前端区分不了「未知」「为空」「失败」，C3、C4、C8 中的规格问题都由此而来。建议定义 `Ok / Empty / Unavailable(reason)` 一类的结果类型。
4. **持久化两套标准**：`floor_plan_store` 拒绝未知文件并保留原文，五个小存储静默重置后覆盖。原子写也有两份实现。
5. **队列互相依赖**：控制队列的轮询要先经过资源队列，资源队列又会拿会话锁，文档里的队列隔离只在稳态成立。
6. **深度绑定上游私有实现**：依赖约 12 个上游私有成员（`_get_qr_login_data`、`_complete_qr_login`、`_request`、`_refresh_token`、`mijiaDevice.__new__` 加手工组装字段、`miutils` 签名函数等），而 `pyproject.toml` 的范围是 `mijiaAPI>=5,<6`。lock 文件固定 5.0.0，但源码安装允许任意 5.x。建议把上限收紧到 `<5.1`，或把这些私有调用集中到一个有版本检查的兼容模块。
7. **Widgets 端没有设备状态的单一所有者**：主窗、挂件、托盘各存一份 `_known_power`，明细面板捕获构造时的值；开关逻辑实现了 4 份（[main_window.py:2529](../app/ui/main_window.py)、[widgets_board.py:1730](../app/ui/widgets_board.py)、[quick_window.py:643](../app/ui/tray/quick_window.py)、[status_panel.py:207](../app/ui/status_panel.py)），同步靠临时推送且接线不对称。这是 W2、W7、3.1 中反馈不一致的共同根因。MainWindow 约 2700 行，同时持有服务、两个执行器、轮询、调度、托盘、挂件、主题、语音、本地化、拖拽排序和 Win32 命中测试。
8. **QML 组件直接读写全局 `App`/`Detail`**：卡片和挂件直接调用 `App.open_device`、`App.toggle_power`，路由只能靠 `main.qml` 的全局 Connections。这是「分出窗口劫持详情」和「重复的详情页」的结构性原因。AppVM 约 1555 行。
### 7.2 具体债务

- **a11y.py 在运行时替换业务控件的方法**：`win._rebuild = rebuild_guarded`、`btn.setEnabled = ...`，全应用的 QPushButton 被关掉 autoDefault，靠 `type(node).__name__ == "TrayQuickWindow"` 这类类名字符串定位目标（[a11y.py:645-712](../app/ui/a11y.py)、`2123-2129`）。托盘「内容没变就不重建」的去重逻辑放在 a11y 模块里，业务类本身仍无条件重建；任何私有属性改名都会让读屏支持和这个去重一起静默失效，托盘退化为每 3 秒整窗重建。
- **几何判断有四套实现、各自的容差**：`FloorPlanGeometry.js`（1e-6）、`WallLayout.js`（5 位小数、1e-8、1e-6、1e-7）、`floor_plan_store.py`（1e-9）、`scene_geometry.py`（1e-9）。F2 是直接后果。建议家具和门窗操作在提交时（松手、点按钮）也调用存储层校验，JS 只做预览。
- **户型编辑器单文件 3008 行**：文档与撤销历史、楼层与坐标重定位、领域规则和家具目录、单个 MouseArea 上约 15 个拖动状态属性组成的手势状态机、Canvas 绘制、检查器、弹窗都在一起。家具类型分散定义在 5 处：目录模型、`furnitureDimensions`、`furnitureLabel`、`Furniture.knownTypes`、`scene_assets.FURNITURE_ASSETS`。
- **生产路径依赖 `prototype/` 目录和样板数据**：主程序的 3D 渲染组件都在 `app/qml/prototype/` 下，那里还混着开发用的 `main.py`、`main.qml`；样板里的占位设备 did `"1001"`–`"1004"` 会在第一次保存时写进用户户型文件；QML Logo 引用 `app/ui/` 下的 Widgets 资源（[MiHomeLogo.qml:12](../app/qml/app/components/MiHomeLogo.qml)）。
- **温湿度单位判断写了四份且不一致**：[HomeDashboard.qml:33-46](../app/qml/app/components/HomeDashboard.qml)、[HomeDeviceCard.qml:167-179](../app/qml/app/components/HomeDeviceCard.qml)、[DeviceCard.qml:146-174](../app/qml/app/components/DeviceCard.qml)、[climate_history.py:8-24](../app/core/climate_history.py)。Python 版校验湿度 0–100，QML 版不校验，越界时详情显示「—」，卡片显示越界值。
- **siui 内置副本**：自首次提交后没有改动，但应用依赖它的内部实现（`_onValueChanged`、重设 `thumbColor`）；[si_theme.py:667-679](../app/ui/si_theme.py) 每次切换或预览主题色都给色组链追加一个节点，从不回收。
- **非打包运行默认开启 QML 热重载**：`hot_reload_default = "0" if is_packaged() else "1"`，源码和 wheel 安装用户都会递归监听 qml 目录，文件一变就替换主窗口（[qml_app.py:131](../app/qml_app.py)）。应改为显式开启。
- **死代码**：`ControlBar.qml`、`InfoCard.qml`、`FurnitureThumbnail.qml` 无引用；`deviceCount`/`onCount`、`voiceFab`、`previewPlan`、`HomeDashboard.offlineCount`、`qml_board` 的 `opacity` 无消费方；`rotateFurniture`、`setSelectedRegionName` 只被测试调用；`planEdited` 普通编辑发当前楼层、撤销重做发整栋，生产环境没有接收方；3D 读取墙的 `height` 字段，存储层却不保留。扩展规则的 ruff 另报 12 个未使用导入，`app_vm.py:29` 与 `1257`、`1270` 重复导入 `name_override_store`，`workbench_panel.py:554` 集合里重复写了 `"execute-text-directive"`。

## 八、工程与仓库

- **[高] 大量工作未纳入版本控制**：`git status` 显示 336 个未跟踪文件，其中 148 个 .py/.qml/.js/.md 文件约 2.9 万行（包括整个 QML 首页、户型编辑器、42 个测试文件、20 个核心模块）、68 个已修改文件，本地 main 领先 origin 2 个提交未推送。最近一次提交是 2026-11-24，之后一周的工作只存在于这块磁盘上，也无法按提交回滚或审查。建议先在分支上按功能分批提交。
- **仓库根目录杂物**：12 个 `pip-*` 临时目录（其中 6 个含文件）和 10 个 `urn_miot-spec-v2_*.json` 规格缓存不在 `.gitignore` 里，显示为未跟踪文件，容易被 `git add .` 带进提交。规格缓存来自上游把缓存写到 `auth.json` 的同级目录，源码模式下就是仓库根。`.tmp/` 有 3.3 GB，含 6 份解包 wheel 的完整源码副本；虽已忽略，但会污染 IDE 搜索和 grep。
- **没有 `.gitattributes`**：git 对 23 个文件提示 LF 将被替换为 CRLF。`build.ps1` 要求 UTF-8 BOM，换行和编码规则应写进 `.gitattributes`。
- **静态检查门槛太低**：CI 的 ruff 只选 `E9, F63, F7, F82`（语法级）。加上 `F`、`B` 规则后，`app`、`tools`、`run.py` 报 43 项，其中 12 个未使用导入、2 个重复定义。没有类型检查。
- **测试形态**：51 个独立脚本逐进程运行，不是 pytest，没有覆盖率统计。以下模块没有被任何测试直接导入：`login_dialog`、`status_panel`、`smooth_scroll`、`restart`、`update_flow`、`overlay_dialog`、`rename_dialog`、`metrics_pick_dialog`、`tray/draggable_row`、`external_resources`、`net_guard`、`icon_store`、`spec_zh`、`home_navigation`、`device_scopes`、`panel_content`、`bootstrap`、`diagnostics`、`qml_app` 等 25 个。多个交互测试依赖 `qWait`/`sleep`（`home_design_interaction_test.py` 有 33 处），在慢机器或 CI 上容易抖动。
- **文档数量多、与代码漂移**：`docs/` 有 17 篇，其中多篇的「已修复」说法与代码不符（见第九节）。建议保留一份当前状态文档，阶段记录归档。

## 九、文档说法与代码不符

| 文档说法 | 实际情况 | 见 |
| --- | --- | --- |
| `prepare_specs` 在资源队列执行，不占会话锁 | 带缓存启动时会经 `_refresh_device_index` 拿会话锁并完整拉一次设备列表 | 5.1 |
| 设备状态通知不重建列表 | 只对托盘和首页网格成立，其余视图每次开关都整表换 model | Q3 |
| 详情在所属窗口的 Overlay 中呈现 | 分出窗口存在时，所有入口的详情都去分出窗口 | 3.1 |
| 挂件打开详情时恢复隐藏或最小化的主窗口 | 同时会取消最大化 | Q2 |
| 未绑定区域不沿用上个区域或全屋设备 | 后台刷新时被重置为全屋设备 | 3.2 |
| 音频目标与默认音箱离线回退不改偏好 | Widgets 语音路径会清空默认音箱 | W7 |
| 分割房间时原区域保留绑定（room-bindings.md） | 自由墙楼层分割后两半都丢名称和绑定 | F5 |
| 房间可直接改名、可设置用途（stage7） | 房间名输入框是只读的，改为首页房间选择 | 7.2 |
| 日志轮换已修复 | 只有 `debug.log` 轮换，源码模式的 `app.log` 持续追加 | C8 |
| 设置写失败保留原状态 | 缺键时共享 `_DEFAULTS` 可变对象，失败后新值仍可读到 | C8 |
| `restart.py`：新进程跳过单实例检查 | `single_instance.py:60` 已改为重新取锁 | — |
| `device_dialog.py`：侧滑抽屉 | 实际是居中面板 | — |

## 十、建议处理顺序

1. **先把现有工作提交到分支**。按功能分批提交，否则后面的修复无法回滚，也无法审查差异。同时把 `pip-*/`、`urn_miot-spec-v2_*.json` 加入 `.gitignore`，补一个 `.gitattributes`。
2. **数据安全**：C1、C2。统一存储层合同：读失败不覆盖原文件，而是隔离加日志；认证文件只在确认是解析错误时才隔离。
3. **错误合同**：区分「失败」「未知」「为空」。一次改动能同时修掉断网误判为未登录（C3）、副标题被清空（C4）、无规格设备永久重试（C8）。
4. **用户可见的 P1，多数改动很小**：
   - 主题控制器启动时读取已保存的模式（W1）；
   - 详情页 toast 接到主窗（Q1）；
   - `onDetailOpened` 改用 `activate_window`（Q2）；
   - 开关和轮询不再发列表级信号（Q3）；
   - 定时对话框按 `currentIndex` 取设备（W4）；
   - 托盘开关回传主窗（W2）；
   - 登录取消时真正退出，或保留登录入口（W3）；
   - 编辑器空名称改为删除 `name` 字段，家具操作提交时走存储层校验，反馈区移到画布可见位置（F1、F2、3.3）。
5. **性能**：轮询按可见性降频；a11y 扫描以 `QAccessible.isActive()` 为开关；`RoundedBoxGeometry` 合并重建；Repeater3D 改为按 id 增量更新；构造设备对象时 `sleep_time=0`；缓存 homes 列表。
6. **结构**：确定 Widgets 前端的退场时间；在退场前给 Widgets 引入统一的设备状态 presenter；编辑器以存储层为唯一校验标准，再按职责拆分 3008 行文件；把私有上游调用集中到带版本检查的兼容模块。
