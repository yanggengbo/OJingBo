# SPDX-License-Identifier: MPL-2.0
"""Exact timestamp pairing. Decode from previous keyframe on nonsequential requests."""

from bisect import bisect_right
from collections import OrderedDict
from threading import Condition

import av
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .engine import MediaError


def timeline(path):
    with av.open(str(path), options={"protocol_whitelist": "file"}) as fh:
        pts = sorted(
            round(p.pts * p.time_base * 1000000)
            for p in fh.demux(video=0)
            if p.pts is not None
        )
    if not pts or len(pts) != len(set(pts)):
        raise MediaError("预览的帧时间戳缺失或重复，请更换起点。")
    return pts


def pair_index(raw, output):
    a, b = timeline(raw), timeline(output)
    if len(a) != len(b) or any(
        abs((x - a[0]) - (y - b[0])) > 2000 for x, y in zip(a, b)
    ):
        raise MediaError("预览两侧帧时间不一致，请更换起点。")
    return a, b


class Reader:
    def __init__(self, fh, times):
        self.file = fh
        self.stream = fh.streams.video[0]
        self.stream.thread_count = 3
        self.times = times
        self.i = -1
        self.frames = fh.decode(self.stream)

    def read(self, i):
        if i <= self.i or i > self.i + 36:
            self.file.seek(
                round(self.times[i] / 1000000 / self.stream.time_base),
                stream=self.stream,
                backward=True,
            )
            self.frames = self.file.decode(self.stream)
        for f in self.frames:
            us = round(f.pts * f.time_base * 1000000)
            if us < self.times[i]:
                continue
            if us != self.times[i]:
                break
            self.i = i
            buf = f.reformat(
                format="bgra", src_colorspace="ITU709" if f.colorspace == 1 else None
            )
            plane = buf.planes[0]
            return QImage(
                plane, buf.width, buf.height, plane.line_size, QImage.Format_RGB32
            ).copy()
        raise MediaError("定位该帧失败。")


class PairPlayer(QThread):
    ready = Signal(int, object, object)
    error = Signal(str)

    def __init__(self, raw, output, times, parent):
        super().__init__(parent)
        self.raw, self.output, self.times = raw, output, times
        self.index = 0
        self.target = 0
        self.closed = False
        self.pending = False
        self.guard = Condition()

    def seek(self, seconds):
        return self.request(
            bisect_right(self.times[1], self.times[1][0] + round(seconds * 1000000) + 2)
            - 1
        )

    def request(self, i):
        with self.guard:
            self.target = self.index = max(0, min(i, len(self.times[1]) - 1))
            self.guard.notify_all()
        return (self.times[1][self.index] - self.times[1][0]) / 1000000

    def acknowledge(self):
        with self.guard:
            self.pending = False
            self.guard.notify_all()

    def stop(self):
        with self.guard:
            self.closed = True
            self.guard.notify_all()
        self.wait()

    def run(self):
        try:
            opts = {"protocol_whitelist": "file"}
            with (
                av.open(str(self.raw), options=opts) as a,
                av.open(str(self.output), options=opts) as b,
            ):
                readers = Reader(a, self.times[0]), Reader(b, self.times[1])
                cache = OrderedDict()
                while True:
                    with self.guard:
                        self.guard.wait_for(
                            lambda: (
                                self.closed
                                or (self.target is not None and not self.pending)
                            )
                        )
                        if self.closed:
                            return
                        i = self.target
                        self.target = None
                    if i not in cache:
                        cache[i] = tuple(r.read(i) for r in readers)
                        if len(cache) > 3:
                            cache.popitem(last=False)
                    with self.guard:
                        self.pending = True
                    self.ready.emit(i, *cache[i])
        except Exception as e:
            self.error.emit(str(e))
