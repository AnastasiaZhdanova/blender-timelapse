# S8: enable/disable the probe extension N times, Reload Scripts, file load mid-session.
# Checks handler/timer/thread/file/GDI/handle residue and process memory after each step.
import bpy, sys, os, json, time, threading, ctypes, gc
from ctypes import wintypes

MOD = "bl_ext.user_default.tl_probe"
N = int(os.environ.get("S8_N", "20"))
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


def proc_stats():
    h = k32.GetCurrentProcess()
    pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
    psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
    hc = wintypes.DWORD()
    k32.GetProcessHandleCount(h, ctypes.byref(hc))
    return {"private_mb": round(pmc.PrivateUsage / 2**20, 1), "ws_mb": round(pmc.WorkingSetSize / 2**20, 1),
            "handles": hc.value, "gdi": user32.GetGuiResources(h, 0), "user": user32.GetGuiResources(h, 1),
            "threads": threading.active_count(), "py_objs": len(gc.get_objects())}


def audit():
    A = sys.modules.get("_tl_probe_audit")
    if A is None:
        return {"audit": None}
    leftover = {"handler": 0, "timer": 0, "thread": 0, "file": 0}
    for kind, obj in A.acquired:
        if kind == "handler" and obj[1] in obj[0]:
            leftover["handler"] += 1
        elif kind == "timer" and bpy.app.timers.is_registered(obj):
            leftover["timer"] += 1
        elif kind == "thread" and obj[2].is_alive():
            leftover["thread"] += 1
        elif kind == "file" and not obj.closed:
            leftover["file"] += 1
    probe_handlers = sum(1 for f in bpy.app.handlers.depsgraph_update_post if getattr(f, "__name__", "") == "on_dg")
    return {"registers": A.registers, "unregisters": A.unregisters, "acquired": len(A.acquired),
            "leftover_live": leftover, "dg_handlers_named_on_dg": probe_handlers,
            "errors": getattr(A, "last_unregister_errors", None), "calls": dict(A.callback_calls)}


res = {"steps": []}


def step(name):
    gc.collect()
    s = {"step": name, "enabled": MOD in bpy.context.preferences.addons, **proc_stats(), **audit()}
    res["steps"].append(s)
    print("S8", json.dumps({k: s[k] for k in ("step", "enabled", "private_mb", "handles", "gdi", "threads", "leftover_live", "dg_handlers_named_on_dg") if k in s}), flush=True)


def seq():
    yield "baseline"
    bpy.ops.extensions.repo_refresh_all()
    for i in range(N):
        bpy.ops.preferences.addon_enable(module=MOD)
        yield f"enabled_{i}"
        bpy.ops.preferences.addon_disable(module=MOD)
        yield f"disabled_{i}"
    bpy.ops.preferences.addon_enable(module=MOD)
    yield "enabled_before_reload"
    bpy.ops.script.reload()
    yield "after_reload_scripts"
    bpy.ops.wm.open_mainfile(filepath="D:/TimelapseSpike/scenes/sculpt_1m.blend")
    yield "after_file_load"
    bpy.ops.preferences.addon_disable(module=MOD)
    yield "final_disabled"


G = seq()


def tick():
    try:
        name = next(G)
    except StopIteration:
        with open("D:/TimelapseSpike/logs/s8_cycle.json", "w") as f:
            json.dump(res, f, indent=1)
        bpy.ops.wm.quit_blender()
        return None
    step(name)
    return 1.2


bpy.app.timers.register(tick, first_interval=2.0, persistent=True)
