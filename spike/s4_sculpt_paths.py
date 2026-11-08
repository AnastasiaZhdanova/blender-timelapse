# S4d: find a capture path that shows sculpt strokes.
#  P1 POST_VIEW draw callback readback (scene color buffer before overlays)
#  P2 offscreen draw_view3d after obj.data.update_tag()   (cost? side effects?)
#  P3 screenshot_area (writes file on D:, crop later)       (cost?)
import bpy, gpu, sys, os, json, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from pngio import write_png
from simdrive import Driver, move_to, path, at_pos, wait, call

FR = "D:/TimelapseSpike/frames/"
LABEL = os.environ.get("S4D_LABEL", "paths")
st = {"req": None, "imgs": {}, "res": {}}


def post_view_cb():
    tag = st["req"]
    if tag is None:
        return
    st["req"] = None
    try:
        reg = bpy.context.region
        fb = gpu.state.active_framebuffer_get()
        vp = gpu.state.viewport_get()
        w, h = vp[2], vp[3]
        t = time.perf_counter()
        f = np.zeros((h, w, 4), dtype=np.float32)
        buf = gpu.types.Buffer('FLOAT', (h, w, 4), f)
        fb.read_color(vp[0], vp[1], w, h, 4, 0, 'FLOAT', data=buf)
        ms = (time.perf_counter() - t) * 1000
        # naive display: clamp + sRGB OETF (only to look at it)
        c = np.clip(f[:, :, :3], 0, 1)
        srgb = np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1 / 2.4) - 0.055)
        img = np.concatenate([(srgb * 255 + .5).astype(np.uint8), np.full((h, w, 1), 255, np.uint8)], axis=2)
        st["imgs"]["pv_" + tag] = img
        write_png(f"{FR}s4d_{LABEL}_postview_{tag}.png", img, w, h)
        st["res"]["postview_" + tag] = {"ms": round(ms, 2), "vp": list(vp), "region": [reg.width, reg.height],
                                        "max": float(f[:, :, :3].max()), "min": float(f[:, :, :3].min())}
    except Exception as e:
        st["res"]["postview_err"] = repr(e)


def req_pv(tag):
    def f():
        st["req"] = tag
        Driver.view3d()[1].tag_redraw()
        return 0.3
    return f


def offscreen(tag, with_tag):
    def f():
        win, area, reg = Driver.view3d()
        space = area.spaces.active
        ob = bpy.context.active_object
        out = {}
        if with_tag:
            u0 = probe.undo_steps()["n"]
            t = time.perf_counter()
            ob.data.update_tag()
            out["update_tag_ms"] = round((time.perf_counter() - t) * 1000, 2)
        w, h = reg.width // 2 * 2, reg.height // 2 * 2
        off = gpu.types.GPUOffScreen(w, h)
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        buf = gpu.types.Buffer('UBYTE', (h, w, 4), arr)
        r = space.region_3d
        t = time.perf_counter()
        off.draw_view3d(win.scene, win.view_layer, space, reg, r.view_matrix, r.window_matrix,
                        do_color_management=True)
        with off.bind():
            gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 4, 0, 'UBYTE', data=buf)
        out["draw_read_ms"] = round((time.perf_counter() - t) * 1000, 2)
        off.free()
        if with_tag:
            out["undo_steps_added"] = probe.undo_steps()["n"] - u0
        st["imgs"]["off_" + tag] = arr
        write_png(f"{FR}s4d_{LABEL}_off_{tag}.png", arr, w, h)
        st["res"]["off_" + tag] = out
    return f


def screenshot(tag):
    def f():
        win, area, reg = Driver.view3d()
        p = f"D:/TimelapseSpike/tmp/s4d_{tag}.png"
        t = time.perf_counter()
        with bpy.context.temp_override(window=win, area=area, region=reg):
            bpy.ops.screen.screenshot_area(filepath=p)
        ms = (time.perf_counter() - t) * 1000
        st["res"]["screenshot_area_" + tag] = {"ms": round(ms, 2), "bytes": os.path.getsize(p),
                                               "area": [area.width, area.height]}
        os.replace(p, f"{FR}s4d_{LABEL}_shot_{tag}.png")
    return f


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


S = [call(frame), wait(1.0), move_to(-150, 0), req_pv("before"), call(offscreen("before", False)),
     at_pos('LEFTMOUSE', 'PRESS')] + path(-150, 0, 150, 40, 16) + [at_pos('LEFTMOUSE', 'RELEASE'), wait(0.5),
     req_pv("after"), call(offscreen("after_plain", False)), call(offscreen("after_tag", True)),
     wait(0.5), call(screenshot("after")), call(screenshot("after2"))]


def diff(a, b):
    A, B = st["imgs"].get(a), st["imgs"].get(b)
    if A is None or B is None:
        return None
    return int(np.any(A[:, :, :3] != B[:, :, :3], axis=2).sum())


def done():
    r = st["res"]
    r["diff_postview"] = diff("pv_before", "pv_after")
    r["diff_off_plain"] = diff("off_before", "off_after_plain")
    r["diff_off_tag"] = diff("off_before", "off_after_tag")
    print("S4D", json.dumps(r), flush=True)
    bpy.types.SpaceView3D.draw_handler_remove(st["h"], 'WINDOW')
    bpy.ops.wm.quit_blender()


def begin():
    st["h"] = bpy.types.SpaceView3D.draw_handler_add(post_view_cb, (), 'WINDOW', 'POST_VIEW')
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
