# SPDX-License-Identifier: MPL-2.0
"""Local file handling and reproducible FFmpeg graphs. All user paths are separate argv entries."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .neural import Config
from pathlib import Path

from .components import vsr_status
from .looks import Look

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
RES = ROOT / "resources"
MEDIA = RES / "bin"
FF = MEDIA / "ffmpeg.exe"
PROBE = MEDIA / "ffprobe.exe"
SHADERS = RES / "shaders"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SUFFIXES = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm", ".ts", ".m2ts"}
LOCAL = [
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg",
]


# The demuxers above identify themselves using compound names, including mov,mp4,...
# Never enable custom playlists or network protocols.
class MediaError(Exception):
    pass


def capture(args, timeout=18):
    try:
        result = subprocess.run(
            [str(i) for i in args],
            check=False,
            timeout=timeout,
            capture_output=True,
            creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaError("读取超时，请检查文件和本地磁盘。") from exc
    except OSError as exc:
        raise MediaError("无法运行本地组件，请检查程序目录是否完整。") from exc
    if result.returncode:
        raise MediaError("无法读取媒体信息，文件可能损坏或格式不支持。")
    return result.stdout.decode("utf-8", "replace")


def ratio(value, default=0):
    try:
        return float(Fraction(str(value).replace(":", "/")))
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return default


def even(value):
    return max(2, round(value / 2) * 2)


def timestamp(seconds, *, millis=False):
    ms = int(max(0, seconds) * 1000 + 0.5)
    m, s = divmod(ms // 1000, 60)
    h, m = divmod(m, 60)
    return (
        (f"{h:d}:" if h else "")
        + f"{m:02d}:{s:02d}"
        + (f".{ms % 1000:03d}" if millis else "")
    )


@dataclass(frozen=True)
class Media:
    path: Path
    width: int
    height: int
    duration: float
    fps: float
    audio: str
    frames: int = 0
    sar: float = 1
    codec: str = ""
    video_index: int = 0
    audio_index: int = -1
    color: str = ""
    transfer: str = ""
    primaries: str = ""
    video_duration: float = 0
    audio_duration: float = 0
    av_delta: float = 0
    pixel_range: str = ""
    rotation: int = 0
    video_tracks: int = 1

    @property
    def aspect(self):
        return self.width * self.sar / self.height

    def target(self, uhd):
        if not uhd:
            return even(self.width), even(self.height)
        w, h = (3840, 2160) if self.aspect >= 1 else (2160, 3840)
        scale = min(w / self.aspect, h)
        return even(scale * self.aspect), even(scale)

    def display_size(self, max_w=1920, max_h=1080):
        scale = min(max_w / self.aspect, max_h, self.height)
        return even(scale * self.aspect), even(scale)


def probe(path: Path) -> Media:
    path = Path(path).absolute()
    if not path.is_file() or not path.stat().st_size:
        raise MediaError("找不到视频或文件为空，请重新选择。")
    raw = capture(
        [
            PROBE,
            "-v",
            "error",
            *LOCAL,
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            path,
        ]
    )
    try:
        doc = json.loads(raw)
        stream = doc["streams"]
        v = next(
            x
            for x in stream
            if x["codec_type"] == "video"
            and not x.get("disposition", {}).get("attached_pic")
        )
        a = next((x for x in stream if x["codec_type"] == "audio"), {})
        w, h = int(v["width"]), int(v["height"])
        sar = ratio(v.get("sample_aspect_ratio"), 1) or 1
        angle = next(
            (
                int(s["rotation"])
                for s in v.get("side_data_list", [])
                if "rotation" in s
            ),
            0,
        )
        if angle % 180 == 90:
            w, h, sar = h, w, 1 / sar
        vd = ratio(v.get("duration"))
        duration = ratio(doc.get("format", {}).get("duration")) or vd
        fps = ratio(v.get("avg_frame_rate")) or ratio(v.get("r_frame_rate"))
        if min(w, h, fps, duration, sar) <= 0:
            raise ValueError
        return Media(
            path,
            w,
            h,
            duration,
            fps,
            a.get("codec_name", ""),
            int(ratio(v.get("nb_frames", 0))),
            sar,
            v.get("codec_name", ""),
            v["index"],
            a.get("index", -1),
            v.get("color_space", ""),
            v.get("color_transfer", ""),
            v.get("color_primaries", ""),
            vd,
            ratio(a.get("duration")),
            ratio(a.get("start_time")) - ratio(v.get("start_time")) if a else 0,
            v.get("color_range", ""),
            angle % 360,
            sum(t["codec_type"] == "video" for t in stream),
        )
    except (KeyError, StopIteration, ValueError, TypeError, ZeroDivisionError) as exc:
        raise MediaError("无法识别有效的视频轨道、帧率或时长。") from exc


def gpu_name():
    tool = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/nvidia-smi.exe"
    if not tool.is_file():
        return ""
    try:
        fields = (
            capture(
                [
                    tool,
                    "--query-gpu=name,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                5,
            )
            .splitlines()[0]
            .split(",")
        )
        return (
            fields[0].replace("NVIDIA GeForce ", "").strip()
            + "  ·  "
            + str(round(int(fields[1]) / 1024))
            + " GB"
        )
    except (MediaError, IndexError, ValueError):
        return ""


def self_check():
    for f in (PROBE, FF, SHADERS / "restore.glsl", SHADERS / "upscale.glsl"):
        if not f.is_file():
            raise MediaError("缺少 " + f.name + "，请重新解压完整的软件包。")
    if "libplacebo" not in capture([FF, "-hide_banner", "-filters"]):
        raise MediaError("当前 FFmpeg 缺少 libplacebo，请恢复配套版本。")
    return "h264_nvenc" in capture([FF, "-hide_banner", "-encoders"])


@dataclass(frozen=True)
class Job:
    media: Media
    uhd: bool
    start: float | None = None
    enhance: bool = True
    look: Look = Look()
    source_stamp: tuple = ()
    neural: Config | None = None
    filters: bool = True

    @property
    def use_filters(self):
        return not self.neural or self.filters

    @property
    def needs_depth(self):
        return self.use_filters and bool(self.look.depth)

    @property
    def resize_neural(self):
        return (
            self.neural
            and self.uhd
            and self.size != (self.media.width, self.media.height)
        )

    @property
    def pure_neural(self):
        return self.neural and not self.use_filters and not self.resize_neural

    def check_source(self):
        if self.source_stamp:
            st = self.media.path.stat()
            if self.source_stamp != (st.st_size, st.st_mtime_ns):
                raise MediaError("原文件已变化，请重新导入。")

    @property
    def preview(self):
        return self.start is not None

    @property
    def length(self):
        if self.preview:
            return min(5.0, self.media.duration - self.start)
        return self.media.duration

    @property
    def size(self):
        return self.media.target(self.uhd)

    @property
    def result_size(self):
        return self.size

    def graph(self, model=True, vsr=False, mask=False):
        w, h = self.size
        sar = "1" if self.uhd else f"{self.media.sar:.8f}"
        graph = "[1:v:0]" if vsr else f"[0:{self.media.video_index}]"
        graph += "format=yuv420p,hwupload,"
        if not vsr or self.resize_neural:
            shader = (
                "upscale.glsl"
                if self.uhd
                and w > self.media.width * (1 if self.neural else 1.2)
                and h > self.media.height * (1 if self.neural else 1.2)
                else "restore.glsl"
            )
            graph += (
                f"libplacebo=w={w}:h={h}:format=yuv420p:deband=0:upscaler=ewa_lanczos"
            )
            if model and (not self.neural or shader == "upscale.glsl"):
                graph += ":custom_shader_path=" + shader
            graph += ","
        if self.use_filters:
            effect = self.look.shader().encode().hex()
            graph += f"libplacebo=w={w}:h={h}:format=yuv420p:deband=0:custom_shader_bin={effect},"
        graph += f"hwdownload,format=yuv420p,setsar={sar}"
        if mask:
            idx = 2 if vsr else 1
            blur = 1.2 + min(w, h) * 0.000065 * self.look.depth
            graph += f",split=2[sharp][src];[src]gblur=sigma={blur:.3f}:steps=2[soft];"
            # Expand the monochrome mask into all three planes so colour and luma blur together.
            graph += f"[{idx}:v:0]format=gray,scale={w}:{h}:flags=bicubic,setsar=1,split=3[k0][k1][k2];"
            graph += f"[k1]scale={w // 2}:{h // 2},setsar=1[u];[k2]scale={w // 2}:{h // 2},setsar=1[v];"
            graph += "[k0][u][v]mergeplanes=map0s=0:map1s=1:map2s=2:format=yuv420p[mask];[sharp][soft][mask]maskedmerge"
        return graph + "[out]"

    def check(self):
        self.check_source()
        if self.length <= 0 or (self.start is not None and self.start < 0):
            raise MediaError("请选择视频范围内的起点。")
        if self.media.transfer in ("smpte2084", "arib-std-b67"):
            raise MediaError("当前版本仅处理 SDR 视频，未对 HDR 原片做修改。")
        if self.neural:
            m = self.media
            if (
                m.rotation
                or abs(m.sar - 1) > 0.0001
                or m.video_tracks != 1
                or m.width % 2
                or m.height % 2
            ):
                raise MediaError(
                    "实验引擎无法保证此片的方向、像素比例或选轨正确，请改用常规引擎。"
                )

    @property
    def vsr_quality(self):
        return 12 if not self.uhd and self.look.style == 0 else 4

    def vsr_unavailable(self):
        m = self.media
        if (
            m.rotation
            or m.sar != 1
            or m.video_tracks != 1
            or m.width % 2
            or m.height % 2
        ):
            return "此视频的方向、比例或轨道需要兼容处理"
        return vsr_status()

    def vsr_args(self, source, dest):
        self.check()
        w, h = self.size
        # Original-size mild deblur and 2x-style VSR are independent NGX modes.
        strength = f"{self.look.power / 100:.2f}"
        return [
            "--avsw",
            "--input-option",
            "protocol_whitelist:file",
            "--input-option",
            "format_whitelist:" + LOCAL[3],
            "-i",
            str(source.absolute()),
            "-o",
            str(dest.absolute()),
            "--codec",
            "h264",
            "--lossless",
            "--preset",
            "P4",
            "--avsync",
            "vfr",
            "--output-res",
            f"{w}x{h}",
            "--vpp-resize",
            f"algo=ngx-vsr,vsr-quality={self.vsr_quality},vsr-strength={strength}",
            "--log-opt",
            "color=off",
            "--colorrange",
            "auto",
            "--colormatrix",
            "auto",
            "--colorprim",
            "auto",
            "--transfer",
            "auto",
        ]

    def ff_input(self):
        args = [
            "-nostdin",
            "-hide_banner",
            "-v",
            "warning",
            "-nostats",
            "-n",
            "-stats_period",
            "0.3",
            "-progress",
            "pipe:1",
        ]
        if self.preview:
            args += ["-ss", f"{self.start:.6f}", "-t", f"{self.length:.6f}"]
        return [*args, *LOCAL, "-i", str(self.media.path)]

    def clip_args(self, dest):
        # Seek once per input using the same demuxer. A lossless short clip avoids
        # seeking to different keyframes or guessing frame numbers on VFR sources.
        return [
            *self.ff_input(),
            "-map",
            f"0:{self.media.video_index}",
            "-an",
            "-fps_mode",
            "passthrough",
            "-c:v",
            "libx264",
            "-g",
            "24",
            "-qp",
            "0",
            "-preset",
            "ultrafast",
            "-threads",
            "6",
            "-pix_fmt",
            "yuv420p",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            str(dest.absolute()),
        ]

    def finish_args(self, video, dest, nvenc=True, mask=None):
        if self.pure_neural:
            # Converter output was validated as H.264. Remux original sound only.
            return [
                *self.ff_input(),
                *LOCAL,
                "-i",
                str(video.absolute()),
                "-map",
                "1:v:0",
                "-c:v",
                "copy",
                *self.output_args(dest, nvenc, copy_video=True),
            ]
        return self.args(dest, nvenc, video=video, mask=mask)

    def args(self, dest: Path, nvenc=True, model=True, video=None, mask=None):
        self.check()
        if bool(mask) != self.needs_depth:
            raise MediaError("景深蒙版缺失或与本次设置不符。")
        args = [
            "-init_hw_device",
            "vulkan=vk:0",
            "-filter_hw_device",
            "vk",
            "-filter_complex_threads",
            "4",
            *self.ff_input(),
        ]
        if video:
            args += [*LOCAL, "-i", str(video.absolute())]
        if mask:
            args += [
                "-protocol_whitelist",
                "file",
                "-f",
                "nut",
                "-i",
                str(mask.absolute()),
            ]
        args += [
            "-filter_complex",
            self.graph(model, video is not None, mask is not None),
            "-map",
            "[out]",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "yuv420p",
        ]
        if self.preview:
            args += ["-g", "24"]
        return args + self.output_args(dest, nvenc)

    def output_args(self, dest, nvenc, copy_video=False):
        args = []
        m = self.media
        for opt, value in (
            ("-colorspace", m.color),
            ("-color_range", m.pixel_range),
            ("-color_primaries", m.primaries),
            ("-color_trc", m.transfer),
        ):
            if value and value not in ("unknown", "unspecified", "reserved"):
                args += [opt, value]
        if m.audio:
            args += ["-map", f"0:{m.audio_index}"]
            if not self.preview and m.audio in {"aac", "mp3", "alac", "ac3", "eac3"}:
                args += ["-c:a", "copy"]
            else:
                args += ["-c:a", "aac", "-b:a", "192k"]
        if not copy_video and nvenc:
            args += [
                "-c:v",
                "h264_nvenc",
                "-preset",
                "p6",
                "-tune",
                "hq",
                "-rc",
                "vbr",
                "-cq",
                "15",
                "-b:v",
                "0",
            ]
        elif not copy_video:
            args += [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-threads",
                "6",
            ]
        args += [
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-metadata:s:v:0",
            "rotate=0",
            "-f",
            "mp4",
            str(dest.absolute()),
        ]
        return args


def temporary_path(folder: Path):
    try:
        if not folder.is_dir() or shutil.disk_usage(folder).free < 32 * 1024**2:
            raise MediaError("保存目录不存在或磁盘空间不足，请更换目录。")
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".ojb-check-"):
            pass
        return folder / (f".ojb-{os.getpid()}-" + uuid.uuid4().hex + ".partial.mp4")
    except OSError as exc:
        raise MediaError("无法写入保存目录，请更换有权限的文件夹。") from exc


def validate(job: Job, result: Media):
    source = job.media
    if (result.width, result.height) != job.result_size:
        raise MediaError("输出尺寸与所选模式不符。")
    if source.audio and not result.audio and not job.preview:
        raise MediaError("导出文件缺少原片音轨。")
    if job.preview:
        if abs((result.video_duration or result.duration) - job.length) > max(
            0.15, 2 / source.fps
        ):
            raise MediaError("预览时长异常，请更换预览起点。")
    else:
        if abs(
            (result.video_duration or result.duration)
            - (source.video_duration or source.duration)
        ) > max(0.12, 2 / source.fps):
            raise MediaError("成片时长异常，请检查原片是否有损坏的帧。")
        if source.frames and result.frames and source.frames != result.frames:
            raise MediaError(
                f"帧数不符，原片 {source.frames} 帧，输出 {result.frames} 帧。"
            )
        if source.audio and abs(result.av_delta - source.av_delta) > max(
            0.08, 2 / source.fps
        ):
            raise MediaError("音画起点偏移过大，已停止保存。")
        if (
            source.audio_duration
            and result.audio_duration
            and abs(source.audio_duration - result.audio_duration) > 0.15
        ):
            raise MediaError("音轨时长异常，已停止保存。")


def publish(temp: Path, job: Job):
    """Windows rename is atomic and fails if the destination already exists."""
    suffix = "_哦~鲸播_4K" if job.uhd else "_哦~鲸播_增强"
    for serial in range(10000):
        target = temp.with_name(
            job.media.path.stem + suffix + (f"_{serial}" if serial else "") + ".mp4"
        )
        try:
            if os.name == "nt":
                temp.rename(target)
            else:
                os.link(temp, target)
                temp.unlink()
            return target
        except FileExistsError:
            continue
    raise MediaError("同名文件过多，请更换保存目录。")


def failure_message(stderr):
    low = stderr.lower()
    if "no space left" in low or "disk full" in low:
        return "磁盘空间不足，换一个保存目录后重试。"
    if "out of memory" in low or "out_of_device_memory" in low:
        return "显存不足，请关闭占用显卡的程序或选择原分辨率。"
    if "permission denied" in low:
        return "文件被占用或没有写入权限，请检查保存目录。"
    if "vulkan" in low or "libplacebo" in low or "shader" in low:
        return "GPU 滤镜无法运行，请检查显卡驱动及配套的模型文件。"
    return "处理失败，请检查视频是否完整，或查看错误详情。"
