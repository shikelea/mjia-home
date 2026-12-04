# Windows 本地构建验收

当前可用的 Python/QML 本地便携包路线见 [Windows 本地便携包](windows-portable.md)，
入口为 `build_portable.ps1`；下面仅为历史 Nuitka/MSVC 记录。

**状态：历史原生构建路线已暂停。** 当前按用户约定使用 Python、QML/JavaScript 开发，
不继续安装 C/C++ 工具链或执行 Nuitka/MSVC 构建。以下命令和阻塞记录仅保留作历史说明，
不属于当前待办，也不是源码运行、测试或开发的前置条件。不发布、不推送、不运行远端工作流。

不得用源码界面截图、wheel 校验或生成 C 源码代替最终 exe 的验收。

## 前置检查

```powershell
.\build.ps1 -CheckOnly
```

此命令检查已有 `.venv` 为 64 位 CPython 3.13，定位 MSVC 与 Windows SDK，
激活选定版本，再编译并链接一段同时使用 Python 与 Windows API 的 C 程序。
探针源码、对象文件、可执行文件与日志保留在 `.tmp/build-preflight/<随机 ID>/`。
该模式不创建虚拟环境、不安装依赖、不清理 `dist`、不执行 Nuitka，
也不代表所有运行依赖已经满足或应用可以启动。

- `tools/windows_build_env.ps1` 的工具发现、环境激活、编译探针职责分开。
- `vswhere` 输出按 UTF-8 显式解码；支持中文及含空格的 VS 路径。
- 比较实际安装的工具集版本，要求 MSVC 14.30+、x64 编译器、链接器、头文件和库。
  只有 IDE、工具集过旧或安装残缺时直接失败，不回退到其它编译器。
- SDK 从 `WindowsSdkDir`、64/32 位注册表和默认目录定位，以版本数值排序。
  验证 UM/UCRT 头文件与 x64 库，以及对应版本的 `rc.exe`、`mt.exe`。
- 激活时显式传入工具集与 SDK 版本，检查实际 `cl.exe` 路径；激活失败立即中止。
- 实际构建仍由 `build.ps1` 维护 Nuitka 参数，前置检查在安装依赖和生成应用 C 代码之前执行。
- 主脚本保留 UTF-8 BOM，以兼容双击入口回退的 Windows PowerShell 5.1。

## 2026-11-29 本机实测

1. `.venv` 为 64 位 Python 3.13.11；当前锁定 Nuitka 4.4。
2. Windows SDK 10.0.16299.0 安装于 `D:\Windows Kits\10\`，原脚本只检查 C 盘，
   因此误报缺失；修复后的前置检查已发现并核验其文件结构。
3. 唯一包含 C++ 工具的 VS 为 2019，工具集 14.29.30133。
   本机另一个较新的 VS 安装没有 C++ 工具，不能据 IDE 版本宣称编译环境可用。
4. 当前 Nuitka 的 `SconsCompilerSettings.py` 对 Python 3.11+ 要求 MSVC 14.3 系列以上，
   对应工具目录版本 14.30+。最小独立程序的实际构建已到达 Scons 后失败：
   `FATAL: Error, cannot locate suitable C compiler.`
5. 因此本次没有成功链接的最终应用 exe，双前端 exe 启动、插件加载、编辑与重启恢复验收仍未完成。
   没有通过降级 Python、修改 Nuitka 安装文件或绕过版本限制制造成功结果。

本地证据（忽略目录，不包含真实账号、设备或户型）：

- `.tmp/msvc-executable-probe.log`：最小 Nuitka/MSVC 编译尝试及失败原因。
- `.tmp/build-preflight-check.log`：修复后工具链检查，正确发现 D 盘 SDK，并报告 MSVC 版本不足。
- `.tmp/build-environment-targeted.log`：PowerShell 7 / Windows PowerShell 5.1 的隔离夹具回归。
- `.tmp/build-preflight-legacy.log`：Windows PowerShell 5.1 的本机预检，失败原因与 PowerShell 7 一致。
- `.tmp/native-build-regression.log`：全部 **28/28** 独立进程回归通过。

Ruff、184 个 Python 文件的架构/语法检查、依赖检查与差异空白检查通过。
源码包与 wheel 的复核目录为 `.tmp/native-build-artifacts`，构建及核验日志为
`.tmp/native-build-artifacts-build.log`、`.tmp/native-build-artifacts-verify.log`；
这两类包的校验不代表原生 exe 验收通过。

## 补齐工具后的步骤

在已安装的 VS 2022 或更新版本中添加“使用 C++ 的桌面开发”，包含 MSVC x64 工具和 Windows SDK。
这是本机开发工具的安装操作，不属于修改项目源码。工具齐备后：

```powershell
.\build.ps1 -CheckOnly
.\build.ps1
.venv\Scripts\python.exe -X utf8 -m tools.verify_executable dist --smoke --report .tmp/executable-smoke.json
```

先确认原生探针通过，再检查正式构建返回成功、`dist\mjia-home.exe` 存在、
构建产物未包含个人 JSON 文件。完整验收必须对整个 `dist` 目录执行：

1. 使用新的临时目录设置 `MIHOME_DATA_DIR`、`MIHOME_AUTH_PATH`，设置 `MIHOME_OFFLINE=1`；
   工作目录使用独立空目录，避免依赖仓库资源或迁移真实用户文件。
2. 分别启动默认 Widgets 前端和 `--frontend qml`，检查 Qt 插件、翻译、图标、3D 模型资源和正常退出。
   两端共享单实例锁，需依次运行；不得强制结束用户原有实例。
3. QML 创建临时户型、另存两个命名视图、编辑和切换，正常退出后重启，核对当前选择和几何恢复。
4. 检查隔离目录日志，确认无 QML 加载、DLL、缺资源或未捕获异常。
5. 将本机 exe 验收结果和日志补到此记录。源码测试与原生探针均不能替代这些步骤；
   离线验收也不证明真实米家登录和设备控制可用。

专项回归命令：

```powershell
.venv\Scripts\python.exe -X utf8 -m tests.build_environment_test
```

专项用临时目录模拟旧/新/残缺工具链、非默认 SDK、中文路径、环境激活失败及编译/链接失败。
探针的成功路径用夹具模拟，并不宣称本机已经具备符合要求的 MSVC 或已经完成真正的应用链接。

## 同日继续：安装权限与产物替换

已实际尝试现有 Visual Studio Installer 的 `modify` 命令，仅添加
`Microsoft.VisualStudio.Component.VC.Tools.x86.x64`，使用静默、不重启和不更新安装器参数。
安装器在执行安装前退出，返回 **5007**，明确记录：
`Commands with --quiet or --passive should be run elevated from the beginning.`
本会话未提权，没有安装成功，也没有修改权限策略；当前工具链阻塞仍然存在。
证据在 `.tmp/vs-cpp-modify-result.log` 和 `.tmp/vs-cpp-modify.stdout.log`。

需由用户在管理员会话中为已安装的较新 VS 添加 C++ 编译工具；
也可在 Visual Studio Installer 里选择“使用 C++ 的桌面开发”和 Windows SDK。
完成后先运行 `-CheckOnly`，确认 C 编译和 Python/SDK 链接确实通过。

已修复后续构建输出流程中可独立验证的旧文件残留问题：

- 一次本地构建持有 `.tmp/nuitka-build.lock`，避免两个构建同时清理或替换输出。
- Nuitka 的 C/object 缓存和编译报告进入 `.tmp/nuitka`；每次只重新生成 `run.dist`，
  `-Clean` 清理该编译暂存，不提前删除上次可用的 `dist`。
- `tools/artifact_contract.py` 共享资源清单和个人数据文件名规则，wheel、源码包与 exe 检查不各自维护不同列表。
- `tools/verify_executable.py` 验证 exe/Python/主要 Qt DLL 的 x64 PE 头、关键 Qt 插件及 QML 目录、
  中文翻译、全部应用资源和 qtawesome 字体/字映射。应用和字体资源逐字节对比，exe 摘要按块计算。
- 拒绝个人数据文件（大小写不敏感）和链接/联接点，再整体替换 `dist`，不做旧目录增量合并。
  普通替换失败会回滚；备份清理失败仅报告保留位置，不把已经成功的替换误报成失败。
- 旧输出若含有遗留个人 JSON 文件，直接拒绝替换/清理，要求先自行保存数据。

目录替换使用两次重命名，**不是断电级原子事务**。如果进程恰在两次重命名之间被终止，
旧输出仍在 `.tmp/build-output-backups/previous-dist-<ID>`；需核对后手动恢复为 `dist`。
该备份目录不在 `-Clean` 的删除范围内。回滚也失败时会报告保留路径，不继续删除旧目录。

## 双前端启动检查工具的范围

`--smoke` 会先校验真实 Nuitka 目录，再分别运行 Widgets 和 QML：

- 使用独立临时数据、认证、缓存、锁和工作目录，清理 Python/Qt/QML 搜索路径环境覆盖；
  只保留系统 PATH，禁用用户 site-packages、真实 HTTP、热更新和 GitHub 自动更新。
- 为子进程使用随机 `USERNAME` 字符串隔离 IPC 命名，不创建或修改系统用户。
  这样不会被真实应用实例拦截，也不会唤起或关闭用户原有窗口。
- 只观察本工具启动的进程及其子进程（包含 Windows venv 解释器跳转器）。
  Widgets 窗口观察后通过正常关闭事件退出；QML 使用已有 `--shot` 路径截图后退出。
- 要求看到可见窗口、退出码为 0、无致命启动日志，QML 截图必须可解码、尺寸有效且有可见内容。
  提前退出、超时和缺截图都失败；超时清理只针对本次创建的进程树。
- 成功和失败都能写结构化报告，证据临时目录保留日志及截图，输出目录不写入运行配置。

没有认证数据时检查的是**未登录界面和退出**。它不声称验证登录后的 3D 渲染、
户型编辑、多视图恢复或真实设备功能；这些仍需要在最终 exe 中继续验收。

另有显式分离的源码自检模式，只用于确认启动检查工具可工作：

```powershell
.venv\Scripts\python.exe -X utf8 -m tools.verify_executable --source-smoke --report .tmp/startup-source-smoke-final.json
.venv\Scripts\python.exe -X utf8 -m tests.executable_artifact_test
```

本机源码自检最终报告 `mode=source-smoke, passed=true`：Widgets 显示窗口后正常退出约 10.45 秒，
QML 显示未登录界面、保存截图并正常退出约 5.30 秒。没有真实账号或网络请求；
离线拒绝二维码请求是预期结果。报告为 `.tmp/startup-source-smoke-final.json`，
此结果没有被标为 exe 验收成功。

`executable_artifact_test` 覆盖伪装 exe、错误架构/缺少/重复 DLL、资源和字体不一致、
大小写个人数据、链接拒绝、旧文件不残留、普通/回滚/清理失败、越界目标、
隔离环境、无窗口/提前退出/错误退出码/缺截图/超时及失败报告。

本轮完整回归为 **29/29**，日志 `.tmp/executable-pipeline-regression.log`；
Ruff、187 个 Python 文件架构/语法检查、依赖检查及差异空白检查通过。
专项日志为 `.tmp/executable-artifact-targeted-final.log`，
PowerShell 7/5.1 的工具链脚本回归为 `.tmp/executable-build-environment.log`。
新增工具和文档的源码包/wheel 在 `.tmp/executable-pipeline-artifacts` 重新构建核对，
日志为 `.tmp/executable-pipeline-artifacts-build.log` 和 `.tmp/executable-pipeline-artifacts-verify.log`。
最终应用 exe 仍未生成，后续验收依旧受上述安装权限阻塞。
