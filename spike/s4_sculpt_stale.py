# S4b: does GPUOffScreen.draw_view3d show sculpt changes? Compare offscreen captures before
# and after a stroke (and after an explicit redraw) with a screenshot of the area.
import bpy, gpu, sys, os, json
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from pngio import write_png
from simdrive import Driver, move_to, path, at_pos, wait, call

FR = "D:/TimelapseSpike/frames/"
LABEL = os.environ.get("S4B_LABEL", "stale")
res = {}
st = {}


def cap(tag):
    def f():
        win, area, reg = Driver.view3d()
        space = area.spaces.active
        if "off" not in st:
            w, h = reg.width // 2 * 2, reg.height // 2 * 2
            st["wh"] = (w, h)
            st["off"] = gpu.types.GPUOffScreen(w, h)
        w, h = st["wh"]
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        buf = gpu.types.Buffer('UBYTE', (h, w, 4), arr)
        r = space.region_3d
        st["off"].draw_view3d(win.scene, win.view_layer, space, reg, r.view_matrix, r.window_matrix)
        with st["off"].bind():
            gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 4, 0, 'UBYTE', data=buf)
        st[tag] = arr
        write_png(f"{FR}s4b_{LABEL}_{tag}.png", arr, w, h)
        print("S4B captured", tag, flush=True)
    return f


def shot(tag):
    def f():
        win, area, reg = Driver.view3d()
        with bpy.context.temp_override(window=win, area=area, region=reg):
            bpy.ops.screen.screenshot_area(filepath=f"{FR}s4b_{LABEL}_{tag}_screen.png")
    return f


def redraw():
    win, area, reg = Driver.view3d()
    area.tag_redraw()


def diff(a, b):
    d = np.any(st[a][:, :, :3] != st[b][:, :, :3], axis=2)
    return int(d.sum())


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


S = [call(frame), wait(1.0), move_to(-150, 0), cap("before"), shot("before"),
     at_pos('LEFTMOUSE', 'PRESS')] + path(-150, 0, 150, 40, 16) + [at_pos('LEFTMOUSE', 'RELEASE'),
     wait(0.4), cap("after_400ms"), call(redraw), wait(0.5), cap("after_redraw"), shot("after"),
     call(lambda: bpy.context.view_layer.update()), cap("after_vl_update")]


def done():
    res["diff_before_after400"] = diff("before", "after_400ms")
    res["diff_before_after_redraw"] = diff("before", "after_redraw")
    res["diff_before_after_vl_update"] = diff("before", "after_vl_update")
    res["undo"] = probe.undo_steps()["steps"][-1]
    print("S4B", json.dumps(res), flush=True)
    st["off"].free()
    bpy.ops.wm.quit_blender()


def begin():
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
