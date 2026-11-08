# S4 debug: compare both readback paths for one frame and save PNGs.
import bpy, gpu, sys, os
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pngio import write_png
FR = "D:/TimelapseSpike/frames/"


def go():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    reg = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    rv3d = space.region_3d
    w, h = 640, 400
    off = gpu.types.GPUOffScreen(w, h, format='RGBA8')
    off.draw_view3d(win.scene, win.view_layer, space, reg, rv3d.view_matrix, rv3d.window_matrix)
    t = off.texture_color.read()
    print("DBG texture buffer dims", t.dimensions, "len", len(t))
    a = np.asarray(t)
    print("DBG tex np", a.dtype, a.shape, a.reshape(-1)[:16])
    buf = gpu.types.Buffer('UBYTE', (h, w, 4))
    with off.bind():
        fb = gpu.state.active_framebuffer_get()
        fb.read_color(0, 0, w, h, 4, 0, 'UBYTE', data=buf)
    b = np.asarray(buf)
    print("DBG fb np", b.dtype, b.shape, b.reshape(-1)[:16])
    b2 = np.array(buf.to_list(), dtype=np.uint8)
    print("DBG fb to_list", b2.shape, b2.reshape(-1)[:16], "equal_asarray", np.array_equal(b, b2))
    write_png(FR + "dbg_tex.png", a.reshape(h, w, 4), w, h)
    write_png(FR + "dbg_fb.png", b.reshape(h, w, 4), w, h)
    write_png(FR + "dbg_fb_list.png", b2.reshape(h, w, 4), w, h)
    off.free()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
