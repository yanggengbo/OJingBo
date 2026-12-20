# SPDX-License-Identifier: MPL-2.0
"""Identity shared by Qt, the Windows build and both diagnostic modes."""

import json
import sys
from pathlib import Path

APP_ID = "OJingBo"
NAME = "哦~鲸播"
ENGLISH = "O~JingBo"
VERSION = "2.2.0"
TITLE = f"{NAME} {VERSION}"
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))


def release_info():
    try:
        repo = json.loads((BASE / "resources/release.json").read_text("utf-8"))["repository"]
    except (OSError, KeyError, ValueError):
        repo = ""
    if repo:
        return f"官方发布与源码  https://github.com/{repo}/releases/tag/v{VERSION}"
    return "当前为本地构建，尚未公开发布。"
