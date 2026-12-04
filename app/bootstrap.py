"""Shared GUI startup conventions; no frontend/window imports."""

import os
import sys

# 基准界面缩放：整体 UI 在系统缩放之上再乘 1.25，作为软件的默认
# 观感基线（即此前系统里 QT_SCALE_FACTOR=1.25 时的样子）；设置页的
# 「界面缩放比例」是在此基准之上的个人微调乘数（默认 100%）。
_BASE_UI_SCALE = 1.25


def _apply_ui_scale_env() -> None:
    """按「基准 1.25 × 设置乘数」写入 QT_SCALE_FACTOR。

    必须在 QApplication 创建之前调用；Qt 只在初始化时读取该变量，
    更改后需重启生效。始终覆写：系统环境里可能残留外部设置的值，
    若不覆盖会与基准叠加导致界面异常巨大。
    """
    from app.core.settings_store import get_ui_scale
    os.environ["QT_SCALE_FACTOR"] = f"{_BASE_UI_SCALE * get_ui_scale():g}"


def _enable_qt_accessibility() -> None:
    """强制激活 Qt 的 Windows UIA 无障碍桥接。

    ``qwindows.dll`` 里已静态编入 QWindowsUia，但 Qt 默认只在检测到 UIA
    客户端时才惰性激活；读屏软件晚于应用启动时，首个窗口的可访问树可能
    来不及建立。设为 1 让桥接从一开始就就绪。对不使用辅助技术的用户
    没有任何视觉或交互影响，也不额外加载 DLL。若用户显式设了值（含 0）
    则尊重用户选择。
    """
    os.environ.setdefault("QT_ACCESSIBILITY", "1")


def _install_qt_translator(app) -> None:
    """加载 Qt 自带控件的中文翻译，兼容源码与 Nuitka 打包两种布局。

    源码模式直接取 QLibraryInfo 指向的 PySide6/translations；打包后该
    目录被复制到 exe 旁边的 PySide6/translations，QLibraryInfo 不一定
    指得准，这里按候选路径逐个找，找到就装。
    """
    from pathlib import Path

    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    name = f"qtbase_{QLocale.system().name()}.qm"
    candidates: list[Path] = []
    try:
        candidates.append(
            Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)) / name)
    except Exception:
        pass
    exe_dir = Path(sys.executable).parent
    candidates.extend((
        exe_dir / "translations" / name,
        exe_dir / "PySide6" / "translations" / name,
    ))
    for path in candidates:
        if not path.is_file():
            continue
        translator = QTranslator(app)
        if translator.load(str(path)):
            app.installTranslator(translator)
            # 挂到 app 上保活：局部变量被回收后翻译会失效
            app._qt_translator = translator  # type: ignore[attr-defined]
            return


