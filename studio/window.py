# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices,
    QIcon,
    QKeySequence,
    QShortcut,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import neural as nr
from . import theme
from .brand import ENGLISH, NAME, TITLE, release_info
from .cache_dialog import CacheDialog
from .chrome import DesktopFrame, EnhanceSwitch, ExperimentButton, ModeButton, TitleBar
from .controls import Creative
from .engine import SUFFIXES, Job, MediaError, gpu_name, probe, self_check, timestamp
from .neural_dialog import NeuralDialog
from .pairs import PairPlayer
from .tasks import Render, Worker
from .visual import Slider, View, app_icon, icon


def label(text="", style=""):
    l = QLabel(text)
    l.setTextFormat(Qt.PlainText)
    l.setObjectName(style)
    return l


def hrow(gap=8):
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(gap)
    return row


def line():
    l = QFrame()
    l.setObjectName("hr")
    return l


def symbol(key, n=18):
    l = label()
    l.setProperty("symbol", key)
    l.setFixedSize(n, n)
    return l


def button(text, key="", role="", slot=None, tip=""):
    b = QPushButton(("  " if text and key else "") + text)
    b.setObjectName(role)
    b.setCursor(Qt.PointingHandCursor)
    if key:
        b.setProperty("key", key)
        b.setIconSize(QSize(18, 18))
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    return b


class Window(DesktopFrame, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{TITLE}  ·  本地 AI 视频修复")
        self.setWindowIcon(app_icon())
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.theme_mode = theme.preferred()
        self.current_theme = None
        self.setAcceptDrops(True)
        area = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1360, area.width() - 40), min(814, area.height() - 38))
        self.setMinimumSize(875, 620)
        self.media = None
        self.output_folder = None
        self.last_output = None
        self.cache = tempfile.TemporaryDirectory(
            prefix=f"OJingBo_{os.getpid()}_", ignore_cleanup_errors=True
        )
        self.raw_preview = self.pair = self.temp_preview = None
        self.displayed = -1
        self.preview_start = None
        self.preview_fallback = ""
        self.worker = None
        self.powered = False
        self.closing = False
        self.immersive = False
        self._resume_at = None
        self._auto_play = False
        self._load_ticket = 0
        self._position = 0
        self._busy = False
        self.neural = None
        self.gpu_names = ()
        self.recipes = {}
        self.attempt_preview = False
        self.renderer = Render(self)
        self.player = QMediaPlayer(self)
        self.video = QVideoSink(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.45)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.video)
        self.build()
        self.apply_theme()
        QApplication.styleHints().colorSchemeChanged.connect(self.system_theme_changed)
        self.video.videoFrameChanged.connect(self.video_frame)
        QShortcut(QKeySequence("Left"), self, activated=lambda: self.step(-1))
        QShortcut(QKeySequence("Right"), self, activated=lambda: self.step(1))
        self.player.positionChanged.connect(self.on_position)
        self.player.playbackStateChanged.connect(self.update_play)
        self.player.mediaStatusChanged.connect(self.on_status)
        self.player.errorOccurred.connect(self.playback_error)
        self.renderer.status.connect(self.render_status)
        self.renderer.engine_changed.connect(self.engine_changed)
        self.renderer.progress.connect(self.progress_changed)
        self.renderer.completed.connect(self.completed)
        self.renderer.cancelled.connect(self.cancelled)
        self.renderer.failed.connect(self.failed)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.choose_file)
        QShortcut(QKeySequence("Escape"), self, activated=self.escape)
        QShortcut(QKeySequence("F11"), self, activated=self.maximize_view)
        QShortcut(QKeySequence("Space"), self, activated=self.toggle)
        self.sync_controls()
        self.start_worker(
            lambda: (self_check(), gpu_name(), nr.devices()), self.initialized
        )

    def select_theme(self, mode):
        self.theme_mode = mode
        settings = theme.preferences()
        settings.setValue("theme", mode)
        settings.sync()
        self.apply_theme()

    def system_theme_changed(self, scheme):
        if self.theme_mode == "system":
            self.apply_theme(scheme)

    def apply_theme(self, scheme=None):
        resolved = theme.resolve(self.theme_mode, scheme)
        night = resolved == "dark"
        c = theme.DARK if night else theme.LIGHT
        if self.current_theme != resolved:
            self.current_theme = resolved
            self.setProperty("night", night)
            self.setStyleSheet(theme.stylesheet(night))
            self.view.set_scene(night)
            for dlg in self.findChildren(CacheDialog):
                dlg.setProperty("night", night)
            for item in self.findChildren(QLabel):
                key = item.property("symbol")
                if key:
                    size = item.width() if item.width() <= 32 else 16
                    col = c["ink" if key == "chip" else "accent"]
                    item.setPixmap(
                        icon(key, col, size).pixmap(
                            QSize(size, size), self.devicePixelRatioF()
                        )
                    )
        for mode, b in self.theme_buttons.items():
            b.setChecked(self.theme_mode == mode)
        for item in self.findChildren(QPushButton):
            key = item.property("key")
            if not key:
                continue
            col = c["ink"]
            if item.objectName() == "main":
                col = "#ffffff"
            elif item.objectName() == "theme" and item.isChecked():
                col = c["active"]
            elif item.objectName() == "preview":
                col = c["accent"]
            self.glyph(item, key, col)
        self.update()

    def glyph(self, item, key, tint=None):
        item.setProperty("key", key)
        glyph = icon(key, tint or theme.colors(self)["ink"])
        glyph.addPixmap(glyph.pixmap(36, 36), QIcon.Disabled)
        item.setIcon(glyph)

    def build(self):
        base = QWidget()
        self.setCentralWidget(base)
        base.setObjectName("base")
        outer = QVBoxLayout(base)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = TitleBar()
        self.header.setObjectName("title")
        self.header.setFixedHeight(55)
        outer.addWidget(self.header)
        header = hrow(9)
        self.header.setLayout(header)
        header.setContentsMargins(16, 0, 6, 0)
        mark = label()
        mark.setPixmap(
            self.windowIcon().pixmap(QSize(34, 34), self.devicePixelRatioF())
        )
        header.addWidget(mark)
        header.addWidget(label(NAME, "brand"))
        self.tagline = label("  │   本地 AI 视频修复", "muted")
        header.addWidget(self.tagline)
        header.addStretch()
        self.device = QFrame()
        self.device.setObjectName("device")
        gpurow = hrow(7)
        gpurow.setContentsMargins(10, 0, 10, 0)
        self.device.setLayout(gpurow)
        self.device.setFixedHeight(34)
        gpurow.addWidget(symbol("chip", 18))
        self.gpu = label("正在检测显卡…", "badge")
        gpurow.addWidget(self.gpu)
        header.addWidget(self.device)
        self.tabs = QFrame()
        self.tabs.setObjectName("tabs")
        self.tabs.setFixedHeight(37)
        tabs = hrow(0)
        tabs.setContentsMargins(1, 1, 1, 1)
        self.tabs.setLayout(tabs)
        self.theme_buttons = {}
        self.theme_group = QButtonGroup(self)
        for mode, text, key in theme.CHOICES:
            b = button(
                text,
                key,
                "theme",
                lambda checked=False, m=mode: self.select_theme(m),
                text,
            )
            b.setIconSize(QSize(16, 16))
            b.setCheckable(True)
            self.theme_group.addButton(b)
            self.theme_buttons[mode] = b
            tabs.addWidget(b)
        header.addWidget(self.tabs)
        self.settings = button(
            "", "gear", "ghost", self.open_settings, "设置 · 实验引擎与缓存管理"
        )
        self.settings.setIconSize(QSize(21, 21))
        self.info = button("", "info", "ghost", self.about, "关于哦~鲸播")
        header.addWidget(self.settings)
        header.addWidget(self.info)
        caps = hrow(0)
        self.max_button = button(
            "", "max", "caption", self.maximize_or_restore, "最大化"
        )
        for btn in (
            button("", "min", "caption", self.showMinimized, "最小化"),
            self.max_button,
            button("", "stop", "close", self.close, "关闭"),
        ):
            btn.setFixedSize(40, 36)
            caps.addWidget(btn)
        header.addLayout(caps)
        body = hrow(15)
        body.setContentsMargins(14, 16, 14, 14)
        outer.addLayout(body, 1)
        self.panel = QFrame()
        self.panel.setObjectName("player")
        body.addWidget(self.panel, 1)
        left = QVBoxLayout(self.panel)
        left.setSpacing(6)
        left.setContentsMargins(10, 10, 10, 11)
        self.fileline = QWidget()
        row = hrow(9)
        self.fileline.setLayout(row)
        row.setContentsMargins(9, 0, 9, 0)
        self.fileline.setFixedHeight(35)
        row.addWidget(symbol("film", 23))
        self.filename = label("视频预览", "headline")
        self.filename.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.filename, 1)
        self.source_info = label("", "hint")
        row.addWidget(self.source_info)
        self.choose = button("更换视频", "open", "ghost", self.choose_file)
        row.addWidget(self.choose)
        left.addWidget(self.fileline)
        self.view = View()
        self.view.opened.connect(self.choose_file)
        self.view.toggle.connect(self.toggle)
        self.view.expand.connect(self.maximize_view)
        left.addWidget(self.view, 1)
        self.review = QWidget()
        bar = hrow(5)
        self.review.setLayout(bar)
        self.fit = button("全景", "", "ghost", lambda: self.zoom(False))
        self.pixel = button(
            "100%",
            "",
            "ghost",
            lambda: self.zoom(True),
            "按实际像素显示，拖动画面可平移",
        )
        self.prev_frame = button("‹ 上一帧", "", "ghost", lambda: self.step(-1))
        self.next_frame = button("下一帧 ›", "", "ghost", lambda: self.step(1))
        self.index = label("", "time")
        self.fit.setCheckable(True)
        self.pixel.setCheckable(True)
        self.fit.setChecked(True)
        for b in (self.fit, self.pixel):
            bar.addWidget(b)
        bar.addStretch()
        for b in (self.prev_frame, self.index, self.next_frame):
            bar.addWidget(b)
        left.addWidget(self.review)
        self.slider = Slider()
        self.slider.setAccessibleName("播放位置，也是预览起点")
        self.slider.jumped.connect(self.seek)
        self.slider.sliderPressed.connect(self.player.pause)
        self.slider.valueChanged.connect(self.scrub)
        left.addWidget(self.slider)
        row = hrow(6)
        self.play = button("", "play", "ghost", self.toggle, "播放或暂停（空格）")
        row.addWidget(self.play)
        self.clock = label("00:00 / 00:00", "timer")
        row.addWidget(self.clock)
        row.addStretch()
        self.compare_hint = label("拖动分隔线对比", "hint")
        row.addWidget(self.compare_hint)
        self.back = button("返回原片", "back", "ghost", self.return_to_source)
        row.addWidget(self.back)
        self.sound = button("", "volume", "ghost", self.mute, "静音或恢复声音")
        row.addWidget(self.sound)
        self.full = button("", "full", "ghost", self.maximize_view, "放大预览（F11）")
        row.addWidget(self.full)
        left.addLayout(row)
        self.sidebar = side = QFrame()
        side.setObjectName("right")
        side.setFixedWidth(364)
        body.addWidget(side)
        controls = QVBoxLayout(side)
        controls.setContentsMargins(18, 14, 18, 18)
        controls.setSpacing(9)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pane = QWidget()
        self.scroll.setWidget(pane)
        controls.addWidget(self.scroll, 1)
        col = QVBoxLayout(pane)
        col.setContentsMargins(1, 0, 1, 0)
        col.setSpacing(10)
        self.inspector = col
        self.enhance = EnhanceSwitch()
        self.enhance.toggled.connect(self.enhance_changed)
        col.addWidget(self.enhance)
        self.effects = EnhanceSwitch()
        self.effects.setText("叠加风格与滤镜")
        self.effects.setAccessibleName(self.effects.text())
        self.effects.setToolTip("关闭后完全跳过基础调色、锐化和七项滤镜。")
        self.effects.setChecked(False)
        self.effects.hide()
        self.effects.toggled.connect(self.effects_changed)
        col.addWidget(self.effects)
        self.creative = Creative()
        self.creative.changed.connect(self.look_changed)
        self.creative.advanced.setProperty("key", "settings")
        col.addWidget(self.creative)
        self.engine_label = label("", "hint")
        self.engine_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(self.engine_label)
        self.experimental = ExperimentButton(self.experiment)
        self.experimental.setToolTip("查看第三方引擎可用性和验证范围")
        col.addWidget(line())
        col.addWidget(self.experimental)
        col.addWidget(line())
        row = hrow(10)
        row.addWidget(symbol("output", 23))
        row.addWidget(label("输出设置", "headline"))
        row.addStretch()
        col.addLayout(row)
        self.group = QButtonGroup(self)
        self.hd = ModeButton(False)
        self.uhd = ModeButton(True)
        self.hd.setChecked(True)
        modes = hrow(10)
        for b in (self.hd, self.uhd):
            modes.addWidget(b, 1)
            self.group.addButton(b)
        col.addLayout(modes)
        self.group.buttonClicked.connect(self.mode_changed)
        self.engine_changed()
        col.addStretch(1)

        def field(name, widget, extra=None):
            row = hrow(9)
            key = label(name, "section")
            key.setFixedWidth(78)
            row.addWidget(key)
            row.addWidget(widget, 1)
            if extra:
                row.addWidget(extra)
            col.addLayout(row)

        self.format = label("MP4  ·  H.264", "value")
        field("输出格式", self.format)
        self.reset = button(
            "", "back", "ghost", self.reset_folder, "恢复为原视频文件夹"
        )
        self.folder = button("与原视频相同", "file", "folder", self.set_folder)
        self.folder.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.folder.setFixedHeight(38)
        field("保存位置", self.folder, self.reset)
        self.range = label("", "time")
        self.range_key = label("预览范围", "section")
        row = hrow()
        row.addWidget(self.range_key)
        row.addStretch()
        row.addWidget(self.range)
        col.addLayout(row)
        self.space = label("", "hint")
        self.space.hide()
        col.addWidget(self.space)
        col.addStretch(1)
        controls.addWidget(line())
        self.preview = button(
            "预览 5 秒", "triangle", "preview", lambda: self.begin(True)
        )
        self.preview.setFixedHeight(48)
        controls.addWidget(self.preview)
        self.export = button("导出整片", "export", "main", lambda: self.begin(False))
        self.export.setProperty("exportButton", True)
        self.export.setFixedHeight(49)
        controls.addWidget(self.export)
        col = controls
        self.cancel = button("取消处理", "stop", "cancel", self.cancel_job)
        self.cancel.setFixedHeight(44)
        col.addWidget(self.cancel)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        left.addWidget(self.progress)
        bottom = hrow(7)
        bottom.setContentsMargins(6, 2, 6, 0)
        bottom.addWidget(symbol("shield", 19))
        self.status = label("全部处理在本机完成，视频不会上传", "muted")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bottom.addWidget(self.status, 1)
        self.metrics = label("", "timer")
        bottom.addWidget(self.metrics)
        self.show_file = button("打开所在文件夹", "file", "ghost", self.reveal)
        bottom.addWidget(self.show_file)
        self.show_file.hide()
        left.addLayout(bottom)

    def start_worker(self, fn, then):
        self.worker = Worker(fn, self)
        self.worker.finished.connect(lambda: self.worker_done(then))
        self.worker.start()

    def worker_done(self, then):
        w = self.worker
        self.worker = None
        w.deleteLater()
        if self.closing:
            self.close()
        elif w.error:
            self.error(w.error)
        else:
            then(w.result)
        self.sync_controls()

    def initialized(self, values):
        self.powered = True
        self.nvenc, name, self.gpu_names = values
        self.experimental.setToolTip(
            nr.gpu_issue(self.gpu_names) or "选择本地转换器 · RTX 50 实机未验证"
        )
        self.gpu.setText(name or "Vulkan  ·  本机处理")
        self.gpu.setToolTip("硬件编码可用时优先使用 NVENC")
        self.status.setText("本地处理，原片保留")
        if getattr(self, "queued", None):
            self.open_file(self.queued)

    def open_settings(self):
        if self.worker or self.renderer.job or not self.powered:
            return
        dialog = CacheDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def about(self):
        self.dialog(
            "关于哦~鲸播",
            f"{TITLE}  ·  本地 AI 视频修复",
            f"{ENGLISH}  ·  官方版免费下载，无需购买激活码。\n"
            f"自有代码采用 MPL 2.0。{release_info()}\n"
            "Qt / PySide6、FFmpeg 动态库使用 LGPL，独立 FFmpeg 工具使用 GPLv3。详见 SOURCE.md。\n\n"
            "拖入视频后可以直接导出，或把进度条拖到想看的位置，预览接下来的 5 秒。\n"
            "对比预览按窗口大小显示，拖动竖线可查看同一处细节。4K 成片以实际输出尺寸为准。\n\n"
            "空格键播放或暂停    F11 放大    Esc 返回\n"
            "顶栏可选择浅色、深色或跟随系统。主题只改变界面，不改变视频。\n\n"
            "AI 画质增强默认开启。原尺寸优化材质，低分辨率可超分。关闭开关或 NVIDIA 增强不可用时使用 Anime4K。\n"
            "适用于 SDR 动画视频。使用 Anime4K、FFmpeg 和 PySide6，可选 NVIDIA VSR 与 NVEncC。\n"
            "第三方神经渲染需单独配置，仅向 RTX 50 系列开放，尚未实机验证。",
        )

    def dialog(self, title, message, info="", detail=""):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(message)
        if info:
            box.setInformativeText(info)
        if detail:
            box.setDetailedText(detail)
        box.addButton("知道了", QMessageBox.AcceptRole)
        box.exec()

    def error(self, message, detail=""):
        self.status.setText(message)
        self.status.setToolTip(message)
        self.dialog("哦~鲸播", message, detail=detail)

    def sync_controls(self):
        busy = self.renderer.job is not None
        have = self.media is not None
        enabled = self.powered and not self.worker and not busy
        self._busy = busy
        for b in (
            self.hd,
            self.uhd,
            self.enhance,
            self.effects,
            self.creative,
            self.settings,
            self.experimental,
            self.choose,
            self.folder,
            self.reset,
            self.view.importer,
        ):
            b.setEnabled(bool(enabled))
        for b in (
            self.export,
            self.preview,
            self.play,
            self.slider,
            self.full,
            self.back,
        ):
            b.setEnabled(bool(have and enabled))
        self.sound.setEnabled(bool(have and self.media.audio))
        self.choose.setVisible(have)
        self.fit_inspector()
        self.range.setVisible(have)
        self.range_key.setVisible(have)
        self.reset.setVisible(bool(self.output_folder))
        self.back.setVisible(self.preview_start is not None)
        self.compare_hint.setVisible(
            self.preview_start is not None and self.width() > 1090
        )
        self.review.setVisible(self.preview_start is not None)
        self.review.setEnabled(bool(enabled))
        self.creative.setEnabled(
            bool(enabled and (not self.neural or self.effects.isChecked()))
        )
        self.cancel.setVisible(busy)
        self.progress.setVisible(busy)
        self.preview.setVisible(not busy)
        self.export.setVisible(not busy)
        self.cancel.setEnabled(not self.renderer.aborting)
        if have:
            m = self.media
            self.hd.detail = f"{m.width} × {m.height}"
            w, h = m.target(True)
            self.uhd.detail = f"{w} × {h}"
            self.uhd.setEnabled(bool(enabled and w > m.width and h > m.height))
            self.format.setText("MP4  ·  H.264")
            self.format.setToolTip("H.264  ·  " + ("保留原声" if m.audio else "无音轨"))
            self.preview.setText(
                "  重新预览"
                if self.preview_start is not None
                else ("  预览短片" if m.duration < 5 else "  预览 5 秒")
            )
            self.hd.update()
            self.uhd.update()
        self.update_path()
        self.details()

    def details(self):
        if self.media:
            m = self.media
            self.source_info.setText(
                f"{m.width} × {m.height}   ·   {m.fps:.4g} fps"
                if self.width() > 990
                else ""
            )
            self.filename.setText(
                self.filename.fontMetrics().elidedText(
                    m.path.name, Qt.ElideMiddle, max(self.filename.width(), 80)
                )
            )
            self.filename.setToolTip(str(m.path))

    def fit_inspector(self):
        compact = self.height() < 700
        self.creative.layout().setSpacing(7 if compact else 14)
        self.engine_label.setVisible(bool(not compact or self.media or self.neural))
        self.inspector.setSpacing(
            max(4, min(19, round((self.height() - (663 if self.media else 612)) / 13)))
        )
        self.sidebar.layout().setSpacing(6 if compact else 12)
        self.sidebar.layout().setContentsMargins(
            17, 8 if compact else 15, 17, 10 if compact else 18
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "sidebar"):
            self.sidebar.setFixedWidth(max(332, min(450, round(self.width() * 0.286))))
            self.tagline.setVisible(self.width() >= 1015)
            self.device.setVisible(self.width() >= 915)
            self.fit_inspector()
            if self.media:
                self.update_path()
        if hasattr(self, "media") and self.media:
            QTimer.singleShot(0, self.details)

    def dragEnterEvent(self, e):
        if (
            e.mimeData().hasUrls()
            and e.mimeData().urls()[0].isLocalFile()
            and not self._busy
        ):
            e.acceptProposedAction()

    def dropEvent(self, e):
        if self._busy:
            return
        urls = e.mimeData().urls()
        if urls and urls[0].isLocalFile():
            e.acceptProposedAction()
            self.open_file(Path(urls[0].toLocalFile()))

    def choose_file(self):
        if self.worker or self._busy or not self.powered:
            return
        filters = "视频文件 (" + " ".join("*" + s for s in sorted(SUFFIXES)) + ")"
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择本地视频",
            str(self.media.path.parent if self.media else Path.home() / "Videos"),
            filters,
        )
        if path:
            self.open_file(Path(path))

    def open_file(self, path):
        if self._busy:
            return
        if not self.powered:
            self.queued = path
            return
        if self.worker:
            return
        if path.suffix.lower() not in SUFFIXES:
            self.error("请选择 MP4、MOV、MKV、WebM 等本地视频。")
            return
        self.status.setText("正在读取视频信息…")
        self.player.pause()
        self.start_worker(lambda: probe(path), self.loaded)
        self.sync_controls()

    def loaded(self, m):
        self.zoom(False)
        self.media = m
        st = m.path.stat()
        self.stamp = st.st_size, st.st_mtime_ns
        self.metrics.clear()
        self.show_file.hide()
        self.preview_start = None
        self.hd.setChecked(True)
        self.engine_changed()
        self.switch_player(m.path, 0)
        self.cleanup_preview()
        self.status.setText("已载入   ·   可拖动时间轴选择预览起点，或直接导出整片")
        QTimer.singleShot(50, self.details)

    def zoom(self, native):
        self.fit.setChecked(not native)
        self.pixel.setChecked(native)
        self.view.set_native(native)
        self.compare_hint.setText("拖动画面平移" if native else "拖动分隔线对比")

    def video_frame(self, frame):
        if self.pair:
            if (
                frame.isValid()
                and self.player.playbackState() == QMediaPlayer.PlayingState
            ):
                self.pair.seek(max(0, frame.startTime() / 1000000))
        else:
            self.view.show_frame(frame)

    def show_pair(self, i, raw, enhanced):
        pair = self.pair
        if self.sender() is not pair or pair is None:
            return
        pair.acknowledge()
        if self.player.playbackState() != QMediaPlayer.PlayingState and i != pair.index:
            return
        self.view.raw = raw
        self.view.img = enhanced
        self.displayed = i
        self.index.setText(f"{i + 1} / {len(pair.times[1])}")
        self.view.update()

    def step(self, delta):
        if self._busy or self.pair is None:
            return
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause()
        current = self.displayed if playing and self.displayed >= 0 else self.pair.index
        ms = round(self.pair.request(current + delta) * 1000)
        self.player.setPosition(ms)
        self.on_position(ms)

    def stop_pair(self):
        if self.pair is not None:
            old = self.pair
            self.pair = None
            old.stop()
            old.deleteLater()
        self.index.clear()
        self.displayed = -1

    def switch_player(self, path, offset=0, play=False, pair_info=None):
        self.stop_pair()
        self._load_ticket += 1
        self.player.stop()
        self.player.setSource(QUrl())
        self.view.reset(False, self.preview_start is not None)
        if pair_info:
            self.pair = PairPlayer(pair_info[0], path, pair_info[1], self)
            self.pair.ready.connect(self.show_pair)
            self.pair.error.connect(self.status.setText)
            self.pair.start()
        self._resume_at = offset
        self._auto_play = play
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.on_position(offset)
        self.sync_controls()

    def on_status(self, state):
        if state == QMediaPlayer.LoadedMedia and self._resume_at is not None:
            pos = self._resume_at
            self._resume_at = None
            self.player.setPosition(pos)
            if self._auto_play:
                self.player.play()
            else:
                self.player.pause()
                ticket = self._load_ticket
                QTimer.singleShot(320, lambda: self.preroll(ticket, pos))
        elif (
            state == QMediaPlayer.EndOfMedia
            and self.preview_start is not None
            and not self._busy
        ):
            self.player.pause()
            self.player.setPosition(0)
            if self.pair:
                self.pair.request(0)

    def preroll(self, ticket, pos):
        if ticket == self._load_ticket and self.view.img.isNull() and not self._busy:
            self.player.play()

            def hold():
                if self._load_ticket == ticket:
                    self.player.pause()
                    self.player.setPosition(pos)

            QTimer.singleShot(90, hold)

    def playback_error(self, code, _message):
        if code != QMediaPlayer.NoError and self.media:
            self.status.setText("播放器无法解码此视频，仍可尝试导出整片。")

    def update_play(self, state):
        self.glyph(self.play, "pause" if state == QMediaPlayer.PlayingState else "play")

    def toggle(self):
        if not self.media or self._busy:
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            if self.player.mediaStatus() == QMediaPlayer.EndOfMedia:
                self.player.setPosition(0)
            self.player.play()

    def mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        self.glyph(self.sound, "mute" if self.audio.isMuted() else "volume")

    def maximize_view(self):
        if not self.media or self._busy:
            return
        self.immersive = not self.immersive
        self.sidebar.setVisible(not self.immersive)
        self.fileline.setVisible(not self.immersive)
        self.header.setVisible(not self.immersive)
        self.glyph(self.full, "fit" if self.immersive else "full")
        if self.immersive:
            self.was_max = self.isMaximized()
            self.showFullScreen()
        elif self.was_max:
            self.showMaximized()
        else:
            self.showNormal()

    def escape(self):
        if self.immersive:
            self.maximize_view()
        elif self.preview_start is not None and not self._busy:
            self.return_to_source()

    def duration(self):
        return (
            min(5.0, self.media.duration - self.preview_start)
            if self.preview_start is not None
            else self.media.duration
        )

    def on_position(self, ms):
        if not self.media or self.slider.isSliderDown():
            return
        self._position = max(0, ms)
        self.slider.setValue(round(10 * ms / max(0.001, self.duration())))
        self.set_time(ms)

    def set_time(self, ms):
        dur = self.duration()
        self.clock.setText(timestamp(ms / 1000) + " / " + timestamp(dur))
        start = (
            self.preview_start
            if self.preview_start is not None
            else min(ms / 1000, self.last_start())
        )
        self.range.setText(
            timestamp(start) + " – " + timestamp(min(start + 5, self.media.duration))
        )
        self.range.setToolTip(
            timestamp(start, millis=True)
            + " – "
            + timestamp(min(start + 5, self.media.duration), millis=True)
        )

    def last_start(self):
        return max(0, self.media.duration - max(1 / self.media.fps, 0.1))

    def scrub(self, value):
        if self.slider.isSliderDown() and self.media:
            self.set_time(value * self.duration() / 10)

    def seek(self, value):
        if not self.media:
            return
        ms = round(self.duration() * value / 10)
        self.player.setPosition(ms)
        if self.pair:
            self.pair.seek(ms / 1000)
        self.on_position(ms)

    def release_preview(self):
        """Release both decoders before manual cleanup; deletion is snapshot-based."""
        if self._busy:
            return
        self._leave_preview()
        self.raw_preview = self.temp_preview = None
        self.renderer.pair_info = None

    def return_to_source(self):
        if self.preview_start is None or self._busy:
            return
        self._leave_preview()
        self.cleanup_preview()

    def _leave_preview(self):
        if self.preview_start is None or self._busy:
            return
        old = self.preview_start
        self.preview_start = None
        self.zoom(False)
        self.switch_player(self.media.path, round(old * 1000))
        self.status.setText("已回到原片预览起点")

    def look_changed(self):
        stale = self.preview_start is not None
        self.return_to_source()
        self.engine_changed()
        self.status.setText(
            "设置已改变，已保留起点，请重新预览"
            if stale
            else "已调整画质   ·   可直接导出，或先预览 5 秒"
        )
        self.metrics.clear()

    def experiment(self):
        if self._busy or self.worker:
            return
        dialog = NeuralDialog(self)
        if dialog.exec():
            self.set_neural(dialog.selection)
        dialog.deleteLater()

    def set_neural(self, config):
        previous = bool(self.neural)
        active = bool(config)
        if previous != active:
            self.recipes[previous] = (
                self.creative.look,
                self.creative.presets.currentIndex(),
            )
            if active in self.recipes:
                self.creative.restore(*self.recipes[active])
        self.neural = config
        self.enhance.setVisible(not active)
        self.effects.setVisible(active)
        self.experimental.setText(
            "实验引擎设置  ·  切回常规" if active else "第三方神经渲染"
        )
        self.look_changed()
        self.sync_controls()
        self.status.setText(
            "第三方神经渲染  ·  RTX 50 实机未验证"
            if active
            else "常规增强  ·  原设置已保留"
        )

    def effects_changed(self):
        self.look_changed()
        self.sync_controls()

    def mode_changed(self, b):
        self.engine_changed()
        if not self.media:
            return
        if self.preview_start is not None and b.uhd != self.preview_mode:
            self.return_to_source()
        self.sync_controls()
        self.status.setText(
            "已选择" + b.name + "   ·   预览与整片导出使用相同的修复设置"
        )
        self.status.setToolTip("")

    def engine_changed(self, name="", reason=""):
        if self.neural:
            text = (
                "实验 · " + self.neural.label + " · " + nr.PROFILES[self.neural.profile]
            )
            if (
                self.uhd.isChecked()
                and self.media
                and self.media.target(True)[0] > self.media.width
            ):
                text += " + Anime4K"
        elif reason:
            text = "NVIDIA 增强暂不可用，已切换到 Anime4K"
        elif name == "Anime4K" or not self.enhance.isChecked():
            text = "Anime4K  ·  经典修复"
        else:
            mode = (
                "4K 视频超分"
                if self.uhd.isChecked()
                else ("原画修复" if self.creative.look.style == 0 else "细节增强")
            )
            text = ("NVIDIA VSR" if name else "优先使用 NVIDIA VSR") + "  ·  " + mode
        self.engine_label.setText(text)
        self.engine_label.setToolTip(reason or text)

    def enhance_changed(self):
        self.return_to_source()
        self.engine_changed()
        self.metrics.clear()
        self.status.setText(
            "已开启自动增强"
            if self.enhance.isChecked()
            else "已切换到 Anime4K 经典修复"
        )
        self.status.setToolTip("")

    def set_folder(self):
        initial = self.output_folder or (
            self.media.path.parent if self.media else Path.home()
        )
        dest = QFileDialog.getExistingDirectory(self, "选择保存位置", str(initial))
        if dest:
            self.output_folder = Path(dest)
            self.sync_controls()

    def reset_folder(self):
        self.output_folder = None
        self.sync_controls()

    def update_path(self):
        path = self.output_folder or (self.media.path.parent if self.media else None)
        if path:
            try:
                free = shutil.disk_usage(path).free / (1024**3)
                self.space.setText(
                    ("4K 文件较大   ·   " if self.uhd.isChecked() else "")
                    + f"磁盘可用 {free:.1f} GB"
                )
            except OSError:
                self.space.setText("保存位置不可用，请重新选择")
        self.space.setVisible(bool(path))
        self.folder.setToolTip(str(path) if path else "默认保存在原视频所在文件夹")
        self.folder.setText(
            "  "
            + (
                self.folder.fontMetrics().elidedText(
                    str(path), Qt.ElideMiddle, max(80, self.folder.width() - 52)
                )
                if self.output_folder
                else "与原视频相同"
            )
        )

    def begin(self, preview):
        if not self.media or self.worker or self._busy:
            return
        if self.immersive:
            self.maximize_view()
        self.player.pause()
        self.attempt_preview = bool(preview)
        start = (
            self.preview_start
            if self.preview_start is not None
            else min(self._position / 1000, self.last_start())
        )
        job = Job(
            self.media,
            self.uhd.isChecked(),
            start if preview else None,
            self.enhance.isChecked(),
            self.creative.look,
            self.stamp,
            self.neural,
            self.effects.isChecked() if self.neural else True,
        )
        dest = (
            Path(self.cache.name)
            if preview
            else (self.output_folder or self.media.path.parent)
        )
        self.progress.setValue(0)
        self.show_file.hide()
        self.metrics.setText("准备中…")
        try:
            # Keep a preview that fell back to Anime4K visually consistent with its export.
            retry_reason = (
                self.preview_fallback
                if not preview and self.preview_start is not None
                else ""
            )
            self.renderer.start(job, dest, self.nvenc, retry_reason)
        except (MediaError, OSError) as exc:
            self.metrics.clear()
            if self.neural:
                self.neural_failure(str(exc))
            else:
                self.error(str(exc))
        self.sync_controls()

    def cancel_job(self):
        self.cancel.setEnabled(False)
        self.status.setText("正在取消…")
        self.renderer.stop()

    def render_status(self, message):
        self.status.setText(
            message
            + "   ·   "
            + ("4K 超分" if self.uhd.isChecked() else "原分辨率修复")
        )

    def progress_changed(self, f, elapsed, remaining):
        self.progress.setValue(int(f * 1000))
        self.metrics.setText(
            f"{f * 100:.1f}%   ·   已用 {timestamp(elapsed)}"
            + ("   ·   剩余约 " + timestamp(remaining) if remaining > 0 else "")
        )

    def completed(self, job, path):
        self.nvenc = self.renderer.nvenc
        self.sync_controls()
        elapsed = time.monotonic() - self.renderer.started
        self.metrics.setText(f"用时 {elapsed:.1f} 秒")
        if job.preview:
            self.preview_start = job.start
            self.preview_fallback = self.renderer.fallback
            self.preview_mode = job.uhd
            self.switch_player(path, 0, True, self.renderer.pair_info)
            self.cleanup_preview()
            self.raw_preview = self.renderer.pair_info[0]
            self.temp_preview = path
            self.status.setText(
                "对比预览   ·   左侧原片，右侧修复后   ·   导出时处理整片"
            )
        else:
            self.last_output = path
            self.metrics.setText(
                f"{path.stat().st_size / 2**20:.1f} MiB   ·   用时 {elapsed:.1f} 秒"
            )
            self.status.setText(
                "已保存   "
                + self.status.fontMetrics().elidedText(path.name, Qt.ElideMiddle, 370)
            )
            self.status.setToolTip(str(path))
            self.show_file.show()
        if self.closing:
            self.close()

    def reveal(self):
        if self.last_output:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_output.parent)))

    def cancelled(self):
        self.engine_changed()
        self.sync_controls()
        self.status.setText("已取消，原视频未改变")
        self.metrics.clear()
        if self.closing:
            self.close()

    def failed(self, text, detail):
        self.engine_changed()
        self.sync_controls()
        self.metrics.clear()
        if self.closing:
            self.close()
        elif self.neural:
            self.neural_failure(text)
        else:
            self.error(text, detail)

    def neural_failure(self, text):
        self.status.setText("实验任务已暂停  ·  设置已保留")
        box = QMessageBox(self)
        box.setWindowTitle("第三方渲染已暂停")
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        box.setInformativeText("重试会从头处理。切换引擎后可检查设置，再开始处理。")
        retry = box.addButton("重试", QMessageBox.AcceptRole)
        change = box.addButton("更改接入方式", QMessageBox.ActionRole)
        regular = box.addButton("切回常规", QMessageBox.ActionRole)
        cancel = box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        chosen = box.clickedButton()
        if chosen == retry:
            QTimer.singleShot(0, lambda: self.begin(self.attempt_preview))
        elif chosen == change:
            self.experiment()
        elif chosen == regular:
            self.set_neural(None)
        else:
            self.status.setText("已取消  ·  原片和渲染设置已保留")

    def cleanup_preview(self):
        if self.raw_preview:
            try:
                self.raw_preview.unlink(missing_ok=True)
            except OSError:
                pass
            self.raw_preview = None
        if self.temp_preview:
            try:
                self.temp_preview.unlink(missing_ok=True)
            except OSError:
                pass
            self.temp_preview = None

    def closeEvent(self, e):
        if self.renderer.job or self.worker:
            self.closing = True
            self.renderer.stop()
            self.status.setText("正在安全结束任务…")
            e.ignore()
            return
        self.stop_pair()
        self.player.stop()
        self.player.setSource(QUrl())
        self.cleanup_preview()
        self.cache.cleanup()
        e.accept()
