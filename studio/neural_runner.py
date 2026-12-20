# SPDX-License-Identifier: MPL-2.0
"""Adapters for the user's v0.1.4 video interface. No third-party imports in Qt."""

from __future__ import annotations

import contextlib
import heapq
import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
from itertools import zip_longest
from pathlib import Path

import psutil

from .engine import NO_WINDOW, MediaError, probe
from .neural import EXE, check_space, gpu_issue, local

HOST, PORT = "127.0.0.1", 7860

# The external interpreter reads only this job's request and writes events locally.
# No source file from the user is imported into the OJingBo process.
BRIDGE = r"""
import json, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
events = open("events.jsonl", "x", encoding="utf8")
def emit(**event):
    events.write(json.dumps(event)+"\n")
    events.flush()
try:
    from dlss5_converter import core
    req = json.loads(sys.stdin.readline())
    path = req.pop("path")
    def stop():
        while not Path("cancel").exists():
            time.sleep(.1)
        core.cancel_active_job()
    threading.Thread(target=stop, daemon=True).start()
    def tick(value, message):
        emit(progress=value)
    result = core.convert_video(path, core.ConversionOptions(**req), tick)
    emit(output=result.output_path, report=result.report_path, frames=result.frames, gpu=result.gpu)
except Exception as exc:
    emit(error=type(exc).__name__, detail=str(exc)[:300])
    sys.exit(1)
"""


def cancelled(stop):
    if stop.is_set():
        raise MediaError("已取消第三方任务。")


def prepare(folder, conf, stop):
    # The converter writes next to its executable, including an extra original.
    # Only stage the video files it needs, in a new private directory per run.
    for name in conf.inventory():
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with (conf.root / name).open("rb") as src, dest.open("xb") as dst:
            while chunk := src.read(2**20):
                cancelled(stop)
                dst.write(chunk)


def timestamps(path, stop):
    # B-frames may be stored out of presentation order. Keep memory bounded.
    import av

    queue = []
    with av.open(str(path), options={"protocol_whitelist": "file"}) as stream:
        for pkt in stream.demux(video=0):
            cancelled(stop)
            if not pkt.size:
                continue
            if pkt.pts is None:
                raise MediaError("视频缺少帧时间戳，无法确认同步。")
            heapq.heappush(queue, float(pkt.pts * pkt.time_base))
            if len(queue) > 32:
                yield heapq.heappop(queue)
        while queue:
            yield heapq.heappop(queue)


def check_timeline(source, rendered, expected, stop):
    a, b = timestamps(source, stop), timestamps(rendered, stop)
    count = 0
    with contextlib.closing(a), contextlib.closing(b):
        for left, right in zip_longest(a, b):
            if left is None or right is None:
                raise MediaError("第三方输出帧数与输入不一致。")
            if count == 0:
                delta = left - right
            if abs(left - right - delta) > 0.00201:
                raise MediaError("帧时间发生偏移，无法保持同步，请改用常规引擎。")
            count += 1
    if count != expected or count < 1:
        raise MediaError("实际帧数与第三方报告不一致。")


def validate_result(folder, source, result, request, stop):
    out = Path(result["output"])
    report = Path(result["report"])
    expected = folder / "outputs"
    if (
        out.parent != expected
        or report != out.with_suffix(out.suffix + ".report.json")
        or out.suffix.lower() != ".mp4"
        or out.resolve() != out
        or report.resolve() != report
        or not out.is_file()
        or not report.is_file()
        or report.stat().st_size > 16 * 1024**2
    ):
        raise MediaError("无法确认输出文件属于本次任务。")
    data = json.loads(report.read_text(encoding="utf-8-sig"))
    n = result["frames"]
    if (
        data.get("status") != "success"
        or Path(data["input"]) != source
        or Path(data["output"]) != out
        or data.get("feature_18_confirmed") is not True
        or not isinstance(n, int)
        or n < 1
        or data.get("frames_processed") != n
        or data.get("successful_direct_evaluations") != n
        or gpu_issue((data["gpu"]["name"],))
        or any(data["options"].get(k) != v for k, v in request.items() if k != "path")
    ):
        raise MediaError("转换器报告与本次输入、设备或渲染参数不符。")
    before = probe(source)
    after = probe(out)
    if (
        after.codec != "h264"
        or after.rotation
        or abs(after.sar - 1) > 0.001
        or (before.width, before.height) != (after.width, after.height)
        or (after.frames and after.frames != n)
        or (before.frames and before.frames != n)
    ):
        raise MediaError("第三方输出的格式、尺寸或帧数不符。")
    check_timeline(source, out, n, stop)
    return out


def failure(result):
    msg = str(result.get("error", "")) + " " + str(result.get("detail", ""))
    if "ModuleNotFound" in msg or "ImportError" in msg:
        return MediaError(
            "配套 Python 环境缺少依赖，请检查 av、numpy、cv2 和转换器模块。"
        )
    if any(
        s in msg.lower()
        for s in (
            "no space",
            "disk full",
            "not enough space",
            "errno 28",
            "winerror 112",
        )
    ):
        return MediaError("转换器所在磁盘空间不足，请腾出空间重试。")
    return MediaError("转换器未能完成任务，请检查 v0.1.4 配套文件、设备和驱动。")


def report_progress(progress, callback):
    value = max(0.0, min(float(progress), 1.0))
    stage = (
        "准备素材" if value < 0.01 else ("神经渲染" if value < 0.91 else "封装中间视频")
    )
    callback(stage, value)


def launch(cmd, folder, piped):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("_PYI_", "PYTHONHOME", "PYTHONPATH"))
    }
    env.update(PYINSTALLER_RESET_ENVIRONMENT="1", PYTHONUTF8="1")
    return psutil.Popen(
        cmd,
        cwd=folder,
        env=env,
        creationflags=NO_WINDOW,
        stdin=subprocess.PIPE if piped else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_owned(proc, folder):
    # Never target an external browser opened by the EXE, or an unrelated listener.
    owned = []
    with contextlib.suppress(psutil.Error):
        for child in proc.children(recursive=True):
            with contextlib.suppress(psutil.Error):
                if Path(child.exe()).is_relative_to(folder):
                    owned.append(child)
    for child in reversed(owned):
        with contextlib.suppress(psutil.Error):
            child.kill()
    if proc.poll() is None:
        with contextlib.suppress(psutil.Error):
            proc.kill()
    psutil.wait_procs(owned, timeout=2)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=3)
    if proc.stdin:
        proc.stdin.close()


def python_run(conf, folder, req, stop, callback):
    proc = launch([str(conf.python), "-I", "-B", "-u", "-c", BRIDGE], folder, True)
    events = folder / "events.jsonl"
    offset = 0
    answer = None
    try:
        proc.stdin.write((json.dumps(req) + "\n").encode("ascii"))
        proc.stdin.flush()
        while True:
            if stop.is_set():
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    (folder / "cancel").touch()
                    proc.wait(timeout=3)
                cancelled(stop)
            code = proc.poll()
            if events.is_file():
                with events.open("rb") as f:
                    f.seek(offset)
                    while line := f.readline(65536):
                        if not line.endswith(b"\n"):
                            break
                        event = json.loads(line)
                        offset = f.tell()
                        if "progress" in event:
                            report_progress(event["progress"], callback)
                        else:
                            answer = event
            if code is not None:
                if code or not answer or "error" in answer:
                    raise failure(answer or {})
                return answer
            stop.wait(0.22)
    finally:
        stop_owned(proc, folder)


class LocalAPI:
    """Verify the connected server belongs to our new process before sending data."""

    def __init__(self, proc):
        self.proc = proc

    def call(self, op, payload=None):
        conn = http.client.HTTPConnection(HOST, PORT, timeout=3)
        try:
            conn.connect()
            client = conn.sock.getsockname()
            # Match the accepted socket, not just a process listening on this port.
            family = [self.proc, *self.proc.children(recursive=True)]
            owner = False
            for p in family:
                with contextlib.suppress(psutil.Error):
                    if Path(p.exe()) != Path(self.proc.exe()):
                        continue
                    if any(
                        c.laddr == (HOST, PORT) and c.raddr == client
                        for c in p.net_connections(kind="tcp4")
                    ):
                        owner = True
                        break
            if not owner:
                raise MediaError("无法确认本机端口归属，未发送任务。")
            body = None if payload is None else json.dumps(payload).encode("ascii")
            conn.auto_open = False
            conn.request(
                "GET" if body is None else "POST",
                "/api/" + op,
                body,
                {"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status != 200:
                raise MediaError("转换器接口不兼容或已在处理其他任务。")
            return json.loads(response.read(1024 * 1024))
        finally:
            conn.close()


def exe_run(conf, folder, req, stop, callback):
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, PORT))
        except OSError as e:
            raise MediaError(
                "本机 7860 端口被占用，请关闭已有转换器或选择后台方式。"
            ) from e
    proc = launch([str(folder / EXE)], folder, False)
    api = LocalAPI(proc)
    started = False
    try:
        deadline = time.monotonic() + 45
        while True:
            cancelled(stop)
            if proc.poll() is not None or time.monotonic() > deadline:
                raise MediaError("EXE 启动失败或超时，请检查程序包。")
            try:
                state = api.call("status")
                break
            except ConnectionRefusedError:
                stop.wait(0.25)
        if (
            any(k not in state for k in ("running", "progress", "done", "result", "ok"))
            or state["running"]
            or state["done"]
        ):
            raise MediaError("本机接口不兼容或非空闲，未提交视频。")
        gpu = api.call("gpu")
        if not gpu.get("ok") or gpu_issue((gpu.get("name", ""),)):
            raise MediaError("EXE 未确认可用的 RTX 50 系列显卡。")
        if not api.call("render", req).get("ok"):
            raise MediaError("转换器拒绝任务。")
        started = True
        tick = 0
        while True:
            cancelled(stop)
            if proc.poll() is not None:
                raise MediaError("转换器在任务完成前退出。")
            if time.monotonic() - tick > 4:
                api.call("heartbeat", {})
                tick = time.monotonic()
            state = api.call("status")
            report_progress(state["progress"], callback)
            if state["done"]:
                started = False
                if not state["ok"]:
                    raise failure(state)
                return state["result"]
            stop.wait(0.45)
    finally:
        if proc.poll() is None:
            with contextlib.suppress(Exception):
                if started:
                    api.call("cancel", {})
                    end = time.monotonic() + 3
                    while time.monotonic() < end and api.call("status")["running"]:
                        time.sleep(0.15)
                if not api.call("status")["running"]:
                    api.call("exit", {})
                    proc.wait(timeout=3)
        stop_owned(proc, folder)


def run(job, src, dest, stop, callback):
    """One invocation owns only its private files and a fresh, unique output."""
    conf = job.neural
    try:
        callback("检查设备与空间", 0)
        conf.check()
        source = local(src)
        local(dest.parent)
        job.check_source()
        check_space(job, dest.parent)
        cancelled(stop)
        request = {
            "path": str(source),
            "profile": conf.profile,
            "quality": "High",
            "codec": "H.264",
            "container": "MP4",
        }
        with tempfile.TemporaryDirectory(prefix=".ojb-render-", dir=conf.root) as tmp:
            folder = Path(tmp)
            callback("准备独立工作目录", 0)
            prepare(folder, conf, stop)
            cancelled(stop)
            callback("启动" + conf.label, 0)
            runner = python_run if conf.mode == "python" else exe_run
            result = runner(conf, folder, request, stop, callback)
            cancelled(stop)
            callback("检查渲染报告与帧时间", 1)
            output = validate_result(folder, source, result, request, stop)
            job.check_source()
            with output.open("rb") as inp, dest.open("xb") as out:
                while chunk := inp.read(2**20):
                    cancelled(stop)
                    out.write(chunk)
    except MediaError:
        raise
    except PermissionError as e:
        raise MediaError("转换器目录或保存目录不可写，或工作文件正被占用。") from e
    except OSError as e:
        if e.errno == 28 or getattr(e, "winerror", 0) == 112:
            raise MediaError("磁盘空间不足，请检查转换器和保存目录所在磁盘。") from e
        raise MediaError(
            "无法启动转换器或读取本机结果，请检查运行环境和目录权限。"
        ) from e
    except (
        psutil.Error,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        http.client.HTTPException,
    ) as e:
        raise MediaError("第三方接口或报告不符合 v0.1.4 格式，任务已停止。") from e
