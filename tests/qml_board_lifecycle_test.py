# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise board ownership, failed creation and terminal shutdown offline."""

import os
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"

from tests._isolate import isolate

data_dir = Path(isolate())

from PySide6.QtCore import (
    QCoreApplication, QEvent, QMetaObject, QObject, Property, QTimer, Signal,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
from shiboken6 import isValid

from app import qml_board
from app.core import board_store
from app.qmlbridge.board_controller import BoardController

app = QGuiApplication([])
app.setQuitOnLastWindowClosed(False)


class FakeApp(QObject):
    toastRequested = Signal(str, str)
    devices = Property("QVariantList", lambda self: [], constant=True)
    loggedIn = Property(bool, lambda self: True, constant=True)


class FakeTheme(QObject):
    accent = Property(str, lambda self: "#3dbba4", constant=True)
    panelBg = Property(str, lambda self: "#202124", constant=True)
    panelCard = Property(str, lambda self: "#2b2c30", constant=True)
    panelText = Property(str, lambda self: "#e8e8ea", constant=True)
    panelTextDim = Property(str, lambda self: "#9a9ca3", constant=True)
    panelBorder = Property(str, lambda self: "#42454b", constant=True)


vm, theme = FakeApp(), FakeTheme()
qml_warnings = []


def drain():
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def make_engine():
    engine = QQmlEngine()
    engine.warnings.connect(
        lambda warnings: qml_warnings.extend(error.toString() for error in warnings))
    engine.rootContext().setContextProperty("App", vm)
    engine.rootContext().setContextProperty("Theme", theme)
    return engine


def owned_objects(engine, object_type):
    # QQmlEngine's root context is not necessarily a QObject child of engine.
    return set(engine.findChildren(object_type)) | set(
        engine.rootContext().findChildren(object_type))


def check_failed_creation():
    engine = make_engine()
    board_store.set_enabled(True)
    broken = data_dir / "Broken.qml"
    broken.write_text("import QtQuick\nWindow { invalid: }\n", encoding="utf-8")
    original_contexts = len(owned_objects(engine, QQmlContext))
    with patch.object(qml_board, "BOARD_QML", broken):
        for _ in range(5):
            assert qml_board.create_board_window(engine, vm) is None
            drain()
            assert len(owned_objects(engine, QQmlContext)) == original_contexts, \
                "failed creation retained a per-window QML context"
            assert not owned_objects(engine, qml_board._BoardSettings)
            assert not getattr(engine, "_mihome_board_runtimes", [])
    assert board_store.get_enabled(), "factory failure changed the startup preference"

    # Also cover creation-time exceptions after allocating the runtime/context.
    with patch.object(qml_board, "QQmlComponent", side_effect=RuntimeError("create failed")):
        try:
            qml_board.create_board_window(engine, vm)
        except RuntimeError as exc:
            assert str(exc) == "create failed"
        else:
            raise AssertionError("unexpected creation error was swallowed")
    drain()
    assert len(owned_objects(engine, QQmlContext)) == original_contexts
    assert not owned_objects(engine, qml_board._BoardSettings)

    # A ready component can still fail during object creation.
    with patch.object(QQmlComponent, "createWithInitialProperties", return_value=None):
        assert qml_board.create_board_window(engine, vm) is None
    drain()
    assert len(owned_objects(engine, QQmlContext)) == original_contexts
    assert not owned_objects(engine, qml_board._BoardSettings)
    engine.deleteLater()
    drain()


def check_repeated_recreation():
    engine = make_engine()
    controller = BoardController(engine, vm, engine)
    context_count = None
    quit_connection_count = None
    for index in range(8):
        controller.restore()
        window = controller.window
        assert window is not None and window.isVisible()
        settings = window._mihome_board_settings
        context = settings.parent()
        runtime = window._mihome_board_runtime
        assert len(engine._mihome_board_runtimes) == 1
        controller.open_manager()
        manager = window.property("managerWindow")
        assert manager is not None and manager.isVisible()
        controller.open_manager()
        assert window.property("managerWindow") is manager
        assert len(engine._mihome_board_runtimes) == 1
        settings.set_opacity(0.41 + index * 0.01)
        settings.schedule_geometry_save(90 + index, 110, 510, 230)

        # Native destruction is different from closing/hiding a reusable board.
        window.deleteLater()
        drain()
        assert controller.window is None
        assert not isValid(window) and not isValid(manager) and not isValid(settings)
        assert not isValid(context) and not isValid(runtime)
        assert not engine._mihome_board_runtimes, "destroyed windows retained wrappers"
        # Qt creates shared style contexts on first use; these must stay bounded.
        remaining_contexts = len(owned_objects(engine, QQmlContext))
        if context_count is None:
            context_count = remaining_contexts
        assert remaining_contexts == context_count, "contexts grew on each recreation"
        remaining_connections = app.receivers("2aboutToQuit()")
        if quit_connection_count is None:
            quit_connection_count = remaining_connections
        assert remaining_connections == quit_connection_count, \
            "application quit retained callbacks from destroyed boards"
        assert not engine.findChildren(QQmlComponent)
        assert board_store.get_geometry() == (90 + index, 110, 510, 230)
        assert board_store.get_opacity() == round(0.41 + index * 0.01, 2)
    controller.shutdown()
    engine.deleteLater()
    drain()


def check_terminal_shutdown():
    engine = make_engine()
    controller = BoardController(engine, vm, engine)
    controller.restore()
    window = controller.window
    settings = window._mihome_board_settings
    window.openManager()
    manager = window.property("managerWindow")
    settings.set_opacity(0.63)
    # Move the actual window so its hide-time QML flush sees the latest position.
    window.setGeometry(240, 250, 580, 270)
    controller.shutdown()
    assert controller.window is None and not window.isVisible() and not manager.isVisible()
    assert board_store.get_geometry() == (240, 250, 580, 270)
    assert board_store.get_opacity() == 0.63
    assert controller.enabled and board_store.get_enabled()
    controller.shutdown()
    controller.restore()
    controller.set_enabled(False)
    assert controller.window is None and board_store.get_enabled(), \
        "late callbacks resurrected or changed a stopped session"
    drain()
    assert not isValid(window) and not isValid(manager) and not isValid(settings)
    assert not engine._mihome_board_runtimes
    engine.deleteLater()
    drain()


def check_failed_save_cleanup():
    engine = make_engine()
    controller = BoardController(engine, vm, engine)
    controller.restore()
    window = controller.window
    settings = window._mihome_board_settings
    previous_opacity = board_store.get_opacity()
    settings.set_opacity(0.91)
    toasts = []

    def collect_toast(message, level):
        toasts.append((message, level))

    vm.toastRequested.connect(collect_toast)
    with patch.object(board_store, "set_opacity", side_effect=OSError("test save failed")):
        controller.shutdown()
    vm.toastRequested.disconnect(collect_toast)
    assert toasts == [("test save failed", "error")], \
        "shutdown silently discarded a failed preference write"
    assert board_store.get_opacity() == previous_opacity
    drain()
    assert not isValid(window) and not isValid(settings)
    assert not engine._mihome_board_runtimes
    engine.deleteLater()
    drain()


def check_explicit_disposal():
    engine = make_engine()
    window = qml_board.create_board_window(engine, vm)
    settings = window._mihome_board_settings
    settings.set_opacity(0.67)
    settings.schedule_geometry_save(280, 290, 570, 260)
    window.hide()
    window.openManager()
    manager = window.property("managerWindow")
    color_dialog = manager.findChild(QObject, "customColorDialog")
    assert color_dialog is not None
    assert QMetaObject.invokeMethod(color_dialog, "open")
    assert color_dialog.property("visible")
    # A hidden board must also flush pending changes before engine replacement.
    settings.schedule_geometry_save(280, 290, 570, 260)
    qml_board.dispose_board_window(window)
    qml_board.dispose_board_window(window)
    assert not manager.isVisible() and not color_dialog.property("visible"), \
        "disposing a hidden board left a modal manager/color dialog open"
    assert board_store.get_opacity() == 0.67
    assert board_store.get_geometry() == (280, 290, 570, 260)
    drain()
    assert not isValid(window) and not isValid(settings)
    assert not isValid(manager) and not isValid(color_dialog)
    qml_board.dispose_board_window(window)
    replacement = qml_board.create_board_window(engine, vm)
    assert replacement is not None and replacement.isVisible()
    assert len(engine._mihome_board_runtimes) == 1
    qml_board.dispose_board_window(replacement)
    drain()
    assert not isValid(replacement)
    engine.deleteLater()
    drain()


def check_engine_ownership():
    engine = make_engine()
    window = qml_board.create_board_window(engine, vm)
    settings = window._mihome_board_settings
    window.openManager()
    manager = window.property("managerWindow")
    engine.deleteLater()
    drain()
    assert not isValid(window) and not isValid(manager) and not isValid(settings), \
        "deleting the engine left an independently owned board alive"


check_failed_creation()
check_repeated_recreation()
check_terminal_shutdown()
check_failed_save_cleanup()
check_explicit_disposal()
check_engine_ownership()

# No stale aboutToQuit callback may reach an already destroyed settings bridge.
engine = make_engine()
window = qml_board.create_board_window(engine, vm)
settings = window._mihome_board_settings
settings.set_opacity(0.72)
QTimer.singleShot(0, app.quit)
app.exec()
assert board_store.get_opacity() == 0.72
drain()
assert not isValid(window) and not isValid(settings)
assert not engine._mihome_board_runtimes
engine.deleteLater()
drain()
assert not [window for window in app.allWindows() if window.isVisible()]
assert not qml_warnings, qml_warnings
print("QML BOARD LIFECYCLE PASS: failures, recreation, shutdown and engine ownership")
