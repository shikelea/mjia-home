# SPDX-License-Identifier: GPL-3.0-or-later
"""主 QML 热重载的离屏回归；不使用真实账号、网络或用户数据。"""

import os
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests._isolate import isolate

probe_directory = Path(isolate()).resolve() / "qml"

from PySide6.QtCore import QCoreApplication, QEvent, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest

from app.qmlbridge.hot_reload import HotReloader

app = QGuiApplication([])


def _drain_deletions() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _source(name: str) -> str:
    return ('import QtQuick\nimport "../scene"\n'
            "Window { id: probe; visible: true; width: 160; height: 100; "
            f'objectName: "{name}"; onClosing: Qt.quit(); '
            'property bool dirtyDraft: false; '
            'Item { objectName: "floorPlanEditor"; function hasUnsavedChanges() { return probe.dirtyDraft } } '
            "property int sceneVersion: sharedProbe.version; "
            "SharedProbe { id: sharedProbe } }\n")


def _run_checks() -> None:
    root_path = probe_directory / "app" / "main.qml"
    component_path = root_path.parent / "components" / "Control.qml"
    prototype_path = probe_directory / "prototype" / "data" / "FloorPlan.js"
    scene_path = probe_directory / "scene" / "SharedProbe.qml"
    board_path = probe_directory / "board" / "BoardWindow.qml"
    for path in (root_path, component_path, prototype_path, scene_path, board_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    root_path.write_text(_source("initial"), encoding="utf-8")
    component_path.write_text("import QtQuick\nItem {}\n", encoding="utf-8")
    prototype_path.write_text("var sample = 1\n", encoding="utf-8")
    scene_path.write_text("import QtQuick\nQtObject { property int version: 1 }\n",
                          encoding="utf-8")
    board_path.write_text(_source("independentBoard"), encoding="utf-8")

    engine = QQmlApplicationEngine()
    qml_quit_events = []
    engine.quit.connect(lambda: qml_quit_events.append(True))
    engine.load(QUrl.fromLocalFile(str(root_path)))
    assert len(engine.rootObjects()) == 1, "测试主窗口未创建"
    reloader = HotReloader(engine, root_path)
    assert reloader.parent() is engine, "热重载器未绑定 engine 生命周期"
    assert reloader._watcher.parent() is reloader
    assert reloader._pending.parent() is reloader

    watched = {Path(path).resolve() for path in (
        reloader._watcher.files() + reloader._watcher.directories())}
    assert root_path in watched and component_path in watched, "未监听主界面组件"
    assert prototype_path in watched, "未监听 prototype 依赖"
    assert scene_path in watched, "未监听共享 scene 组件"
    assert not any(path == board_path.parent or board_path.parent in path.parents
                   for path in watched), "独立挂件进入了主窗口热重载范围"
    reloader._on_changed(str(board_path))
    assert not reloader._pending.isActive(), "挂件变化触发了主窗口重载"

    # 独立创建的窗口不应被主窗口替换流程销毁。
    board_component = QQmlComponent(engine, QUrl.fromLocalFile(str(board_path)))
    board = board_component.create()
    assert board is not None and board.isVisible(), "测试独立窗口未创建"
    replacements = []
    reloader.rootReplaced.connect(replacements.append)

    # 手动重载时屏蔽文件系统事件，避免同一次测试写入又触发一次去抖重载。
    reloader._watcher.blockSignals(True)
    for index in range(3):
        old_root = engine.rootObjects()[0]
        root_path.write_text(_source(f"reloaded_{index}"), encoding="utf-8")
        reloader._reload()
        assert not old_root.isVisible(), "新主窗口成功创建后旧窗口仍可见"
        _drain_deletions()
        roots = engine.rootObjects()
        assert len(roots) == 1, f"重载后根窗口数量增长: {len(roots)}"
        assert roots[0].objectName() == f"reloaded_{index}", "没有加载最新 QML"
        assert replacements[-1] is roots[0], "未通知新的主窗口实例"
        assert len(app.allWindows()) == 2 and board.isVisible(), \
            "主窗口重载影响了独立窗口"
        assert not qml_quit_events, "替换窗口触发了 onClosing 的 Qt.quit()"
        assert not quit_events, "替换旧窗口时触发了应用退出"

    old_root = engine.rootObjects()[0]
    old_root.setProperty("dirtyDraft", True)
    root_path.write_text(_source("blocked_by_draft"), encoding="utf-8")
    reloader._reload()
    _drain_deletions()
    assert engine.rootObjects() == [old_root] and old_root.isVisible()
    assert old_root.property("dirtyDraft") and len(replacements) == 3, "热重载丢弃了未保存草稿"
    old_root.setProperty("dirtyDraft", False)
    root_path.write_text("import QtQuick\nWindow { invalid: }\n", encoding="utf-8")
    reloader._reload()
    _drain_deletions()
    assert engine.rootObjects() == [old_root] and old_root.isVisible(), \
        "错误 QML 没有保留原主窗口"
    assert len(replacements) == 3, "失败的重载仍发出了替换通知"
    assert not qml_quit_events, "错误 QML 触发了 Qt.quit()"
    assert not quit_events, "错误 QML 导致了应用退出"

    root_path.write_text(_source("recovered"), encoding="utf-8")
    reloader._reload()
    _drain_deletions()
    assert len(engine.rootObjects()) == 1
    assert engine.rootObjects()[0].objectName() == "recovered", "修复 QML 后未恢复"
    assert len(replacements) == 4

    app.processEvents()
    reloader._watcher.blockSignals(False)
    board_path.write_text(_source("changedBoard"), encoding="utf-8")
    QTest.qWait(300)
    assert not reloader._pending.isActive() and len(replacements) == 4, \
        "保存独立挂件 QML 创建了新的主窗口"
    assert board.isVisible() and board.objectName() == "independentBoard"
    assert not qml_quit_events, "热重载触发了关闭主窗口的退出路径"
    assert not quit_events, "热重载期间应用提前退出"

    # A shared component is an actual QML dependency, so changing it must both
    # trigger the watcher and clear the old component cache before replacing.
    scene_path.write_text("import QtQuick\nQtObject { property int version: 2 }\n",
                          encoding="utf-8")
    QTest.qWait(350)
    _drain_deletions()
    assert len(replacements) == 5 and len(engine.rootObjects()) == 1, \
        "共享 scene 修改没有替换主窗口，或重复创建了窗口"
    assert engine.rootObjects()[0].property("sceneVersion") == 2, \
        "共享 scene 修改未清除旧组件缓存"
    assert board.property("sceneVersion") == 1 and board.isVisible(), \
        "主窗口重载意外更新或关闭了独立挂件"
    assert not qml_quit_events and not quit_events

    # 测试完成后再关闭引擎，防止活跃 watcher 进入后续清理阶段。
    engine.deleteLater()
    board.deleteLater()
    _drain_deletions()


def _run_prototype_entry_checks() -> None:
    # The account-free entry uses prototype/main.qml directly, so its sibling
    # shared scene directory must remain watched without including app/board.
    root_path = probe_directory / "prototype" / "main.qml"
    scene_path = probe_directory / "scene" / "SharedProbe.qml"
    data_path = root_path.parent / "data" / "FloorPlan.js"
    board_path = probe_directory / "board" / "BoardWindow.qml"
    root_path.write_text(_source("prototype"), encoding="utf-8")
    engine = QQmlApplicationEngine()
    engine.load(QUrl.fromLocalFile(str(root_path)))
    assert len(engine.rootObjects()) == 1
    reloader = HotReloader(engine, root_path)
    watched = {Path(path).resolve() for path in (
        reloader._watcher.files() + reloader._watcher.directories())}
    assert root_path in watched and data_path in watched and scene_path in watched, \
        "prototype 入口未同时监听原型与共享 scene 两个目录"
    assert not any(probe_directory / excluded == path
                   or probe_directory / excluded in path.parents
                   for excluded in ("app", "board") for path in watched), \
        "prototype 入口监听了独立应用或挂件目录"

    replacements = []
    qml_quit_events = []
    reloader.rootReplaced.connect(replacements.append)
    engine.quit.connect(lambda: qml_quit_events.append(True))
    scene_path.write_text("import QtQuick\nQtObject { property int version: 3 }\n",
                          encoding="utf-8")
    QTest.qWait(350)
    _drain_deletions()
    assert len(replacements) == 1 and len(engine.rootObjects()) == 1
    assert engine.rootObjects()[0].property("sceneVersion") == 3, \
        "prototype 入口未重新加载共享 scene 依赖"

    data_path.write_text("var sample = 2\n", encoding="utf-8")
    QTest.qWait(350)
    _drain_deletions()
    assert len(replacements) == 2 and len(engine.rootObjects()) == 1, \
        "prototype 数据修改没有触发单次替换"
    board_path.write_text(_source("boardSavedDuringPrototype"), encoding="utf-8")
    QTest.qWait(300)
    assert len(replacements) == 2 and not reloader._pending.isActive(), \
        "prototype 入口错误监听了独立挂件"
    assert not qml_quit_events and not quit_events, "prototype 热重载触发了退出"
    engine.deleteLater()
    _drain_deletions()


quit_events = []
failures = []
completed = []
app.aboutToQuit.connect(lambda: quit_events.append(True))


def _exercise_and_quit() -> None:
    try:
        _run_checks()
        _run_prototype_entry_checks()
        completed.append(True)
    except BaseException as error:
        failures.append(error)
    finally:
        app.quit()


QTimer.singleShot(0, _exercise_and_quit)
app.exec()
if failures:
    raise failures[0]
assert completed, "热重载检查完成前应用退出"
print("QML HOT RELOAD PASS: replacement, failure recovery, lifetime and watch scope")
