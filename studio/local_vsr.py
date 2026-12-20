# SPDX-License-Identifier: MPL-2.0
"""Windows-only render worker. Limit its job to the worker and one encoder.

The NVIDIA driver may otherwise start an online NGX update helper. This job
changes neither the driver configuration nor the user's network settings.
"""

import ctypes as c
import subprocess
from ctypes import wintypes as w

from .engine import NO_WINDOW
from .components import VSR, vsr_status


class BasicLimits(c.Structure):
    _fields_ = [
        ("per_process_time", c.c_int64),
        ("per_job_time", c.c_int64),
        ("flags", w.DWORD),
        ("min_ws", c.c_size_t),
        ("max_ws", c.c_size_t),
        ("active_processes", w.DWORD),
        ("affinity", c.c_size_t),
        ("priority", w.DWORD),
        ("scheduling", w.DWORD),
    ]


class ExtendedLimits(c.Structure):
    _fields_ = [
        ("basic", BasicLimits),
        ("io_counters", c.c_uint64 * 6),
        ("memory_limits", c.c_size_t * 4),
    ]


def run(args):
    if vsr_status():
        return 3
    api = c.WinDLL("kernel32", use_last_error=True)
    api.CreateJobObjectW.restype = w.HANDLE
    api.GetCurrentProcess.restype = w.HANDLE
    api.SetInformationJobObject.argtypes = (w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
    api.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
    job = api.CreateJobObjectW(None, None)
    limits = ExtendedLimits()
    # JOB_OBJECT_LIMIT_ACTIVE_PROCESS and JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
    # The last handle closes at worker exit, including a Qt cancellation.
    limits.basic.flags = 0x8 | 0x2000
    limits.basic.active_processes = 2
    if not (
        job
        and api.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
        and api.AssignProcessToJobObject(job, api.GetCurrentProcess())
    ):
        return 2
    try:
        result = subprocess.run(
            [VSR, *args],
            cwd=VSR.parent,
            check=False,
            creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
    except OSError:
        return 3
    return 0 if result.returncode == 0 else 1
