# SPDX-License-Identifier: GPL-3.0-or-later
"""离屏测试 QML 桌面挂件的持久化状态与点击分流。"""

import os
from pathlib import Path

native = os.environ.get("MIHOME_BOARD_NATIVE") == "1"
if native:
    os.environ.pop("QT_QPA_PLATFORM", None)
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ["QSG_RENDER_LOOP"] = "basic"

from tests._isolate import isolate

isolate()

from PySide6.QtCore import (
    QMetaObject, QObject, QPoint, QPointF, Property, Qt, Signal, Slot,
)
from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtQml import QQmlEngine, QQmlExpression

app = QGuiApplication([])

from app.core import board_store
from app.qml_board import BOARD_QML, create_board_window


class _FakeApp(QObject):
    devicesChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._devices = [self._device("d1", "客厅"),
                         self._device("d2", "卧室"),
                         self._device("d3", "书房")]
        # 另一个家庭的设备：主窗当前家庭的 devices 里没有它，挂件仍要能显示
        self._other_home = [dict(self._device("d4", "车库"), home="老家")]
        self.toggled: list[str] = []
        self.opened: list[str] = []

    @staticmethod
    def _device(did: str, room: str) -> dict:
        return {
            "did": did,
            "name": f"测试设备{did[1:]}",
            "icon": "",
            "metrics": "",
            "room": room,
            "home": "我的家",
            "online": True,
            "busy": False,
            "hasPower": did == "d1",
            "power": False,
        }

    devices = Property("QVariantList", lambda self: self._devices,
                       notify=devicesChanged)
    allDevices = Property("QVariantList", lambda self: self._devices + self._other_home,
                          notify=devicesChanged)
    homes = Property("QVariantList", lambda self: [{"key": "h1", "name": "我的家"},
                                                   {"key": "h2", "name": "老家"}],
                     constant=True)
    loggedIn = Property(bool, lambda self: True)

    @Slot(str)
    def toggle_power(self, did: str) -> None:
        self.toggled.append(did)

    @Slot(str)
    def open_board_device(self, did: str) -> None:
        self.opened.append(did)


class _FakeTheme(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._background = "#202124"

    accent = Property(str, lambda self: "#3dbba4", constant=True)
    panelBg = Property(str, lambda self: self._background, notify=changed)
    panelCard = Property(str, lambda self: "#2c2e33", constant=True)
    panelText = Property(str, lambda self: "#eeeeee", constant=True)
    panelTextDim = Property(str, lambda self: "#aaaaaa", constant=True)
    panelBorder = Property(str, lambda self: "#45474b", constant=True)


def _click(window, item: QQuickItem, x_ratio: float = 0.5,
           y_ratio: float = 0.5) -> None:
    point = item.mapToScene(QPointF(item.width() * x_ratio,
                                    item.height() * y_ratio))
    QTest.mouseClick(
        window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(round(point.x()), round(point.y())),
    )
    app.processEvents()


def _find_visual_item(parent: QQuickItem, name: str) -> QQuickItem | None:
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        found = _find_visual_item(child, name)
        if found is not None:
            return found
    return None


def capture(window, filename):
    if native:
        QTest.qWait(160)
        folder = Path(__file__).resolve().parents[1] / ".shots"
        folder.mkdir(exist_ok=True)
        assert window.grabWindow().save(str(folder / filename))


assert BOARD_QML.is_file(), f"QML 资源不存在: {BOARD_QML}"
board_store.set_enabled(True)
board_store.save_devices(["d1"])
board_store.set_columns(3)
board_store.set_opacity(0.73)
board_store.set_bg("#334455")
board_store.set_topmost(True)
board_store.set_collapsed(True)
board_store.set_locked(True)
board_store.set_geometry(100, 120, 540, 220)

engine = QQmlEngine()
fake_app = _FakeApp()
fake_theme = _FakeTheme()
engine.rootContext().setContextProperty("App", fake_app)
engine.rootContext().setContextProperty("Theme", fake_theme)

window = create_board_window(engine, fake_app)
assert window is not None, "QML 挂件窗口创建失败"
window.show()
app.processEvents()

assert (window.x(), window.y()) == (100, 120), "未恢复保存的位置"
# 尺寸只由列数和设备数决定：保存的 540×220 只用来恢复位置，不再把挂件撑大
assert (window.width(), window.height()) == (3 * 160 + 2 * 8 + 24, 48), \
    f"宽度没有按列数计算或折叠状态未恢复: {window.width()}x{window.height()}"
assert window.opacity() == 1.0, "背景透明度不应降低整个原生窗口透明度"
surface = window.findChild(QQuickItem, "boardSurface")
assert surface and abs(surface.property("color").alphaF() - 0.73) < 0.02, \
    "旧透明度未迁移为背景不透明度"
assert window.flags() & Qt.WindowType.WindowStaysOnTopHint, "未应用置顶设置"
assert window.property("boardBackground").name().lower() == "#334455", \
    "未应用保存的背景色"

lock_button = window.findChild(QQuickItem, "lockButton")
topmost_button = window.findChild(QQuickItem, "topmostButton")
collapse_button = window.findChild(QQuickItem, "collapseButton")
grid = window.findChild(QQuickItem, "deviceGrid")
assert lock_button and topmost_button and collapse_button and grid, \
    "挂件设置或设备网格控件未创建"
assert not grid.isVisible(), "折叠状态仍显示设备网格"

# 锁定状态仍能从标题栏解锁；折叠横条也保留展开入口。
_click(window, lock_button)
assert not board_store.get_locked(), "锁定挂件按钮未解锁"
_click(window, collapse_button)
assert not board_store.get_collapsed(), "折叠横条未能展开"
assert grid.isVisible(), "展开后设备网格仍隐藏"
assert (window.width(), window.height()) == (3 * 160 + 2 * 8 + 24, 100), \
    f"展开后的尺寸没有贴合内容: {window.width()}x{window.height()}"
capture(window, "board-vectors-native.png")

_click(window, topmost_button)
assert not board_store.get_topmost(), "置顶按钮未切换设置"
assert not window.flags() & Qt.WindowType.WindowStaysOnTopHint, \
    "置顶状态变化未更新窗口标志"

power_button = _find_visual_item(grid, "power_d1")
device_card = _find_visual_item(grid, "device_d1")
assert power_button and device_card, "测试设备卡片未创建"
_click(window, power_button)
assert fake_app.toggled == ["d1"], f"电源点击分流错误: {fake_app.toggled}"
assert fake_app.opened == [], "电源点击同时打开了设备详情"
_click(window, device_card, x_ratio=0.2)
assert fake_app.opened == ["d1"], f"卡片点击未打开详情: {fake_app.opened}"

# 140 px cards cut most Chinese names after about six characters with no way
# to read the rest. The name now stops before the power button and a cut-off
# name and its detail line show in a tooltip.
fake_app._devices[0]["name"] = "客厅北侧落地窗智能窗帘电机"
fake_app.devicesChanged.emit()
app.processEvents()
device_card = _find_visual_item(grid, "device_d1")
power_button = _find_visual_item(grid, "power_d1")
name_label = _find_visual_item(grid, "deviceName_d1")
name_right = name_label.mapToItem(device_card, QPointF(name_label.width(), 0)).x()
assert name_right <= power_button.x() - 4, (name_right, power_button.x())
assert name_label.property("truncated"), "测试名称应当被截断"
card_point = device_card.mapToScene(QPointF(device_card.width() * 0.3, device_card.height() / 2))
QTest.mouseMove(window, QPoint(round(card_point.x()), round(card_point.y())))
QTest.qWait(800)
tooltip = QQmlExpression(QQmlEngine.contextForObject(device_card), device_card,
                         "ToolTip.visible ? ToolTip.text : ''").evaluate()[0]
assert tooltip.startswith("客厅北侧落地窗智能窗帘电机") and "客厅" in tooltip.split("\n")[-1], \
    f"截断的设备名没有悬停提示: {tooltip!r}"
QTest.mouseMove(window, QPoint(2, 2))
fake_app._devices[0]["name"] = "测试设备1"
fake_app.devicesChanged.emit()
app.processEvents()

# 离线或命令处理中，电源不能再次发命令；离线详情仍允许查看。
for field in ("online", "busy"):
    fake_app._devices[0][field] = field == "busy"
    fake_app.devicesChanged.emit()
    app.processEvents()
    power_button = _find_visual_item(grid, "power_d1")
    _click(window, power_button)
    assert fake_app.toggled == ["d1"], f"{field} 状态仍可发送电源命令"
    if field == "online":
        _click(window, _find_visual_item(grid, "device_d1"), x_ratio=0.2)
        assert fake_app.opened == ["d1", "d1"], "离线设备详情入口被禁用"
    fake_app._devices[0][field] = field == "online"
    fake_app.devicesChanged.emit()
    app.processEvents()

# 展开/收起只保存位置，避免用折叠横条高度覆盖展开尺寸。
QTest.qWait(520)
assert board_store.get_geometry() == (100, 120, 520, 100), \
    f"折叠状态覆盖了展开尺寸: {board_store.get_geometry()}"

window.setPosition(210, 215)
QTest.qWait(520)
assert board_store.get_geometry() == (210, 215, 520, 100), \
    f"窗口几何未去抖保存: {board_store.get_geometry()}"

if not native:
    # The offscreen platform declines startSystemMove, exercising the fallback.
    # Send a monotonic *global* pointer path while the local origin moves.
    from PySide6.QtCore import QEvent
    from unittest.mock import patch
    drag_area = window.findChild(QQuickItem, "boardDragArea")
    assert drag_area and drag_area.isEnabled()
    start = QPointF(window.x() + 28, window.y() + 16)
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, QPoint(28, 16))
    positions = []
    with patch.object(board_store, "set_geometry", wraps=board_store.set_geometry) as write:
        for offset in range(4, 85, 4):
            global_point = start + QPointF(offset, offset / 2)
            local = global_point - QPointF(window.x(), window.y())
            event = QMouseEvent(QEvent.Type.MouseMove, local, global_point,
                                Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
            app.sendEvent(window, event)
            app.processEvents()
            positions.append((window.x(), window.y()))
        assert positions[-1] == (294, 257), positions
        assert positions == sorted(positions), "挂件拖动产生位置回跳"
        assert write.call_count == 0, "连续拖动不应逐帧写配置"
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, QPoint(28, 16))
        QTest.qWait(520)
        assert write.call_count == 1, "拖动结束应合并为一次位置保存"
    # Restore this test's baseline without touching the real user configuration.
    window.setPosition(210, 215)
    QTest.qWait(520)

# 管理窗口只显示当前已登录设备；选择项会写入配置并通知挂件刷新。
manager_button = _find_visual_item(window.contentItem(), "managerButton")
assert manager_button is not None, "标题栏缺少管理入口"
_click(window, manager_button)
app.processEvents()
manager = window.property("managerWindow")
assert isinstance(manager, QQuickWindow) and manager.isVisible(), \
    "管理窗口未打开"
capture(manager, "board-manager-vectors-native.png")

device_two = _find_visual_item(manager.contentItem(), "device_d2")
device_three = _find_visual_item(manager.contentItem(), "device_d3")
assert device_two and device_three, "管理窗口未列出已登录设备"
_click(manager, device_two)
_click(manager, device_three)
assert board_store.load_devices() == ["d1", "d2", "d3"], \
    f"设备选择未持久化: {board_store.load_devices()}"
assert _find_visual_item(grid, "device_d2") and _find_visual_item(grid, "device_d3"), \
    "设备清单变化未通知挂件刷新"

# 管理窗列出全部家庭的设备；多家庭时标出所属家庭
device_four = _find_visual_item(manager.contentItem(), "device_d4")
assert device_four is not None, "管理窗只列出了主窗当前家庭的设备"
assert "老家" in device_four.property("text"), device_four.property("text")
_click(manager, device_four)
assert board_store.load_devices() == ["d1", "d2", "d3", "d4"]
assert _find_visual_item(grid, "device_d4") is not None, "其它家庭的设备没有显示在挂件上"
assert window.height() == 32 + 12 + 2 * 44 + 8 + 12, f"4 台设备两行的高度不对: {window.height()}"

columns_button = _find_visual_item(manager.contentItem(), "columns_1")
assert columns_button is not None, "管理窗口缺少列数按钮"
_click(manager, columns_button)
assert board_store.get_columns() == 1, "列数设置未持久化"
assert window.property("rows") == 4, "列数变化未驱动挂件重新布局"
assert window.width() == 160 + 24, f"减少列数后挂件没有变窄: {window.width()}"
_click(manager, device_four)
assert window.property("rows") == 3
assert window.height() == 32 + 12 + 3 * 44 + 2 * 8 + 12, \
    f"减少设备后挂件没有变矮: {window.height()}"

opacity_slider = _find_visual_item(manager.contentItem(), "opacitySlider")
assert opacity_slider is not None, "管理窗口缺少透明度滑块"
_click(manager, opacity_slider, x_ratio=0.5)
opacity = round(opacity_slider.property("value"), 2)
assert 0.25 <= opacity < 0.75, (
    f"透明度滑块点击未改变数值: {opacity}; "
    f"geometry={opacity_slider.width()}x{opacity_slider.height()}")
QTest.qWait(280)
assert board_store.get_background_opacity() == opacity, "背景透明度设置未持久化"
assert window.opacity() == 1.0, "滑块不应降低文字和整个窗口的不透明度"
assert abs(surface.property("color").alphaF() - opacity) < 0.02, "透明度未通知挂件背景"
assert board_store.get_opacity() == 0.73, "背景滑块改写了旧前端的整体透明度"

settings = window._mihome_board_settings
settings.set_background_opacity(0.0)
settings.flush_preferences()
app.processEvents()
assert surface.property("color").alphaF() == 0.0, "不能设置完全透明背景"
assert window.opacity() == 1.0, "透明背景同时隐藏了设备文字或按钮"
settings.set_background_opacity(0.88)
settings.flush_preferences()
app.processEvents()

background_custom = _find_visual_item(manager.contentItem(), "backgroundCustom")
assert background_custom is not None, "管理窗口缺少自定义背景入口"
_click(manager, background_custom)
color_dialog = manager.findChild(QObject, "customColorDialog")
assert color_dialog and color_dialog.property("visible"), "自定义颜色选择器未打开"
color_dialog.setProperty("selectedColor", QColor("#778899"))
assert QMetaObject.invokeMethod(color_dialog, "accept"), \
    "自定义颜色选择器未能确认颜色"
app.processEvents()
assert board_store.get_bg() == "#778899", \
    f"自定义背景未持久化: {board_store.get_bg()}"

background_white = _find_visual_item(manager.contentItem(), "backgroundPreset_4")
assert background_white is not None, "管理窗口缺少浅色背景预设"
_click(manager, background_white)
assert board_store.get_bg() == "#ffffff", "背景预设未持久化"
assert window.property("boardForeground").name().lower() == "#1e1f24", \
    "浅色背景下标题和卡片文字未切换为深色"
board_title = window.findChild(QQuickItem, "boardTitle")
device_label = _find_visual_item(grid, "deviceName_d1")
assert board_title and device_label, "缺少标题或设备名称"
assert device_label.property("color").name().lower() == "#1e1f24", \
    "白色背景下设备名称不可读"
assert board_title.property("color").red() < 64, "白色背景下标题不可读"
capture(window, "board-vectors-light-native.png")

background_auto = _find_visual_item(manager.contentItem(), "backgroundAuto")
assert background_auto is not None, "管理窗口缺少跟随主题入口"
_click(manager, background_auto)
assert board_store.get_bg() is None, "跟随主题设置未持久化"
theme_bg = window.property("boardBackground").name().lower()
assert theme_bg == "#202124", f"跟随主题未更新挂件背景: {theme_bg}"
fake_theme._background = "#f5f1e8"
fake_theme.changed.emit()
app.processEvents()
assert window.property("boardBackground").name().lower() == "#f5f1e8", \
    "挂件未跟随主题背景变化"
assert window.property("boardForeground").name().lower() == "#1e1f24", \
    "浅色主题下挂件文字未切换为深色"

manager.close()
app.processEvents()

settings = window._mihome_board_settings
# 管理窗是挂件的模态子窗口，关掉之后再点：其它家庭的设备走挂件专用入口打开详情
settings.set_devices(["d4"])
app.processEvents()
_click(window, _find_visual_item(grid, "device_d4"), x_ratio=0.2)
assert fake_app.opened[-1] == "d4", f"其它家庭设备的详情没有打开: {fake_app.opened}"

# 设备移除到零项必须保留空态，不能又回退显示前六台。
settings.set_devices([])
app.processEvents()
assert board_store.load_devices() == [], "清空设备选择未持久化"
assert _find_visual_item(grid, "device_d1") is None, "空选择意外恢复了默认设备"

# 其它设置通知和折叠/展开不能让几何跳回启动时的值。
window.setPosition(250, 260)
app.processEvents()
settings.set_collapsed(True)
app.processEvents()
assert window.height() == 48, "移动窗口后折叠未生效"
assert (window.x(), window.y()) == (250, 260), "折叠后跳回启动位置"
settings.set_locked(True)
settings.set_background("#16202e")
settings.set_collapsed(False)
app.processEvents()
expanded_geometry = (window.x(), window.y(), window.height())
# 设备清空后只剩一行空态提示，展开高度随之收缩
assert expanded_geometry == (250, 260, 100), (
    f"设置通知或展开重置了窗口几何: {expanded_geometry}")

window.openManager()
app.processEvents()
assert window.property("managerWindow") is manager, "管理窗口被重复创建"
assert QObject.parent(manager) is window, "管理窗口未归属于挂件窗口"
assert manager.isVisible(), "管理窗口未重新显示"
_click(manager, background_custom)
assert color_dialog.property("visible"), "颜色选择器未重新显示"

# 退出必须 flush 最新移动，不能丢掉 250ms 去抖窗口内最后一次位置。
window.setPosition(270, 280)
window.close()
assert board_store.get_geometry() == (270, 280, window.width(), 100), \
    f"关闭窗口未立即保存最新几何: {board_store.get_geometry()}"
assert not manager.isVisible(), "挂件关闭后管理窗口仍处于模态显示"
assert not color_dialog.property("visible"), "挂件关闭后颜色选择器仍处于模态显示"
engine.deleteLater()
app.processEvents()
print("QML BOARD PASS: settings, geometry, manager editing and click routing")
