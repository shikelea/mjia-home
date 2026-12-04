# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline QML session regression with a fake tray and real production windows."""

import copy
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

native = os.environ.get("MIHOME_SESSION_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate

data_dir = Path(isolate())

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget
from shiboken6 import isValid

from app.core import board_store, floor_plan_store, settings_store
from app.core.floor_plan_store import FloorPlanStore
from app.core.single_instance import activate_window
from app.qmlbridge.app_vm import AppVM, STATE_READY
from app.qmlbridge.asset_catalog import AssetCatalog
from app.qmlbridge.board_controller import BoardController
from app.qmlbridge.floor_plan_controller import FloorPlanController
from app.qmlbridge.hot_reload import HotReloader
from app.qmlbridge.scene_geometry import register_scene_types
from app.qmlbridge.session_controller import SessionController
from app.qmlbridge.theme import ThemeBridge
from app.tray_icon import make_tray_icon
from tests.fakes import FakeJobs

app = QApplication([])
register_scene_types()
ROOT_QML = Path(__file__).resolve().parents[1] / "app/qml/app/main.qml"
qml_warnings = []


class FakeTray(QObject):
    activated = Signal(object)

    def __init__(self, parent=None, *, available=True):
        super().__init__(parent)
        self.available = available
        self.visible = False
        self.menu = None
        self._icon = QIcon()

    def setToolTip(self, _text):
        pass

    def setContextMenu(self, menu):
        self.menu = menu

    def setIcon(self, icon):
        self._icon = icon

    def icon(self):
        return self._icon

    def isSystemTrayAvailable(self):
        return self.available

    def isVisible(self):
        return self.visible

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


class ShowRecorder(QObject):
    def __init__(self):
        super().__init__()
        self.windows = []

    def eventFilter(self, watched, event):
        if isinstance(watched, QQuickWindow) and event.type() == QEvent.Type.Show:
            self.windows.append(watched)
        return False


recorder = ShowRecorder()
app.installEventFilter(recorder)


def drain():
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def evaluate(obj, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert not undefined, source
    return value.toVariant() if hasattr(value, "toVariant") else value


def create_fixture(*, enabled=True, hidden=False, available=True, force_visible=False,
                   native_tray=False, startup_animation=False, background=False):
    settings_store.set_minimize_to_tray(enabled)
    settings_store.set_start_minimized(hidden)
    board_store.set_enabled(False)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("StartupAnimationEnabled", startup_animation)
    engine.warnings.connect(
        lambda errors: qml_warnings.extend(error.toString() for error in errors))
    factory = None if native_tray else lambda parent: FakeTray(parent, available=available)
    session = SessionController(app, engine, force_visible=force_visible, tray_factory=factory)
    jobs, web_jobs = FakeJobs(), FakeJobs()
    vm = AppVM(service=SimpleNamespace(), jobs=jobs, web_jobs=web_jobs)
    vm._set_state(STATE_READY, "")
    vm.settingsChanged.connect(session.sync_settings)
    theme, board, assets = ThemeBridge(), BoardController(engine, vm, engine), AssetCatalog(engine)
    plan = FloorPlanController(parent=engine, store=FloorPlanStore(data_dir / "session-plan.json"))
    for name, obj in (("App", vm), ("Detail", vm.detail_vm), ("Theme", theme),
                      ("BoardController", board), ("SceneAssets", assets),
                      ("FloorPlanStore", plan), ("WindowSession", session)):
        engine.rootContext().setContextProperty(name, obj)
    initial = {"showFloorPlan": False}
    if background:
        initial["flags"] = int(Qt.WindowType.Window | Qt.WindowType.WindowDoesNotAcceptFocus)
    engine.setInitialProperties(initial)
    engine.load(QUrl.fromLocalFile(str(ROOT_QML)))
    assert len(engine.rootObjects()) == 1, qml_warnings
    window = engine.rootObjects()[0]
    session.attach_window(window)
    return SimpleNamespace(engine=engine, session=session, vm=vm, theme=theme,
                           board=board, assets=assets, plan=plan, window=window,
                           jobs=jobs, web_jobs=web_jobs, tray=session._tray)


def cleanup(fixture, *, ended=False):
    fixture.session.shutdown()
    fixture.board.shutdown()
    if not ended:
        fixture.vm.shutdown()
    fixture.engine.deleteLater()
    drain()
    fixture.vm.deleteLater()
    fixture.theme.deleteLater()
    drain()
    assert not isValid(fixture.tray)
    assert fixture.jobs.shutdown_calls == fixture.web_jobs.shutdown_calls == 1


def check_startup_and_reachability():
    for enabled, hidden, available, force, shown in (
            (True, True, True, False, False),
            (True, False, True, False, True),
            (False, True, True, False, True),
            (True, True, False, False, True),
            (True, True, True, True, True)):
        fixture = create_fixture(enabled=enabled, hidden=hidden, available=available,
                                 force_visible=force)
        assert fixture.window.isVisible() == shown
        if not shown:
            assert fixture.window not in recorder.windows, "silent startup briefly showed a window"
        assert fixture.tray.isVisible() == (enabled and available)
        cleanup(fixture)

    fixture = create_fixture(hidden=True)
    fixture.vm.set_minimize_to_tray(False)
    assert fixture.window.isVisible() and not fixture.tray.isVisible()
    assert not fixture.session._availability_timer.isActive()
    with patch.object(app, "quit") as quit_app:
        assert fixture.window.close()
        assert quit_app.call_count == 1, "no-tray close left a background process"
    cleanup(fixture)

    fixture = create_fixture(hidden=True)
    fixture.tray.available = False
    fixture.session._sync_availability()
    assert fixture.window.isVisible() and not fixture.tray.isVisible()
    fixture.tray.available = True
    fixture.session._sync_availability()
    assert fixture.tray.isVisible() and fixture.window.isVisible()
    assert not fixture.window.close() and not fixture.window.isVisible()
    with patch("app.qmlbridge.session_controller.make_tray_icon", return_value=QIcon()):
        fixture.session.sync_settings()
    assert fixture.window.isVisible() and not fixture.tray.isVisible(), \
        "a missing tray icon stranded a hidden session"
    cleanup(fixture)

    # Exercise the actual Qt object under the offscreen platform too.
    fixture = create_fixture(hidden=True, native_tray=True)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        assert fixture.window.isVisible()
    cleanup(fixture)


def check_actions_and_setting_failure():
    fixture = create_fixture(hidden=True)
    requests = []
    fixture.session.quickRequested.connect(requests.append)
    fixture.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    fixture.session._click_timer.stop()
    fixture.session._finish_single_click()
    assert requests[-1] is True and not fixture.window.isVisible()
    for _ in range(2):
        fixture.tray.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)
        assert fixture.window.isVisible()
        fixture.window.showMinimized()
        fixture.session.activate_main()
        assert fixture.window.visibility() == QQuickWindow.Visibility.Windowed
        fixture.window.hide()

    actions = {action.objectName(): action for action in fixture.session._menu.actions()}
    actions["showSettings"].trigger()
    assert fixture.window.isVisible() and evaluate(fixture.window, "settingsDialog.open")
    evaluate(fixture.window, "settingsDialog.close_(); true")
    fixture.window.hide()
    actions["showSchedules"].trigger()
    assert fixture.window.isVisible() and evaluate(fixture.window, "scheduleDialog.open")
    evaluate(fixture.window, "scheduleDialog.close_(); true")
    fixture.window.hide()
    with patch.object(settings_store, "set_minimize_to_tray", side_effect=OSError("test setting failed")):
        fixture.vm.set_minimize_to_tray(False)
    assert settings_store.get_minimize_to_tray()
    assert fixture.tray.isVisible() and not fixture.window.isVisible(), \
        "a failed setting write changed session reachability"
    cleanup(fixture)


def make_dirty(fixture):
    fixture.session.activate_main()
    fixture.window.setProperty("floorPlanEditorOpen", True)
    app.processEvents()
    editor = evaluate(fixture.window, "floorPlanEditorLoader.item")
    draft = copy.deepcopy(fixture.plan.plan)
    draft["floor"]["color"] = "#12abf0" if draft["floor"]["color"] == "#f0ab12" else "#f0ab12"
    editor.setProperty("draft", draft)
    assert evaluate(editor, "hasUnsavedChanges()")
    return editor, draft


def check_guarded_exit():
    fixture = create_fixture()
    editor, draft = make_dirty(fixture)
    with patch.object(app, "quit") as quit_app:
        assert not fixture.window.close() and not fixture.window.isVisible()
        assert not evaluate(fixture.window, "draftDialog.visible")
        fixture.session.request_quit()
        guard = evaluate(fixture.window, "draftDialog")
        assert fixture.window.isVisible() and guard.property("visible")
        assert quit_app.call_count == 0 and editor.property("draft") == draft
        guard.reject()
        assert not fixture.window.close() and not fixture.window.isVisible(), \
            "canceling quit left a sticky force-quit state"
        fixture.session.request_quit()
        with patch.object(floor_plan_store.os, "replace", side_effect=OSError("test save failed")):
            guard.saveRequested.emit()
        assert guard.property("visible") and "失败" in guard.property("errorText")
        assert quit_app.call_count == 0 and evaluate(editor, "hasUnsavedChanges()")
        guard.saveRequested.emit()
        assert quit_app.call_count == 1 and fixture.plan.plan == draft
    cleanup(fixture)


def check_hot_replacement():
    fixture = create_fixture(hidden=True)
    reloader = HotReloader(fixture.engine, ROOT_QML)
    reloader.rootReplaced.connect(fixture.session.attach_window)
    reloader._watcher.blockSignals(True)
    original_tray = fixture.tray
    for state in (QQuickWindow.Visibility.Hidden, QQuickWindow.Visibility.Windowed,
                  QQuickWindow.Visibility.Minimized, QQuickWindow.Visibility.Maximized):
        if state == QQuickWindow.Visibility.Windowed:
            fixture.session.activate_main()
        elif state == QQuickWindow.Visibility.Minimized:
            fixture.window.showMinimized()
        elif state == QQuickWindow.Visibility.Maximized:
            fixture.window.showMaximized()
        else:
            fixture.window.hide()
        old = fixture.window
        reloader._reload()
        fixture.window = fixture.engine.rootObjects()[-1]
        drain()
        assert not isValid(old)
        assert fixture.session._window is fixture.window
        assert fixture.window.visibility() == state
        assert fixture.tray is original_tray
        assert len(fixture.engine.findChildren(FakeTray)) == 1
        fixture.session.activate_main()
        assert fixture.window.isVisible(), "activation still targeted a deleted root"
    fixture.session.shutdown()
    fixture.session.shutdown()
    fixture.session.sync_settings()
    fixture.session.activate_main()
    fixture.session.request_quit()
    assert not fixture.tray.isVisible() and not fixture.window.isVisible()
    cleanup(fixture)


def check_engine_cleanup_and_widgets_activation():
    engine = QQmlEngine()
    session = SessionController(app, engine, tray_factory=FakeTray)
    menu, tray, timer = session._menu, session._tray, session._availability_timer
    engine.deleteLater()
    drain()
    assert not isValid(session) and not isValid(menu) and not isValid(tray) and not isValid(timer)

    # The same public activation helper is used by the Widgets frontend.
    window = QWidget()
    window.showMinimized()
    activate_window(window)
    assert window.isVisible() and not window.isMinimized()
    window.hide()
    window.deleteLater()
    drain()


def check_shared_icons():
    for scheme in ("light", "dark"):
        assert not make_tray_icon(scheme, "system").isNull()
        icon = make_tray_icon(scheme, "#123456")
        image = icon.pixmap(32, 32).toImage()
        colors = {image.pixelColor(x, y).name() for x in range(image.width())
                  for y in range(image.height()) if image.pixelColor(x, y).alpha() > 200}
        assert colors, "tray icon has no visible pixels"
        # Premultiplied alpha/scaling can round each color channel by one.
        assert all(abs(int(color[offset:offset + 2], 16) - target) <= 1
                   for color in colors for offset, target in ((1, 0x12), (3, 0x34), (5, 0x56))), colors


def check_startup_animation(*, hidden=False, background=False):
    fixture = create_fixture(hidden=hidden, startup_animation=True, background=background)
    if hidden:
        assert not fixture.window.property("startupAnimationPending")
        assert fixture.session._startup_animation_pending, "silent startup consumed the opening animation"
        fixture.session.activate_main()
    elif background:
        other_window = QQuickWindow()
        other_window.setTitle("开屏动画后台等待检查")
        other_window.show()
        other_window.requestActivate()
        QTest.qWait(1600)
        assert not fixture.window.isActive(), "background test window unexpectedly took focus"
        # Some platforms briefly activate newly created windows despite the
        # no-focus flag. In that case the still-pending animation must pause.
        assert (fixture.session._startup_animation_pending
                or fixture.window.property("startupAnimationPending")), "animation finished in the background"
        background_logo = fixture.window.findChild(QObject, "startupLogo")
        if background_logo is not None:
            assert background_logo.property("progress") < 0.08, "background animation advanced before presentation"
        other_window.close()
        other_window.deleteLater()
        fixture.window.setFlag(Qt.WindowType.WindowDoesNotAcceptFocus, False)
        fixture.session.activate_main()
    else:
        fixture.window.requestActivate()
    QTest.qWait(40)
    drain()
    assert fixture.window.property("startupAnimationPending")
    assert not fixture.session._startup_animation_pending
    splash = fixture.window.findChild(QObject, "startupOverlay")
    assert splash is not None
    assert splash.isVisible(), "startup animation exists but is hidden by its visual parent"
    assert splash.width() == fixture.window.width() and splash.height() == fixture.window.height()
    logo = fixture.window.findChild(QObject, "startupLogo")
    assert logo is not None and logo.property("ready")
    assert splash.property("started") and splash.property("framePresented")
    if native:
        counts = []
        for index in range(3):
            image = fixture.window.grabWindow()
            point = logo.mapToScene(QPointF(0, 0))
            scale = image.width() / fixture.window.width()
            x0, y0 = round(point.x() * scale), round(point.y() * scale)
            x1 = round((point.x() + logo.width()) * scale)
            y1 = round((point.y() + logo.height()) * scale)
            counts.append(sum(image.pixelColor(x, y).red() > 240
                              and image.pixelColor(x, y).green() > 240
                              and image.pixelColor(x, y).blue() > 240
                              for y in range(y0, y1) for x in range(x0, x1)))
            label = "hidden" if hidden else "background" if background else "normal"
            shot = ROOT_QML.parents[3] / f".shots/startup-{label}-{index}.png"
            shot.parent.mkdir(exist_ok=True)
            assert image.save(str(shot))
            QTest.qWait(400)
        assert counts[0] < counts[1] < counts[2], counts
        print("Native startup white-stroke coverage:", label, counts, flush=True)
        QTest.qWait(400)
    else:
        QTest.qWait(1500)
    drain()
    assert not fixture.window.property("startupAnimationPending")
    assert fixture.window.findChild(QObject, "startupOverlay") is None
    fixture.window.hide()
    fixture.session.activate_main()
    drain()
    assert not fixture.window.property("startupAnimationPending"), "restoring the window replayed the animation"
    assert not fixture.session.take_startup_animation()
    cleanup(fixture)
    if not hidden and not background:
        check_startup_animation(hidden=True)
        check_startup_animation(background=True)


def check_real_event_loop_exit():
    fixture = create_fixture()
    before = copy.deepcopy(fixture.plan.plan)
    make_dirty(fixture)
    fixture.board.set_enabled(True)
    board_window = fixture.board.window
    assert board_window is not None and board_window.isVisible()
    app.aboutToQuit.connect(fixture.board.shutdown)
    app.aboutToQuit.connect(fixture.vm.shutdown)
    fixture.session.request_quit()
    guard = evaluate(fixture.window, "draftDialog")
    assert guard.property("visible")
    timed_out = []
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: (timed_out.append(True), app.exit(97)))
    watchdog.start(5_000)
    QTimer.singleShot(0, guard.discardRequested.emit)
    result = app.exec()
    watchdog.stop()
    assert result == 0 and not timed_out, "confirmed tray exit failed to end the event loop"
    assert fixture.plan.plan == before, "discarding a draft saved its changes"
    assert not fixture.window.isVisible() and not fixture.tray.isVisible()
    drain()
    assert not isValid(board_window) and not isValid(fixture.tray)
    assert fixture.board.enabled and board_store.get_enabled()
    app.aboutToQuit.disconnect(fixture.board.shutdown)
    app.aboutToQuit.disconnect(fixture.vm.shutdown)
    cleanup(fixture, ended=True)


checks = (check_startup_animation,) if native else (
              check_startup_and_reachability, check_actions_and_setting_failure,
              check_guarded_exit, check_hot_replacement,
              check_engine_cleanup_and_widgets_activation, check_shared_icons,
              check_startup_animation, check_real_event_loop_exit)
for check in checks:
    check()
    print(check.__name__, "PASS", flush=True)
assert not qml_warnings, qml_warnings
app.removeEventFilter(recorder)
print("QML SESSION PASS: foreground startup animation" if native else
      "QML SESSION PASS: tray, silent startup, fallback, draft guard, hot reload and exit")
