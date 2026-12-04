# 项目架构、技术债与性能审查

审查日期：2026-11-28（Asia/Shanghai）  
审查对象：当前工作区，包括已有未提交修改和新增文件；不是仅审查 HEAD。  
工作范围：架构与依赖边界、设备控制与异步一致性、调度、持久化、QML/3D 性能、测试及分发。业务源码未作修改。

## 1. 总体判断

现有分层值得保留：第三方米家接口集中在 `MijiaService`，网络有后台队列和批量读取，调度判定是纯逻辑，户型有独立校验与原子存储，场景资产有元数据和回退机制。没有证据支持整体推倒重写。

主要问题是**共享业务状态和应用会话尚未成为独立层**：两套前端分别编排轮询、能力探测、乐观写入、日程与持久化，甚至通过各自控件的生命周期维护状态。因此局部已有的保护不能覆盖其他入口，例如电源按钮有 generation，定时写入却没有；设备切换有请求代数，同设备读写却仍会互相覆盖。

当前不能只按“界面和功能已经接通”判定迁移完成。优先处理控制对象身份、失败恢复、调度有效性与单实例，再优化主线程工作量，最后推进前端能力与发布验收。

本报告列出 **5 项 P1、10 项 P2**。P1 表示可能误控设备、阻塞控制链路或使设备控制持续不可用；P2 表示状态、持久化、性能或工程可靠性缺陷。以下每项标明了代码依据与验证方式。

## 2. 实际架构及规模

```text
run.py
  ├─ Widgets 启动：单实例、缩放、翻译、主题、托盘
  │    └─ MainWindow / 托盘 / 挂件 / 工作台
  └─ QML 提前分流：qml_app.run
       └─ AppVM / DeviceDetailVM / BoardController / FloorPlanController
            └─ QML 总览、设备页、3D 场景、2D 编辑器

两端分别编排业务
  ├─ JobExecutor：控制/数据/空闲优先级，串行后台任务
  ├─ MijiaService：上游客户端、全局实例锁、设备/spec/图标/名称缓存
  ├─ Scheduler：纯到点判定
  └─ JSON stores：普通配置与独立的 FloorPlanStore
```

按当前文件统计（含注释、空行）：

| 范围 | 文件数 | 行数 |
| --- | ---: | ---: |
| `app/core` | 19 | 4,054 |
| `app/qmlbridge` | 11 | 2,929 |
| `app/ui` | 40 | 19,492 |
| `app/qml` 的 QML/JS | 36 | 9,674 |
| 内置 `app/siui` | 53 | 13,955 |
| `tests` | 27 | 9,748 |

职责集中的文件包括 `MainWindow` 2,744 行、`AppVM` 1,227 行、`MijiaService` 1,224 行、`WidgetsBoard` 2,191 行、`FloorPlanEditor.qml` 2,219 行、`FloorPlanGeometry.js` 901 行。行数本身不是缺陷；问题在于这些文件同时包含多种变更原因，并复制业务规则。

## 3. P1：优先修复的控制与可靠性问题

### F01：同名房间会跨家庭合并，并一起下发批量控制

代码：`app/core/models.py:13`、`app/core/service.py:230`、`app/qmlbridge/app_vm.py:582`、`:1035`。

`DeviceInfo` 只有 `home_name/room_name`，没有稳定的家庭与房间身份。QML 用房间名构造集合、筛选设备，`turn_off_room(room)` 也只比较房间名。两处家庭都有“客厅”时，UI 合并成一个标签，房间全部关闭会同时操作两处家庭。

**验证：已复现。** 两个不同家庭、同名房间，各一台已开启设备；调用一次房间关闭，提交了两台设备的写入。

建议：从云端适配层保留 `home_id/room_id`，使用组合身份做筛选和命令范围；显示名只负责展示。迁移设备缓存版本，并覆盖同名家庭/房间与共享设备。户型绑定也应复用同一身份合同。

### F02：首次探测失败与无能力混淆，恢复联网后可能仍无开关

代码：`app/core/service.py:649`、`:880`；`app/qmlbridge/app_vm.py:1064`；`app/ui/main_window.py:1691`。

存在两条独立的失败路径：

1. `_fetch_spec()` 把网络异常转换为 `None`，`_specs_for()` 将它长期存进 `_spec_cache`，`power_states()` 又把它视为没有开关能力。失败结果没有 TTL 或重试分类。
2. QML 在发请求前就把设备加入 `_probed`；失败没有移除。后续周期轮询排除所有 `power_known is None` 的设备，手动刷新设备列表又保留 `_probed`。即使 spec 正常，只要第一次属性请求失败，也可能不再自动探测。Widgets 周期轮询对“未读到状态”的设备也存在跳过路径。

**验证：已复现。** 连续两次服务查询只拉取一次失败 spec；QML 首次失败后，周期轮询重试任务数为 0，重新应用设备列表后仍在 `_probed`。

建议：拆开 capability 和当前 value，明确 unknown/supported/unsupported/transient-error；仅对确认不支持的结果长期缓存。失败使用有限退避，设备上线/手动刷新可重探，不能把网络失败写成永久无能力。

### F03：独立网页队列仍占控制锁，优先级不能保证交互响应

代码：`app/core/service.py:105`、`:995`、`:1039`、`:1072`；`app/core/jobs.py:115`；`app/qmlbridge/app_vm.py:1193`。

图标下载虽然被放入 `_web_jobs`，但 `icon_file()` 与 `product_page_name()` 仍带 `_serialized`，持有与设备控制相同的 `RLock`。因此第二条线程没有隔离慢网页对设备控制的影响。另外 `icon_urls()` 整批型号在一次任务内逐个请求；批量 spec/状态读取也在一个任务边界内完成。队列优先级只能作用于尚未开始的任务。

**验证：已复现。** 假图标请求占用约 300ms 时，另一线程的电源写入等待约 307ms；没有真实网络参与。实际下载配置了 15 秒请求超时，慢请求可把这种等待放大到秒级；该超时也不是整个任务的绝对时限。

建议：保留上游有状态客户端的串行所有权；把纯外部 HTTP 的缓存与同步策略从客户端锁中分离。将型号查询、批量读取拆成可让出调度权的有限任务，增加队列等待、锁等待、执行时间和控制端到端 P95 指标。

### F04：单实例保护存在启动分流和重启后的空窗

代码：`run.py:146`、`:197`；`app/qml_app.py:49`；`app/ui/restart.py:31`。

QML 在单实例检查前返回，不建立锁与本地唤醒服务。默认 Widgets 的 `restart_app()` 又通过 `MIHOME_RESTARTED=1` 让新进程跳过整段单实例逻辑；新进程没有在旧进程释放锁后重新取得所有权。

后果：QML 可以多开；重启后的 Widgets 也可能与后续正常启动的实例并存。各自启动轮询和日程，并读写相同 JSON 文件。本地“同日只执行一次”不是跨进程保证。

**验证：代码路径确认，未对真实桌面实例执行多开/重启。**

建议：在选择前端前建立共享 `ApplicationSession`。重启采用有时限的锁交接或等待旧实例退出后再取锁，不能永久跳过。两个前端应使用同一实例命名空间与数据写入所有权。

### F05：日程任务入队后，停用或删除规则也不能阻止执行

代码：`app/qmlbridge/app_vm.py:614`、`:687`；`app/ui/main_window.py:896`；`app/core/jobs.py:94`。

提交到队列的闭包只捕获设备和目标电源状态，真正执行前不再检查规则是否存在、是否启用、修订是否变化、目标分钟是否已过。队列没有取消句柄或 deadline。

**验证：已复现。** 到点提交规则后停用它，存储中的 enabled 已为 false，但执行已排队的函数仍下发了开机请求。删除和超时排队是同一缺失校验路径；没有用真实设备验证这些扩展情形。

建议：抽共享 `ScheduleCoordinator`，为任务保留规则 ID、修订号、触发日期和执行时限。执行前复核当前规则；停用/删除取消尚未执行的任务。进程退出、跨午夜记账和写入失败策略一并纳入合同。

## 4. P2：状态一致性、数据和性能问题

### F06：同设备读写与定时写入仍能被旧结果覆盖

代码：`app/qmlbridge/detail_vm.py:345`、`:353`、`:397`、`:419`；`app/qmlbridge/app_vm.py:629`、`:1088`。

详情页 generation 只区分设备打开请求，没有区分同一设备的属性写入。初始读取在途时，用户可以先写入；旧值回来后仍被 `_on_values()` 接受，写入成功只清 busy，不再恢复正确值。另一方面，日程成功更新电源时没有 `bump_gen()`，旧轮询仍可通过 generation 检查。

**验证：两条路径均已复现。** 写入亮度 80 后，旧读取 20 到达，最终显示 20 且 busy=false；日程成功设为 true 后，旧轮询又将其改为 false，generation 仍为 0。

建议：集中管理每个设备/属性的命令修订，所有写入口共用同一规则。读取携带读取时的版本，旧读不得覆盖新写；详情页加载与写入状态分别建模。写入响应需要时安排确认读取。

### F07：耗材汇总存在实际回归，失败状态还会显示“正常”

代码：`app/qml/app/components/HomeDashboard.qml:51`、`:260`；`app/qmlbridge/app_vm.py:480`、`:514`；`app/core/service.py:843`。

耗材汇总调用 `App.device(did)` 查设备；方法内部的 Python 字典变化不会成为 QML 绑定依赖。耗材比设备列表先到时，第一次计算为 0，设备到达后没有触发这条绑定重新求值。

**验证：完整回归中的唯一失败。** `tests/qml_runtime_test.py:546` 已拿到一条 low=true 的耗材，QML count 仍为 0。真实 QML 最小探针确认：设备到达、无变化轮询后均为 0，再发一次 consumablesChanged 才变为 1。

另有状态合同问题：服务异常返回空列表，VM 又标记 loaded=true；页面将“读取失败/结果未知”展示成“耗材正常”。QML 当前只有启动调用耗材刷新，手动刷新设备未联动耗材。

建议：在共享状态层维护可观察的设备索引或直接导出按身份聚合的摘要；区分 loading/success/error、成功空结果与读取失败，保留更新时间和显式重试入口。

### F08：QML 改名未正确保留云端名，也未重放本地覆盖

代码：`app/qmlbridge/app_vm.py:547`、`:951`、`:968`；`app/qmlbridge/device_vm.py:174`。

云端数据的 `cloud_name` 默认是空，QML 初次改名没有先保存云端名，`cloud_name` getter 随后回退到已改的 name。“恢复默认”因此仍得到自定义名。加载云端列表时也没有应用 `name_override_store`，刷新会覆盖显示名，而本地自定义记录仍然存在。

**验证：已复现。** Cloud → Custom → 恢复默认后仍为 Custom；存储 SavedCustom 后重新加载云端列表，显示 Cloud。

建议：建立共享显示名解析流程，严格区分 cloud_name、override_name 与展示名；两端复用，缓存只存清晰的原始字段。

### F09：在线状态变更的通知被赋值顺序吞掉

代码：`app/qmlbridge/app_vm.py:560`；`app/qmlbridge/device_vm.py:185`；`app/qml/app/components/DeviceCard.qml:356`。

先替换 `vm._info = info`，再执行 `vm.set_online(info.online)`，比较时新旧已经相同，导致 `onlineChanged` 不发出。依赖该信号的重连亮度刷新不执行；总列表通知也不能替代订阅单设备信号的所有对象。

**验证：已复现。** true → false 的状态值已更新，但 onlineChanged 次数为 0。

建议：通过 `DeviceVM.apply_info()` 比较旧快照并逐字段通知，避免表现层直接改私有字段。

### F10：普通存储吞掉写失败，上层仍返回保存成功

代码：`app/core/_json_store.py:80`；`app/core/schedule_store.py:139`；`app/qmlbridge/app_vm.py:679`。

`write_json()` 捕获 OSError 后只写日志，没有错误返回。多数上层无法判断失败，可能先修改内存再提示成功。固定 `<name>.tmp` 还不适合多个写入者：原子替换只能防半份目标文件，不能保证并发读改写不丢数据。

**验证：已复现错误反馈问题。** 注入 os.replace 的 PermissionError，`add_schedule()` 返回 true，但磁盘规则数为 0。并发覆盖未做破坏性压力复现；其风险由固定临时文件及缺少跨进程写入所有权直接推导。

建议：统一明确的存储失败合同，成功写入后再提交内存状态；使用唯一临时文件。以单实例或文件锁保证读改写所有权。`FloorPlanStore` 已有唯一临时文件、校验、fsync 与写后核对，可提炼其公共部分。另需统一打包判断：`data_file()` 迁移分支仅检查 sys.frozen，而项目的 Nuitka 判断是 is_packaged()。

### F11：边界拖动在主线程重复全量校验，复杂户型明显超出帧预算

代码：`app/qml/scene/FloorPlanEditor.qml:151`、`:184`、`:1702`；`app/qmlbridge/floor_plan_controller.py:77`；`app/core/floor_plan_store.py:270`、`:305`、`:385`。

每次边界鼠标移动都会克隆完整 JSON，跨 QML/Python 传整个草稿，执行包含墙体两两检查、家具×墙体检查的全量校验，然后更新草稿并重绘。它发生在 GUI 线程；生产入口还将 QSG_RENDER_LOOP 设为 basic，不能指望独立渲染线程掩盖 UI 计算。

**验证：已测量。** 以下为本机有效合成户型，每个规模都同时含对应数量的墙和家具，三次完整 validate_plan 的中位数，不包括 JS 克隆、跨语言转换与重绘：

| 墙数 / 家具数 | 校验时间 |
| --- | ---: |
| 20 / 20 | 2.64ms |
| 100 / 100 | 33.95ms |
| 256 / 256 | 157.22ms |
| 512 / 512 | 725.17ms |

这证明允许输入规模下存在主线程长任务；它不是默认样板实际帧率测量。512/512 仍在当前存储合同上限内。

建议：鼠标移动合并到每帧一次，坐标吸附未改变时直接跳过；拖动阶段只对相邻区域/受影响墙和家具做增量校验，松手或保存执行全量权威校验。昂贵的纯几何计算可后台执行，但回写需验证草稿版本。

### F12：QML 高频设置交互同步反复读写 JSON

代码：`app/qml_board.py:96`、`:118`；`app/qml/board/BoardManagerWindow.qml:253`；`app/qmlbridge/app_vm.py:272`；`app/core/settings_store.py:60`。

透明度滑块每个 onMoved 都同步调用 set_opacity；桥接先读、setter 内再读并写、末尾又读。绑定 getter 也直接读文件。设备列表 getter 每次求值至少读取三次 settings.json，并重新筛选排序；无变化轮询仍无条件发 devicesChanged。

**验证：已复现。** 10 次透明度值变化产生 30 次文件读和 10 次写；10 次 visibleDevices 求值产生 30 次设置读取。

建议：在 SettingsRepository/桥接对象维护内存状态；滑块实时预览仅改内存，松手或短去抖后持久化，退出 flush。通知应区分集合变化、属性变化和摘要变化。

**反证记录：** 最小真实 QML GridView 中，3 台设备经过 5 次无变化轮询，新增/销毁 delegate 都是 0。不能据“重新返回 QVariantList”断言每轮必重建全部卡片。本报告没有将该推测当作已证实性能问题。

### F13：首次创建数据目录前，日志初始化可能静默失效

代码：`app/__init__.py:21`；`app/core/_json_store.py:26`；`run.py:143`。

setup_logging() 直接构造 FileHandler，没有先创建父目录；失败后返回 None。全新用户数据目录还不存在时，首次启动可能整场没有 debug.log，即使后续保存设置创建了目录也不再重试。

**验证：已复现。** 指向不存在的父目录，未安装 handler，也未创建日志文件。代码还使用无限追加的普通 FileHandler；长期常驻下的实际增长速率未测量。

建议：启动时先建立数据目录，并显式记录初始化失败；使用有容量限制的轮换日志。补齐 job ID、设备 ID、任务类型、等待与执行耗时，避免只有异常字符串。

### F14：源码验证尚未形成可复现的发布验证

代码：`pyproject.toml:6`、`:14`；`build.ps1:280`；`.gitignore`；`docs/architecture-and-tech-debt.md`。

依赖只有宽版本范围，没有受控发布约束或锁定的构建工具版本；构建环境还存在对 Nuitka 的就地兼容补丁。当前 wheel/Nuitka 产物的插件、QML、GLB、许可证与启动行为没有在本次完成端到端验收。

本次离线 wheel 尝试明确失败于当前 venv 缺少 setuptools：`Cannot import build backend setuptools.build_meta`。pyproject 已声明 setuptools 构建依赖，因此这是本次无构建隔离环境的限制，不能据此断言正常的隔离构建必然失败。未为本次审查安装依赖或运行完整 Nuitka 编译。

此外运行期 `floor_plan.json` 当前没有被 .gitignore 排除，Git 状态将它列为未跟踪文件；随着真实户型/设备接入，容易混入个人数据。样例应与用户存档分目录。

建议：定义受控的发布依赖与工具链；在干净 Windows 环境验收源码、wheel 和 Nuitka 三种运行方式，检查资源清单与两种前端启动。保留当前混合家具策略的产物验证证据，不沿用旧包结论。

### F15：测试基础已有价值，但隔离、真实调度语义与门禁不足

代码：`tests/__main__.py:16`；`tests/_isolate.py:15`；`tests/qml_runtime_test.py:193`；`tests/audio_test.py:31`。

现有测试覆盖优先级、模态投递、乐观回滚、子设备、编辑器、几何与真实 QML 对象，属于应保留的资产。缺口包括：

- isolate() 只隔离业务 JSON，部分测试仍直接构造 MijiaService，访问真实用户 auth.json。初次沙箱运行因此出现认证目录权限失败；部分测试在空账号下也会尝试图标接口，尚非严格断网测试。
- FakeJobs 使用 FIFO，丢弃 priority，不能准确重现真实队列。耗材先到的顺序仍是合法生产竞态，但需要分别覆盖不同完成顺序，而不是依赖某一种测试桩调度。
- 总入口按独立进程隔离是正确的，但 subprocess.run 没有 timeout；一个挂起脚本会挡住后面的汇总。
- 没有仓库 CI 工作流、统一静态检查或回归门禁；测试结果容易落后于文档陈述。

建议：向服务显式注入认证路径/假客户端，测试环境阻断出站 HTTP；为每个 suite 配置超时和进程树回收。让可控测试执行器保留优先级、失败与延迟语义。优先补充本报告已复现的缺失分支，再建立 Windows CI，而非先追求覆盖率百分比。

## 5. 建议的架构演进顺序

### 第一阶段：修正确认的问题，保留现有界面

1. 补家庭/房间稳定身份，限制批量命令范围。
2. 修探测重试与负缓存，统一能力/值/错误状态。
3. 分离外部 HTTP 与控制锁，拆分长任务。
4. 建立真正覆盖两种前端和重启流程的单实例会话。
5. 为日程加入执行前复核、取消和时限。
6. 修复同设备旧读、耗材绑定、改名与 onlineChanged，并加入针对性回归。

### 第二阶段：沿功能提取共享应用层

```text
ApplicationSession
  ├─ DeviceRepository：稳定身份、设备快照、能力与新鲜度
  ├─ DeviceCommandCoordinator：写入、忙碌、版本、回滚、确认
  ├─ ScheduleCoordinator：到点、执行前复核、取消、记账
  ├─ SettingsRepository：内存状态、通知、持久化失败
  ├─ ExternalResourceClient：纯外部 HTTP、独立超时和缓存
  └─ JobExecutor / MijiaService：受控执行与第三方适配

Widgets presenters / QML QObject adapters
  └─ 只负责视图状态、用户输入和导航
```

最先提取 ScheduleCoordinator 和 DeviceCommandCoordinator，原因是两端已有实际行为漂移和多个写入入口。不要先将 service.py 机械拆成很多类；先确定客户端、锁、缓存和请求调度的所有权，再分内部适配器。无需为此引入微服务或立即更换技术栈。

### 第三阶段：性能和发布基线

- 编辑器：记录输入到画面的 P95、长于 50ms 的 GUI 任务、各阶段几何耗时；建立 20/100/256/512 规模基线。
- 控制：记录排队、锁等待、网络、主线程回调四段耗时，按冷启动/热缓存/弱网区分。
- 3D：在目标机器测量实际帧时间、GPU/CPU 和显存。当前仅能确认有延迟加载、几何缓存与失败回退，不能凭代码给出实际 FPS 或泄漏结论。
- 家具缩略图：当前每项是独立 View3D，使用高质量 MSAA；是否需要缩略图缓存/共享渲染应由编辑器打开和滚动的 GPU 数据决定，本次未作为已确认瓶颈。
- 系统与分发：验收多屏/DPI、最小化、退出、扫码恢复、无障碍、wheel/Nuitka 的离线资源和插件。

## 6. 验证记录、产物与限制

环境：Windows；Python 3.13.11；Qt/PySide6 Essentials/Addons 6.12.0；mijiaAPI 5.0.0。

| 检查 | 结果 |
| --- | --- |
| 第一轮受限沙箱完整回归 | 11/24；失败混有认证目录权限与 Qt 插件加载限制，不能直接算作 13 个产品缺陷 |
| 临时空账号目录、沙箱外离屏完整回归 | **23/24**；唯一失败是 qml_runtime_test 的耗材计数 |
| Python AST 语法检查 | 全部被检查的项目/测试/工具 Python 文件无语法错误 |
| 离线业务最小探针 | 复现身份、重试、锁等待、通知、改名、日程、旧读、存储失败及日志问题 |
| 真实 QML 绑定探针 | 复现耗材依赖缺失；无变化轮询未产生 delegate 重建 |
| 户型全量校验基准 | 20/100/256/512 四种有效输入规模，三次中位数 |
| 本地离线 wheel | 环境缺 setuptools，未完成；未运行完整 Nuitka |
| Open Code Review 辅助审查 | 报告标为部分完成，15/25 选中项失败，含限流/超时、检索限制及结果目录权限问题；未视为覆盖证明。其挂件同步 I/O 建议已手工验证，其余低价值意见未计入发现 |

本地审查证据保存在忽略目录 `.tmp/`：

- `architecture-review-tests.log`：首轮回归。
- `architecture-review-tests-isolated.log`：23/24 的完整输出。
- `architecture_review_probes.py` / `architecture-review-probes.log`：离线业务复现与基准。
- `architecture_review_qml_probes.py` / `architecture-review-qml-probes.log`：真实 QML 绑定及 delegate 生命周期。

没有使用真实设备做写操作，没有进行真实账号登录、硬件网络时延、长时内存/显存、真实 GPU FPS 或安装包验收。测试使用临时配置，完整离屏回归会按原测试行为更新忽略目录中的截图。审查新增本报告，未修改业务源码或覆盖原有架构文档。
