# SPDX-License-Identifier: MPL-2.0
"""Settings for the optional local video converter."""

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from . import neural as nr
from .engine import MediaError
from .visual import Combo


def label(value, style=""):
    widget = QLabel(value)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(style)
    widget.setWordWrap(True)
    return widget


def action(title, slot, role="ghost"):
    b = QPushButton(title)
    b.setAutoDefault(False)
    b.setObjectName(role)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(slot)
    return b


class NeuralDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("哦~鲸播设置  ·  实验引擎")
        self.setFixedWidth(620)
        self.selection = window.neural
        old = self.selection or nr.load()
        self.folder = old.root if old else None
        self.python = old.python if old else None
        self.names = window.gpu_names
        col = QVBoxLayout(self)
        col.setContentsMargins(24, 20, 24, 22)
        col.setSpacing(13)
        col.addWidget(label("第三方神经渲染", "brand"))
        col.addWidget(
            label("适配目标  ·  " + nr.TARGET + "  ·  RTX 50 实机未验证", "hint")
        )
        panel = QFrame()
        panel.setObjectName("engineBox")
        grid = QVBoxLayout(panel)
        grid.setContentsMargins(16, 15, 16, 15)
        grid.setSpacing(11)

        def row(title, control):
            line = QHBoxLayout()
            left = label(title, "section")
            left.setFixedWidth(90)
            line.addWidget(left)
            line.addWidget(control, 1)
            grid.addLayout(line)

        gpu = label(" / ".join(self.names) or "未识别 NVIDIA 设备", "medium")
        row("本机设备", gpu)
        self.root_button = action("", self.pick)
        self.root_button.setAccessibleName("选择转换器目录")
        row("转换器目录", self.root_button)
        self.py_button = action("", self.pick_python)
        self.py_button.setAccessibleName("选择后台 Python 环境")
        row("后台环境", self.py_button)
        self.modes = Combo()
        self.modes.setAccessibleName("运行方式")
        self.modes.currentIndexChanged.connect(self.explain)
        row("运行方式", self.modes)
        self.profiles = Combo()
        self.profiles.setAccessibleName("神经渲染风格")
        for key, name in nr.PROFILES.items():
            self.profiles.addItem(name, key)
        if old:
            self.profiles.setCurrentIndex(self.profiles.findData(old.profile))
        row("神经风格", self.profiles)
        self.reason = label("")
        self.hint = label("", "hint")
        grid.addWidget(self.reason)
        grid.addWidget(self.hint)
        col.addWidget(panel)
        col.addWidget(
            label(
                "仅选择你信任且有权使用的本地程序。启用后会执行第三方代码。哦~鲸播不附带该工具、修改版模型或 NVIDIA 官方 DLSS 5 视频接口。",
                "hint",
            )
        )
        bottom = QHBoxLayout()
        self.clear_button = action("清除配置", self.reset)
        bottom.addWidget(self.clear_button)
        bottom.addStretch()
        bottom.addWidget(action("取消", self.reject))
        if window.neural:
            bottom.addWidget(action("切回常规", self.regular))
        self.confirm = action("保存并启用", self.activate, "main")
        bottom.addWidget(self.confirm)
        col.addLayout(bottom)
        self.refresh(old.mode if old else None)

    def pick(self):
        directory = QFileDialog.getExistingDirectory(
            self, "选择可信的 v0.1.4 转换器目录", str(self.folder or "")
        )
        if directory:
            try:
                self.folder = nr.local(directory)
                self.python = nr.interpreter(self.folder)
                self.refresh()
            except (OSError, MediaError) as e:
                QMessageBox.warning(self, "无法选择目录", str(e))

    def pick_python(self):
        file, _ = QFileDialog.getOpenFileName(
            self, "选择配套解释器", str(self.folder or ""), "Python (python.exe)"
        )
        if file:
            try:
                self.python = nr.local(file)
                self.refresh("python")
            except (OSError, MediaError) as e:
                QMessageBox.warning(self, "无法选择解释器", str(e))

    def refresh(self, prefer=None):
        for button, value, empty in (
            (self.root_button, self.folder, "选择本地目录…"),
            (self.py_button, self.python, "可选  ·  选择 python.exe…"),
        ):
            button.setText(
                button.fontMetrics().elidedText(str(value), Qt.ElideMiddle, 338)
                if value
                else empty
            )
            button.setToolTip(str(value) if value else empty)
        modes, self.problem = nr.available(self.folder, self.python)
        self.modes.blockSignals(True)
        self.modes.clear()
        for key in modes:
            self.modes.addItem(nr.MODES[key], key)
        if prefer in modes:
            self.modes.setCurrentIndex(modes.index(prefer))
        if not modes:
            self.modes.addItem("暂无可用方式")
        self.modes.setEnabled(len(modes) > 1)
        self.modes.blockSignals(False)
        self.clear_button.setEnabled(nr.CONFIG.is_file())
        self.explain()

    def explain(self, *args):
        issue = nr.gpu_issue(self.names)
        ready = not (self.problem or issue)
        self.reason.setText(
            "可尝试  ·  将在启动时检查接口和依赖" if ready else issue or self.problem
        )
        self.reason.setObjectName("ready" if ready else "warning")
        self.reason.style().unpolish(self.reason)
        self.reason.style().polish(self.reason)
        self.confirm.setEnabled(ready)
        if self.modes.currentData() == "exe":
            hint = "EXE 会打开本机浏览器，独占 7860 端口。请只在哦~鲸播提交和取消任务。"
        elif self.modes.currentData() == "python":
            hint = "独立后台进程。配套 Python 需包含 av、numpy、cv2 等依赖。"
        else:
            hint = (
                self.problem
                if issue and self.folder
                else "常规增强和缓存管理可继续使用。"
            )
        self.hint.setText(hint)

    def activate(self):
        try:
            cfg = nr.Config(
                self.folder,
                self.python,
                self.modes.currentData(),
                self.profiles.currentData(),
            )
            cfg = replace(cfg, stamp=cfg.fingerprint())
            cfg.save()
        except (MediaError, OSError, ValueError) as e:
            QMessageBox.warning(self, "配置未保存", str(e))
            return
        self.selection = cfg
        self.accept()

    def regular(self):
        self.selection = None
        self.accept()

    def reset(self):
        try:
            nr.CONFIG.unlink(missing_ok=True)
        except OSError:
            QMessageBox.warning(self, "未清除", "配置文件正在使用或不可写。")
            return
        self.regular()
