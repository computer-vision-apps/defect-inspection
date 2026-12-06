"""Peak memory of this process, as recorded in evaluation reports. Measured on Windows and Linux."""
import ctypes
import sys


def peak_working_set_mib() -> float | None:
    """The most memory this process has used, in MiB, or None on a platform that is not measured."""
    if sys.platform.startswith("linux"):
        import resource  # noqa: PLC0415 - only exists on Unix

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # Linux reports kibibytes
    if sys.platform != "win32":
        return None
    from ctypes import wintypes  # noqa: PLC0415 - only exists on Windows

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
