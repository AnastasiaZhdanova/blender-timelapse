# S4 debug 2: what does the buffer protocol of gpu.types.Buffer actually expose?
import bpy, gpu, time, traceback
import numpy as np


def probe(name, fn):
    try:
        print("DBG2", name, fn(), flush=True)
    except Exception as e:
        print("DBG2", name, "ERROR", repr(e), flush=True)


def go():
    w, h = 640, 400
    off = gpu.types.GPUOffScreen(w, h, format='RGBA8')

    def fill(data):
        with off.bind():
            fb = gpu.state.active_framebuffer_get()
            fb.clear(color=(1.0, 0.5, 0.25, 1.0))
            fb.read_color(0, 0, w, h, 4, 0, 'UBYTE', data=data)

    buf = gpu.types.Buffer('UBYTE', (h, w, 4))
    fill(buf)
    probe("3d to_list px0", lambda: buf[0][0].to_list())
    probe("3d memoryview", lambda: memoryview(buf))
    probe("3d mv info", lambda: (lambda m: (m.format, m.itemsize, m.shape, m.strides, m.nbytes))(memoryview(buf)))
    probe("3d np.asarray 8", lambda: np.asarray(buf).reshape(-1)[:8])
    probe("3d np.asarray info", lambda: (lambda a: (a.shape, a.strides, a.flags['C_CONTIGUOUS'], a.flags['OWNDATA']))(np.asarray(buf)))
    probe("3d np.frombuffer 8", lambda: np.frombuffer(buf, dtype=np.uint8)[:8])

    flat = gpu.types.Buffer('UBYTE', w * h * 4)
    fill(flat)
    probe("1d to_list 8", lambda: flat[:8])
    probe("1d mv info", lambda: (lambda m: (m.format, m.itemsize, m.shape, m.strides, m.nbytes))(memoryview(flat)))
    probe("1d np.asarray 8", lambda: np.asarray(flat)[:8])
    probe("1d np.frombuffer 8", lambda: np.frombuffer(flat, dtype=np.uint8)[:8])

    arr = np.zeros((h, w, 4), dtype=np.uint8)

    def wrapped():
        wb = gpu.types.Buffer('UBYTE', (h, w, 4), arr)
        fill(wb)
        return ("numpy after read", arr.reshape(-1)[:8], "buffer px0", wb[0][0].to_list())
    probe("wrap numpy (3d)", wrapped)
    arr1 = np.zeros(w * h * 4, dtype=np.uint8)

    def wrapped1():
        wb = gpu.types.Buffer('UBYTE', w * h * 4, arr1)
        fill(wb)
        return ("numpy after read", arr1[:8], "buffer", wb[:8])
    probe("wrap numpy (1d)", wrapped1)

    def tex():
        t = off.texture_color.read()
        return (t.dimensions, t[0][0].to_list(), np.asarray(t).reshape(-1)[:8])
    probe("texture_color.read", tex)

    def tl():
        t = time.perf_counter()
        np.array(flat.to_list(), dtype=np.uint8)
        return round((time.perf_counter() - t) * 1000, 1)
    probe("to_list 640x400 ms", tl)
    off.free()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
