# SPDX-License-Identifier: MPL-2.0
"""Synthetic A/V integration test. No external media or network needed."""
import sys
import tempfile
import subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.engine import FF, NO_WINDOW, SHADERS, Job, probe, validate
from studio.looks import Look


def run(*items):
    subprocess.run([FF,"-loglevel","error","-nostdin",*items], cwd=SHADERS, check=True,
                   creationflags=NO_WINDOW, timeout=180)


with tempfile.TemporaryDirectory(prefix="OJ audio ") as folder:
    base=Path(folder)
    src=base/"同步 测试.mp4"
    run("-f","lavfi","-i","testsrc2=size=1280x720:rate=30:duration=1.2",
        "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=1.2",
        "-c:v","libx264","-preset","ultrafast","-c:a","aac",src)
    media=probe(src)
    for i in range(3):
        dest=base/f"输出 {i}.mp4"
        job=Job(media,i==2,enhance=False,look=Look(style=i,texture=35,grade=20))
        run(*job.args(dest,nvenc=False))
        result=probe(dest)
        validate(job,result)
        assert result.frames==36 and result.audio=="aac"
        print(i,job.size,result.frames,result.audio,round(result.av_delta-media.av_delta,4))
