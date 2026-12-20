# SPDX-License-Identifier: MPL-2.0
"""Assemble a checked runtime. Only release files go in this directory."""
from pathlib import Path
import hashlib
import shutil
import sys
import zipfile

BASE = Path(__file__).resolve().parents[1]


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def package(folder, output):
    for raw in ("LICENSE", "docs/SOURCE.md", "docs/使用说明.txt", "deploy/Shortcut.ps1"):
        shutil.copyfile(BASE / raw, folder / Path(raw).name)
    manifest = folder / "distribution.sha256"
    entries = sorted(f for f in folder.rglob("*") if f.is_file() and f != manifest)
    with manifest.open("w", encoding="utf-8",newline="\n") as stream:
        for path in entries:
            rel = path.relative_to(folder).as_posix()
            if (path.is_symlink() or path.suffix.lower() in {".mp4",".nut",".mov",".mkv",".log",".tsv",".env",".pem",".lnk"}
                    or "vsr" in path.parts or path.name.lower() in {"nvngx_vsr.dll","nvencc64.exe",
                    "dlss5videoconverter.exe","nvngx.dll","nvngx_dlssnr.dll","neural.json"}
                    or path.name == "测试记录.md"):
                raise ValueError(rel)
            stream.write(f"{sha256(path)}  {rel}\n")
    output.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(output/"OJingBo-Portable.zip","w",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in [manifest, *entries]:
            z.write(p,"OJingBo/"+p.relative_to(folder).as_posix())


if __name__ == "__main__":
    package(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
