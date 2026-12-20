# SPDX-License-Identifier: MPL-2.0
"""Recipe selection and an explicit apply/cancel dialog for the seven independent effects."""

from dataclasses import asdict, replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .looks import GROUPS, PRESETS, STYLES, Look
from .visual import Combo


def row():
    r = QHBoxLayout()
    r.setContentsMargins(0, 0, 0, 0)
    return r


def caption(t):
    x = QLabel(t)
    x.setObjectName("section")
    return x


def bar(name, value, lo=0):
    r = row()
    title = caption(name)
    title.setFixedWidth(76)
    r.addWidget(title)
    b = QSlider(Qt.Horizontal)
    b.setFixedHeight(24)
    b.setAccessibleName(name)
    b.setRange(lo, 100)
    b.setValue(value)
    v = QLabel(str(value))
    v.setFixedWidth(35)
    v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    v.setObjectName("time")
    b.valueChanged.connect(lambda x: v.setText(str(x)))
    r.addWidget(b, 1)
    r.addWidget(v)
    return r, b


HINTS = [
    "调整画面反差和色彩浓度，保留暗部层次。",
    "调整高光和阴影。输出仍为 SDR。",
    "只扩散高于阈值的亮部。扩散范围越大，光晕越宽。",
    "强化细纹和局部层次，自动限制强反差边缘的锐化。",
    "负值偏冷，正值偏暖。50 为中性色调。",
    "叠加细颗粒、暗角和淡化的黑位。",
    "本地 AI 估计相对深度。焦点数值越高，清晰区域越靠近镜头。开启后处理时间会增加。",
]


class Editor(QDialog):
    def __init__(self, look, parent):
        super().__init__(parent)
        from .brand import TITLE

        self.setWindowTitle(f"{TITLE}  ·  高级滤镜")
        self.setMinimumSize(655, 400)
        self.bars = {}
        self.checks = {}
        self.initial = look
        self.nav = QButtonGroup(self)
        self.pages = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        top = row()
        title = QLabel("高级滤镜")
        title.setObjectName("headline")
        top.addWidget(title)
        top.addStretch()
        top.addWidget(caption("独立调节   /   应用后可预览 5 秒"))
        layout.addLayout(top)
        body = row()
        body.setSpacing(24)
        layout.addLayout(body, 1)
        menu = QVBoxLayout()
        body.addLayout(menu)
        body.addWidget(self.pages, 1)
        buttons = []
        for i, (name, k, opts) in enumerate(GROUPS):
            b = QPushButton(name)
            b.setAccessibleName(name)
            b.setFixedWidth(157)
            b.setCheckable(True)
            b.setObjectName("nav")
            self.nav.addButton(b, i)
            buttons.append(b)
            menu.addWidget(b)
            page = QWidget()
            col = QVBoxLayout(page)
            col.setSpacing(14)
            self.pages.addWidget(page)
            enabled = QCheckBox("启用" + name)
            self.checks[k] = enabled
            col.addWidget(enabled)
            desc = caption(HINTS[i])
            desc.setWordWrap(True)
            col.addWidget(desc)
            controls = QWidget()
            items = QVBoxLayout(controls)
            items.setContentsMargins(0, 8, 0, 0)
            items.setSpacing(20)
            for key, label, default in (
                (k, "冷暖" if k == "temp" else "强度", 30),
                *opts,
            ):
                x, slider = bar(
                    label,
                    getattr(look, key) if key != k else getattr(look, key) or default,
                    -100 if key == "temp" else 0,
                )
                self.bars[key] = slider
                items.addLayout(x)

            def marker(checked, button=b, label=name):
                button.setText(("●   " if checked else "○   ") + label)

            marker(getattr(look, k) != 0)
            enabled.toggled.connect(marker)
            enabled.toggled.connect(controls.setEnabled)
            enabled.setChecked(getattr(look, k) != 0)
            controls.setEnabled(enabled.isChecked())
            col.addWidget(controls)
            col.addStretch()
        self.nav.idClicked.connect(self.pages.setCurrentIndex)
        buttons[0].setChecked(True)
        actions = row()
        actions.addWidget(
            self.action(
                "全部关闭", lambda: [b.setChecked(False) for b in self.checks.values()]
            )
        )
        actions.addWidget(self.action("恢复默认", self.reset))
        actions.addStretch()
        actions.addWidget(self.action("取消", self.reject))
        actions.addWidget(self.action("应用滤镜", self.accept, "main"))
        layout.addLayout(actions)

    def action(self, label, fn, name=""):
        b = QPushButton(label)
        b.setObjectName(name)
        b.clicked.connect(fn)
        return b

    def reset(self):
        for k, v in asdict(Look()).items():
            if k in self.checks:
                self.checks[k].setChecked(bool(v))
            if k in self.bars:
                self.bars[k].setValue((v or 30) if k in self.checks else v)

    def result_look(self):
        values = {k: s.value() for k, s in self.bars.items()}
        for k, c in self.checks.items():
            if not c.isChecked():
                values[k] = 0
        return replace(self.initial, **values)


class Creative(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.look = Look()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)
        head = row()
        head.addWidget(caption("渲染风格"))
        self.styles = Combo()
        self.styles.addItems(STYLES)
        self.styles.setCurrentIndex(1)
        self.styles.setAccessibleName("渲染风格")
        self.styles.currentIndexChanged.connect(self.adjust)
        head.itemAt(0).widget().setFixedWidth(78)
        head.addWidget(self.styles, 1)
        col.addLayout(head)
        line, self.power = bar("增强强度", self.look.power)
        self.power.valueChanged.connect(self.adjust)
        col.addLayout(line)
        filters = row()
        self.presets = Combo()
        self.presets.addItems([*PRESETS, "自定义"])
        self.presets.model().item(len(PRESETS)).setEnabled(False)
        self.presets.setAccessibleName("滤镜预设")
        self.presets.currentTextChanged.connect(self.preset)
        filters.addWidget(self.presets, 1)
        self.advanced = QPushButton("  高级滤镜")
        self.advanced.clicked.connect(self.edit)
        filters.addWidget(self.advanced)
        col.addLayout(filters)

    def restore(self, look, preset):
        for control in (self.styles, self.presets):
            control.blockSignals(True)
        self.look = look
        self.styles.setCurrentIndex(look.style)
        self.presets.setCurrentIndex(preset)
        self.blockSignals(True)
        self.power.setValue(look.power)
        self.blockSignals(False)
        for control in (self.styles, self.presets):
            control.blockSignals(False)

    def adjust(self, *_):
        self.look = replace(
            self.look, style=self.styles.currentIndex(), power=self.power.value()
        )
        self.changed.emit()

    def preset(self, name):
        if name in PRESETS:
            self.look = Look.preset(name, self.look.style, self.look.power)
            self.changed.emit()

    def edit(self):
        edit = Editor(self.look, self)
        if edit.exec() and edit.result_look() != self.look:
            self.look = edit.result_look()
            self.presets.setCurrentIndex(len(PRESETS))
            self.changed.emit()
        edit.deleteLater()
