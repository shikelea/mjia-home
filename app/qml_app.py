# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""QML 前端的启动入口。由 run.py 的 --frontend qml 选择器调用。

与 QtWidgets 前端共用全部后端（app.core），但窗口层换成 QtQuick：
  - AppVM 作为 context property "App" 注入
  - ThemeBridge 作为 context property "Theme" 注入
  - 主题切换经 ThemeController → ThemeBridge.refresh() 广播

热更新：监听主界面与原型依赖，加载成功后替换主窗口（仅开发模式，
MIHOME_QML_HOT=1 或未打包时默认开启）；独立桌面挂件需重启查看 QML 修改。
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QFont, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtWidgets import QApplication

from app import is_packaged, resource_path
from app.core import settings_store
from app.core.service import MijiaService
from app.qmlbridge.app_vm import AppVM
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.hot_reload import HotReloader
from app.qmlbridge.orchestration_controller import OrchestrationController
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.session_controller import SessionController
from app.qmlbridge.tray_panel_controller import TrayPanelController
from app.qmlbridge.theme import ThemeBridge
from app.ui.theme_service import ThemeController, apply_theme

logger = logging.getLogger(__name__)

QML_DIR = resource_path("app/qml")


def run(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # 原生 Windows Controls 样式不支持项目自绘的背景与滚动条部件。
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    # Python QQuick3DGeometry 的同步需留在 GUI 线程，避免渲染线程等待 GIL。
    os.environ.setdefault("QSG_RENDER_LOOP", "basic")
    shot_path: Path | None = None
    if "--shot" in argv:
        idx = argv.index("--shot")
        if idx + 1 < len(argv):
            shot_path = Path(argv[idx + 1]).resolve()

    from app.bootstrap import _apply_ui_scale_env, _enable_qt_accessibility, _install_qt_translator
    _apply_ui_scale_env()
    _enable_qt_accessibility()
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)
    # Native tray menus need QApplication; the main UI remains QtQuick/Basic.
    app = QApplication(argv)
    app.setApplicationName("mjia-home")
    app.setApplicationDisplayName("mjia-home")
    app.setWindowIcon(QIcon(str(resource_path("app/ui/mihome-logo.png"))))
    from app.core.single_instance import install_single_instance
    instance = install_single_instance(app)
    if instance is None:
        return 0
    _install_qt_translator(app)

    # 字体：与 run.py 保持一致
    font = QFont("Microsoft YaHei UI", 9)
    font.setStyleStrategy(QFont.PreferAntialias)
    font.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(font)

    # 主题：先按设置初始化 si_theme，再建桥
    apply_theme(settings_store.get_theme_mode(), use_siui=False)
    theme_bridge = ThemeBridge()

    # 主题切换 → 桥刷新
    controller = ThemeController(use_siui=False)
    controller.theme_changed.connect(lambda _mode: theme_bridge.refresh())

    # 视图模型
    service = MijiaService()
    vm = AppVM(service=service)
    vm.set_theme_controller(controller)
    orchestration = OrchestrationController(vm, vm)

    register_scene_types()
    engine = QQmlApplicationEngine()
    session = SessionController(app, engine, force_visible=shot_path is not None)
    tray_panel = TrayPanelController(engine, vm, anchor=session.tray_geometry)
    session.quickRequested.connect(tray_panel.set_visible)
    tray_panel.visibilityChanged.connect(session.set_quick_visible)
    tray_panel.mainRequested.connect(session.activate_main)
    vm.settingsChanged.connect(session.sync_settings)
    asset_catalog = AssetCatalog(engine)
    floor_plan_controller = FloorPlanController(parent=engine)
    root_qml = QML_DIR / "app" / "main.qml"
    # Theme 用 context property 而非 qmlRegisterSingletonInstance：
    # PySide6 6.12 的该 API 绑定参数校验有误（type+callback 形式被拒），
    # context property 简单可靠，且 prototype 阶段已验证。
    engine.rootContext().setContextProperty("Theme", theme_bridge)
    engine.rootContext().setContextProperty("App", vm)
    engine.rootContext().setContextProperty("Automation", orchestration)
    engine.rootContext().setContextProperty("Detail", vm.detail_vm)
    board_controller = BoardController(engine, vm, engine)
    engine.rootContext().setContextProperty("BoardController", board_controller)
    engine.rootContext().setContextProperty("SceneAssets", asset_catalog)
    engine.rootContext().setContextProperty("FloorPlanStore", floor_plan_controller)
    engine.rootContext().setContextProperty("WindowSession", session)
    engine.rootContext().setContextProperty("StartupAnimationEnabled", shot_path is None)
    engine.load(QUrl.fromLocalFile(str(root_qml)))

    if not engine.rootObjects():
        logger.fatal("QML 加载失败")
        session.shutdown()
        tray_panel.shutdown()
        vm.shutdown()
        instance.release()
        return 1

    window = engine.rootObjects()[0]
    session.attach_window(window)
    instance.activationRequested.connect(session.activate_main)
    vm.start()
    board_controller.restore()

    hot_reload_default = "0" if is_packaged() else "1"
    if shot_path is None and os.environ.get(
            "MIHOME_QML_HOT", hot_reload_default) == "1":
        app._qml_hot_reloader = HotReloader(engine, root_qml)  # type: ignore[attr-defined]
        app._qml_hot_reloader.rootReplaced.connect(session.attach_window)
        logger.info("[hot] 主界面与原型依赖热重载已启用；独立挂件需重启")

    app.aboutToQuit.connect(board_controller.shutdown)
    app.aboutToQuit.connect(tray_panel.shutdown)
    app.aboutToQuit.connect(orchestration.shutdown)
    app.aboutToQuit.connect(vm.shutdown)

    if shot_path is not None:
        # --open-did <did>：截图前自动打开指定设备的详情（验证控件工厂用）
        open_did: str | None = None
        if "--open-did" in argv:
            idx = argv.index("--open-did")
            if idx + 1 < len(argv):
                open_did = argv[idx + 1]
        # --rename-did <did>：截图前打开改名对话框
        rename_did: bool = "--rename-did" in argv
        # --schedules：截图前打开定时任务对话框
        show_schedules: bool = "--schedules" in argv
        # --settings：截图前打开设置对话框
        show_settings: bool = "--settings" in argv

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
                    vm.renameRequested.emit("1187779278")
                else:
                    QTimer.singleShot(400, _rename)

            QTimer.singleShot(1200, _rename)
            QTimer.singleShot(3500, _grab)
        elif show_schedules:
            _orig_rules: list | None = None

            def _sched() -> None:
                nonlocal _orig_rules
                if getattr(vm, "_devices", None):
                    # 插入一条临时规则让列表非空（截图后还原），验证列表渲染。
                    # 必须走 add_schedule 而不是直接调 store：只有它会把
                    # schedulesChanged 发出去，QML 的绑定才会刷新
                    from app.core import schedule_store as _ss

                    _orig_rules = _ss.load()
                    devs = vm._devices
                    if devs:
                        vm.add_schedule(devs[0].did, "07:30", "on")
                    window.showSchedules()
                else:
                    QTimer.singleShot(400, _sched)

            def _grab() -> None:
                image = window.grabWindow()
                shot_path.parent.mkdir(parents=True, exist_ok=True)
                ok = image.save(str(shot_path))
                # 截图完成后才还原规则，否则对话框里刚插入的规则被清掉
                if _orig_rules is not None:
                    from app.core import schedule_store as _ss

                    _ss.save(_orig_rules)
                logger.info("[shot] %s saved=%s %dx%d",
                            shot_path, ok, image.width(), image.height())
                app.quit()

            QTimer.singleShot(1200, _sched)
            QTimer.singleShot(3500, _grab)
        elif show_settings:
            QTimer.singleShot(1500, window.showSettings)
            QTimer.singleShot(3500, _grab)
        else:
            QTimer.singleShot(2500, _grab)

    try:
        return app.exec()
    finally:
        instance.release()
