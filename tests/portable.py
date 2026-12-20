# SPDX-License-Identifier: MPL-2.0
"""Smoke-test the portable executable with an isolated cache and sample its process tree's sockets.

psutil is an optional test-only dependency. No network settings are changed.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil


def run(exe):
    with tempfile.TemporaryDirectory(prefix="OJingBo Clean ") as tmp:
        env = dict(os.environ)
        env.update(
            TEMP=tmp,
            TMP=tmp,
            APPDATA=tmp,
            LOCALAPPDATA=tmp,
            PYTHONPATH="",
            PYTHONHOME="",
            PATH=os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"],
        )
        if "--expect-vsr" in sys.argv:
            env["LOCALAPPDATA"] = os.environ["LOCALAPPDATA"]
        p = subprocess.Popen(
            [str(exe.resolve()), "--self-test", str(Path(tmp) / "OJingBo-self-test.json")],
            cwd=tmp,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        deadline = time.monotonic() + 230
        observed = set()
        detected = set()
        samples = 0
        while p.poll() is None:
            if time.monotonic() > deadline:
                p.kill()
                raise TimeoutError("Self-test did not complete")
            try:
                root = psutil.Process(p.pid)
                for proc in [root, *root.children(recursive=True)]:
                    name = proc.name()
                    observed.add(name)
                    for socket in proc.net_connections(kind="inet"):
                        if socket.raddr:
                            detected.add(name)
            except psutil.NoSuchProcess:
                pass
            samples += 1
            time.sleep(0.12)
        report = json.loads(
            (Path(tmp) / "OJingBo-self-test.json").read_text(encoding="utf-8")
        )
        print(
            json.dumps(
                {
                    "result": report,
                    "observed": sorted(observed),
                    "samples": samples,
                    "remote": sorted(detected),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        assert p.returncode == 0 and report["ok"] and not detected
        if "--expect-vsr" in sys.argv[2:]:
            assert [item["actual"] for item in report["engines"]] == [
                "NVIDIA VSR"
            ] * 4 + ["Anime4K"] * 2
            assert not any(item["fallback"] for item in report["engines"])


if __name__ == "__main__":
    run(Path(sys.argv[1]))
