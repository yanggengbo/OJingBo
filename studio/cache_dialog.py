# SPDX-License-Identifier: MPL-2.0
"""Manual, category-based cache management for the desktop app."""

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from . import cache_store as cache
from .tasks import Worker
from .theme import colors
from .visual import icon

GROUPS = {
    "preview": ("当前预览", "清理后返回原片，保留预览起点和画质设置。", "#ffbd80"),
    "orphan": (
        "中断任务的临时文件",
        "仅检查哦~鲸播临时目录和当前保存位置，跳过运行中的进程。",
        "#a69dfa",
    ),
    "sample": (
        "开发测试视频",
        "早期试片和中间蒙版。已交付的对比样片会保留。",
        "#70b8ff",
    ),
    "build": ("开发构建缓存", "旧测试版本、模型副本、构建文件和测试日志。", "#61dfc1"),
}


def text_label(s, style=""):
    label = QLabel(s)
    label.setTextFormat(Qt.PlainText)
    label.setObjectName(style)
    return label


def action(text, slot, role=""):
    button = QPushButton(text)
    button.setObjectName(role)
    button.setCursor(Qt.PointingHandCursor)
    button.setAutoDefault(False)
    button.clicked.connect(slot)
    return button


class Category(QCheckBox):
    """High contrast check mark for both light and dark Windows themes."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = (self.height() - 16) // 2
        on = self.isChecked()
        p.setPen(QPen(QColor(colors(self)["blue" if on else "idle"]), 1))
        p.setBrush(QColor(colors(self)["blue" if on else "panel"]))
        p.drawRoundedRect(QRectF(0.5, y + 0.5, 15, 15), 3, 3)
        if on:
            p.setPen(QPen(QColor("#ffffff"), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(4, y + 8, 7, y + 11)
            p.drawLine(7, y + 11, 12, y + 5)
        p.end()


class Meter(QFrame):
    def __init__(self):
        super().__init__()
        self.sizes = {}
        self.setFixedHeight(9)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 4, 4)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(colors(self)["track"]))
        total = sum(self.sizes.values())
        offset = 0
        for key, n in self.sizes.items():
            if n:
                width = self.width() * n / total
                p.fillRect(
                    QRectF(offset, 0, width, self.height()), QColor(GROUPS[key][2])
                )
                offset += width
        p.end()


class CacheDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setProperty("night", window.property("night"))
        self.host = window
        self.setWindowTitle("哦~鲸播设置")
        self.setMinimumWidth(632)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.boxes = {}
        self.counts = {}
        self.items = ()
        self.worker = None
        self.initialized = False
        self.scope = None
        shell = QVBoxLayout(self)
        shell.setContentsMargins(24, 20, 24, 22)
        shell.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(text_label("缓存管理", "brand"))
        head.addStretch()
        head.addWidget(action("实验引擎", window.experiment, "ghost"))
        self.refresh_btn = action("重新扫描", self.refresh, "ghost")
        head.addWidget(self.refresh_btn)
        shell.addLayout(head)
        panel = QFrame()
        panel.setObjectName("cachePanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(11)
        summary = QHBoxLayout()
        summary.addWidget(text_label("可清理", "section"))
        self.total = text_label("正在扫描…", "cacheTotal")
        summary.addWidget(self.total)
        summary.addStretch()
        self.details = action("查看文件明细", self.show_details, "ghost")
        summary.addWidget(self.details)
        layout.addLayout(summary)
        self.meter = Meter()
        layout.addWidget(self.meter)
        self.project = cache.project_root()
        for key, (name, hint, color) in GROUPS.items():
            if key in ("build", "sample") and self.project is None:
                continue
            r = QHBoxLayout()
            dot = text_label("●")
            dot.setStyleSheet(f"color:{color};font-size:11px;")
            r.addWidget(dot)
            col = QVBoxLayout()
            col.setSpacing(3)
            box = Category(name)
            box.setObjectName("cacheChoice")
            box.setCursor(Qt.PointingHandCursor)
            box.toggled.connect(self.selection_changed)
            self.boxes[key] = box
            col.addWidget(box)
            detail = text_label(hint, "hint")
            detail.setContentsMargins(25, 0, 0, 0)
            col.addWidget(detail)
            r.addLayout(col, 1)
            self.counts[key] = text_label("", "cacheCount")
            r.addWidget(self.counts[key])
            layout.addLayout(r)
        shell.addWidget(panel)
        note = QHBoxLayout()
        shield = QLabel()
        shield.setProperty("symbol", "shield")
        shield.setPixmap(icon("shield", colors(self)["accent"], 16).pixmap(16, 16))
        note.addWidget(shield)
        note.addWidget(
            text_label("保留原视频、正式成片、当前程序和在用的 AI 模型。", "muted"), 1
        )
        shell.addLayout(note)
        self.feedback = text_label("", "value")
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        shell.addWidget(self.feedback)
        footer = QHBoxLayout()
        self.summary = text_label("", "section")
        footer.addWidget(self.summary, 1)
        self.close_btn = action("关闭", self.reject)
        footer.addWidget(self.close_btn)
        self.clear_btn = action("清理所选", self.confirm, "main")
        self.clear_btn.setMinimumWidth(108)
        footer.addWidget(self.clear_btn)
        shell.addLayout(footer)
        self.refresh()

    def selection(self):
        return tuple(i for i in self.items if self.boxes[i.group].isChecked())

    def selection_changed(self, *args):
        sel = self.selection()
        size = cache.human_size(sum(e.size for e in sel))
        self.summary.setText(
            f"已选 {len(sel)} 项    ·    {size}" if self.items else "暂无可清理的缓存"
        )
        self.clear_btn.setEnabled(bool(sel) and not self.worker)

    def run(self, fn, done):
        if self.worker:
            return
        for b in [
            self.clear_btn,
            self.close_btn,
            self.details,
            self.refresh_btn,
            *self.boxes.values(),
        ]:
            b.setEnabled(False)
        self.worker = Worker(fn, self)
        self.worker.finished.connect(lambda: self.finished_work(done))
        self.worker.start()

    def finished_work(self, done):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        self.close_btn.setEnabled(True)
        self.refresh_btn.setEnabled(True)
        if worker.error:
            self.show_result("操作未完成，请重新扫描。" + worker.error)
            self.total.setText("无法统计")
            self.summary.setText("")
            return
        done(worker.result)

    def show_result(self, message):
        self.feedback.setText(message)
        self.feedback.setVisible(bool(message))

    def refresh(self, *args, message=""):
        if self.worker:
            return
        host = self.host
        self.scope = cache.Selection(
            Path(host.cache.name),
            tuple(p for p in (host.raw_preview, host.temp_preview) if p),
            host.output_folder or (host.media.path.parent if host.media else None),
            (host.media.path if host.media else None, host.last_output),
            self.project,
        )
        self.show_result(message)
        self.total.setText("正在扫描…")
        self.summary.setText("正在核对文件")
        scope = self.scope
        self.run(lambda: cache.collect(scope), self.loaded)

    def loaded(self, snapshot):
        initial = not self.initialized
        self.initialized = True
        self.items = snapshot.items
        self.total.setText(cache.human_size(sum(i.size for i in self.items)))
        self.details.setEnabled(bool(self.items))
        for key, box in self.boxes.items():
            entries = [i for i in self.items if i.group == key]
            size = sum(i.size for i in entries)
            self.meter.sizes[key] = size
            box.setEnabled(bool(entries))
            if initial or not entries:
                box.setChecked(bool(entries) and key != "preview")
            self.counts[key].setText(
                f"{len(entries)} 项    {cache.human_size(size)}"
                if entries
                else "无缓存"
            )
        self.meter.update()
        self.selection_changed()
        if snapshot.warnings:
            self.show_result(
                "  ".join(filter(None, (self.feedback.text(), *snapshot.warnings)))
            )

    def show_details(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("缓存文件明细")
        dialog.resize(840, 480)
        col = QVBoxLayout(dialog)
        col.addWidget(
            text_label(
                "列出全部可识别文件，按大小排列。将鼠标停在路径上可查看全名。", "muted"
            )
        )
        tree = QTreeWidget()
        tree.setRootIsDecorated(False)
        tree.setHeaderLabels(["类别", "大小", "完整路径"])
        tree.setTextElideMode(Qt.ElideMiddle)
        tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        for i in sorted(self.items, key=lambda e: -e.size):
            node = QTreeWidgetItem(
                [GROUPS[i.group][0], cache.human_size(i.size), str(i.path)]
            )
            node.setToolTip(2, str(i.path))
            tree.addTopLevelItem(node)
        col.addWidget(tree)
        col.addWidget(action("返回", dialog.accept), alignment=Qt.AlignRight)
        dialog.exec()
        dialog.deleteLater()

    def confirm(self):
        chosen = self.selection()
        if not chosen or self.worker or self.host.renderer.job is not None:
            return
        groups = {i.group for i in chosen}
        box = QMessageBox(self)
        box.setWindowTitle("确认清理")
        box.setTextFormat(Qt.PlainText)
        box.setText(
            f"永久删除 {len(chosen)} 个缓存文件，共 {cache.human_size(sum(i.size for i in chosen))}？"
        )
        lines = [GROUPS[k][0] for k in GROUPS if k in groups]
        explanation = (
            "、".join(lines) + "。\n文件不会进入回收站。已变化或被占用的文件将跳过。"
        )
        if "preview" in groups:
            explanation += "\n将关闭当前预览，回到原片的预览起点。"
        box.setInformativeText(explanation)
        yes = box.addButton("确认清理", QMessageBox.DestructiveRole)
        cancel = box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() != yes or self.host.renderer.job is not None:
            return
        scope = self.scope
        if "preview" in groups:
            self.host.release_preview()
        self.show_result("正在清理所选缓存…")
        self.run(lambda: cache.clean(scope, chosen), self.cleaned)

    def cleaned(self, result):
        msg = f"已清理 {result.count} 项，共 {cache.human_size(result.size)}。"
        if result.skipped:
            msg += f"有 {result.skipped} 项已变化或无法删除，已跳过。"
        self.host.update_path()
        self.refresh(message=msg)

    def reject(self):
        if not self.worker:
            super().reject()

    def closeEvent(self, event):
        if self.worker:
            event.ignore()
        else:
            super().closeEvent(event)
