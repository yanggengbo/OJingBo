# SPDX-License-Identifier: MPL-2.0
"""Run the manual cleanup UI on a synthetic preview inside its own temp directory."""
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QApplication,QMessageBox

from studio.window import Window
from studio.engine import FF,NO_WINDOW
from studio.cache_dialog import CacheDialog

app=QApplication([])
app.setStyle("Fusion")
win=Window()
win.setAttribute(Qt.WA_DontShowOnScreen)
errors=[]
win.dialog=lambda *args,**kwargs:errors.append(args)
win.show()

def wait(test):
    deadline=time.monotonic()+45
    while not test():
        app.processEvents()
        time.sleep(.015)
        if errors: raise RuntimeError(errors)
        if time.monotonic()>deadline:raise TimeoutError(win.status.text())
    app.processEvents()

def confirm_test_only():
    box=app.activeModalWidget()
    if isinstance(box,QMessageBox):
        assert box.defaultButton().text()=="取消"
        for button in box.buttons():
            if button.text()=="确认清理":
                button.click()
                return
        box.reject()

with tempfile.TemporaryDirectory(prefix="OJingBo-UI-test-") as tmp:
    root=Path(tmp)
    src=root/"测试片.mp4"
    subprocess.run([FF,"-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=640x360:d=2:r=30","-c:v","libx264",src],check=True,creationflags=NO_WINDOW)
    try:
        wait(lambda:win.powered)
        win.open_file(src)
        wait(lambda:win.media and win.view.img.width()>0)
        win.player.setPosition(500)
        win.on_position(500)
        win.preview.click()
        assert not win.settings.isEnabled()
        wait(lambda:win.pair and win.displayed>=0)
        win.player.pause()
        files={win.temp_preview,win.raw_preview}
        assert all(p.is_relative_to(Path(win.cache.name)) for p in files)
        with patch("studio.cache_store.project_root",return_value=None):
            dlg=CacheDialog(win)
        dlg.setAttribute(Qt.WA_DontShowOnScreen)
        dlg.show()
        wait(lambda:dlg.worker is None)
        assert not dlg.boxes["preview"].isChecked()
        for key,box in dlg.boxes.items():box.setChecked(key=="preview")
        assert {x.path for x in dlg.selection()}==files
        QTimer.singleShot(40,confirm_test_only)
        dlg.clear_btn.click()
        wait(lambda:dlg.worker is None)
        print(dlg.feedback.text(),flush=True)
        assert not any(p.exists() for p in files) and src.exists()
        assert not win.pair and win.preview_start is None
        assert not dlg.clear_btn.isEnabled()
        wait(lambda:abs(win._position-500)<80)
        dlg.close()
        win.preview.click()
        wait(lambda:win.pair and win.displayed>=0)
        print("preview rebuilt",win.preview_start,flush=True)
        assert abs(win.preview_start-.5)<.08
    finally:
        win.close()
        wait(lambda:not win.isVisible())

