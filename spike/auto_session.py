# Automated stand-in for the owner's manual session (Checkpoint A).
# Same engine as manual_session.py, driven by simulated input, plus window tests
# (occluded, minimized, partly off-screen, second monitor) and a main-thread stall meter.
#   AUTO=model|sculpt AUTO_REC=1|0 run_blender.sh --enable-event-simulate <scene> --python spike/auto_session.py
import bpy, sys, os, time, json, ctypes
from ctypes import wintypes
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe, wincap
import manual_session as ms
from simdrive import Driver, step_block, key, drag, move_to, path, at_pos, wait, mark, call

AUTO = os.environ.get("AUTO", "model")
REC = os.environ.get("AUTO_REC", "1") == "1"
user32 = wincap.user32
SW_MINIMIZE, SW_RESTORE = 6, 9
SWP_NOSIZE, SWP_NOZORDER = 0x1, 0x4
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                   wintypes.HINSTANCE, wintypes.LPVOID]
user32.DestroyWindow.argtypes = [wintypes.HWND]
st = {"gaps": [], "last_tick": None, "strokes": {}, "occ": None}


# ---------- main-thread stall meter (spike instrumentation only)
def meter():
    t = time.perf_counter()
    if st["last_tick"] is not None:
        st["gaps"].append((t - st["last_tick"]) * 1000)
    st["last_tick"] = t
    return 0.01


def hwnd():
    return next(h for h, c in wincap.blender_hwnds() if c.startswith("GHOST"))


def monitors():
    out = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hm, hdc, r, lp):
        rr = r.contents
        out.append((rr.left, rr.top, rr.right, rr.bottom))
        return True
    user32.EnumDisplayMonitors(None, None, PROC(cb), 0)
    return out


def wrect():
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd(), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def win_action(name):
    def f():
        h = hwnd()
        probe.log("WINTEST", name=name, rect=wrect(), monitors=monitors())
        if name == "occlude_on":
            l, t, r, b = wrect()
            WS_POPUP, WS_VISIBLE, WS_EX_TOPMOST = 0x80000000, 0x10000000, 0x8
            st["occ"] = user32.CreateWindowExW(WS_EX_TOPMOST, "STATIC", "occluder", WS_POPUP | WS_VISIBLE,
                                               l + (r - l) // 3, t + (b - t) // 4, (r - l) // 2, (b - t) // 2,
                                               None, None, None, None)
        elif name == "occlude_off":
            user32.DestroyWindow(st["occ"])
        elif name == "minimize":
            user32.ShowWindow(h, SW_MINIMIZE)
        elif name == "restore":
            user32.ShowWindow(h, SW_RESTORE)
        elif name == "offscreen_partial":
            st["orig"] = wrect()
            l, t, r, b = st["orig"]
            mon = monitors()
            minx = min(m[0] for m in mon)
            user32.SetWindowPos(h, None, minx - (r - l) // 2, t, 0, 0, SWP_NOSIZE | SWP_NOZORDER)
        elif name == "second_monitor":
            l, t, r, b = st["orig"]
            mon = monitors()
            other = [m for m in mon if not (m[0] <= l + 50 < m[2] and m[1] <= t + 50 < m[3])]
            if other:
                m = other[0]
                user32.ShowWindow(h, SW_RESTORE)
                user32.SetWindowPos(h, None, m[0] + 20, m[1] + 20, 0, 0, SWP_NOSIZE | SWP_NOZORDER)
            probe.log("WINTEST_second_monitor", target=other[:1], rect=wrect())
        elif name == "back_home":
            l, t, r, b = st["orig"]
            user32.SetWindowPos(h, None, l, t, 0, 0, SWP_NOSIZE | SWP_NOZORDER)
        return 0.8
    return f


def tool(idname):
    def f():
        win, area, reg = Driver.view3d()
        with bpy.context.temp_override(window=win, area=area, region=reg):
            bpy.ops.wm.tool_set_by_id(name=idname)
    return f


def gizmo_drag():
    """Drag the move-gizmo centre of the active object (real event path)."""
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    win, area, reg = Driver.view3d()
    ob = bpy.context.active_object
    p = location_3d_to_region_2d(reg, area.spaces.active.region_3d, ob.matrix_world.translation)
    cx, cy = Driver.center()
    dx, dy = int(reg.x + p.x - cx), int(reg.y + p.y - cy)
    return ([move_to(dx + 2, dy + 2), wait(0.2), move_to(dx, dy), wait(0.4), at_pos('LEFTMOUSE', 'PRESS')]
            + path(dx, dy, dx + 80, dy + 30, 8) + [at_pos('LEFTMOUSE', 'RELEASE')])


def expand(fn):
    """Step that generates further steps at runtime and runs them next."""
    def f():
        d = st["driver"]
        d.steps[d.i:d.i] = fn()
    return f


def stroke(tag,dx0, dy0, dx1, dy1, n=16, pause_mid=None, **mods):
    def t0():
        st["strokes"][tag] = time.perf_counter()

    def t1():
        st["strokes"][tag] = round((time.perf_counter() - st["strokes"][tag]) * 1000, 1)
    acts = [move_to(dx0, dy0), call(t0), at_pos('LEFTMOUSE', 'PRESS', **mods)]
    pts = path(dx0, dy0, dx1, dy1, n)
    acts += (pts[:n // 2] + [wait(pause_mid)] + pts[n // 2:]) if pause_mid else pts
    return acts + [at_pos('LEFTMOUSE', 'RELEASE', **mods), call(t1)]


def grab(dx=60, dy=20):
    return [move_to(0, 0)] + key('G') + path(0, 0, dx, dy, 4) + key('LEFTMOUSE')


def reselect_cube():
    # driver setup (spike test file): make the original cube active again
    ob = bpy.data.objects.get("Cube")
    if ob:
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob


def rna_edit():
    ob = bpy.context.active_object
    if ob and ob.modifiers:
        ob.modifiers[0].levels = 1     # spike test file only: stands in for a slider drag


def frame_view():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2 if AUTO.startswith("sculpt") else 14.0


S = [call(frame_view), wait(1.0), move_to(0, 0)]
if AUTO == "model":
    S += step_block("grab_G", grab(), 0.8)
    S += [call(tool("builtin.move")), wait(0.6)]
    S += step_block("gizmo_drag", [expand(gizmo_drag)], 0.8)
    S += [call(tool("builtin.select_box")), wait(0.4)]
    S += step_block("duplicate_shiftD", [move_to(0, 0)] + key('D', shift=True) + path(0, 0, -120, -40, 4) + key('LEFTMOUSE'), 0.8)
    S += step_block("delete", key('DEL'), 0.8)
    S += [call(reselect_cube), wait(0.5)]
    S += step_block("subsurf_ctrl2", [move_to(0, 0)] + key('TWO', ctrl=True), 0.8)
    S += step_block("rna_property_edit", [call(rna_edit)], 0.8)
    S += step_block("tab_edit", key('TAB'), 0.8)
    S += step_block("extrude", [move_to(0, 0)] + key('E') + path(0, 0, 0, 80, 4) + key('LEFTMOUSE'), 0.8)
    S += step_block("bevel", [move_to(150, 0)] + key('B', ctrl=True) + path(150, 0, 190, 0, 3) + key('LEFTMOUSE'), 0.8)
    S += step_block("loopcut", [move_to(40, 20)] + key('R', ctrl=True) + path(40, 20, 42, 22, 1) + key('LEFTMOUSE') + key('RIGHTMOUSE'), 0.8)
    S += step_block("tab_object", key('TAB'), 0.8)
    S += step_block("undo3", sum([key('Z', ctrl=True) + [wait(0.5)] for _ in range(3)], []), 0.8)
    S += step_block("redo1", key('Z', ctrl=True, shift=True), 0.8)
    S += step_block("grab_after_undo", grab(-50, 10), 0.8)
    S += step_block("orbit", drag('MIDDLEMOUSE', 0, 0, 160, 40, n=14), 1.2)
    S += step_block("zoom", [move_to(0, 0)] + [at_pos('WHEELUPMOUSE', 'PRESS'), wait(0.08)] * 4, 1.2)
    S += step_block("pan", drag('MIDDLEMOUSE', 0, 0, -100, -30, n=10, shift=True), 1.2)
    S += step_block("orbit2", drag('MIDDLEMOUSE', 0, 0, -120, 20, n=14), 1.2)
    S += [call(frame_view), wait(1.5)]
    S += step_block("occluded", [win_action("occlude_on")] + grab(30, 30), 0.8) + [win_action("occlude_off")]
    S += step_block("minimized", [win_action("minimize")] + grab(-30, -30), 0.8) + [win_action("restore")]
    S += step_block("offscreen_partial", [win_action("offscreen_partial")] + grab(20, -20), 0.8)
    S += step_block("second_monitor", [win_action("second_monitor")] + grab(-20, 20), 0.8)
    S += [win_action("back_home")]
elif AUTO == "model_long":
    import random
    rnd = random.Random(7)
    for i in range(16):
        S += step_block(f"grab{i}", grab(rnd.randint(-60, 60), rnd.randint(-40, 40)), 0.45)
        S += step_block(f"tab_e{i}", key('TAB'), 0.45)
        S += step_block(f"extrude{i}", [move_to(0, 0)] + key('E') + path(0, 0, rnd.randint(-30, 30), rnd.randint(20, 60), 3) + key('LEFTMOUSE'), 0.45)
        S += step_block(f"tab_o{i}", key('TAB'), 0.45)
        if i % 4 == 3:
            S += step_block(f"orbit{i}", drag('MIDDLEMOUSE', 0, 0, rnd.randint(-120, 120), rnd.randint(-30, 30), n=8), 1.0)
        if i % 5 == 4:
            S += step_block(f"undo{i}", key('Z', ctrl=True) + [wait(0.45)] + key('Z', ctrl=True), 0.45)
elif AUTO == "sculpt_long":
    import random
    rnd = random.Random(11)
    for i in range(120):
        x0, y0 = rnd.randint(-250, 50), rnd.randint(-250, 250)
        mods = {"shift": True} if i % 7 == 6 else ({"ctrl": True} if i % 11 == 10 else {})
        S += step_block(f"stroke{i}", stroke(f"s{i}", x0, y0, x0 + rnd.randint(80, 260), y0 + rnd.randint(-60, 60), n=10, **mods), 0.45)
        if i % 15 == 14:
            S += step_block(f"orbit{i}", drag('MIDDLEMOUSE', 0, 0, rnd.randint(-100, 100), rnd.randint(-20, 20), n=8), 1.0)
        if i % 20 == 19:
            S += step_block(f"undo{i}", key('Z', ctrl=True) + [wait(0.45)] + key('Z', ctrl=True), 0.45)
elif AUTO in ("soak", "idle"):
    import random, tracemalloc, procstats
    rnd = random.Random(3)
    SOAK_S = float(os.environ.get("SOAK_MIN", "10")) * 60
    st["soak_t0"] = None
    st["samples"] = []

    def sampler():
        if st["soak_t0"] is None:
            st["soak_t0"] = time.perf_counter()
            tracemalloc.start(10)
        el = time.perf_counter() - st["soak_t0"]
        s = procstats.stats()
        s["t_s"] = round(el, 1)
        s["py_traced_mb"] = round(tracemalloc.get_traced_memory()[0] / 2**20, 2)
        s["frames"] = ms.eng["n"] if REC else None
        st["samples"].append(s)
        probe.log("SOAK", **s)
        if abs(el - 60) < 5 and "snap60" not in st:
            st["snap60"] = tracemalloc.take_snapshot()
        return 10.0

    def soak_block():
        if time.perf_counter() - st["soak_t0"] > SOAK_S:
            return []
        if AUTO == "idle":
            return [wait(5.0), expand(soak_block)]
        acts = []
        for i in range(8):
            x0, y0 = rnd.randint(-250, 50), rnd.randint(-250, 250)
            acts += stroke(f"soak{rnd.random()}", x0, y0, x0 + rnd.randint(80, 260), y0 + rnd.randint(-60, 60), n=8) + [wait(0.45)]
        acts += key('Z', ctrl=True) + [wait(0.45)] + key('Z', ctrl=True) + [wait(0.45)] + key('Z', ctrl=True, shift=True) + [wait(0.45)]
        acts += drag('MIDDLEMOUSE', 0, 0, rnd.randint(-100, 100), rnd.randint(-20, 20), n=8) + [wait(1.0)]
        return acts + [expand(soak_block)]

    S += [call(lambda: bpy.app.timers.register(sampler, first_interval=0.0)), wait(0.5), expand(soak_block)]
    st["strokes"] = {}
else:
    for i in range(10):
        S += step_block(f"stroke{i}", stroke(f"s{i}", -200, -150 + 32 * i, 200, -130 + 32 * i), 0.8)
    S += step_block("stroke_pause_1s", stroke("pause", -200, 190, 200, 210, pause_mid=1.0), 0.8)
    S += step_block("undo2", key('Z', ctrl=True) + [wait(0.5)] + key('Z', ctrl=True), 0.8)
    S += step_block("redo1", key('Z', ctrl=True, shift=True), 0.8)
    S += step_block("orbit", drag('MIDDLEMOUSE', 0, 0, 140, 30, n=14), 1.2)
    S += step_block("stroke_after_orbit", stroke("after_orbit", -150, 0, 150, 40), 0.8)
S += [wait(1.0)]


def done():
    if "samples" in st and st["samples"]:
        import tracemalloc
        sm = st["samples"]
        warm = [s for s in sm if s["t_s"] >= 60] or sm
        st["soak_summary"] = {"n_samples": len(sm), "duration_s": sm[-1]["t_s"],
                              "private_mb_after_warmup": [warm[0]["private_mb"], warm[-1]["private_mb"]],
                              "drift_pct": round((warm[-1]["private_mb"] - warm[0]["private_mb"]) / warm[0]["private_mb"] * 100, 2),
                              "py_traced_mb": [warm[0]["py_traced_mb"], warm[-1]["py_traced_mb"]],
                              "handles": [warm[0]["handles"], warm[-1]["handles"]], "gdi": [warm[0]["gdi"], warm[-1]["gdi"]],
                              "threads": [warm[0]["threads"], warm[-1]["threads"]], "frames": sm[-1]["frames"]}
        if "snap60" in st:
            top = tracemalloc.take_snapshot().compare_to(st["snap60"], "lineno")[:5]
            st["soak_summary"]["tracemalloc_top_growth"] = [str(t)[:160] for t in top]
        print("SOAK", json.dumps(st["soak_summary"]), flush=True)
        st["strokes"] = {}
    if bpy.app.timers.is_registered(meter):
        bpy.app.timers.unregister(meter)
    g = sorted(st["gaps"]) or [0.0]
    res = {"auto": AUTO, "rec": REC, "strokes_ms": st["strokes"],
           "tick_gaps_ms": {"n": len(g), "p50": round(g[len(g) // 2], 1), "p99": round(g[int(len(g) * .99)], 1),
                            "max": round(g[-1], 1), "over_50": sum(1 for x in g if x > 50),
                            "over_100": sum(1 for x in g if x > 100)}}
    print("AUTO", json.dumps(res), flush=True)
    probe.log("AUTO_RESULT", **res)
    pass
    if REC:
        ms.stop()
    else:
        probe.stop()
    bpy.ops.wm.quit_blender()


def begin():
    if REC:
        ms.begin()
    else:
        probe.start(f"auto_{AUTO}_norec")
    if AUTO != "idle":
        bpy.app.timers.register(meter, first_interval=0.01)
    st["driver"] = Driver(S, done)
    st["driver"].run()


bpy.app.timers.register(begin, first_interval=2.0)
