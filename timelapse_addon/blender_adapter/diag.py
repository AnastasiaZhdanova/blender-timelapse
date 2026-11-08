"""Process statistics for the optional diagnostics log (Windows; returns {} elsewhere)."""
import sys
import threading

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32")
    _psapi = ctypes.WinDLL("psapi")
    _user32 = ctypes.WinDLL("user32")
    _k32.GetCurrentProcess.restype = wintypes.HANDLE

    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t)]

    _psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    _k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]


def process_stats():
    out = {"threads": threading.active_count()}
    if sys.platform != "win32":
        return out
    try:
        h = _k32.GetCurrentProcess()
        pmc = _PMC()
        pmc.cb = ctypes.sizeof(_PMC)
        _psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
        hc = wintypes.DWORD()
        _k32.GetProcessHandleCount(h, ctypes.byref(hc))
        out.update(private_mb=round(pmc.PrivateUsage / 2**20, 1), handles=hc.value,
                   gdi=_user32.GetGuiResources(h, 0))
    except Exception:
        pass
    return out
