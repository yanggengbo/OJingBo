# SPDX-License-Identifier: MPL-2.0
"""Use inert stand-ins for both interfaces and real Qt, FFmpeg and timeline checks."""

import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from itertools import product
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from studio import neural as nr
from studio import neural_runner as runner
from studio.engine import FF, Job, probe, validate
from studio.looks import Look
from studio.tasks import Render

CORE = """
import json, shutil, threading, time
from pathlib import Path
from types import SimpleNamespace
ConversionOptions=SimpleNamespace
gpu="NVIDIA GeForce RTX 5080"
stop=threading.Event()
def cancel_active_job():
    stop.set()
def convert_video(path,options,tick):
    out=Path.cwd()/"outputs"
    out.mkdir()
    tick(.35,"working")
    if options.profile=="Extreme / Overdrive":
        stop.wait(10)
        raise RuntimeError("cancelled")
    f=out/"sample.mp4"
    shutil.copyfile(path,f)
    report=f.with_suffix(".mp4.report.json")
    n=6
    report.write_text(json.dumps(dict(input=path,output=str(f),frames_processed=n,options=vars(options),
        status="success",feature_18_confirmed=True,gpu=dict(name=gpu),successful_direct_evaluations=n)))
    return SimpleNamespace(output_path=str(f), report_path=str(report),frames=n,gpu=gpu)
"""

SERVER = """
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import sys
state=dict(running=False,progress=0,done=False,ok=False,result=None)
def compute(body):
    path=body.pop("path")
    try:
        r=convert_video(path,ConversionOptions(**body),lambda *x:None)
        state.update(done=True,running=False,ok=True,progress=1,result=dict(output=r.output_path,report=r.report_path,frames=r.frames,gpu=gpu))
    except Exception:
        state.update(done=True,running=False,ok=False,error="cancelled")
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        obj={"ok":True}
        if self.path=="/api/status": obj=state.copy()
        elif self.path=="/api/gpu": obj["name"]=gpu
        elif self.path=="/api/render":
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state.update(running=True,progress=.35)
            threading.Thread(target=compute,args=(body,),daemon=True).start()
        elif self.path=="/api/exit": threading.Timer(.05,self.server.shutdown).start()
        elif self.path=="/api/cancel": cancel_active_job()
        elif self.path!="/api/heartbeat": raise ValueError()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())
    do_POST=do_GET
ThreadingHTTPServer(("127.0.0.1",int(sys.argv[1])),Handler).serve_forever()
"""


def run():
    app = QApplication([])
    with tempfile.TemporaryDirectory(prefix="OJ 模拟 ") as folder:
        path = Path(folder).resolve()
        sample = path / "有声 片段.mp4"
        subprocess.run(
            [
                str(FF),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x360:rate=12:duration=0.5",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=220:duration=0.5",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "aac",
                str(sample),
            ],
            check=True,
        )
        source = probe(sample)
        for file in (*nr.ASSETS, *nr.MODULES, nr.EXE):
            f = path / file
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(CORE if f.name == "core.py" else "", encoding="utf8")
        real = runner.launch

        def fake_launch(cmd, folder, piped):
            if not piped:
                cmd = [
                    sys._base_executable,
                    "-I",
                    "-c",
                    CORE + SERVER,
                    str(runner.PORT),
                ]
            return real(cmd, folder, piped)

        render = Render()
        outcomes = []
        render.completed.connect(lambda job, out: outcomes.append(out))
        render.failed.connect(lambda msg, detail: outcomes.append((msg, detail)))
        render.cancelled.connect(lambda: outcomes.append("cancelled"))
        render.neural_progress.connect(
            lambda s, p: (
                render.stop()
                if render.job
                and render.job.neural.profile == "Extreme / Overdrive"
                and p > 0
                else None
            )
        )
        with (
            patch.object(nr, "devices", return_value=("NVIDIA GeForce RTX 5080",)),
            patch.object(runner, "launch", fake_launch),
        ):
            for mode, uhd, effects, preview in [
                *product(nr.MODES, [False, True], [False, True], [False, True]),
                ("python", 0, 0, "cancel"),
                ("exe", 0, 0, "cancel"),
            ]:
                cancel = preview == "cancel"
                cfg = nr.Config(
                    path,
                    Path(sys.executable),
                    mode,
                    "Extreme / Overdrive" if cancel else "Natural",
                )
                cfg = replace(cfg, stamp=cfg.fingerprint())
                job = Job(
                    source,
                    bool(uhd),
                    0.0 if preview else None,
                    look=Look(bloom=12, texture=40),
                    neural=cfg,
                    filters=bool(effects),
                )
                outcomes.clear()
                render.start(job, path, nvenc=False)
                deadline = time.monotonic() + 45
                while not outcomes and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.01)
                assert outcomes, (render.stage, "timeout")
                output = outcomes[0]
                assert not list(path.glob(".ojb-render-*"))
                if cancel:
                    assert output == "cancelled", output
                else:
                    assert isinstance(output, Path), output
                    result = probe(output)
                    assert (
                        result.audio
                        and result.frames == 6
                        and result.width == (3840 if uhd else 640)
                    )
                    validate(job, result)
                    assert "第三方" in render.engine and not render.fallback
                print("PASS", mode, uhd, effects, preview, flush=True)


if __name__ == "__main__":
    run()
