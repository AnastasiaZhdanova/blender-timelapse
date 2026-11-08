# S4: GPU offscreen capture of the 3D viewport. Run in UI mode:
#   run_blender.sh [scene.blend] --python spike/s4_capture.py -- <label>
import bpy, gpu, time, json, sys, os, traceback
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pngio import write_png

LABEL = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "default"
OUT = "D:/TimelapseSpike/logs/"
FR = "D:/TimelapseSpike/frames/"
N = 25
res = {"label": LABEL, "blender": bpy.app.version_string,
       "backend": gpu.platform.backend_type_get(), "renderer": gpu.platform.renderer_get()}


def log(*a):
    print("S4", *a, flush=True)


def target():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                reg = next(r for r in area.regions if r.type == 'WINDOW')
                return win, area, area.spaces.active, reg
    return None


def fit(rw, rh, long_edge):
    s = long_edge / max(rw, rh)
    return max(2, int(rw * s) // 2 * 2), max(2, int(rh * s) // 2 * 2)


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p * len(xs)))], 2)


def make_buf(w, h):
    """Preallocated numpy array plus a gpu Buffer that wraps (does not copy) its memory.
    Never np.asarray() a multi-dim gpu.types.Buffer: 5.1.2 exports reversed strides."""
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    return arr, gpu.types.Buffer('UBYTE', (h, w, 4), arr)


def one_capture(off, w, h, win, space, reg, bufpair, mode):
    arr, buf = bufpair
    rv3d = space.region_3d
    t0 = time.perf_counter()
    off.draw_view3d(win.scene, win.view_layer, space, reg, rv3d.view_matrix, rv3d.window_matrix,
                    do_color_management=True)
    t1 = time.perf_counter()
    if mode == "texture_read":
        off.texture_color.read()   # timing only (returns a new multi-dim Buffer each call)
    else:
        with off.bind():
            fb = gpu.state.active_framebuffer_get()
            fb.read_color(0, 0, w, h, 4, 0, 'UBYTE', data=buf)
    t2 = time.perf_counter()
    return (t1 - t0) * 1000, (t2 - t1) * 1000, arr


def bench_timer():
    win, area, space, reg = target()
    res["region"] = [reg.width, reg.height]
    res["window"] = [win.width, win.height]
    res["shading"] = space.shading.type
    res["overlays_on"] = space.overlay.show_overlays
    res["mode"] = bpy.context.mode
    for tier, le in (("1080p", 1920), ("4k", 3840)):
        w, h = fit(reg.width, reg.height, le)
        tc = time.perf_counter()
        off = gpu.types.GPUOffScreen(w, h, format='RGBA8')
        res[f"create_offscreen_{tier}_ms"] = round((time.perf_counter() - tc) * 1000, 2)
        buf = make_buf(w, h)
        for mode in ("texture_read", "fb_read_into_prealloc"):
            draws, reads, arr = [], [], None
            for i in range(N):
                d, r, arr = one_capture(off, w, h, win, space, reg, buf, mode)
                if i >= 3:  # warm-up excluded
                    draws.append(d)
                    reads.append(r)
            tot = [a + b for a, b in zip(draws, reads)]
            res[f"timer/{tier}/{mode}"] = {
                "size": [w, h],
                "draw_p50": pct(draws, .5), "read_p50": pct(reads, .5),
                "total_p50": pct(tot, .5), "total_p95": pct(tot, .95), "total_max": round(max(tot), 2)}
            log(tier, mode, res[f"timer/{tier}/{mode}"])
        write_png(f"{FR}s4_{LABEL}_{tier}.png", buf[0], w, h)
        tf = time.perf_counter()
        off.free()
        res[f"free_offscreen_{tier}_ms"] = round((time.perf_counter() - tf) * 1000, 2)
    # create+free per frame cost (what we must NOT do)
    w, h = fit(reg.width, reg.height, 1920)
    cyc = []
    for _ in range(10):
        tc = time.perf_counter()
        gpu.types.GPUOffScreen(w, h).free()
        cyc.append((time.perf_counter() - tc) * 1000)
    res["create_free_cycle_1080p_p50"] = pct(cyc, .5)
    try:
        with bpy.context.temp_override(window=win, area=area, region=reg):
            bpy.ops.screen.screenshot_area(filepath=f"{FR}s4_{LABEL}_area_ref.png")
        res["screenshot_area"] = "ok"
    except Exception as e:
        res["screenshot_area"] = repr(e)


# ---- (b) capture inside a POST_PIXEL draw callback, requested by a flag
state = {"pending": 0, "draws": [], "reads": [], "err": None, "handle": None}


def draw_cb():
    if state["pending"] <= 0:
        return
    try:
        win, area, space, reg = target()
        w, h = state["size"]
        d, r, _ = one_capture(state["off"], w, h, win, space, reg, state["buf"], "fb_read_into_prealloc")
        state["draws"].append(d)
        state["reads"].append(r)
        state["pending"] -= 1
    except Exception:
        state["err"] = traceback.format_exc()
        state["pending"] = 0


def bench_draw_cb_start():
    win, area, space, reg = target()
    w, h = fit(reg.width, reg.height, 1920)
    state["size"] = (w, h)
    state["off"] = gpu.types.GPUOffScreen(w, h)
    state["buf"] = make_buf(w, h)
    state["handle"] = bpy.types.SpaceView3D.draw_handler_add(draw_cb, (), 'WINDOW', 'POST_PIXEL')
    state["pending"] = N

    def kick():
        if state["pending"] > 0 and state["err"] is None:
            area.tag_redraw()
            return 0.05
        return None
    bpy.app.timers.register(kick, first_interval=0.0)


def finish():
    if state["pending"] > 0 and state["err"] is None:
        return 0.2
    if state["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(state["handle"], 'WINDOW')
        state["off"].free()
    tot = [a + b for a, b in zip(state["draws"], state["reads"])][3:]
    res["drawcb/1080p/fb_read"] = {"err": state["err"], "n": len(tot),
                                   "total_p50": pct(tot, .5) if tot else None,
                                   "total_p95": pct(tot, .95) if tot else None}
    log("drawcb", res["drawcb/1080p/fb_read"])
    with open(f"{OUT}s4_{LABEL}.json", "w") as f:
        json.dump(res, f, indent=1)
    log("DONE")
    bpy.ops.wm.quit_blender()
    return None


def frame_object():
    # Spike-only: fill the viewport with the mesh so draw cost is realistic (test files only).
    win, area, space, reg = target()
    rv3d = space.region_3d
    rv3d.view_location = (0.0, 0.0, 0.0)
    rv3d.view_distance = 2.6
    area.tag_redraw()
    res["framed"] = True


def main():
    if os.environ.get("S4_FRAME") == "1":
        frame_object()
        bpy.app.timers.register(main_after_frame, first_interval=1.5)
        return None
    return main_after_frame()


def main_after_frame():
    try:
        bench_timer()
    except Exception:
        res["timer_error"] = traceback.format_exc()
        log(res["timer_error"])
    try:
        bench_draw_cb_start()
    except Exception:
        res["drawcb_error"] = traceback.format_exc()
        log(res["drawcb_error"])
        state["pending"] = 0
    bpy.app.timers.register(finish, first_interval=0.5)
    return None


bpy.app.timers.register(main, first_interval=3.0)
