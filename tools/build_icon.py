# SPDX-License-Identifier: MPL-2.0
"""Compile the two original SVG marks into Qt and Windows application assets."""

from pathlib import Path
from struct import pack, unpack_from

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

RES = Path(__file__).resolve().parents[1] / "resources"
SIZES = (16, 20, 24, 28, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256)


def render(size):
    svg = QSvgRenderer(str(RES / ("icon-small.svg" if size <= 32 else "icon.svg")))
    if not svg.isValid():
        raise ValueError("Invalid application icon SVG")
    scale = 8 if size <= 128 else 4
    canvas = QImage(size * scale, size * scale, QImage.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.transparent)
    with QPainter(canvas) as painter:
        svg.render(painter)
    return canvas.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def encode(img, fmt):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not img.save(buf, fmt):
        raise RuntimeError(f"Cannot encode {fmt}")
    return bytes(buf.data())


def build():
    # Use Qt's native DIB/AND mask encoder below 256, a PNG at 256.
    # The directory offsets refer to the full multi-resolution ICO.
    directory = pack("<HHH", 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    payloads = []
    for n in SIZES:
        if n == 256:
            frame = encode(render(n), "PNG")
        else:
            single = encode(render(n), "ICO")
            length, start = unpack_from("<II", single, 14)
            frame = single[start : start + length]
        directory += pack(
            "<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(frame), offset
        )
        payloads.append(frame)
        offset += len(frame)
    (RES / "icon.ico").write_bytes(directory + b"".join(payloads))
    (RES / "icon.png").write_bytes(encode(render(1024), "PNG"))


if __name__ == "__main__":
    build()
