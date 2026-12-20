# SPDX-License-Identifier: MPL-2.0
"""Only import the known runtime files from a local, user-supplied distribution.

No downloader or driver changes. Never search for executables in the current
working directory, and never run the input copy of NVEncC.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from .brand import BASE, APP_ID

RES = BASE / "resources"
PIN = json.loads((RES / "components.json").read_text("utf-8"))
DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_ID
DIRECTORY = DATA / "components" / "vsr-9.44"
VSR = DIRECTORY / "NVEncC64.exe"


@lru_cache(maxsize=128)
def _hash(path, size, mtime, inode):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(folder, group, strict=False):
    """No execution before the pinned inventory matches."""
    files = PIN[group]
    if strict and (folder.is_symlink() or folder.is_junction()
                   or {p.name for p in folder.iterdir()} != set(files)):
        raise ValueError("组件目录含未识别文件或缺少文件")
    for name, expected in files.items():
        path = folder / name
        info = path.stat()
        if path.is_symlink() or _hash(path, info.st_size, info.st_mtime_ns, info.st_ino) != expected:
            raise ValueError(f"组件校验不通过  {name}")


@lru_cache(maxsize=1)
def has_rtx():
    smi = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/nvidia-smi.exe"
    try:
        result = subprocess.run([smi, "--query-gpu=name", "--format=csv,noheader"],
                                capture_output=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW)
        return not result.returncode and b"RTX" in result.stdout.upper()
    except (OSError, subprocess.TimeoutExpired):
        return False


def vsr_status():
    if os.environ.get("OJINGBO_BASE_ONLY") == "1":
        return "当前使用基础版"
    if not has_rtx():
        return "未检测到兼容的 RTX 显卡或驱动"
    if not VSR.is_file():
        return "未配置可用的 NVIDIA 增强组件"
    try:
        verify(DIRECTORY, "vsr", strict=True)
    except (OSError, ValueError):
        return "NVIDIA 增强组件不完整或校验失败"
    return ""


def configure(args=()):
    """Return 0 for ready, 2 for optional component absent, 3 for invalid."""
    if not vsr_status():
        return 0
    if not has_rtx() or os.environ.get("OJINGBO_BASE_ONLY") == "1":
        return 2
    candidates = [Path(p) for p in args]
    if provided := os.environ.get("OJINGBO_VSR_SOURCE"):
        candidates.append(Path(provided))
    candidates += [RES / "vsr", DATA / "imports/vsr"]
    candidates += [d for part in os.get_exec_path() if (d := Path(part)).is_absolute()
                   and (d / "NVEncC64.exe").is_file()]
    code = 2
    for candidate in candidates:
        if not candidate.is_absolute() or not candidate.is_dir():
            continue
        try:
            verify(candidate, "vsr")
            DIRECTORY.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.TemporaryDirectory(dir=DIRECTORY.parent) as tmp:
                stage = Path(tmp) / "new"
                stage.mkdir()
                for name in PIN["vsr"]:
                    shutil.copyfile(candidate / name, stage / name)
                verify(stage, "vsr", strict=True)
                # On Windows rename refuses to replace existing folders.
                stage.rename(DIRECTORY)
            return 0
        except (ValueError, OSError):
            code = 3
    return code
