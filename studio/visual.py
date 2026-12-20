# SPDX-License-Identifier: MPL-2.0
"""Small vector assets, a painted welcome scene, and GPU-independent video presentation."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QComboBox, QPushButton, QSlider, QWidget

from .engine import RES
from .theme import colors

INK = "#142342"
PATHS = {
    "screen": "M4 4H20Q22 4 22 6V16Q22 18 20 18H4Q2 18 2 16V6Q2 4 4 4ZM12 18V21M8 21H16",
    "sun": "M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M20 4l-1.5 1.5m-13 13L4 20M7 12a5 5 0 1 1 10 0 5 5 0 1 1-10 0",
    "moon": "M21.5 13A9.6 9.6 0 1 1 11 2.5 8 8 0 0 0 21.5 13Z",
    "spark": "M14 2Q15 10 23 11Q15 12 14 20Q13 12 5 11Q13 10 14 2ZM5 14Q6 17 9 18Q6 19 5 22Q4 19 1 18Q4 17 5 14Z",
    "output": "M4 3H20Q22 3 22 5V15Q22 17 20 17H4Q2 17 2 15V5Q2 3 4 3ZM12 17V21M7 21H17M10 7L15 10L10 13Z",
    "neural": "M9 6a3 3 0 1 1 6 0 3 3 0 1 1-6 0M1 18a3 3 0 1 1 6 0 3 3 0 1 1-6 0M17 18a3 3 0 1 1 6 0 3 3 0 1 1-6 0M6 15L10 9M14 9L18 15M7 18H17",
    "chevron": "M9 5l7 7-7 7",
    "down": "M6 9l6 6 6-6",
    "triangle": "M6 3.5 20 12 6 20.5Z",
    "min": "M5 12h14",
    "max": "M5 5h14v14H5Z",
    "restore": "M8 8V4H20V16H16M4 8H16V20H4Z",
    "gear": "M9 4l1-2h4l1 2 2 1 2 0 2 4-2 2v2l2 2-2 4-2 0-2 1-1 2h-4l-1-2-2-1-2 0-2-4 2-2v-2L3 9l2-4 2 0ZM8.5 12a3.5 3.5 0 1 1 7 0 3.5 3.5 0 1 1-7 0",
    "settings": "M4 6h7m4 0h5M4 12h2m4 0h10M4 18h9m4 0h3 M11 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M6 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M13 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "add": "M12 4v16M4 12h16",
    "file": "M3 6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z M3 10h18",
    "open": "M4 5h6l2 2h7a2 2 0 0 1 2 2v10H3V5Z M9 13h6M12 10v6",
    "film": "M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4",
    "play": "M7 4.5 19 12 7 19.5Z",
    "pause": "M8 5v14 M16 5v14",
    "volume": "M3 9h4l5-4v14l-5-4H3Z M16 9a4 4 0 0 1 0 6M18.5 6a8 8 0 0 1 0 12",
    "mute": "M3 9h4l5-4v14l-5-4H3Z M16 9l6 6M22 9l-6 6",
    "full": "M4 10V4h6M14 4h6v6M20 14v6h-6M10 20H4v-6",
    "fit": "M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5",
    "compare": "M12 2v20 M9 5H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h5 M15 5h5a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-5",
    "export": "M12 15V3M7 8l5-5 5 5M4 14v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5",
    "chip": "M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3",
    "shield": "M12 3l8 3v6c0 5-5 8-8 9-3-1-8-4-8-9V6Z M8.5 12l2.5 2.5 4.5-5",
    "back": "M10 6l-6 6 6 6M4 12h16",
    "check": "M4 12l5 5L20 6",
    "stop": "M5 5l14 14M19 5 5 19",
    "info": "M12 11v5M12 7v.4M12 3a9 9 0 1 1-.001 0",
    "arrow": "M5 12h14M14 7l5 5-5 5",
}


def icon(key, color="#dbe6ed", size=20):
    fill = color if key == "play" else "none"
    stroke = 3 if key == "pause" else 1.75
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path fill="{fill}" d="{PATHS[key]}" stroke="{color}" stroke-width="{stroke}" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def app_icon():
    """Use the same hand-tuned small sizes as the Windows executable."""
    return QIcon(str(RES / "icon.ico"))


class Combo(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        icon("down", colors(self)["sub"], 16).paint(
            p, self.width() - 28, (self.height() - 16) // 2, 16, 16
        )
        p.end()


class Slider(QSlider):
    jumped = Signal(int)

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("timeline")
        self.setRange(0, 10000)
        self.setFixedHeight(22)

    def pick(self, e):
        self.setValue(
            round((e.position().x() - 6) / max(1, self.width() - 12) * self.maximum())
        )

    def mousePressEvent(self, e):
        self.setSliderDown(True)
        self.pick(e)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.pick(e)

    def mouseReleaseEvent(self, e):
        self.pick(e)
        self.setSliderDown(False)
        self.jumped.emit(self.value())

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        self.jumped.emit(self.value())


class View(QWidget):
    opened = Signal()
    toggle = Signal()
    expand = Signal()

    def __init__(self):
        super().__init__()
        self.img = QImage()
        self.raw = QImage()
        self.native = False
        self.pan = QPointF()
        self.pan_at = None
        self.viewport = QRectF()
        self.bg = None
        self.empty = True
        self.compare = False
        self.divider = 0.5
        self.dragging = False
        self.dest = QRectF()
        self.setMinimumSize(360, 235)
        self.importer = QPushButton("  选择视频", self)
        self.importer.setObjectName("main")
        self.importer.setCursor(Qt.PointingHandCursor)
        self.importer.setFixedSize(146, 42)
        self.importer.setIcon(icon("add", "#FFFFFF"))
        self.importer.clicked.connect(self.opened)
        self.setMouseTracking(True)

    def reset(self, empty, compare=False):
        self.raw = QImage()
        self.pan = QPointF()
        self.pan_at = None
        self.empty, self.compare = empty, compare
        self.img = QImage()
        self.divider = 0.5
        self.importer.setVisible(empty)
        self.update()

    def set_native(self, checked):
        self.native = checked
        self.update()

    def show_frame(self, frame):
        if frame.isValid() and not self.empty:
            self.img = frame.toImage()
            self.update()

    def set_scene(self, dark):
        self.night = dark
        self.bg = QPixmap(str(RES / ("whale-dark.png" if dark else "whale-light.png")))
        self.update()

    def resizeEvent(self, e):
        w, h = self.width(), self.height()
        scale = min(1.18, max(0.6, min(w / 1000, h / 590)))
        self.importer.setFixedSize(
            max(124, round(224 * scale)), max(40, round(54 * scale))
        )
        self.importer.setStyleSheet(
            f"font-size:{max(14, round(19 * scale))}px;border-radius:10px;"
        )
        self.importer.move(round(w * 0.068), round(h * 0.51))

    def welcome(self, p, w, h):
        if self.bg is None:
            self.set_scene(False)
        # Allow modest cropping at the top and bottom, keeping text clear of the whale.
        art_h = max(h, min(w * 0.6, h * 1.21))
        art_w = max(w, min(art_h * 1.6667, w * 1.10))
        scene = QRectF((w - art_w) * 0.5, (h - art_h) * 0.42, art_w, art_h)
        p.drawPixmap(scene, self.bg, QRectF(self.bg.rect()))
        left = w * 0.068
        px = int(min(49, w * 0.039, h * 0.073))
        heading = QFont("Microsoft YaHei UI")
        heading.setPixelSize(max(14, px))
        heading.setWeight(QFont.Bold)
        p.setFont(heading)
        p.setPen(QColor("#F6FAFF" if self.night else "#172E59"))
        p.drawText(
            QRectF(left, h * 0.330, w * 0.43, px * 1.45),
            Qt.AlignLeft | Qt.AlignVCenter,
            "拖入视频，开始修复",
        )
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(max(10, round(px * 0.49)))
        p.setFont(font)
        p.setPen(QColor("#B4D9FF" if self.night else "#405878"))
        subtitle = "支持 MP4、MOV、MKV、WEBM" if w >= 515 else "MP4 / MOV / MKV / WEBM"
        p.drawText(
            QRectF(left, h * 0.421, w * 0.48, max(16, px * 0.94)),
            Qt.AlignLeft | Qt.AlignVCenter,
            subtitle,
        )

    def paintEvent(self, e):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        rect = QRectF(0, 0, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        p.setClipPath(path)
        p.fillRect(rect, QColor("#090c11"))
        if self.empty:
            self.welcome(p, w, h)
        elif not self.img.isNull():
            iw, ih = self.img.width(), self.img.height()
            ratio = self.devicePixelRatioF()
            scale = 1 / ratio if self.native else min(w / iw, h / ih)
            dw, dh = iw * scale, ih * scale
            dx, dy = max(0, (dw - w) / 2), max(0, (dh - h) / 2)
            self.pan = QPointF(
                max(-dx, min(dx, self.pan.x())), max(-dy, min(dy, self.pan.y()))
            )
            x0, y0 = (w - dw) / 2, (h - dh) / 2
            if self.native:
                x0 = round((x0 + self.pan.x()) * ratio) / ratio
                y0 = round((y0 + self.pan.y()) * ratio) / ratio
                p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            box = self.dest = QRectF(x0, y0, dw, dh)
            visible = self.viewport = box.intersected(rect)
            p.drawImage(box, self.raw if self.compare else self.img)
            if self.compare:
                x = visible.x() + self.divider * visible.width()
                p.save()
                p.setClipRect(
                    QRectF(x, visible.top(), visible.right() - x, visible.height()),
                    Qt.IntersectClip,
                )
                p.drawImage(box, self.img)
                box = visible
                p.restore()
                p.setPen(QPen(QColor("#ffffff"), 2))
                p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(QPointF(x, h / 2), 14, 14)
                p.setPen(QColor(INK))
                p.setFont(QFont("Segoe UI", 12, QFont.Bold))
                p.drawText(QRectF(x - 15, h / 2 - 15, 30, 30), Qt.AlignCenter, "‹ ›")
                for left, label in [
                    (box.x() + 12, "原片"),
                    (box.right() - 76, "增强后"),
                ]:
                    area = QRectF(left, box.y() + 11, 64, 26)
                    p.setBrush(QColor(8, 16, 22, 200))
                    p.setPen(Qt.NoPen)
                    p.drawRoundedRect(area, 6, 6)
                    p.setPen(QColor("white"))
                    p.setFont(QFont("Microsoft YaHei UI", 9))
                    p.drawText(area, Qt.AlignCenter, label)
        else:
            p.setPen(QColor("#a2b3c3"))
            p.drawText(rect, Qt.AlignCenter, "正在读取画面…")
        p.end()

    def near_line(self, e):
        return (
            self.compare
            and abs(
                e.position().x()
                - self.viewport.x()
                - self.divider * self.viewport.width()
            )
            < 18
        )

    def mousePressEvent(self, e):
        if self.native and not self.empty and not self.near_line(e):
            self.pan_at = e.position()
        elif self.compare:
            self.dragging = True
            self.mouseMoveEvent(e)
        elif not self.empty:
            self.toggle.emit()

    def mouseReleaseEvent(self, e):
        self.pan_at = None
        self.dragging = False

    def mouseMoveEvent(self, e):
        if self.pan_at is not None:
            self.pan += e.position() - self.pan_at
            self.pan_at = e.position()
            self.update()
        if self.dragging:
            self.divider = max(
                0.01,
                min(
                    0.99,
                    (e.position().x() - self.viewport.x())
                    / max(1, self.viewport.width()),
                ),
            )
            self.update()
        if self.near_line(e) or (self.compare and not self.native):
            self.setCursor(Qt.SplitHCursor)
        elif self.native:
            self.setCursor(
                Qt.ClosedHandCursor if self.pan_at is not None else Qt.OpenHandCursor
            )
        else:
            self.unsetCursor()

    def mouseDoubleClickEvent(self, e):
        if self.empty:
            self.opened.emit()
        else:
            self.expand.emit()
