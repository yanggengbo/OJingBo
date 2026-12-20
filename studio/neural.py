# SPDX-License-Identifier: MPL-2.0
"""Local, opt-in converter selection. Discovery never executes user programs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .components import DATA
from .engine import MediaError, capture

CONFIG = DATA / "neural.json"
MODES = {"python": "后台运行", "exe": "EXE 模式"}
PROFILES = {
    "Natural": "自然",
    "Faithful": "忠实",
    "Strong / Cinematic": "电影",
    "Extreme / Overdrive": "强烈",
}
EXE = "DLSS5VideoConverter.exe"
MODULES = tuple("dlss5_converter/" + x for x in ("__init__.py", "core.py", "guides.py"))
ASSETS = (
    "bin/runtime/nvngx.dll",
    "bin/runtime/nvngx_dlssnr.dll",
    "bin/ffmpeg/bin/ffmpeg.exe",
    "bin/ffmpeg/bin/ffprobe.exe",
)
TARGET = "DLSS5 Video Converter v0.1.4"


def devices():
    smi = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/nvidia-smi.exe"
    if not smi.is_file():
        return ()
    try:
        return tuple(
            s.strip()
            for s in capture(
                [smi, "--query-gpu=name", "--format=csv,noheader"], 6
            ).splitlines()
            if s.strip()
        )
    except MediaError:
        return ()


def gpu_issue(names):
    if len(names) > 1:
        return "多张 NVIDIA 显卡，无法确认转换器实际使用的设备。"
    if not names or not re.search(r"\bGeForce\s+RTX\s+50\d\d\b", names[0], re.I):
        return "此实验功能仅向可识别的 GeForce RTX 50 系列开放。"
    return ""


def local(path):
    p = Path(path)
    if not p.is_absolute() or str(p).startswith(("\\\\", "//")):
        raise MediaError("请选择本机磁盘中的绝对路径。")
    p = p.resolve()
    if os.name == "nt":
        import ctypes

        if ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) not in (2, 3, 6):
            raise MediaError("实验引擎只接受本地磁盘路径。")
    return p


def interpreter(folder, selected=None):
    if selected:
        return local(selected)
    for name in (
        ".venv/Scripts/python.exe",
        "venv/Scripts/python.exe",
        "python.exe",
        "bin/python*/python.exe",
    ):
        for path in sorted(folder.glob(name)):
            if path.is_file():
                return path.resolve()
    return None


def available(folder, python):
    if not folder or not folder.is_dir():
        return (), "请选择本地转换器目录。"
    for name in ASSETS:
        if not (folder / name).is_file():
            return (), f"缺少 {name}"
    modes = []
    if (
        python
        and python.name.lower() == "python.exe"
        and python.is_file()
        and all((folder / x).is_file() for x in MODULES)
    ):
        modes.append("python")
    if (folder / EXE).is_file():
        modes.append("exe")
    if not modes:
        if all((folder / x).is_file() for x in MODULES):
            return (), "已找到 Python 模块，请选择配套环境的 python.exe。"
        return (), "需要完整的转换器模块和 Python 环境，或 " + EXE
    return tuple(modes), ""


@dataclass(frozen=True)
class Config:
    root: Path
    python: Path | None
    mode: str
    profile: str = "Natural"
    stamp: str = ""

    @property
    def label(self):
        return MODES[self.mode]

    def inventory(self):
        return ASSETS + (MODULES if self.mode == "python" else (EXE,))

    def fingerprint(self):
        # Detect replacement after user confirmation. This is not a publisher signature.
        h = hashlib.sha256()
        for name in self.inventory():
            p = self.root / name
            if p.resolve() != p or not p.is_file():
                raise MediaError("转换器文件缺失或指向其他目录，请重新配置。")
            s = p.stat()
            h.update(str((p, s.st_ino, s.st_size, s.st_mtime_ns)).encode())
        if self.mode == "python":
            s = self.python.stat()
            h.update(str((self.python, s.st_ino, s.st_size, s.st_mtime_ns)).encode())
        return h.hexdigest()

    def check(self):
        problem = gpu_issue(devices())
        if problem:
            raise MediaError(problem)
        if local(self.root) != self.root or self.profile not in PROFILES:
            raise MediaError("转换器配置无效。")
        modes, reason = available(self.root, self.python)
        if self.mode not in modes:
            raise MediaError(reason or "所选方式不可用，请重新选择。")
        if self.stamp != self.fingerprint():
            raise MediaError("转换器文件已更改，请重新检查并确认目录。")

    def save(self):
        CONFIG.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=CONFIG.parent, encoding="utf8", delete=False
        ) as f:
            json.dump(asdict(self), f, default=str)
        try:
            os.replace(f.name, CONFIG)
        finally:
            Path(f.name).unlink(missing_ok=True)


def load():
    try:
        raw = json.loads(CONFIG.read_text(encoding="utf-8"))
        conf = Config(
            local(raw["root"]),
            local(raw["python"]) if raw["python"] else None,
            raw["mode"],
            raw["profile"],
            raw["stamp"],
        )
        if conf.mode in MODES and conf.profile in PROFILES:
            return conf
    except (ValueError, TypeError, KeyError, OSError, MediaError, RuntimeError):
        pass
    return None


def check_space(job, dest):
    """Conservatively combine simultaneous files on each volume."""
    root = job.neural.root
    m = job.media
    pixels = m.width * m.height * m.fps * job.length
    estimated_clip = int(pixels * 0.85) if job.preview else 0
    source_bytes = estimated_clip or m.path.stat().st_size
    # Compressed intermediate, mux, source copy, private runtime and output.
    rendered = int(pixels * 0.25)
    result = int(job.size[0] * job.size[1] * m.fps * job.length * 0.18) + rendered
    if job.needs_depth:
        result += int(pixels * 0.25)
    tools = sum((root / x).stat().st_size for x in job.neural.inventory())
    volumes = {}
    for path, amount in (
        (root, source_bytes + rendered * 2 + tools),
        (dest, estimated_clip + result),
    ):
        key = path.stat().st_dev
        volumes[key] = (path, amount + volumes.get(key, (None, 0))[1])
    for path, amount in volumes.values():
        free = shutil.disk_usage(path).free
        need = amount + max(128 * 2**20, amount // 10)
        if free < need:
            raise MediaError(
                f"{path.anchor} 空间不足，预计需 {need / 2**30:.1f} GB，可用 {free / 2**30:.1f} GB。请腾出空间或更换目录。"
            )
