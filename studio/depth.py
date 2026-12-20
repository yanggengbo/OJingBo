# SPDX-License-Identifier: MPL-2.0
"""Offline relative depth. A separate process owns DirectML and terminates before VSR."""

import hashlib
import sys
from fractions import Fraction

import av
import cv2
import numpy as np
import onnxruntime as ort

from .engine import RES, LOCAL

MODEL = RES / "depth" / "small.onnx"
DIGEST = "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c"


def session():
    with MODEL.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != DIGEST:
            raise RuntimeError("Depth model integrity check failed")
    opt = ort.SessionOptions()
    opt.enable_mem_pattern = False
    opt.intra_op_num_threads = 4
    opt.log_severity_level = 3
    ort.disable_telemetry_events()
    providers = ["DmlExecutionProvider", "CPUExecutionProvider"]
    return ort.InferenceSession(str(MODEL), opt, providers=providers)


class Stabilizer:
    """Reproject the last estimate. A cut or disocclusion rejects previous pixels."""

    def __init__(self, guard, focus):
        self.gray = None
        self.guard = guard / 100
        self.focus = focus / 100
        self.flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)

    def update(self, rgb, depth):
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        low, high = np.percentile(depth, (3, 97))
        z = np.clip((depth - low) / max(0.001, high - low), 0, 1).astype(np.float32)
        if self.gray is not None and np.mean(cv2.absdiff(gray, self.gray)) < 32:
            flow = self.flow.calc(gray, self.gray, None)
            xy = self.grid + flow
            prev = cv2.remap(self.z, xy, None, cv2.INTER_LINEAR)
            diff = cv2.absdiff(gray, cv2.remap(self.gray, xy, None, cv2.INTER_LINEAR))
            trust = (
                0.78
                * np.clip(1.0 - diff.astype("f") / 40, 0, 1)
                * np.clip(1.0 - np.abs(z - prev) * 3, 0, 1)
            )
            z += (prev - z) * trust
        else:
            self.grid = np.indices(z.shape, dtype="f")[::-1].transpose(1, 2, 0).copy()
        self.z, self.gray = z, gray
        # Relative inverse depth increases towards the camera. Feather behind silhouettes.
        focus = 0.21 + 0.48 * self.focus
        near = cv2.dilate(z, np.ones((5, 5), np.uint8))
        bg = np.clip((focus + 0.14 - (z + (near - z) * self.guard)) / 0.31, 0, 1)
        edge = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        bg *= 1.0 - self.guard * 0.42 * np.clip(edge.astype("f") / 90, 0, 1)
        return (cv2.GaussianBlur(bg * bg * (3.0 - 2.0 * bg), (7, 7), 1.2) * 255).astype(
            np.uint8
        )


def run(args):
    src, target, start, duration, guard, focus, angle, track = args
    start, duration = float(start), float(duration)
    model = session()
    print("depth-provider=" + model.get_providers()[0], file=sys.stderr, flush=True)
    key = model.get_inputs()[0].name
    st = Stabilizer(float(guard), float(focus))
    cv2.setNumThreads(3)
    with (
        av.open(
            src, options={"protocol_whitelist": "file", "format_whitelist": LOCAL[3]}
        ) as reader,
        av.open(target, "w", format="nut") as out,
    ):
        v = reader.streams[int(track)]
        v.thread_count = 4
        w, h = v.width, v.height
        long = max(w, h)
        w, h = [max(112, round(d * 37 / long) * 14) for d in (w, h)]
        turn = int(angle) // 90
        stream = out.add_stream("ffv1", rate=v.average_rate or 30)
        stream.width, stream.height = (h, w) if turn % 2 else (w, h)
        stream.pix_fmt = "gray"
        stream.time_base = stream.codec_context.time_base = Fraction(1, 1000000)
        origin = v.start_time or 0
        seek = max(0, start - 0.8)
        if seek:
            reader.seek(origin + int(seek / v.time_base), stream=v)
        mean = np.array([0.485, 0.456, 0.406], dtype="f")
        std = np.array([0.229, 0.224, 0.225], dtype="f")
        first = None
        for frame in reader.decode(v):
            pts = float((frame.pts - origin) * v.time_base)
            if pts + 1e-6 < seek:
                continue
            if pts >= start + duration - 1e-6:
                break
            rgb = frame.reformat(width=w, height=h, format="rgb24").to_ndarray()
            if turn:
                rgb = np.ascontiguousarray(np.rot90(rgb, turn))
            x = (rgb.astype("f") / 255 - mean) / std
            z = model.run(None, {key: x.transpose(2, 0, 1)[None].copy()})[0][0]
            if not np.isfinite(z).all():
                raise ValueError("Invalid depth")
            mask = st.update(rgb, z)
            if pts + 1e-6 < start:
                continue
            if first is None:
                first = pts
            f = av.VideoFrame.from_ndarray(mask, format="gray")
            f.time_base = stream.codec_context.time_base
            f.pts = round((pts - first) / f.time_base)
            out.mux(stream.encode(f))
            print(f"out_time_us={int((pts - first) * 1000000)}", flush=True)
        if first is None:
            raise ValueError("Empty depth interval")
        out.mux(stream.encode())
    return 0
