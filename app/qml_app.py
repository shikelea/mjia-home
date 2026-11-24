# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""QML 前端的启动入口。由 run.py 的 --frontend qml 选择器调用。

与 QtWidgets 前端共用全部后端（app.core），但窗口层换成 QtQuick：
  - AppVM 作为 context property "App" 注入
  - ThemeBridge 作为 context property "Theme" 注入
  - 主题切换经 ThemeController → ThemeBridge.refresh() 广播

热更新：与原型一致，监听 app/qml 下所有 .qml，保存即重载（仅开发模式，
MIHOME_QML_HOT=1 或未打包时默认开启）。
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

from app.core import settings_store
from app.core.service import MijiaService
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.theme import ThemeBridge
from app.ui.theme_service import ThemeController, apply_theme

logger = logging.getLogger(__name__)

QML_DIR = Path(__file__).resolve().parent / "qml"


class HotReloader:
    """QML 热重载：文件变化后清组件缓存并重设 source。

    与原型里验证过的实现一致（阶段 0 验收：延迟约 0.18s）。
    """

    def __init__(self, engine: QQmlApplicationEngine, root_qml: Path) -> None:
        self._engine = engine
        self._root = root_qml
        self._watcher = QFileSystemWatcher()
        self._pending = QTimer()
        self._pending.setSingleShot(True)
        self._pending.setInterval(180)
        self._pending.timeout.connect(self._reload)
        self._watcher.fileChanged.connect(self._on_changed)
        self._watcher.directoryChanged.connect(self._on_changed)
        self.refresh_paths()

    def refresh_paths(self) -> None:
        watched = self._watcher.files() + self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        dirs = {str(p) for p in QML_DIR.rglob("*") if p.is_dir()} | {str(QML_DIR)}
        if dirs:
            self._watcher.addPaths(sorted(dirs))
        files = [str(p) for pattern in ("*.qml", "*.js")
                 for p in QML_DIR.rglob(pattern)]
        if files:
            self._watcher.addPaths(files)

    def _on_changed(self, _path: str) -> None:
        self._pending.start()

    def _reload(self) -> None:
        logger.info("[hot] reloading QML ...")
        self._engine.clearComponentCache()
        self.refresh_paths()
        self._engine.load(QUrl.fromLocalFile(str(self._root)))


def run(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    shot_path: Path | None = None
    if "--shot" in argv:
        idx = argv.index("--shot")
        if idx + 1 < len(argv):
            shot_path = Path(argv[idx + 1]).resolve()

    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    app = QGuiApplication(argv)
    app.setApplicationName("MiHome-Windows-QML")

    # 字体：与 run.py 保持一致
    font = QFont("Microsoft YaHei UI", 9)
    font.setStyleStrategy(QFont.PreferAntialias)
    font.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(font)

    # 主题：先按设置初始化 si_theme，再建桥
    apply_theme(settings_store.get_theme_mode())
    theme_bridge = ThemeBridge()

    # 主题切换 → 桥刷新
    controller = ThemeController()
    controller.theme_changed.connect(lambda _mode: theme_bridge.refresh())

    # 视图模型
    service = MijiaService()
    vm = AppVM(service=service)

    engine = QQmlApplicationEngine()
    root_qml = QML_DIR / "app" / "main.qml"
    # Theme 用 context property 而非 qmlRegisterSingletonInstance：
    # PySide6 6.12 的该 API 绑定参数校验有误（type+callback 形式被拒），
    # context property 简单可靠，且 prototype 阶段已验证。
    engine.rootContext().setContextProperty("Theme", theme_bridge)
    engine.rootContext().setContextProperty("App", vm)
    engine.rootContext().setContextProperty("Detail", vm.detail_vm)
    engine.load(QUrl.fromLocalFile(str(root_qml)))

    if not engine.rootObjects():
        logger.fatal("QML 加载失败")
        return 1

    window = engine.rootObjects()[0]
    vm.start()

    if shot_path is None and os.environ.get("MIHOME_QML_HOT", "1") == "1":
        HotReloader(engine, root_qml)
        logger.info("[hot] watching %s — 保存 .qml 即生效", QML_DIR)

    app.aboutToQuit.connect(vm.shutdown)

    if shot_path is not None:
        # --open-did <did>：截图前自动打开指定设备的详情（验证控件工厂用）
        open_did: str | None = None
        if "--open-did" in argv:
            idx = argv.index("--open-did")
            if idx + 1 < len(argv):
                open_did = argv[idx + 1]
        # --rename-did <did>：截图前打开改名对话框
        rename_did: str | None = None
        if "--rename-did" in argv:
            idx = argv.index("--rename-did")
            if idx + 1 < len(argv):
                rename_did = argv[idx + 1]

        def _grab() -> None:
            image = window.grabWindow()
            shot_path.parent.mkdir(parents=True, exist_ok=True)
            ok = image.save(str(shot_path))
            logger.info("[shot] %s saved=%s %dx%d",
                        shot_path, ok, image.width(), image.height())
            app.quit()

        if open_did:
            # 等设备列表落地后再打开，否则 VM 里找不到这台设备
            def _open() -> None:
                # _devices 是 AppVM 的内部列表；Python 侧读 Property 拿不到值，
                # 这里直接读内部属性，避免再开一个只给调试用的 Property
                if getattr(vm, "_devices", None):
                    vm.open_device(open_did)
                else:
                    QTimer.singleShot(400, _open)

            QTimer.singleShot(1200, _open)
            QTimer.singleShot(3500, _grab)
        elif rename_did:
            def _rename() -> None:
                if getattr(vm, "_devices", None):
                    # 走与 UI 相同的信号链：main.qml 的 Connections 弹出对话框
                    vm.renameRequested.emit(rename_did)
                else:
                    QTimer.singleShot(400, _rename)

            QTimer.singleShot(1200, _rename)
            QTimer.singleShot(3500, _grab)
        else:
            QTimer.singleShot(2500, _grab)

    return app.exec()
