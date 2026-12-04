# Windows 本地便携包

当前分发路线为 **PyInstaller onedir + ZIP**。源码继续使用 Python、QML/JavaScript；
不执行 Python→C 转换，不调用 Nuitka/MSVC，不安装 C/C++ 编译器。
打包只在本地生成文件，不提交、不推送、不创建 GitHub Release。

## 构建

需要 Windows x64 Python 3.13。优先使用已有 `.venv`，没有时使用 `py -3.13`，
也可通过 `-Python <解释器绝对路径>` 指定。请在项目目录运行：

```powershell
.\build_portable.ps1
```

也可双击 `build_portable.bat`。脚本创建独立的 `.tmp/portable-venv`，
按 `requirements/runtime.lock` 和 `requirements/portable.lock` 安装二进制 wheel；
找不到兼容 wheel 时直接失败，不能回退到源码编译。
`tools/portable.spec` 是 PyInstaller 参数及资源清单的入口。

已经准备好完整依赖 wheel 目录时可离线安装打包依赖：

```powershell
.\build_portable.ps1 -Wheelhouse D:\Wheelhouse
```

已有完整打包环境时可用 `-SkipInstall` 跳过安装，但仍会校验每个锁定版本和依赖一致性。
不要使用历史 `build.ps1` / `build_msvc.bat`，它们是已暂停的原生编译路线。

## 输出与分享

每次构建使用新的独立目录，只有全部验证通过才写入：

```text
dist/portable/<本次构建编号>/
  mjia-home-<版本>-win-x64.zip
  SHA256SUMS.txt
  verification.json
```

把 **ZIP** 发给对方即可。ZIP 内有完整 `mjia-home/` 目录：

- `mjia-home.exe`：默认启动 QML 界面；`--frontend qtwidgets` 可显式使用兼容界面。
- `_internal/`：Python、Qt、QML、3D 模型、图标字体等依赖，不能删掉或单独拆发 EXE。
- `使用说明.txt`、`LICENSE`、`THIRD-PARTY-NOTICES.txt`、`licenses/`。
- `SOURCE/`：本次构建对应的源码包，包含未提交的当前项目实现，不包含本机配置。
- `BUILD-INFO.json`：版本与依赖清单，不记录本机个人路径。

对方应完整解压后运行，而不是在压缩软件里直接双击。无需安装 Python 或开发工具，
首次使用登录自己的米家账号。个人配置与日志保存在 `%LOCALAPPDATA%\MiHome-Windows`，
此旧目录名为已有用户保留，与程序资源目录分开。

旧 `dist` 和历史输出不会被清理、合并或覆盖。构建过程与失败证据保存在
`.tmp/portable/<本次构建编号>/`，不打进分享 ZIP。

## 验证范围

打包流程依次检查：

1. 架构/语法规则与锁定依赖；拒绝未解析的原生 DLL 依赖，检查 EXE、Python DLL 和主要 Qt DLL 的 x64 PE 头。
2. QML、GLB、图标、字体逐文件校验；Qt 平台、Controls、Quick3D/AssetUtils、Assimp 导入插件与中文翻译资源。
3. 产物中的认证、设备缓存、户型、个性化配置、日志、锁和链接；源码归档同样检查个人数据文件名。
4. ZIP 完整性，以及解压到含中文和空格路径后的资源完整性。
5. 直接运行解压后的 EXE，检查 TLS/证书、压缩、decimal、ctypes、XML 原生模块；
   编译主窗口、桌面组件、户型编辑、托盘等 QML 组件，实际加载并渲染 GLB。
6. 空标准句柄下的窗口版启动，防止第三方日志模块错误依赖控制台；两个前端的可见窗口、
   QML 截图、正常退出和错误日志；运行后确认程序资源没有被写入或改动。
7. 最终 ZIP 的 SHA-256。

所有 EXE 验证使用独立的数据、认证、临时目录及单实例命名空间，强制离线，
清除外部 Python/Qt/QML 搜索路径，PATH 只保留系统目录，不借用项目解释器或本机 Qt。
不会关闭用户已经运行的程序，也不会读取真实认证或户型。

这些是**本机隔离离线验收**，不等于已在另一台干净电脑上验收；真实扫码登录、设备控制、
不同显卡/DPI/系统环境仍需实际确认。若 EXE 验证失败，不会把源码截图或 wheel 检查当成成功。
本流程不处理代码签名、安装器、自动更新或远端发布。
