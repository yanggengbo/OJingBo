# SPDX-License-Identifier: MPL-2.0
"""Verify that Windows, Qt and the standalone icon share the same original artwork."""

from pathlib import Path
from struct import unpack_from
import sys

import pefile
from PySide6.QtGui import QImageReader


def verify(app):
    base = Path(__file__).resolve().parents[1]
    raw = (base / "resources/icon.ico").read_bytes()
    assert raw == (app.parent / "_internal/resources/icon.ico").read_bytes()
    _, kind, count = unpack_from("<HHH", raw)
    assert kind == 1
    sizes = []
    images = []
    for i in range(count):
        width, height, _, _, planes, bits, length, off = unpack_from(
            "<BBBBHHII", raw, 6 + i * 16
        )
        assert width == height and bits == 32 and planes == 1
        sizes.append(width or 256)
        images.append(raw[off : off + length])
    assert set([16, 20, 24, 32, 48, 64, 128, 256]).issubset(sizes)
    with pefile.PE(str(app), fast_load=True) as pe:
        pe.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        icons = next(t for t in pe.DIRECTORY_ENTRY_RESOURCE.entries if t.id == 3)
        embedded = []
        for icon in icons.directory.entries:
            entry = icon.directory.entries[0].data.struct
            embedded.append(pe.get_data(entry.OffsetToData, entry.Size))
        assert len(embedded) == count and all(frame in embedded for frame in images)
    reader = QImageReader(str(base / "resources/icon.ico"))
    assert reader.imageCount() == count
    for i, n in enumerate(sizes):
        assert reader.jumpToImage(i)
        img = reader.read()
        assert img.width() == img.height() == n
        assert img.pixelColor(0, 0).alpha() == 0
        assert img.pixelColor(n // 2, n // 2).lightness() > 235
        blue = img.pixelColor(round(n * 0.44), round(n * 0.79))
        assert blue.blue() > blue.red() + 120
    print("Windows icon resources and Qt decoding OK", sizes)


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
