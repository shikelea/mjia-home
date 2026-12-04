# mjia-home

<p align="center">
  <img src="docs/images/startup-animation.gif" width="320" alt="mjia-home Logo 开屏动画" />
</p>

<p align="center">
  面向 Windows 的米家桌面控制中心<br />
  设备、户型与自动化，在一个安静清晰的界面里。
</p>

<p align="center">
  <a href="https://github.com/shikelea/mjia-home/releases">Windows 免安装版</a>
  · <a href="https://github.com/shikelea/mjia-home/issues">反馈问题</a>
  · GPL-3.0-or-later
</p>

<p align="center">
  <img src="docs/images/home-3d.png" width="840" alt="mjia-home 的设备与户型界面" />
</p>

## 让日常控制更直接

mjia-home 使用 [mijiaAPI](https://github.com/Do1e/mijia-api) 连接米家账号，在 Windows 桌面管理设备、场景与家庭空间。首次使用时扫码登录；账号凭据由上游 API 按其默认方式保管。截图使用演示数据。

- **设备与房间**：按家庭和房间浏览设备，查看状态、传感器读数与耗材提醒；支持常用控制、场景和定时任务。
- **空间视图**：在 3D 户型中查看空间与设备，也可编辑户型、墙体和家具。
- **自动化编排**：在画布上连接应用启动、运行场景和设备调整等组件；桌面进程可作为触发条件。
- **桌面与托盘**：从系统托盘快速控制设备，或把常用设备放在桌面组件中。
- **轻量偏好**：深浅主题、界面缩放、设备别名与卡片布局均可按需调整。

<p align="center">
  <img src="docs/images/automation-canvas.png" width="840" alt="自动化编排画布" />
</p>

## 获取与运行

前往 [Releases](https://github.com/shikelea/mjia-home/releases) 下载 Windows x64 免安装 ZIP。完整解压后运行 `mjia-home.exe`，首次启动扫码登录米家账号。请保留解压目录中的 `_internal` 文件夹。

也可从源码运行（Windows、Python 3.13）：

```powershell
git clone https://github.com/shikelea/mjia-home.git
cd mjia-home
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe run.py
```

构建可分享的免安装包：

```powershell
.\build_portable.ps1
```

输出位于 `dist/portable/`。每个 ZIP 都带对应源码、许可证和依赖声明；离线构建验收记录也一并生成。

## 隐私与数据

应用只在登录后读取米家账号的家庭和设备信息。自动化进程扫描在本机完成，进程名称用于匹配用户配置的触发条件。偏好、设备缓存、户型和日志保存在 `%LOCALAPPDATA%\MiHome-Windows`；该目录名为兼容已有安装而保留。发布包不包含制作者的账号或设备数据。

## 开发与检查

```powershell
.venv\Scripts\python.exe -X utf8 -m tests
```

测试使用隔离的临时数据目录和离线模式；不会访问真实账号或控制设备。

## 一起完善设备适配

作者手头的米家设备有限，暂时无法逐一验证所有型号。欢迎开发者协助适配更多设备、完善控制面板与交互；也欢迎在 [Issues](https://github.com/shikelea/mjia-home/issues) 中提供设备型号、问题描述和脱敏后的日志，或提交 Pull Request。

## 许可与致谢

本项目以 [GPL-3.0-or-later](LICENSE) 发布。特别感谢：

- [mijia-api](https://github.com/Do1e/mijia-api)：米家 API 与设备数据基础。
- [MiHome-Windows](https://github.com/huanyuejue/MiHome-Windows)：原始桌面项目；本项目沿用其实现，并在 [3D 分支](https://github.com/TYWIM/MiHome-Windows-3D) 的基础上继续开发。

项目内包含 [PySide6-SiliconUI](https://github.com/H1DDENADM1N/PySide6-SiliconUI) 组件。原作者版权与许可声明予以保留，其他依赖信息见便携包中的 `THIRD-PARTY-NOTICES.txt` 和 `licenses/`。
