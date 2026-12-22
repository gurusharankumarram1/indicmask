"""CLI timing and peak process memory in an isolated interpreter."""

from __future__ import annotations

import ctypes
import json
import sys
import time
from ctypes import wintypes

from indicmask.cli import main

MB = 1024 * 1024


class _Counters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


if sys.platform == "win32":

    def peak_memory_mb() -> float:
        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_Counters),
            wintypes.DWORD,
        ]
        process = kernel.GetCurrentProcess()
        if not psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
            raise OSError("GetProcessMemoryInfo failed")
        return float(counters.PeakWorkingSetSize) / MB

else:

    def peak_memory_mb() -> float:
        import resource  # noqa: PLC0415

        peak = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return peak / MB if sys.platform == "darwin" else peak / 1024


if __name__ == "__main__":
    start = time.perf_counter()
    status = main(["mask", "-"])
    elapsed = time.perf_counter() - start
    if status:
        raise SystemExit(status)
    print(json.dumps([elapsed, peak_memory_mb()]), file=sys.stderr)
