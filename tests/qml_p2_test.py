# SPDX-License-Identifier: GPL-3.0-or-later
"""QML 前端 P2 修复的回归测试（离线、隔离数据目录，不连真实设备）。

覆盖：
- 首次加载显示全屏加载层；已有设备时后台刷新保持就绪，首页滚动位置不被重置；
- 场景列区分加载中、加载失败（可重试）和确认没有场景；
- 对话框按钮、开关、主题选项、场景按钮和首页卡片电源钮能用键盘操作，读屏能拿到名称；
- 开屏 Logo 加载失败直接跳过动画；慢点击不被吞掉；
- 属性控件在值未知、离线、只按不拖、内容未改时不写入；
- 轻提示长文本换行；卡片亮度跟随详情页，过期后重读；挂件入口先切到设备所属家庭。
- 关着的详情弹层、灯光浮层不建详情页和卡片。
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate
isolate()

from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QAccessible, QFont, QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

app = QGuiApplication([])
app.setFont(QFont("Microsoft YaHei UI", 9))

from app.core.models import ActionInfo, DeviceDetail, DeviceInfo, PropInfo
from app.core.room_bindings import account_scope, make_catalog
from app.qmlbridge.app_vm import AppVM, STATE_LOADING, STATE_READY
from app.qmlbridge.detail_vm import PropVM
from app.qmlbridge.theme import ThemeBridge
from tests.fakes import FakeJobs

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ROOT / "app/qml/app/components"
ACCOUNT = account_scope("qml-p2-test")
HOMES = [{"id": "h", "name": "测试家庭", "roomlist": [{"id": "living", "name": "客厅"},
                                                      {"id": "bed", "name": "卧室"}]},
         {"id": "o", "name": "老家", "roomlist": [{"id": "r", "name": "客厅"}]}]
BRIGHTNESS = PropInfo("brightness", "亮度", "int", True, True, (1, 100, 1))
POWER = PropInfo("on", "开关", "bool", True, True)


class Service:
    def __init__(self):
        self.brightness = 80
        self.scenes = []
        self.scene_error = None
        self.snapshot_error = None
        self.power_calls = []
        self.writes = []
        self.action_calls = []
        self.action_error = None

    def device_snapshot(self):
        if self.snapshot_error is not None:
            raise self.snapshot_error
        devices = [DeviceInfo(str(i), f"台灯 {i:02}", "test.light.v1", "测试家庭",
                              "客厅" if i % 2 == 0 else "卧室", True, home_id="h",
                              room_id="living" if i % 2 == 0 else "bed") for i in range(16)]
        devices.append(DeviceInfo("far", "老家的灯", "test.light.v1", "老家", "客厅", True,
                                  home_id="o", room_id="r"))
        return devices, make_catalog(ACCOUNT, HOMES)

    def spec_has_published_functions(self, _spec):
        return True

    def scene_list(self):
        if self.scene_error is not None:
            raise self.scene_error
        return list(self.scenes)

    def device_detail(self, did):
        return DeviceDetail(did, "台灯", "test.light.v1", [BRIGHTNESS, POWER],
                            [ActionInfo("identify", "识别设备")])

    def run_action(self, did, name):
        self.action_calls.append((did, name))
        if self.action_error is not None:
            raise self.action_error

    def read_props(self, _did, names):
        values = {"brightness": self.brightness, "on": True}
        return {name: values[name] for name in names if name in values}

    def write_prop(self, did, name, value):
        self.writes.append((did, name, value))
        if name == "brightness":
            self.brightness = value

    def set_power_state(self, did, power):
        self.power_calls.append((did, power))


def make_vm(*, scenes=False):
    service, jobs = Service(), FakeJobs()
    vm = AppVM(service=service, jobs=jobs, web_jobs=FakeJobs())
    stubbed = ["_refresh_consumables", "_refresh_power_states", "_refresh_metrics", "_load_card_icons"]
    if not scenes:
        stubbed.append("load_scenes")
    for name in stubbed:
        setattr(vm, name, lambda *args, **kwargs: None)
    return vm, jobs, service


def ready_vm(**kwargs):
    vm, jobs, service = make_vm(**kwargs)
    vm.load_devices()
    jobs.drain()
    assert vm.loginState == STATE_READY
    return vm, jobs, service


def evaluate(obj, source):
    expr = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value, undefined = expr.evaluate()
    assert not expr.hasError(), expr.error().toString()
    return None if undefined else (value.toVariant() if hasattr(value, "toVariant") else value)


def find(root, name):
    if root.objectName() == name:
        return root
    for child in root.childItems():
        item = find(child, name)
        if item is not None:
            return item
    return None


def descendants(root):
    """按可视树遍历：Repeater/Loader 生成的项不一定是 QObject 子对象。"""
    for child in root.childItems():
        yield child
        yield from descendants(child)


def center(item):
    return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()


class Harness:
    """在组件目录下加载一段 QML，组件按目录名解析，Theme/App 走上下文属性。"""

    def __init__(self, source, **context):
        self.engine = QQmlEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda errors: self.warnings.extend(e.toString() for e in errors))
        self.theme = ThemeBridge()
        self.engine.rootContext().setContextProperty("Theme", self.theme)
        for name, value in context.items():
            self.engine.rootContext().setContextProperty(name, value)
        self.component = QQmlComponent(self.engine)
        self.component.setData(source.encode("utf-8"),
                               QUrl.fromLocalFile(str(COMPONENTS / "P2Harness.qml")))
        assert self.component.isReady(), [e.toString() for e in self.component.errors()]
        self.window = self.component.create()
        assert self.window is not None, [e.toString() for e in self.component.errors()]
        self.window.show()
        QTest.qWaitForWindowExposed(self.window)
        QTest.qWait(30)

    def find(self, name):
        item = find(self.window.contentItem(), name)
        assert item is not None, name
        return item

    def click(self, item, x_ratio=0.5):
        point = item.mapToScene(QPointF(item.width() * x_ratio, item.height() / 2)).toPoint()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, point)
        app.processEvents()

    def key(self, item, key):
        item.forceActiveFocus(Qt.TabFocusReason)
        app.processEvents()
        assert item.hasActiveFocus(), item.objectName()
        QTest.keyClick(self.window, key)
        app.processEvents()

    def close(self):
        self.window.close()
        self.window.deleteLater()
        self.engine.deleteLater()
        QCoreApplication.sendPostedEvents()


def accessible(item):
    iface = QAccessible.queryAccessibleInterface(item)
    assert iface is not None and iface.isValid(), item.objectName()
    return iface


# ---------------------------------------------------------------- 3.2 加载态


def test_first_load_shows_loading_layer_instead_of_empty_home():
    vm, jobs, _service = make_vm()
    vm.load_devices()
    assert vm.loginState == STATE_LOADING
    assert vm.loggedIn is False, "首次加载期间进入了首页，会显示「还没有设备」而不是加载层"
    assert not vm.devicesRefreshing
    jobs.drain()
    assert vm.loginState == STATE_READY and vm.loggedIn is True
    vm.shutdown()


def test_background_refresh_stays_ready_and_keeps_room():
    vm, jobs, service = ready_vm()
    vm.select_room("home:h/room:bed")
    room_signals, state_signals = [], []
    vm.currentRoomChanged.connect(lambda: room_signals.append(vm.currentRoom))
    vm.loginStateChanged.connect(lambda: state_signals.append(vm.loginState))
    vm.load_devices()
    # 托盘按 loginState == "ready" 判断能否控制；以前刷新期间它提示「请先登录」
    assert vm.loginState == STATE_READY and vm.loggedIn and vm.devicesRefreshing
    assert vm.roomCatalog["rooms"] == [], "刷新期间仍提供旧的绑定目录（room-bindings.md）"
    jobs.drain()
    assert not vm.devicesRefreshing and vm.loginState == STATE_READY
    assert vm.currentRoom == "home:h/room:bed" and vm.homeCardsEditable
    assert room_signals == [], f"房间没变却发了 currentRoomChanged: {room_signals}"
    assert STATE_LOADING not in state_signals, state_signals

    # 刷新失败：保持就绪和缓存的设备，只提示
    toasts = []
    vm.toastRequested.connect(lambda message, kind: toasts.append((message, kind)))
    service.snapshot_error = OSError("网络不可用")
    vm.load_devices()
    jobs.drain()
    assert vm.loginState == STATE_READY and not vm.devicesRefreshing and len(vm._devices) == 17
    assert toasts and toasts[-1][1] == "warn", toasts
    vm.shutdown()


def test_scene_column_distinguishes_loading_failure_and_empty():
    vm, jobs, service = make_vm(scenes=True)
    service.scene_error = OSError("网络不可用")
    vm.load_devices()
    jobs.drain()
    assert vm.scenesStatus == "error" and "网络不可用" in vm.scenesError

    harness = Harness('''import QtQuick
Window {
    width: 300; height: 300
    SceneButtons { x: 20; y: 20 }
}''', App=vm)
    text = harness.find("scenePlaceholderText")
    placeholder = harness.find("scenePlaceholder")
    assert text.property("text") == "加载失败 · 重试", text.property("text")
    assert accessible(placeholder).role() == QAccessible.Role.Button
    # 点击重试会重新拉取；拉取期间显示加载中
    service.scene_error = None
    harness.click(placeholder)
    assert vm.scenesStatus == "loading" and text.property("text") == "正在加载…"
    jobs.drain()
    app.processEvents()
    assert vm.scenesStatus == "ready" and text.property("text") == "暂无场景"

    # 已拿到过列表后刷新失败：继续显示旧列表，不退回失败态
    from app.core.models import SceneInfo
    service.scenes = [SceneInfo("s1", "回家", "h", "测试家庭")]
    vm.load_scenes()
    jobs.drain()
    app.processEvents()
    service.scene_error = OSError("超时")
    vm.load_scenes()
    jobs.drain()
    app.processEvents()
    assert vm.scenesStatus == "ready" and [s["name"] for s in vm.scenes] == ["回家"]
    scene = harness.find("sceneButton_s1")
    assert scene.property("activeFocusOnTab") and accessible(scene).text(QAccessible.Text.Name) == "执行场景：回家"
    assert not harness.warnings, harness.warnings
    harness.close()
    vm.shutdown()


def test_home_grid_keeps_scroll_during_background_refresh():
    vm, jobs, service = ready_vm()
    for device in vm.devices:
        device.set_power(False)
    harness = Harness('''import QtQuick
Window {
    width: 1100; height: 560
    HomeDashboard { anchors.fill: parent; uiScale: 0.8 }
}''', App=vm, Detail=vm.detail_vm)
    grid = harness.find("homeDeviceGrid")
    assert grid.property("contentHeight") > grid.height() + grid.property("cellHeight"), \
        "测试需要能滚动的首页网格"
    grid.setProperty("contentY", grid.property("cellHeight"))
    QTest.qWait(30)
    offset = grid.property("contentY")
    vm.load_devices()
    QTest.qWait(30)
    assert grid.property("contentY") == offset, "后台刷新开始时首页网格滚回了顶部"
    jobs.drain()
    QTest.qWait(30)
    assert grid.property("contentY") == offset, "后台刷新结束后首页网格滚回了顶部"

    # 首页卡片电源钮：Tab 可聚焦，空格切换
    power = harness.find("homeDevicePower_0")
    assert power.property("activeFocusOnTab"), "电源钮拿不到键盘焦点"
    harness.key(power, Qt.Key_Space)
    jobs.drain()
    assert service.power_calls == [("0", True)], service.power_calls
    assert not harness.warnings, harness.warnings
    harness.close()
    vm.shutdown()


# ------------------------------------------------------- 4 键盘操作与读屏
class FakeBoard(QObject):
    from PySide6.QtCore import Property, Signal
    enabledChanged = Signal()

    def __init__(self):
        super().__init__()
        self._enabled = False

    enabled = Property(bool, lambda self: self._enabled, notify=enabledChanged)

    @Slot(bool)
    def set_enabled(self, value):
        self._enabled = value
        self.enabledChanged.emit()


def test_modal_button_and_toggle_work_from_keyboard():
    harness = Harness('''import QtQuick
Window {
    width: 360; height: 160
    property int clicks: 0
    property bool on: false
    Row {
        x: 20; y: 40; spacing: 16
        ModalButton { objectName: "button"; label: "确定"; primary: true; onClicked: clicks += 1 }
        Toggle { objectName: "toggle"; label: "隐藏离线设备"; checked: on; onToggled: value => on = value }
    }
}''')
    button, toggle = harness.find("button"), harness.find("toggle")
    assert button.property("activeFocusOnTab") is not False
    harness.key(button, Qt.Key_Space)
    harness.key(button, Qt.Key_Return)
    assert harness.window.property("clicks") == 2, "对话框按钮不能用空格/回车触发"
    button_iface = accessible(button)
    assert button_iface.role() == QAccessible.Role.Button
    assert button_iface.text(QAccessible.Text.Name) == "确定"

    assert toggle.property("activeFocusOnTab"), "开关拿不到键盘焦点"
    harness.key(toggle, Qt.Key_Space)
    assert harness.window.property("on") is True and toggle.property("checked") is True
    harness.key(toggle, Qt.Key_Return)
    assert harness.window.property("on") is False
    toggle_iface = accessible(toggle)
    assert toggle_iface.role() == QAccessible.Role.CheckBox
    assert toggle_iface.text(QAccessible.Text.Name) == "隐藏离线设备"
    assert not harness.warnings, harness.warnings
    harness.close()


def test_settings_theme_options_and_toggles_are_accessible():
    vm, _jobs, _service = ready_vm()
    board = FakeBoard()
    harness = Harness('''import QtQuick
Window {
    width: 600; height: 900
    SettingsDialog { id: settings; objectName: "settings" }
    Component.onCompleted: settings.begin()
}''', App=vm, BoardController=board)
    QTest.qWait(260)
    popup = harness.window.findChild(QObject, "modalPopup")
    content = popup.property("contentItem")
    target = "light" if vm.themeMode != "light" else "dark"
    option = find(content, "themeMode_" + target)
    assert option is not None, "主题选项不是可聚焦的按钮"
    harness.key(option, Qt.Key_Space)
    assert vm.themeMode == target, "主题选项不能用键盘切换"
    assert accessible(option).text(QAccessible.Text.Name) ==         "主题模式：" + {"light": "浅色", "dark": "深色"}[target]
    toggle = find(content, "boardEnabledToggle")
    assert accessible(toggle).text(QAccessible.Text.Name) == "桌面组件"
    harness.key(toggle, Qt.Key_Space)
    assert board.enabled is True, "设置里的开关不能用键盘切换"
    assert not harness.warnings, harness.warnings
    harness.close()
    vm.shutdown()


# ------------------------------------------------------------ Q4b～Q4e
def test_startup_overlay_skips_when_logo_fails():
    harness = Harness('''import QtQuick
Window {
    width: 400; height: 400
    property bool done: false
    StartupOverlay { id: overlay; anchors.fill: parent; onFinished: done = true }
    function present() { overlay.presentFrame() }
}''')
    logo = harness.find("startupLogo")
    logo.setProperty("imageSource", QUrl.fromLocalFile(str(ROOT / "missing-logo-for-test.png")))
    for _ in range(50):
        if logo.property("failed"):
            break
        QTest.qWait(10)
    assert logo.property("failed"), "Logo 缺失没有被识别为失败"
    evaluate(harness.window, "present()")
    for _ in range(60):
        if harness.window.property("done"):
            break
        QTest.qWait(10)
    assert harness.window.property("done"), "Logo 加载失败时开屏遮罩一直挡着主窗口"
    harness.close()


def test_slow_click_is_still_a_tap():
    harness = Harness('''import QtQuick
Window {
    width: 300; height: 200
    property int taps: 0
    property int holds: 0
    property bool editing: false
    HoldToEditArea {
        objectName: "area"; x: 20; y: 20; width: 200; height: 120
        editingEnabled: editing
        onTapped: taps += 1
        onHoldStarted: holds += 1
    }
}''')
    area = harness.find("area")
    point = center(area)
    QTest.mousePress(harness.window, Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(600)
    QTest.mouseRelease(harness.window, Qt.LeftButton, Qt.NoModifier, point)
    app.processEvents()
    assert harness.window.property("taps") == 1, "不能编辑时按住超过 450ms 再松开，点击被吞掉了"
    harness.window.setProperty("editing", True)
    QTest.mousePress(harness.window, Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(600)
    QTest.mouseRelease(harness.window, Qt.LeftButton, Qt.NoModifier, point)
    app.processEvents()
    assert harness.window.property("holds") == 1 and harness.window.property("taps") == 1
    harness.close()


class Writer(QObject):
    def __init__(self):
        super().__init__()
        self.calls = []

    @Slot(str, "QVariant")
    def write(self, name, value):
        self.calls.append((name, value))


def prop_harness(prop, writer, *, enabled=True):
    harness = Harness('''import QtQuick
Window {
    width: 480; height: 200
    property bool online: true
    PropControl { objectName: "control"; x: 20; y: 20; width: 440
                  prop: TestProp; detail: TestWriter; enabled: online }
}''', TestProp=prop, TestWriter=writer)
    harness.window.setProperty("online", enabled)
    app.processEvents()
    return harness


def test_prop_controls_do_not_guess_or_repeat_writes():
    writer = Writer()
    switch = PropVM(POWER)
    harness = prop_harness(switch, writer)
    capsule = harness.find("propSwitch_on")
    harness.click(capsule)
    assert writer.calls == [], "还没读到当前值时开关就写入了"
    switch.set_value(False)
    app.processEvents()
    harness.click(capsule)
    assert writer.calls == [("on", True)], writer.calls
    harness.window.setProperty("online", False)
    app.processEvents()
    harness.click(capsule)
    assert writer.calls == [("on", True)], "离线设备的开关仍能写入"
    harness.close()

    writer = Writer()
    slider_prop = PropVM(BRIGHTNESS)
    slider_prop.set_value(50)
    harness = prop_harness(slider_prop, writer)
    control = harness.find("control")
    slider = next(item for item in descendants(control) if item.inherits("QQuickSlider"))
    handle = slider.property("handle")
    point = center(handle)
    QTest.mousePress(harness.window, Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(40)
    QTest.mouseRelease(harness.window, Qt.LeftButton, Qt.NoModifier, point)
    app.processEvents()
    assert writer.calls == [], f"只按住滑块不拖也写入了: {writer.calls}"
    harness.close()

    writer = Writer()
    mode = PropVM(PropInfo("mode", "模式", "uint", True, True, None,
                           [{"value": 0, "description": "日光"}, {"value": 1, "description": "夜灯"}]))
    mode.set_value(0)
    harness = prop_harness(mode, writer)
    control = harness.find("control")
    labels = {item.property("text"): item.parentItem() for item in descendants(control)
              if item.inherits("QQuickText") and item.property("text") in ("日光", "夜灯")}
    active, other = labels["日光"], labels["夜灯"]
    assert active.property("active") is True and other.property("active") is False
    harness.click(active)
    assert writer.calls == [], "已选中的枚举项再点一次又下发了"
    harness.click(other)
    assert writer.calls == [("mode", 1)], writer.calls
    harness.close()

    writer = Writer()
    label = PropVM(PropInfo("label", "名称", "string", True, True))
    label.set_value("客厅")
    harness = prop_harness(label, writer)
    control = harness.find("control")
    field = next(item for item in descendants(control) if item.inherits("QQuickTextInput"))
    # 回车和失焦都会触发 editingFinished
    harness.key(field, Qt.Key_Return)
    assert writer.calls == [], "文本框内容没改也写入了"
    harness.key(field, Qt.Key_End)
    QTest.keyClick(harness.window, Qt.Key_X)
    QTest.keyClick(harness.window, Qt.Key_Return)
    app.processEvents()
    assert writer.calls == [("label", "客厅x")], writer.calls
    harness.close()


# ------------------------------------------------------- Toast / 亮度 / 挂件
def test_toast_wraps_long_text_above_modal_layer():
    harness = Harness('''import QtQuick
import QtQuick.Controls
Window {
    width: 520; height: 420
    Toast { id: toast; parent: Overlay.overlay }
    function say(text) { toast.show(text, "error") }
}''')
    message = "刷新失败：" + "连接米家服务器超时，请检查网络代理设置后重试。" * 3
    evaluate(harness.window, f"say({message!r})")
    QTest.qWait(250)
    toast = harness.window.findChild(QQuickItem, "toast")
    label = harness.window.findChild(QQuickItem, "toastLabel")
    assert toast is not None and label is not None
    overlay = evaluate(harness.window, "Overlay.overlay")
    assert toast.parentItem() is overlay, "提示不在 Overlay 上，会被弹窗暗层盖住"
    assert toast.z() > 1000, toast.z()
    assert label.property("lineCount") > 1, "长错误文本没有换行"
    assert toast.width() <= harness.window.width() - 48 + 0.5, toast.width()
    # label 属于 Toast.qml 自己的上下文，hideTimer 在那里可见
    assert evaluate(label, "hideTimer.interval") > 2500, "长文本停留时间没有加长"
    harness.close()


def test_card_brightness_follows_detail_and_rereads_when_stale():
    vm, jobs, service = ready_vm()
    vm.load_card_brightness("0")
    jobs.drain()
    card = vm.device("0").brightnessVM
    assert card is not None and card.value == 80

    # 详情页读到的新值同步给卡片
    service.brightness = 30
    vm.open_device("0")
    jobs.drain()
    assert card.value == 30, f"详情读到的亮度没有同步给卡片: {card.value}"
    # 详情页写入成功后同步
    vm.detail_vm.write("brightness", 70)
    jobs.drain()
    assert card.value == 70, f"详情写入的亮度没有同步给卡片: {card.value}"

    # 刚读过：重新展开不再请求
    vm.load_card_brightness("0")
    assert jobs.tasks == [], "亮度刚读过又重复请求"
    # 过期后重新展开会重读一次值
    service.brightness = 55
    vm._card_brightness_read_at["0"] -= 3600
    vm.load_card_brightness("0")
    assert len(jobs.tasks) == 1
    jobs.drain()
    assert card.value == 55, f"过期的卡片亮度没有重读: {card.value}"
    vm.shutdown()


def test_board_entry_switches_to_the_devices_home():
    vm, jobs, _service = ready_vm()
    opened = []
    vm.detailOpened.connect(opened.append)
    assert vm.currentHome == "home:h"
    vm.open_device("far")
    assert opened == [], "主窗口入口不应打开其它家庭的设备"
    vm.open_board_device("far")
    jobs.drain()
    assert vm.currentHome == "home:o", vm.currentHome
    assert opened == ["far"] and vm.detail_vm.did == "far"
    assert vm.detailOrigin == "main"
    vm.shutdown()


def test_device_panel_room_tabs_scroll_and_take_focus():
    """3D「设备与视图」面板的房间页签：放不下时可滚动，能用键盘切换。"""
    vm, _jobs, _service = ready_vm()
    harness = Harness('''import QtQuick
Window {
    width: 420; height: 320
    DeviceGrid { x: 10; y: 10; width: 120; height: 280 }
}''', App=vm, Detail=vm.detail_vm)
    tabs = harness.find("deviceGridRoomTabs")
    assert tabs.property("contentWidth") > tabs.width(), "测试需要放不下的房间页签"
    assert tabs.property("clip"), "页签超出面板时应裁剪在可滚动区域内"
    evaluate(tabs, "positionViewAtEnd()")
    QTest.qWait(30)
    last = harness.find(f"deviceGridRoomTab_{len(vm.rooms)}")
    right = last.mapToItem(tabs, QPointF(last.width(), 0)).x()
    assert right <= tabs.width() + 0.5, f"最后一个房间页签滚不进可视区: {right} > {tabs.width()}"
    harness.click(last)
    assert vm.currentRoom == vm.rooms[-1], vm.currentRoom
    evaluate(tabs, "positionViewAtBeginning()")
    QTest.qWait(30)
    first = harness.find("deviceGridRoomTab_0")
    assert first.property("activeFocusOnTab"), "房间页签拿不到键盘焦点"
    assert accessible(first).text(QAccessible.Text.Name).startswith("筛选房间：")
    harness.key(first, Qt.Key_Space)
    assert vm.currentRoom == "", "房间页签不能用键盘切换"
    assert not harness.warnings, harness.warnings
    harness.close()
    vm.shutdown()


def test_closed_popups_build_no_detail_page_or_light_cards():
    """关着的详情弹层和灯光浮层不建详情页和卡片；打开时照常建出，关上后释放。"""
    vm, jobs, _service = ready_vm()
    harness = Harness('''import QtQuick
Window {
    width: 900; height: 800
    DeviceControlDialog { objectName: "mainDialog" }
    DeviceControlDialog { objectName: "otherDialog" }
    HomeLightsDialog { objectName: "lights"; lights: App.devices }
}''', App=vm, Detail=vm.detail_vm)

    def pages():
        return harness.window.findChildren(QQuickItem, "deviceControlPage")

    lights = harness.window.findChild(QObject, "lights")

    def light_cards():
        return [item for item in descendants(lights.property("contentItem"))
                if item.objectName().startswith("homeDevice_")]

    try:
        # 主窗口和分出窗口各有一个详情弹层，共用一个详情 VM
        vm.open_device("0")
        jobs.drain()
        app.processEvents()
        assert vm.detail_vm.did == "0"
        assert not pages(), f"详情弹层没打开就建了 {len(pages())} 份详情页"
        assert not light_cards(), f"灯光浮层没打开就建了 {len(light_cards())} 张卡片"

        dialog = harness.window.findChild(QObject, "mainDialog")
        evaluate(dialog, "present()")
        QTest.qWait(60)
        opened = pages()
        assert len(opened) == 1, f"只打开一个详情弹层却建了 {len(opened)} 份详情页"
        assert find(opened[0], "devicePageDeviceName").property("text")
        expected = max(260, min(760, 800 - 48, opened[0].implicitHeight()))
        assert abs(dialog.property("height") - expected) < 1, (dialog.property("height"), expected)
        evaluate(dialog, "close()")
        QTest.qWait(300)
        assert not pages(), "关上详情弹层后详情页仍常驻"

        evaluate(lights, "open()")
        QTest.qWait(60)
        assert len(light_cards()) == len(vm.devices) > 0, len(light_cards())
        evaluate(lights, "close()")
        QTest.qWait(300)
        assert not light_cards(), "关上灯光浮层后卡片仍常驻"
        assert not harness.warnings, harness.warnings
    finally:
        harness.close()
        vm.shutdown()


def test_device_actions_are_online_and_single_flight():
    """Action busy state is shared, survives close/reopen, and releases on errors."""
    vm, jobs, service = ready_vm()
    detail = vm.detail_vm
    harness = Harness('''import QtQuick
Window {
    width: 760; height: 700
    Row {
        anchors.fill: parent
        DeviceControlPage { objectName: "mainDetailPage"; width: 380; height: parent.height; vm: Detail }
        DeviceControlPage { objectName: "detachedDetailPage"; width: 380; height: parent.height; vm: Detail }
    }
}''', App=vm, Detail=detail)
    notices = []
    detail.toastRequested.connect(lambda message, kind: notices.append((message, kind)))
    try:
        vm.open_device("0")
        jobs.drain()
        harness.find("mainDetailPage").setProperty("advancedOpen", True)
        harness.find("detachedDetailPage").setProperty("advancedOpen", True)
        QTest.qWait(50)
        action = harness.find("deviceAction_identify")
        second_action = next(item for item in descendants(harness.window.contentItem())
                             if item.objectName() == "deviceAction_identify" and item is not action)
        assert action.property("enabled")
        harness.click(action)
        assert not action.property("enabled"), "The action button stayed enabled while its request was queued"
        assert not second_action.property("enabled"), "The other detail surface did not share action busy state"
        detail.run_action("identify")
        assert detail.pendingActions == ["identify"]
        assert len(jobs.tasks) == 1, "Repeated action presses queued duplicate commands"

        # Closing and reopening must not forget an in-flight physical request.
        detail.close()
        assert detail.pendingActions == []
        detail.open("0")
        assert detail.pendingActions == ["identify"]
        jobs.drain()
        harness.find("mainDetailPage").setProperty("advancedOpen", True)
        harness.find("detachedDetailPage").setProperty("advancedOpen", True)
        QTest.qWait(50)
        assert service.action_calls == [("0", "identify")]
        assert detail.pendingActions == []
        assert not notices, "A completion from the previous detail session showed a stale toast"

        service.action_error = RuntimeError("设备拒绝")
        detail.run_action("identify")
        assert detail.pendingActions == ["identify"]
        jobs.drain()
        assert detail.pendingActions == []
        assert notices and notices[-1] == ("执行失败：设备拒绝", "error")

        # The presenter guard also protects callers that bypass disabled QML controls.
        vm.device("0").set_online(False)
        action = harness.find("deviceAction_identify")
        second_action = next(item for item in descendants(harness.window.contentItem())
                             if item.objectName() == "deviceAction_identify" and item is not action)
        app.processEvents()
        detail.run_action("identify")
        assert not jobs.tasks and len(service.action_calls) == 2
        assert not action.property("enabled"), "Offline device action remained enabled"
        assert not second_action.property("enabled"), "Offline action remained enabled in the other detail surface"
        assert not harness.warnings, harness.warnings
    finally:
        harness.close()
        vm.shutdown()


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"qml p2: {len(tests)} passed")
