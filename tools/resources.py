"""Peak process working set on the measured Windows target."""
import ctypes
import os
from ctypes import wintypes


def peak_working_set_mib() -> float | None:
    if os.name != "nt":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("peakWorkingSet", "workingSet", "peakPaged", "paged",
                                                "peakNonPaged", "nonPaged", "pagefile", "peakPagefile")
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    measure = kernel.K32GetProcessMemoryInfo
    measure.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    measure.restype = wintypes.BOOL
    state = Counters()
    size = ctypes.sizeof(state)
    state.cb = size
    return state.peakWorkingSet / 1024**2 if measure(kernel.GetCurrentProcess(), ctypes.byref(state), size) else None
