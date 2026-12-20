# SPDX-License-Identifier: MPL-2.0
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_delvewheel_libs_directory
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct,
    VarFileInfo, VarStruct
)

base = Path(SPECPATH)
sys.path.insert(0, str(base))
from studio.brand import APP_ID, ENGLISH, NAME, VERSION
from studio.components import RES, PIN, verify

verify(RES, 'core')
av_data, av_bins = collect_delvewheel_libs_directory("av")
files = [*PIN["core"], "components.json", "release.json", "icon.ico", "icon.png"]
files += [p.relative_to(RES).as_posix() for p in (RES / 'licenses').rglob('*')
          if p.is_file() and p.suffix.lower() in ('', '.txt', '.rst', '.md')]
assets = [(str(RES / item), (Path('resources') / item).parent.as_posix()) for item in files]
v = tuple(int(i) for i in VERSION.split(".")) + (0,)
metadata = dict(FileDescription=NAME+" · 本地 AI 视频修复", FileVersion=VERSION,
                InternalName=APP_ID, OriginalFilename=APP_ID+".exe",
                ProductName=NAME+" / "+ENGLISH, ProductVersion=VERSION)
version = VSVersionInfo(ffi=FixedFileInfo(filevers=v, prodvers=v, mask=63, flags=0, OS=0x40004, fileType=1),
    kids=[StringFileInfo([StringTable('080404b0', [StringStruct(k, val) for k,val in metadata.items()])]),
          VarFileInfo([VarStruct('Translation',[2052,1200])])])
a = Analysis([str(base/"main.py")], pathex=[str(base)],
    binaries=av_bins+collect_dynamic_libs('onnxruntime'), datas=av_data+assets,
    hiddenimports=[], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=["sympy","onnx","torch","matplotlib","pandas","scipy","PySide6.QtWebEngineCore",
              "PySide6.QtWebEngineWidgets","PySide6.QtPdf","PySide6.QtQml","PySide6.QtQuick",
              "PySide6.QtOpenGLWidgets","tkinter"], noarchive=False)
# Only ship the desktop widgets and multimedia stack used by the application.
# Qt discovers extra modules via plugins even when Python imports are excluded.
def used(entry):
    name = Path(entry[0]).name.lower()
    return (name not in {"qpdf.dll", "qt6pdf.dll", "qtvirtualkeyboardplugin.dll",
                         "qt6virtualkeyboard.dll"}
            and not name.startswith(("qt6qml", "qt6quick", "opencv_videoio_ffmpeg")))

a.binaries = [entry for entry in a.binaries if used(entry)]
a.datas = [entry for entry in a.datas if used(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=APP_ID, console=False,
          version=version, upx=False, strip=False, icon=str(RES/"icon.ico"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP_ID)
