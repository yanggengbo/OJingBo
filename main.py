# SPDX-License-Identifier: MPL-2.0
"""哦~鲸播 Windows entry point."""

import os
import sys
from pathlib import Path
from studio.brand import TITLE, APP_ID, VERSION

os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.ffmpeg.*=false")


def main():
    if sys.argv[1:2] == ["--local-depth"]:
        import traceback

        try:
            from studio.depth import run

            return run(sys.argv[2:])
        except Exception:
            traceback.print_exc()
            return 1
    if sys.argv[1:2] == ["--local-vsr"]:
        from studio.local_vsr import run

        return run(sys.argv[2:])
    import logging
    from logging.handlers import RotatingFileHandler

    try:
        logs = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_ID
        logs.mkdir(exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            handlers=[
                RotatingFileHandler(
                    logs / "jobs.log", maxBytes=512000, backupCount=2, encoding="utf8"
                )
            ],
            format="%(asctime)s %(message)s",
        )
    except OSError:
        pass
    from PySide6.QtWidgets import QApplication

    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OJingBo.Desktop")
    if sys.argv[1:2] == ["--configure-vsr"]:
        from studio.components import configure
        return configure(sys.argv[2:])
    from studio.visual import app_icon
    from studio.window import Window

    if sys.argv[1:2] not in (["--quick-test"], ["--self-test"]):
        from studio.components import VSR, configure
        if not VSR.is_file():
            configure()
    app = QApplication([sys.argv[0]])
    app.setApplicationName(TITLE)
    app.setApplicationVersion(VERSION)
    app.setOrganizationName(APP_ID)
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    if sys.argv[1:2] in (["--self-test"], ["--quick-test"]):
        from studio.diagnostics import run

        return run(app, sys.argv[1] == "--quick-test", sys.argv[2:])
    window = Window()
    args = sys.argv[1:]
    if args and Path(args[0]).is_file():
        window.queued = Path(args[0]).absolute()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
