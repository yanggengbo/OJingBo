# SPDX-License-Identifier: MPL-2.0
"""Only clean a confirmed, unchanged snapshot of files owned by OJingBo."""

import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

import psutil


# Parent directory for the developer copy. Portable installations never search
# other drives or use the process working directory to discover a project.
def project_root():
    if getattr(sys, "frozen", False):
        return None
    root = Path(__file__).absolute().parents[1]
    if (root / "studio/window.py").is_file() and (root / ".ojingbo-cache.tsv").is_file():
        return root
    return None


def human_size(n):
    size = float(n)
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or suffix == "TiB":
            return f"{size:.0f} B" if suffix == "B" else f"{size:.2f} {suffix}"
        size /= 1024


@dataclass(frozen=True)
class Entry:
    group: str
    path: Path
    size: int
    modified: int
    device: int
    inode: int

    @property
    def identity(self):
        return (self.size, self.modified, self.device, self.inode)


@dataclass(frozen=True)
class Selection:
    session: Path
    current: tuple
    output: Path | None
    protected: tuple
    project: Path | None


@dataclass(frozen=True)
class Snapshot:
    items: tuple
    warnings: tuple


@dataclass(frozen=True)
class Result:
    count: int
    size: int
    skipped: int


PARTIAL = re.compile(r"\.ojb-([1-9]\d{0,9})-[0-9a-f]{32}\.partial\.(?:mp4|nut)")
SESSION = re.compile(r"OJingBo_([1-9]\d{0,9})_[a-z0-9_]{8}")


def safe_folder(path):
    # Refuse directory junctions and symbolic links, including ancestors.
    try:
        return (
            path.is_absolute()
            and path.resolve(strict=True) == path
            and path.is_dir()
            and not path.is_junction()
        )
    except (OSError, RuntimeError, ValueError):
        return False


def candidate(group, path, protected):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or path in protected
    ):
        return None
    return Entry(group, path, info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)


def project_items(project, protected):
    """A local inventory lists this project's historical benchmark files.

    Do not infer ownership from .mp4, executable names or the directory name.
    Unlisted files and replacements in the same location remain untouched.
    """
    root = project / ".cache"
    if not root.exists():
        return
    if not safe_folder(root):
        raise ValueError("缓存路径不安全")
    index = project / ".ojingbo-cache.tsv"
    if index.is_symlink() or index.stat().st_size > 2_000_000:
        raise ValueError("清单不可用")
    # If someone launched an old build from inside .cache, leave that build alone.
    active_build = False
    for proc in psutil.process_iter(["name", "exe"]):
        name = proc.info.get("name") or ""
        if name.lower() == "ojingbo.exe":
            exe = proc.info.get("exe")
            if not exe or Path(exe).is_relative_to(root):
                active_build = True
                break
    checked = set()
    for line in index.read_text(encoding="utf-8").splitlines():
        raw, *identity = line.split("\t")
        rel = Path(raw)
        if not rel.parts or rel.anchor or ".." in rel.parts or ":" in raw:
            continue
        if active_build and rel.parts[0] == "first-release-2.0":
            continue
        path = root / rel
        if path.parent not in checked:
            if not safe_folder(path.parent):
                continue
            checked.add(path.parent)
        try:
            group = "sample" if path.suffix.lower() in {".mp4", ".nut"} else "build"
            item = candidate(group, path, protected)
        except FileNotFoundError:
            continue
        if item and item.identity == tuple(map(int, identity)):
            yield item


def collect(scope):
    items = {}
    warnings = []
    protected = set()
    for p in scope.protected:
        if p:
            protected.add(p.absolute())
            try:
                protected.add(p.resolve())
            except (OSError, RuntimeError):
                pass

    def partials(folder, group, pid=None):
        if not safe_folder(folder):
            return
        for path in folder.glob(".ojb-*.partial.*"):
            match = PARTIAL.fullmatch(path.name)
            if not match:
                continue
            owner = int(match[1])
            if pid is not None and owner != pid:
                continue
            if group == "preview":
                if path not in scope.current:
                    continue
            elif owner > 2**31 - 1 or psutil.pid_exists(owner):
                continue
            try:
                entry = candidate(group, path, protected)
                if entry:
                    items[path] = entry
            except FileNotFoundError:
                pass

    try:
        partials(scope.session, "preview", os.getpid())
        base = scope.session.parent
        if safe_folder(base):
            for sub in base.glob("OJingBo_*"):
                match = SESSION.fullmatch(sub.name)
                if match and sub != scope.session:
                    partials(sub, "orphan", int(match[1]))
        if scope.output and scope.output != scope.session:
            partials(scope.output, "orphan")
    except (OSError, ValueError, psutil.Error):
        warnings.append("部分临时目录无法访问")
    if scope.project:
        try:
            for item in project_items(scope.project, protected):
                items[item.path] = item
        except (OSError, ValueError, psutil.Error):
            warnings.append("部分开发缓存无法核实，已跳过")
    return Snapshot(tuple(items.values()), tuple(warnings))


def clean(scope, confirmed):
    # Never expand a confirmation to files that appeared while the dialog was open.
    valid = set(collect(scope).items)
    chosen = set(confirmed)
    count = size = 0
    for item in chosen.intersection(valid):
        try:
            p = item.path
            if not safe_folder(p.parent) or candidate(item.group, p, ()) != item:
                continue
            p.unlink()
            count += 1
            size += item.size
        except (OSError, ValueError):
            continue
    return Result(count, size, len(chosen) - count)
