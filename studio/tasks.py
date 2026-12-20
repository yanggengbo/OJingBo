# SPDX-License-Identifier: MPL-2.0
"""An asynchronous renderer, with local validation before committing any output file."""

import logging
import re
import shutil
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QThread, QTimer, Signal

from .components import VSR
from .engine import (
    FF,
    ROOT,
    SHADERS,
    Job,
    MediaError,
    failure_message,
    probe,
    publish,
    temporary_path,
    validate,
)


class Worker(QThread):
    """Short checks run off the GUI thread; results are collected in the GUI thread."""

    def __init__(self, work, parent):
        super().__init__(parent)
        self.work = work
        self.result = self.error = None

    def run(self):
        try:
            self.result = self.work()
        except Exception as e:  # noqa: BLE001 - deliver unexpected worker errors to the GUI
            self.error = str(e)


def input_or_disk_error(log):
    low = log.lower()
    return any(
        marker in low
        for marker in (
            "no space left",
            "not enough space",
            "disk full",
            "permission denied",
            "access is denied",
            "input/output error",
            "error writing",
            "failed to write",
            "error opening output",
            "failed to open output",
            "no such file",
            "invalid data",
            "corrupt",
            "error while decoding",
            "decode error",
            "failed to open input",
            "error opening input",
            "failed to read",
            "invalid nal",
            "moov atom not found",
            "failed to decode",
            "file not found",
            "not enough free space",
            "unable to write",
            "error muxing",
            "disk is full",
            "failed to find stream",
            "unable to open input",
            "invalid bitstream",
        )
    )


class Render(QObject):
    progress = Signal(float, float, float)
    status = Signal(str)
    engine_changed = Signal(str, str)
    completed = Signal(object, object)
    failed = Signal(str, str)
    cancelled = Signal()
    neural_progress = Signal(str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.SeparateChannels)
        self.process.readyReadStandardOutput.connect(self.read_progress)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.job = self.checking = self.temp = self.clip = self.video = None
        self.engine = self.log = self.fallback = self.stage = ""
        self.aborting = False
        self.nvenc = True
        self.started = 0.0
        self.mask = None
        self.pair_info = None
        self.depth_provider = ""
        self.neural_worker = None
        self.neural_stop = threading.Event()
        self.neural_progress.connect(self.on_neural_progress)

    def set_engine(self, name):
        self.engine = name
        self.engine_changed.emit(name, self.fallback)

    def start(self, job: Job, folder: Path, nvenc=True, preview_fallback=""):
        if self.job:
            raise MediaError("正在处理其他任务。")
        job.check()
        self.temp = temporary_path(folder)
        self.job = job
        self.nvenc = nvenc
        self.aborting = False
        self.fallback = ""
        self.pair_info = None
        self.depth_provider = ""
        self.started = time.monotonic()
        self.vsr_confirmed = False
        self.engine = ""
        self.preview_reason = preview_fallback
        try:
            # Conservative working estimate, checked again by the encoders while writing.
            estimate = (
                job.length
                * job.media.fps
                * job.size[0]
                * job.size[1]
                * (0.32 if job.enhance else 0.09)
            )
            if job.preview:
                estimate += (
                    job.media.width
                    * job.media.height
                    * job.length
                    * job.media.fps
                    * 0.3
                )
            if (
                not job.neural
                and shutil.disk_usage(folder).free < estimate + 32 * 2**20
            ):
                raise MediaError(
                    f"高质量处理预计需 {estimate / 2**30:.1f} GB 临时空间，请更换目录。"
                )
            if job.neural:
                from .neural import check_space

                check_space(job, folder)
            if job.needs_depth:
                if not (ROOT / "resources" / "depth" / "small.onnx").is_file():
                    raise MediaError("缺少本地景深模型，请恢复模型或关闭 AI 景深。")
                self.mask = temporary_path(folder).with_suffix(".nut")
            if job.preview:
                self.clip = temporary_path(folder)
            logging.info(
                "start size=%s length=%.3f settings=%s",
                job.size,
                job.length,
                asdict(job.look),
            )
            if self.mask:
                self.launch("depth")
            elif job.preview:
                self.launch("clip")
            else:
                self.select_engine()
        except Exception:
            self.clear()
            raise

    def select_engine(self):
        job = self.job
        if job.neural:
            self.start_neural()
            return
        if not job.enhance:
            self.launch("anime")
            return
        reason = self.preview_reason or job.vsr_unavailable()
        if reason:
            self.retry_anime(reason)
            return
        self.set_engine("")
        self.video = temporary_path(self.temp.parent)
        self.launch("vsr")

    def start_neural(self):
        from .neural_runner import run

        job = self.job
        self.set_engine("第三方神经渲染 · " + job.neural.label)
        self.video = temporary_path(self.temp.parent)
        self.stage = "neural"
        self.offset = 0.12 if job.preview else 0
        self.weight = 0.65 - self.offset
        if self.mask:
            self.offset = 0.48 + self.offset * 0.52
            self.weight *= 0.52
        self.position = 0.0
        self.neural_stop.clear()
        self.neural_worker = Worker(
            lambda: run(
                job,
                self.clip or job.media.path,
                self.video,
                self.neural_stop,
                self.neural_progress.emit,
            ),
            self,
        )
        self.neural_worker.finished.connect(self.neural_done)
        self.neural_worker.start()

    def on_neural_progress(self, stage, value):
        if self.job and self.stage == "neural" and not self.aborting:
            self.status.emit(stage)
            self.update(value)

    def neural_done(self):
        error = self.neural_worker.error
        self.neural_worker.deleteLater()
        self.neural_worker = None
        if self.aborting:
            self.end_cancel()
        elif error:
            self.fail(error, "")
        else:
            try:
                self.launch("finish")
            except (MediaError, OSError) as exc:
                self.fail(str(exc), "")

    def launch(self, stage):
        self.stage = stage
        job = self.job
        self.log = ""
        self.pending = b""
        self.bad_input = False
        self.position = 0.0
        self.offset, self.weight = 0.0, 1.0
        exe, cwd = FF, SHADERS
        if stage == "depth":
            exe, cwd = sys.executable, ROOT
            args = [] if getattr(sys, "frozen", False) else [str(ROOT / "main.py")]
            args += [
                "--local-depth",
                str(job.media.path),
                str(self.mask),
                str(job.start or 0),
                str(job.length),
                str(job.look.guard),
                str(job.look.focus),
                str(job.media.rotation),
                str(job.media.video_index),
            ]
            self.weight = 0.48
            state = "正在估算景深与运动"
        elif stage == "clip":
            args = job.clip_args(self.clip)
            self.weight = 0.12
            state = "正在提取预览片段"
        elif stage == "vsr":
            exe, cwd = sys.executable, VSR.parent
            args = [] if getattr(sys, "frozen", False) else [str(ROOT / "main.py")]
            args += [
                "--local-vsr",
                *job.vsr_args(self.clip or job.media.path, self.video),
            ]
            if job.preview:
                self.offset, self.weight = 0.12, 0.53
            else:
                self.weight = 0.65
            state = "正在启动 NVIDIA 视频增强"
        elif stage == "finish":
            args = job.finish_args(self.video, self.temp, self.nvenc, self.mask)
            self.offset = 0.65
            self.weight = 1 - self.offset
            state = "正在封装原声与视频" if job.pure_neural else "正在合成画面与原声"
        else:
            self.set_engine("Anime4K")
            args = job.args(self.temp, self.nvenc, mask=self.mask)
            if job.preview:
                self.offset, self.weight = 0.12, 0.88
            state = "正在生成对比预览" if job.preview else "正在导出整片"
            if self.fallback:
                state = "NVIDIA 增强暂不可用，已切换到 Anime4K"
        if self.mask and stage != "depth":
            self.offset = 0.48 + 0.52 * self.offset
            self.weight *= 0.52
        self.status.emit(state)
        self.update(0)
        self.process.setWorkingDirectory(str(cwd))
        self.process.start(str(exe), args)

    def retry_anime(self, reason):
        # Called only from the NVIDIA branch, never from an Anime4K retry.
        self.fallback = reason
        try:
            for p in (self.video, self.temp):
                if p:
                    p.unlink(missing_ok=True)
            self.video = None
            self.launch("anime")
        except (MediaError, OSError) as exc:
            self.fail(str(exc), self.log)

    def update(self, fraction):
        elapsed = time.monotonic() - self.started
        self.position = max(self.position, min(1, fraction))
        f = min(0.995, self.offset + self.weight * self.position)
        remaining = elapsed * (1 / f - 1) if elapsed > 1.3 and f > 0.003 else -1.0
        self.progress.emit(f, elapsed, remaining)

    def read_progress(self):
        data = bytes(self.process.readAllStandardOutput())
        if not self.job or self.stage == "vsr":
            return
        *lines, self.pending = (self.pending + data).split(b"\n")
        for line in lines:
            if line.startswith(b"out_time_us="):
                try:
                    self.update(
                        float(line.partition(b"=")[2].strip()) / 1e6 / self.job.length
                    )
                except ValueError:
                    continue

    def read_error(self):
        data = bytes(self.process.readAllStandardError()).decode("utf-8", "replace")
        if not self.job or not data:
            return
        chunk = self.log[-160:] + data
        self.log = (self.log + data)[-6800:]
        self.bad_input |= input_or_disk_error(chunk)
        if self.stage == "depth" and "depth-provider=" in chunk:
            self.depth_provider = chunk.split("depth-provider=")[-1].splitlines()[0]
        if self.stage != "vsr":
            return
        if (
            not self.vsr_confirmed
            and f"nvsdk-ngx vsr: quality: {self.job.vsr_quality}," in chunk
        ):
            self.vsr_confirmed = True
            self.set_engine("NVIDIA VSR")
            self.status.emit("正在增强预览片段" if self.job.preview else "正在增强整片")
        # The NVEncC percentage is based on input read-ahead, so use encoded frames.
        frames = re.findall(r"(\d+) frames:", chunk)
        if frames:
            total = (self.job.media.frames if not self.job.preview else 0) or (
                self.job.length * self.job.media.fps
            )
            self.update(int(frames[-1]) / max(1, total))

    def process_error(self, err):
        if err == QProcess.FailedToStart and self.job:
            if self.aborting:
                self.end_cancel()
            elif self.stage == "vsr":
                self.retry_anime("NVIDIA 组件无法启动")
            else:
                self.fail(
                    "无法启动 FFmpeg。请确认程序已完整解压。",
                    self.process.errorString(),
                )

    def stop(self):
        if not self.job:
            return
        self.aborting = True
        self.neural_stop.set()
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()

    def end_cancel(self):
        self.clear()
        self.cancelled.emit()

    def finished(self, code, exit_status):
        if not self.job:
            return
        self.read_progress()
        self.read_error()
        self.finish_stage(code != 0 or exit_status != QProcess.NormalExit)

    def finish_stage(self, failed, attempts=40):
        if self.stage == "vsr" and (
            self.aborting or failed or self.bad_input or not self.vsr_confirmed
        ):
            # When the worker is killed, Windows can signal exit just before its
            # job releases the encoder's open file. Keep cancellation responsive.
            try:
                self.video.unlink(missing_ok=True)
            except PermissionError as exc:
                if attempts and getattr(exc, "winerror", None) in (32, 33):
                    QTimer.singleShot(
                        50, lambda: self.finish_stage(failed, attempts - 1)
                    )
                    return
            except OSError:
                pass
        if self.aborting:
            self.end_cancel()
            return
        if self.stage == "depth" and failed:
            self.fail("AI 景深处理失败，请检查本地模型或关闭景深后重试。", self.log)
            return
        if self.bad_input and (failed or self.stage == "vsr"):
            self.fail(failure_message(self.log), self.log)
            return
        if self.stage == "vsr" and (failed or not self.vsr_confirmed):
            self.retry_anime(
                "NVIDIA 视频增强运行中断" if failed else "未确认 NVIDIA 滤镜已启动"
            )
            return
        if failed:
            low = self.log.lower()
            if (
                not self.job.neural
                and self.nvenc
                and self.stage in ("anime", "finish")
                and any(
                    k in low
                    for k in (
                        "h264_nvenc",
                        "nvencodeapi",
                        "nvenc api",
                        "no capable devices",
                        "unsupported device",
                        "nvcuda",
                    )
                )
            ):
                self.nvenc = False
                try:
                    self.temp.unlink(missing_ok=True)
                    self.launch(self.stage)
                    self.status.emit("硬件编码不可用，改用 CPU 编码")
                except (MediaError, OSError) as e:
                    self.fail(str(e), self.log)
                return
            self.fail(failure_message(self.log), self.log)
            return
        if self.stage in ("clip", "depth"):
            try:
                if self.stage == "depth" and self.job.preview:
                    self.launch("clip")
                else:
                    self.select_engine()
            except (OSError, MediaError) as exc:
                self.fail(str(exc), self.log)
            return
        if self.stage == "vsr" and self.video != self.temp:
            self.launch("finish")
            return
        self.status.emit("正在检查输出文件")

        def verify():
            self.job.check_source()
            validate(self.job, probe(self.temp))
            if self.job.preview:
                from .pairs import pair_index

                return pair_index(self.clip, self.temp)

        self.checking = Worker(verify, self)
        self.checking.finished.connect(self.verified)
        self.checking.start()

    def verified(self):
        error = self.checking.error
        pair_info = self.checking.result
        self.checking.deleteLater()
        self.checking = None
        if self.aborting:
            self.end_cancel()
            return
        if error:
            self.fail(error, self.log)
            return
        job = self.job
        try:
            output = self.temp if job.preview else publish(self.temp, job)
        except OSError as e:
            self.fail("无法保存文件，请检查写入权限。", str(e))
            return
        except MediaError as e:
            self.fail(str(e), "")
            return
        if job.preview:
            self.pair_info = (self.clip, pair_info)
            self.clip = None
        logging.info(
            "ok engine=%s vsr_mode=%s depth=%s fallback=%s elapsed=%.2f",
            self.engine,
            job.vsr_quality if self.engine == "NVIDIA VSR" else "-",
            self.depth_provider,
            self.fallback,
            time.monotonic() - self.started,
        )
        self.temp = None
        self.clear()
        self.completed.emit(job, output)

    def clear(self):
        for path in (self.temp, self.clip, self.video, self.mask):
            if path:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        self.temp = self.clip = self.video = self.job = self.mask = None

    def fail(self, text, detail):
        if self.job and self.job.neural:
            phase = {
                "depth": "AI 景深",
                "clip": "提取预览",
                "neural": "第三方渲染",
                "finish": "合成与校验",
            }.get(self.stage, "准备")
            text = phase + " · " + text
            detail = ""
        self.clear()
        self.failed.emit(text, detail)
