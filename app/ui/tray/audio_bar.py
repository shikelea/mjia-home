# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""托盘快捷窗口顶部的音箱控制栏。

构成：音箱选择（下拉）→ 上一首 / 静音 / 下一首 → 音量条。
下拉只列**在线**音箱：离线音箱点了也控制不了，混在列表里只会让人困惑；
音响栏选的是**放歌的音箱**，与「语音指令发给哪台」是两个独立偏好。
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

import qtawesome as qta

from app.audio_controller import SpeakerAudioController
from app.core.jobs import JobExecutor
from app.core.models import DeviceInfo
from app.core.service import MijiaService
from app.ui.si_theme import PRIMARY_TEXT, SiColors, themed_combo


class _TrayAudioBar(QFrame):
    """托盘顶部的音箱控制栏：选音箱 + 上一首/静音/下一首 + 音量条。"""

    # 成功保存并切换目标后通知外层；业务状态由共享 presenter 管理。
    speaker_changed = Signal(str)

    def __init__(self, service: MijiaService, jobs: JobExecutor, parent=None, *, commands=None):
        super().__init__(parent)
        self.controller = SpeakerAudioController(service, jobs, self, commands=commands)
        self._preview_version = -1
        self._enabled_state = {}
        self._render_version = -1
        self.setObjectName("audioBar")
        # 上用 SURFACE、下用 WINDOW_BG 的极轻渐变：整块从"贴纸"变成一块
        # 有厚度的卡片，比纯平底色耐看（用户反馈"太扁平"）
        self.setStyleSheet(
            "QFrame#audioBar {"
            " background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f" stop:0 {SiColors.CTRL_BG}, stop:1 {SiColors.WINDOW_BG});"
            f" border: 1px solid {SiColors.LINE}; border-radius: 14px; }}")
        self.hide()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)

        lay.addLayout(self._build_head())
        lay.addLayout(self._build_transport())
        lay.addLayout(self._build_volume())

        self._status = QLabel()
        self._status.setWordWrap(True)
        self._status.setStyleSheet(f"color: {SiColors.TEXT_SECONDARY}; background: transparent; font-size: 9pt;")
        lay.addWidget(self._status)
        self.controller.speakersChanged.connect(self._sync_speakers)
        self.controller.stateChanged.connect(self._sync_state)
        self._sync_state()

    def sizeHint(self) -> QSize:  # noqa: N802
        """补上 QSS 圆角边框的 2px。

        边框是样式表画的，不算进 QFrame 的 frameWidth，布局按 sizeHint
        给的可用高度就少 2px；顶部那颗固定尺寸的播放圆钮会被上边框裁掉
        一条（用户截图反馈"顶被裁切"）。
        """
        hint = super().sizeHint()
        return QSize(hint.width(), hint.height() + 2)

    # ---------- 界面搭建 ----------

    def _build_head(self) -> QHBoxLayout:
        """顶部：音箱图标 + 下拉选择（取代原来写死的「小爱音响控制」标题）。"""
        row = QHBoxLayout()
        row.setSpacing(6)
        icon = QLabel()
        # 必须固定尺寸：带 pixmap 的 QLabel 在高 DPI 下 sizeHint 会算成 48px，
        # 图标和下拉之间就空出一大块
        icon.setFixedSize(16, 16)
        icon.setScaledContents(True)
        icon.setPixmap(qta.icon("mdi.speaker-wireless",
                                color=SiColors.THEME).pixmap(16, 16))
        icon.setStyleSheet("background: transparent;")
        row.addWidget(icon)

        self._speaker_combo = themed_combo([], "")
        # themed_combo 给设置页的窄下拉定了 112px，这里要让音箱名放得下；
        # 上限 240：再宽就成了"输入框"，不像选择器了
        self._speaker_combo.setMinimumWidth(150)
        self._speaker_combo.setMaximumWidth(240)
        self._speaker_combo.setFixedHeight(30)
        self._speaker_combo.setToolTip("选择要控制的音箱")
        self._speaker_combo.currentIndexChanged.connect(self._on_combo_changed)
        row.addWidget(self._speaker_combo, stretch=1)
        return row

    def _build_transport(self) -> QHBoxLayout:
        """中间：上一首 / 静音（强调色圆形）/ 下一首。"""
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addStretch(1)

        self._btn_prev = self._make_transport_button(
            "mdi.skip-previous", "上一首", self._on_prev, accent=False)
        row.addWidget(self._btn_prev)

        self._btn_play = self._make_transport_button(
            "mdi.volume-off", "静音", self.controller.toggle_mute, accent=True)
        row.addWidget(self._btn_play)

        self._btn_next = self._make_transport_button(
            "mdi.skip-next", "下一首", self._on_next, accent=False)
        row.addWidget(self._btn_next)

        row.addStretch(1)
        return row

    def _make_transport_button(self, icon: str, tip: str, slot,
                               *, accent: bool) -> QPushButton:
        """播放键用强调色实心圆（主操作），前后切歌是弱化的图标按钮。"""
        btn = QPushButton()
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tip)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if accent:
            # 36px：再大就把顶部圆圈顶到边框上（用户反馈"顶被裁切"），
            # 只比切歌键(34)大一圈，靠实心色区分主次
            size, icon_size = 36, 20
            btn.setStyleSheet(
                f"QPushButton {{ background: {SiColors.THEME}; border: none;"
                f" border-radius: {size // 2}px; }}"
                f"QPushButton:hover {{ background: {SiColors.THEME_HOVER}; }}"
                f"QPushButton:pressed {{ background: {SiColors.THEME_DIM}; }}"
                f"QPushButton:disabled {{ background: {SiColors.THEME_DIM}; }}")
        else:
            size, icon_size = 34, 24
            btn.setStyleSheet(
                "QPushButton { background: transparent; border: none;"
                f" border-radius: {size // 2}px; }}"
                f"QPushButton:hover {{ background: {SiColors.SURFACE}; }}"
                f"QPushButton:pressed {{ background: {SiColors.BTN_PRESSED}; }}")
        btn.setFixedSize(size, size)
        btn.setIconSize(QSize(icon_size, icon_size))
        # 强调色实心圆上的图标与主按钮文字同一套：固定白色
        btn.setIcon(qta.icon(icon, color=PRIMARY_TEXT if accent else SiColors.TEXT_PRIMARY))
        btn._icon_name = icon          # 供主题切换/换图标时复用
        btn._accent = accent
        btn.clicked.connect(slot)
        return btn

    def _build_volume(self) -> QHBoxLayout:
        """底部：音量图标 + 渐变音量条 + 数值徽标。"""
        row = QHBoxLayout()
        row.setSpacing(10)

        self._vol_icon = QLabel()
        self._vol_icon.setFixedSize(16, 16)
        self._vol_icon.setStyleSheet("background: transparent;")
        self._refresh_vol_icon(None)
        row.addWidget(self._vol_icon)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 100)
        self._slider.setFixedHeight(22)
        self._slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self._slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._slider.setStyleSheet(
            # 已播放部分用主题绿渐变（左深右亮），未播放部分是低对比轨道；
            # 拇指是白芯 + 绿色描边，深色底上边缘清楚，不像纯白圆那样突兀
            f"QSlider::groove:horizontal {{ height: 6px; border-radius: 3px;"
            f" background: {SiColors.SCROLLBAR}; }}"
            f"QSlider::sub-page:horizontal {{ border-radius: 3px;"
            " background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            f" stop:0 {SiColors.THEME_DIM}, stop:1 {SiColors.THEME}); }}"
            f"QSlider::add-page:horizontal {{ border-radius: 3px;"
            f" background: {SiColors.SCROLLBAR}; }}"
            # 拇指是主题色圆环 + 白色内芯：描边加粗到 4px，白芯收小到约
            # 7px（外径 15px），不然 12px 白芯占满拇指，看着像颗白球
            "QSlider::handle:horizontal { width: 12px; height: 12px;"
            f" margin: -5px 0; border-radius: 8px; background: {SiColors.THUMB};"
            f" border: 4px solid {SiColors.THEME}; }}"
            "QSlider::handle:horizontal:hover {"
            f" border-color: {SiColors.THEME_HOVER}; }}"
            "QSlider::handle:horizontal:disabled {"
            f" background: {SiColors.OFFLINE_SUB};"
            f" border-color: {SiColors.SURFACE}; }}")
        self._slider.valueChanged.connect(self._on_slider_preview)
        self._slider.sliderReleased.connect(self._on_slider_commit)
        row.addWidget(self._slider, stretch=1)

        self._vol_label = QLabel("—")
        self._vol_label.setFixedSize(38, 22)
        self._vol_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._vol_label.setStyleSheet(
            f"QLabel {{ background: {SiColors.SURFACE_PRESSED};"
            f" border-radius: 6px; color: {SiColors.TEXT_PRIMARY};"
            " font-size: 9pt; font-weight: 600; }")
        row.addWidget(self._vol_label)
        return row

    def set_devices(self, devices: list[DeviceInfo]) -> None:
        self.controller.set_devices(devices)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.controller.set_active(True)

    def hideEvent(self, event) -> None:  # noqa: N802
        self.controller.set_active(False)
        super().hideEvent(event)

    def _sync_speakers(self) -> None:
        self._speaker_combo.blockSignals(True)
        try:
            self._speaker_combo.clear()
            for speaker in self.controller.speakers:
                self._speaker_combo.addItem(speaker["label"], speaker["did"])
        finally:
            self._speaker_combo.blockSignals(False)
        self._sync_state()

    def _sync_state(self) -> None:
        state = self.controller
        self._speaker_combo.blockSignals(True)
        self._slider.blockSignals(True)
        try:
            self._speaker_combo.setCurrentIndex(self._speaker_combo.findData(state.selectedDid))
            self._slider.setRange(round(state.minimum), round(state.maximum))
            self._slider.setSingleStep(max(1, round(state.step)))
            self._slider.setValue(round(state.volume if state.volume is not None else state.minimum))
        finally:
            self._speaker_combo.blockSignals(False)
            self._slider.blockSignals(False)
        for control, enabled in ((self._slider, state.canVolume), (self._btn_prev, state.canPrevious),
                                 (self._btn_next, state.canNext), (self._btn_play, state.canMute)):
            # Accessibility may intentionally keep a busy focused control
            # enabled. Do not undo that guard on unrelated state notifications.
            if self._render_version != state.targetVersion or self._enabled_state.get(control) != enabled:
                control.setEnabled(enabled)
            self._enabled_state[control] = enabled
        self._render_version = state.targetVersion
        self._vol_label.setText("…" if state.loading else state.volumeText)
        self._btn_play.setToolTip("取消静音" if state.muted else "静音")
        self._btn_play.setIcon(qta.icon("mdi.volume-high" if state.muted else "mdi.volume-off", color=PRIMARY_TEXT))
        self._status.setText(state.error or ("正在读取音箱状态…" if state.loading else "静音不改变播放进度"))
        self._refresh_vol_icon(state.volume)
        self.setVisible(state.available)

    def _on_combo_changed(self, index: int) -> None:
        did = self._speaker_combo.itemData(index)
        if did and did != self.controller.selectedDid and self.controller.select_speaker(str(did)):
            self.speaker_changed.emit(str(did))

    def _refresh_vol_icon(self, volume) -> None:
        if self.controller.muted:
            icon = "mdi.volume-off"
        elif volume is None:
            icon = "mdi.volume-medium"
        elif volume <= 0:
            icon = "mdi.volume-mute"
        else:
            fraction = (volume - self.controller.minimum) / (self.controller.maximum - self.controller.minimum)
            icon = "mdi.volume-low" if fraction < 0.34 else "mdi.volume-medium" if fraction < 0.67 else "mdi.volume-high"
        self._vol_icon.setPixmap(qta.icon(icon, color=SiColors.TEXT_SECONDARY).pixmap(16, 16))

    def _on_slider_preview(self, value: int) -> None:
        self._preview_version = self.controller.targetVersion
        self._vol_label.setText(str(value))
        self._refresh_vol_icon(value)

    def _on_slider_commit(self) -> None:
        if self._preview_version == self.controller.targetVersion:
            self.controller.set_volume(self._slider.value())

    def _on_prev(self) -> None:
        self.controller.transport("previous")

    def _on_next(self) -> None:
        self.controller.transport("next")
