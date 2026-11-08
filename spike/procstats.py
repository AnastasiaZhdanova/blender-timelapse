# Process stats for the spike (Windows): private memory, working set, handles, GDI objects.
import ctypes, threading
from ctypes import wintypes

k32 = ctypes.WinDLL("kernel32")
psapi = ctypes.WinDLL("psapi")
user32 = ctypes.WinDLL("user32")
k32.GetCurrentProcess.restype = wintypes.HANDLE


class PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]


psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
user32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]


def stats():
    h = k32.GetCurrentProcess()
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
    hc = wintypes.DWORD()
    k32.GetProcessHandleCount(h, ctypes.byref(hc))
    return {"private_mb": round(pmc.PrivateUsage / 2**20, 1), "ws_mb": round(pmc.WorkingSetSize / 2**20, 1),
            "handles": hc.value, "gdi": user32.GetGuiResources(h, 0), "threads": threading.active_count()}
