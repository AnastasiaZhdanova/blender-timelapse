# S4e: does update_tag() + depsgraph evaluation make the offscreen show sculpt strokes?
# Cost at 1M/5M, undo side effects, and does the next stroke still work normally?
import bpy, gpu, sys, os, json, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from pngio import write_png
from simdrive import Driver, move_to, path, at_pos, wait, call

FR = "D:/TimelapseSpike/frames/"
LABEL = os.environ.get("S4E_LABEL", "tageval")
st = {"imgs": {}, "res": {}}


def ensure_off():
    win, area, reg = Driver.view3d()
    if "off" not in st:
        s = 1920 / max(reg.width, reg.height)
        w, h = int(reg.width * s) // 2 * 2, int(reg.height * s) // 2 * 2
        st["wh"] = (w, h)
        st["off"] = gpu.types.GPUOffScreen(w, h)
        st["arr"] = np.zeros((h, w, 4), dtype=np.uint8)
        st["buf"] = gpu.types.Buffer('UBYTE', (h, w, 4), st["arr"])
    return win, area, reg


def offscreen(tag, mode):
    def f():
        win, area, reg = ensure_off()
        space = area.spaces.active
        ob = bpy.context.active_object
        out = {}
        u0 = probe.undo_steps()
        t = time.perf_counter()
        if mode == "tag_eval":
            ob.data.update_tag()
            bpy.context.evaluated_depsgraph_get()   # forces evaluation of the tagged mesh
        elif mode == "tag_vl_update":
            ob.data.update_tag()
            bpy.context.view_layer.update()
        out["prep_ms"] = round((time.perf_counter() - t) * 1000, 2)
        w, h = st["wh"]
        r = space.region_3d
        t = time.perf_counter()
        st["off"].draw_view3d(win.scene, win.view_layer, space, reg, r.view_matrix, r.window_matrix,
                              do_color_management=True)
        with st["off"].bind():
            gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 4, 0, 'UBYTE', data=st["buf"])
        out["draw_read_ms"] = round((time.perf_counter() - t) * 1000, 2)
        u1 = probe.undo_steps()
        out["undo_changed"] = (u0["n"], u0["active"]) != (u1["n"], u1["active"])
        st["imgs"][tag] = st["arr"].copy()
        write_png(f"{FR}s4e_{LABEL}_{tag}.png", st["arr"], w, h)
        st["res"][tag] = out
    return f


def stroke_timed(tag, y):
    t = {}

    def start():
        t["t0"] = time.perf_counter()
    def end():
        st["res"][tag + "_wall_ms"] = round((time.perf_counter() - t["t0"]) * 1000, 1)
    return ([call(start), move_to(-150, y), at_pos('LEFTMOUSE', 'PRESS')] + path(-150, y, 150, y + 40, 16)
            + [at_pos('LEFTMOUSE', 'RELEASE'), call(end)])


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


MODE = os.environ.get("S4E_MODE", "tag_eval")
S = [call(frame), wait(1.0), call(offscreen("before", "plain"))]
S += stroke_timed("stroke1", 0) + [wait(0.5), call(offscreen("after1_plain", "plain")),
                                    call(offscreen("after1_" + MODE, MODE))]
S += stroke_timed("stroke2", -120) + [wait(0.5), call(offscreen("after2_" + MODE, MODE))]
S += stroke_timed("stroke3", 120) + [wait(0.5), call(offscreen("after3_" + MODE, MODE))]


def diff(a, b):
    A, B = st["imgs"][a], st["imgs"][b]
    return int(np.any(A[:, :, :3] != B[:, :, :3], axis=2).sum())


def done():
    r = st["res"]
    r["diff_plain"] = diff("before", "after1_plain")
    r["diff_mode_1"] = diff("before", "after1_" + MODE)
    r["diff_mode_2_vs_1"] = diff("after1_" + MODE, "after2_" + MODE)
    r["diff_mode_3_vs_2"] = diff("after2_" + MODE, "after3_" + MODE)
    u = probe.undo_steps()
    r["undo_final"] = {"n": u["n"], "active": u["active"], "names": [s[2] for s in u["steps"]]}
    print("S4E", json.dumps(r), flush=True)
    st["off"].free()
    bpy.ops.wm.quit_blender()


def begin():
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
