# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""程序入口。

用法: .venv\\Scripts\\python.exe run.py
"""

import os
import sys


def _enable_per_monitor_dpi() -> None:
    """在导入 PySide6 之前把进程 DPI 感知设为 PerMonitorV2。

    Qt 库一加载就会确定进程的 DPI 感知级别，之后再调用
    SetProcessDpiAwarenessContext 会被系统拒绝（日志里表现为一条
    「拒绝访问」的警告）。因此这一步必须抢在导入之前完成。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 的句柄值为 -4
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


_enable_per_monitor_dpi()

from PySide6.QtCore import QTimer, Qt

from app import __version__

_SERVER_NAME = "MiHome-Windows"
_LOCK_NAME = "MiHome-Windows.lock"


def _set_console_visible(visible: bool) -> None:
    """Nuitka onefile 通过控制台解压文件，解压完成后隐藏控制台窗口；
    崩溃时再恢复，保证 start.bat 承诺的「截屏报错」可兑现。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 4 if visible else 0)  # SW_SHOWNOACTIVATE / SW_HIDE
    except Exception:
        pass


from app.bootstrap import _apply_ui_scale_env, _enable_qt_accessibility, _install_qt_translator


def _requested_frontend() -> str:
    """解析 --frontend 选择器：qtwidgets（默认）| qml。

    也可用环境变量 MIHOME_FRONTEND 指定，便于 start.bat / 快捷方式切换。
    QML 前端仍在开发中，默认保持 QtWidgets 不变。
    """
    if "--frontend" in sys.argv:
        idx = sys.argv.index("--frontend")
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1].strip().lower()
    return os.environ.get("MIHOME_FRONTEND", "").strip().lower() or "qtwidgets"


def main() -> int:
    # 日志先落地：控制台在运行期是隐藏的，异常与失败只能靠文件留存
    from app import is_packaged, setup_logging
    setup_logging()

    # QML 前端走独立入口，自己创建支持原生托盘菜单的 QApplication；
    # 主界面仍使用 QtQuick/Basic，不初始化 Widgets 的业务窗口、滚动或提示控制器。
    # 必须在创建应用实例之前分流，保持每个进程只有一份 Qt application。
    if _requested_frontend() == "qml":
        from app.qml_app import run as run_qml
        return run_qml()

    # 源码模式额外把控制台输出与崩溃堆栈同步写进 app.log：崩溃时
    # 控制台窗口会一起消失，事后只剩这个文件能提供线索
    if not is_packaged():
        from app.core import _json_store
        from app.diagnostics import setup_console_log
        setup_console_log(_json_store.data_file("app.log"))
    from PySide6.QtWidgets import QApplication
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    _apply_ui_scale_env()
    _enable_qt_accessibility()
    app = QApplication(sys.argv)
    from app.core.single_instance import install_single_instance, activate_window
    instance = install_single_instance(app)
    if instance is None:
        return 0

    # 无障碍桥接必须在任何控件创建之前安装：全局事件过滤器要能捕获
    # 后续所有 widget 的 Show / ChildAdded，才能补上名称、焦点与键盘入口。
    # 纯加法，不改变既有绘制与鼠标交互；详见 app/ui/a11y.py。
    from app.ui.a11y import install_accessibility
    app._a11y_bridge = install_accessibility(app)  # type: ignore[attr-defined]

    # Qt 自带控件的文案（取色板、消息框按钮等）按系统语言加载翻译：
    # 不加载时 QColorDialog 会整屏英文（"Basic colors"/"OK"/"Cancel"）
    _install_qt_translator(app)

    # 主题必须在创建任何控件之前生效：调色板决定全部内联样式的取值
    from app.core.settings_store import get_theme_mode
    from app.ui.theme_service import apply_theme
    # apply_theme 内部已设置全局 QSS，无需重复应用
    apply_theme(get_theme_mode())

    # 原生 QToolTip 在系统深色模式下始终是黑底，QSS 覆盖不稳定；
    # 统一换成自绘提示窗，配色跟随应用主题
    from app.ui.tooltip import TooltipController
    app._tooltip_controller = TooltipController(app)  # type: ignore[attr-defined]

    # 滚轮滚动统一走缓动动画，避免原生逐条跳变的抽帧感
    from app.ui.smooth_scroll import SmoothScrollFilter
    app._smooth_scroll = SmoothScrollFilter(app)  # type: ignore[attr-defined]

    # 应用默认字体（抗锯齿优先）。默认字号放在这里而不是全局 QSS 里，
    # 控件自己 setFont 的字号才不会被样式表压平
    from app.ui import si_theme
    app.setFont(si_theme.base_font())
    app.setApplicationName("mjia-home")
    app.setApplicationDisplayName("mjia-home")
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)

    from app.ui.main_window import MainWindow
    window = MainWindow()

    instance.activationRequested.connect(lambda: activate_window(window))

    from app.core.settings_store import get_start_minimized, get_minimize_to_tray
    # 以托盘方式静默启动：完全不显示主窗口（设备列表在后台加载，
    # 卡片网格延迟到首次唤出才构建，常驻内存显著更低）。曾用
    # 「透明 show 再隐藏」初始化原生窗口，但那会连带构建整页卡片
    _start_hidden = get_start_minimized() and get_minimize_to_tray()
    if not _start_hidden:
        window.show()
    # 登录检查放在 show 之后发起：回调经队列信号回到主线程，
    # 先启动事件循环可保证首次回调不被阻塞在窗口绘制之前
    window.start()
    if _start_hidden:
        # 事件循环转起来、后台加载完成后修剪工作集
        from app import trim_working_set

        QTimer.singleShot(500, trim_working_set)
    try:
        return app.exec()
    finally:
        instance.release()


if __name__ == "__main__":
    _set_console_visible(False)
    try:
        code = main()
    except BaseException:
        # 崩溃时恢复控制台并保留报错内容等用户确认，
        # 避免窗口一闪而过、用户按 start.bat 提示截屏时什么都看不到
        _set_console_visible(True)
        import traceback
        traceback.print_exc()
        try:
            input("程序异常退出，按回车键关闭…")
        except Exception:
            pass
        code = 1
    raise SystemExit(code)
