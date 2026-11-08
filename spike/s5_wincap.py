# S5 (+ S4 sculpt alternative): OS-level capture of the Blender window and of the viewport
# rectangle. Shows sculpt strokes? Cost? Pixel scale vs Blender coordinates?
import bpy, sys, os, json, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe, wincap
from pngio import write_png
from simdrive import Driver, move_to, path, at_pos, wait, call

FR = "D:/TimelapseSpike/frames/"
LABEL = os.environ.get("S5_LABEL", "wincap")
st = {"imgs": {}, "res": {"t": {}}}


def setup():
    hw = wincap.blender_hwnds()
    st["res"]["hwnds"] = [(int(h), c) for h, c in hw]
    hwnd = next(h for h, c in hw if c.startswith("GHOST"))
    cw, ch = wincap.client_size(hwnd)
    win, area, reg = Driver.view3d()
    st["res"]["client"] = [cw, ch]
    st["res"]["blender_window"] = [win.width, win.height]
    st["res"]["dpi"] = wincap.user32.GetDpiForWindow(hwnd)
    st["res"]["pixel_size"] = bpy.context.preferences.system.pixel_size
    st["hwnd"] = hwnd
    st["full"] = wincap.Grabber(hwnd, cw, ch)
    # viewport region rect in client coords (Blender: origin bottom-left)
    st["vp"] = (reg.x, ch - (reg.y + reg.height), reg.width, reg.height)
    st["vpg"] = wincap.Grabber(hwnd, reg.width, reg.height)


def grab(tag):
    def f():
        for meth in ("bitblt_client", "printwindow"):
            ts = []
            for i in range(8):
                t = time.perf_counter()
                ok = st["full"].grab(meth)
                ts.append((time.perf_counter() - t) * 1000)
            st["res"]["t"][f"full_{meth}_{tag}"] = {"ok": ok, "p50": round(sorted(ts)[4], 2), "max": round(max(ts), 2)}
            a = st["full"].arr[:, :, [2, 1, 0, 3]].copy()
            a[:, :, 3] = 255
            st["imgs"][f"full_{meth}_{tag}"] = a
            write_png(f"{FR}s5_{LABEL}_full_{meth}_{tag}.png", a[::-1], a.shape[1], a.shape[0])
        x, y, w, h = st["vp"]
        ts = []
        for i in range(8):
            t = time.perf_counter()
            st["vpg"].grab("bitblt_client", x, y)
            ts.append((time.perf_counter() - t) * 1000)
        st["res"]["t"][f"viewport_bitblt_{tag}"] = {"p50": round(sorted(ts)[4], 2), "max": round(max(ts), 2)}
        a = st["vpg"].arr[:, :, [2, 1, 0, 3]].copy()
        a[:, :, 3] = 255
        st["imgs"]["vp_" + tag] = a
        write_png(f"{FR}s5_{LABEL}_viewport_{tag}.png", a[::-1], w, h)
    return f


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


S = [call(frame), wait(1.0), call(setup), move_to(-150, 0), wait(0.3), call(grab("before")),
     at_pos('LEFTMOUSE', 'PRESS')] + path(-150, 0, 150, 40, 16) + [at_pos('LEFTMOUSE', 'RELEASE'), wait(0.5),
     call(grab("after"))]


def done():
    r = st["res"]
    for k in ("full_bitblt_client", "full_printwindow"):
        A, B = st["imgs"][k + "_before"], st["imgs"][k + "_after"]
        r["diff_" + k] = int(np.any(A[:, :, :3] != B[:, :, :3], axis=2).sum())
        r["black_frac_" + k] = round(float((B[:, :, :3].max(axis=2) == 0).mean()), 3)
    A, B = st["imgs"]["vp_before"], st["imgs"]["vp_after"]
    r["diff_viewport"] = int(np.any(A[:, :, :3] != B[:, :, :3], axis=2).sum())
    print("S5", json.dumps(r), flush=True)
    st["full"].close()
    st["vpg"].close()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(lambda: Driver(S, done).run(), first_interval=2.0)
