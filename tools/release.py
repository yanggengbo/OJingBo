# SPDX-License-Identifier: MPL-2.0
"""Export only known public project inputs, never the current working tree or history."""
from pathlib import Path
import argparse
import json
import re
import sys
import shutil
import zipfile
from payload import sha256

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.brand import VERSION

ROOT_FILES = ("main.py", "OJingBo.spec", "requirements.txt", "Install.ps1", "build.ps1",
              "README.md", "LICENSE", "AGENTS.md", ".gitignore", ".gitattributes")
ASSETS = ("icon.svg", "icon-small.svg", "icon.ico", "icon.png", "whale-light.png", "whale-dark.png", "components.json", "release.json",
          "shaders/restore.glsl", "shaders/upscale.glsl")
OTHER = ("tests/installer_sandbox.ps1", "tests/release_fixture.ps1",
         "deploy/installer.nsi", "deploy/SetupBridge.cs", "deploy/Shortcut.ps1",
         "docs/SOURCE.md", "docs/使用说明.txt", "docs/RELEASE.md", "docs/light.png", "docs/dark.png",
         "tools/build_icon.py", "tools/payload.py", "tools/release.py")
MODULES = ("__init__ brand cache_dialog cache_store chrome components controls depth diagnostics "
           "engine local_vsr looks neural neural_dialog neural_runner pairs tasks theme visual window").split()
TESTS = ("audio_export cache_preview check_icon portable neural_flow test_neural test_cache test_distribution "
         "test_engine test_looks test_theme test_vsr").split()


def sources():
    for name in [*ROOT_FILES,*OTHER,*("resources/"+a for a in ASSETS),
                 *("studio/"+a+".py" for a in MODULES), *("tests/"+a+".py" for a in TESTS)]:
        yield ROOT / name
    for p in sorted((ROOT/"resources/licenses").rglob("*")):
        if p.is_file() and (p.suffix.lower() in (".md",".rst",".txt") or p.name in
                            ("LICENSE","COPYING","ONNXRuntime-LICENSE")):
            yield p


def make_source(target):
    with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sources():
            if not p.is_file() or p.resolve() != p.absolute() or p.is_symlink():
                raise ValueError(p.name)
            if p.suffix not in {".png",".ico"}:
                data=p.read_text("utf-8-sig")
                if re.search(r"(?i)[a-z]:[\\/](users|documents and settings|deepseek harness)[\\/]|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[a-zA-Z0-9]{36}",data):
                    raise ValueError(f"Review local information in {p.name}")
            z.write(p,"OJingBo/"+p.relative_to(ROOT).as_posix())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("app",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    out=args.out.resolve()
    repo=json.loads((ROOT/"resources/release.json").read_text("utf-8-sig"))["repository"]
    if repo and repo != "yanggengbo/-" and not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/OJingBo",repo):
        raise ValueError("Invalid repository name")
    meta=dict(version=VERSION, arch="win-x64", repository=repo,
              exeSha256=sha256(args.app/"OJingBo.exe"),
              inventorySha256=sha256(args.app/"distribution.sha256"))
    (out/"release.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")
    make_source(out/"OJingBo-Source.zip")
    shutil.copyfile(ROOT/"Install.ps1",out/"Install.ps1")
    lines=[]
    for name in ("OJingBo-Setup.exe","OJingBo-Portable.zip","OJingBo-Source.zip","Install.ps1","release.json"):
        file=out/name
        if not 0<file.stat().st_size<2**31:
            raise ValueError(name)
        lines.append(f"{sha256(file)}  {name}\n")
    (out/"SHA256SUMS.txt").write_text("".join(lines),encoding="ascii",newline="\n")
    print(f"Version {VERSION}. Verify third-party distribution before publication.")


if __name__=="__main__":
    main()
