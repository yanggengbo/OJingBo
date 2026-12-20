# SPDX-License-Identifier: MPL-2.0
"""Window frame and compact controls for the two ocean themes."""

import ctypes
import os
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QPushButton

from .theme import colors
from .visual import icon


def face(size, bold=False):
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(size)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return font


def draw_symbol(painter, name, color, x, y, n):
    icon(name, color, n).paint(painter, int(x), int(y), n, n)


class TitleBar(QFrame):
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            handle = self.window().windowHandle()
            if handle:
                handle.startSystemMove()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().maximize_or_restore()


class DesktopFrame:
    """Let Windows handle edge dragging, including high-DPI and secondary displays."""

    def nativeEvent(self, event_type, message):
        if os.name == "nt" and event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if (
                msg.message == 0x84
                and not self.isMaximized()
                and not self.isFullScreen()
            ):
                rect = wintypes.RECT()
                if ctypes.windll.user32.GetWindowRect(
                    wintypes.HWND(msg.hWnd), ctypes.byref(rect)
                ):
                    x = ctypes.c_short(msg.lParam).value
                    y = ctypes.c_short(msg.lParam >> 16).value
                    margin = round(6 * self.devicePixelRatioF())
                    col = (
                        0
                        if x < rect.left + margin
                        else 2
                        if x >= rect.right - margin
                        else 1
                    )
                    row = (
                        0
                        if y < rect.top + margin
                        else 2
                        if y >= rect.bottom - margin
                        else 1
                    )
                    # WM_NCHITTEST: top-left through bottom-right sizing hit codes.
                    hit = ((13, 12, 14), (10, 0, 11), (16, 15, 17))[row][col]
                    if hit:
                        return True, hit
        return super().nativeEvent(event_type, message)

    def maximize_or_restore(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self, "max_button"):
            self.max_button.setProperty(
                "key", "restore" if self.isMaximized() else "max"
            )
            self.max_button.setToolTip("还原" if self.isMaximized() else "最大化")
            self.max_button.setIcon(
                icon(self.max_button.property("key"), colors(self)["ink"])
            )


class EnhanceSwitch(QPushButton):
    def __init__(self):
        super().__init__("画质增强")
        self.setAccessibleName(self.text())
        self.setObjectName("toggle")
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(36)
        self.setToolTip("开启后优先使用 NVIDIA VSR，关闭后使用 Anime4K。")

    def paintEvent(self, event):
        c = colors(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        draw_symbol(p, "spark", c["accent"], 0, 6, 24)
        p.setPen(QColor(c["ink"]))
        p.setFont(face(18, True))
        p.drawText(33, 24, self.text())
        active = self.isChecked()
        x = self.width() - 48
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["blue" if active else "idle"]))
        p.drawRoundedRect(QRectF(x, 6, 46, 24), 12, 12)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(x + (34 if active else 12), 18), 9, 9)
        if self.hasFocus() or self.underMouse():
            p.setPen(QPen(QColor(c["ring"]), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(x - 2, 4, 50, 28), 14, 14)
        p.end()


class ModeButton(QPushButton):
    def __init__(self, uhd):
        super().__init__()
        self.uhd = uhd
        self.detail = "3840 × 2160" if uhd else "保留原视频尺寸"
        self.name = "4K 超分" if uhd else "原分辨率"
        self.setAccessibleName(self.name)
        self.setObjectName("mode")
        self.setCheckable(True)
        self.setFixedHeight(72)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        c = colors(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        sel = self.isChecked()
        active = self.isEnabled() and (self.underMouse() or self.hasFocus())
        p.setPen(
            QPen(
                QColor(c["accent" if sel else "ring" if active else "border"]),
                1.4 if sel else 1,
            )
        )
        p.setBrush(QColor(c["select" if sel else "hover" if active else "field"]))
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 10, 10)
        p.setPen(QColor(c["ink" if self.isEnabled() or sel else "muted"]))
        p.setFont(face(16, True))
        p.drawText(13, 30, self.name)
        p.setFont(face(13))
        p.setPen(QColor(c["muted"]))
        p.drawText(13, 54, self.detail)
        x = self.width() - 21
        p.setPen(QPen(QColor(c["blue" if sel else "idle"]), 1.3))
        p.setBrush(QColor(c["blue"]) if sel else Qt.NoBrush)
        p.drawEllipse(QPointF(x, 23), 8, 8)
        if sel:
            draw_symbol(p, "check", "#ffffff", x - 7, 16, 14)
        p.end()


class ExperimentButton(QPushButton):
    def __init__(self, slot):
        super().__init__("第三方神经渲染")
        self.setObjectName("experiment")
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(slot)

    def paintEvent(self, event):
        c = colors(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if self.isEnabled() and (self.hasFocus() or self.underMouse()):
            p.setBrush(QColor(c["hover"]))
            p.drawRoundedRect(self.rect(), 7, 7)
        draw_symbol(p, "neural", c["accent"], 1, 9, 22)
        p.setFont(face(14))
        p.setPen(QColor(c["ink"]))
        p.drawText(33, 25, self.text())
        x = p.fontMetrics().horizontalAdvance(self.text()) + 42
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["select"]))
        r = QRectF(x, 10, 42, 20)
        p.drawRoundedRect(r, 10, 10)
        p.setFont(face(12, True))
        p.setPen(QColor(c["accent"]))
        p.drawText(r, Qt.AlignCenter, "实验")
        draw_symbol(p, "chevron", c["sub"], self.width() - 24, 11, 17)
        p.end()
