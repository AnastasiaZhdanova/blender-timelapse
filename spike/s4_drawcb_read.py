# S4c: read the 3D viewport's own framebuffer inside a POST_PIXEL draw callback (what the
# artist sees). Does it include the sculpt stroke? What else is in it (overlays, text,
# gizmos, brush cursor)? Cost?
import bpy, gpu, sys, os, json, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from pngio import write_png
from simdrive import Driver, move_to, path, at_pos, wait, call, key

FR = "D:/TimelapseSpike/frames/"
LABEL = os.environ.get("S4C_LABEL", "drawcb")
st = {"req": None, "imgs": {}, "ms": [], "info": {}}


def draw_cb():
    tag = st["req"]
    if tag is None:
        return
    st["req"] = None
    reg = bpy.context.region
    fb = gpu.state.active_framebuffer_get()
    vp = gpu.state.viewport_get()
    w, h = reg.width, reg.height
    t = time.perf_counter()
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    buf = gpu.types.Buffer('UBYTE', (h, w, 4), arr)
    fb.read_color(vp[0], vp[1], w, h, 4, 0, 'UBYTE', data=buf)
    st["ms"].append((time.perf_counter() - t) * 1000)
    st["imgs"][tag] = arr
    st["info"][tag] = {"viewport": list(vp), "region": [reg.x, reg.y, w, h], "fb": repr(fb)}
    write_png(f"{FR}s4c_{LABEL}_{tag}.png", arr, w, h)


def req(tag):
    def f():
        st["req"] = tag
        win, area, reg = Driver.view3d()
        area.tag_redraw()
        return 0.3
    return f


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


S = [call(frame), wait(1.0), move_to(-150, 0), req("before"),
     at_pos('LEFTMOUSE', 'PRESS')] + path(-150, 0, 150, 40, 16) + [at_pos('LEFTMOUSE', 'RELEASE'),
     wait(0.4), req("after")]


def done():
    a, b = st["imgs"].get("before"), st["imgs"].get("after")
    out = {"info": st["info"], "read_ms": [round(x, 2) for x in st["ms"]]}
    if a is not None and b is not None:
        out["diff_px"] = int(np.any(a[:, :, :3] != b[:, :, :3], axis=2).sum())
        out["alpha_unique"] = [int(x) for x in np.unique(b[:, :, 3])[:5]]
    print("S4C", json.dumps(out), flush=True)
    bpy.types.SpaceView3D.draw_handler_remove(st["h"], 'WINDOW')
    bpy.ops.wm.quit_blender()


def begin():
    st["h"] = bpy.types.SpaceView3D.draw_handler_add(draw_cb, (), 'WINDOW', 'POST_PIXEL')
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
