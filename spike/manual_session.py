# Checkpoint A: manual session with real hands. Logs signals + ground-truth undo stack and
# saves, per settled action, two half-size captures (GDI window grab, GPU offscreen) so both
# paths can be compared on real modeling/sculpting. PNG writing runs on a worker thread.
# Everything goes to D:\TimelapseSpike. Launch with spike\manual_session.cmd
import bpy, gpu, sys, os, time, threading, queue, hashlib
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe, wincap
from pngio import write_png

FULL = os.environ.get("SPIKE_FULL") == "1"
OUT = os.environ.get("SPIKE_OUT", "D:/TimelapseSpike/frames/manual/")
os.makedirs(OUT, exist_ok=True)
SETTLE = 0.3
eng = {"armed": False, "last": 0.0, "nu": 0, "nr": 0, "n": 0, "view": None, "q": queue.Queue(maxsize=8),
       "off": None, "dropped": 0}


def writer():
    while True:
        item = eng["q"].get()
        if item is None:
            return
        path, arr = item
        write_png(path, arr, arr.shape[1], arr.shape[0])


def target():
    win = bpy.context.window_manager.windows[0]
    areas = [a for a in win.screen.areas if a.type == 'VIEW_3D']
    if not areas:
        return None
    area = max(areas, key=lambda a: a.width * a.height)
    reg = next(r for r in area.regions if r.type == 'WINDOW')
    return win, area, reg


def enqueue(name, arr):
    if os.environ.get("SPIKE_NOSAVE") == "1":
        return
    try:
        eng["q"].put_nowait((OUT + name, arr))
    except queue.Full:
        eng["dropped"] += 1


def capture(tag):
    t = target()
    if t is None:
        return
    win, area, reg = t
    eng["n"] += 1
    n = eng["n"]
    # GDI full window
    t0 = time.perf_counter()
    hwnd = next(h for h, c in wincap.blender_hwnds() if c.startswith("GHOST"))
    cw, ch = wincap.client_size(hwnd)
    if eng.get("gsize") != (cw, ch):
        if eng.get("g"):
            eng["g"].close()
        eng["g"] = wincap.Grabber(hwnd, cw, ch)
        eng["gsize"] = (cw, ch)
    eng["g"].grab("bitblt_client")
    if FULL:
        g = eng["g"].arr.copy()          # BGRA, full res; channel swap happens in the writer
        g[:, :, 3] = 255                 # GDI leaves alpha at 0
        gdi_ms = (time.perf_counter() - t0) * 1000
        enqueue(f"{n:05d}_{tag}_full.png", g[::-1][:, :, [2, 1, 0, 3]])
        probe.log("cap", n=n, tag=tag, gdi_ms=round(gdi_ms, 2), size=[cw, ch], mode=probe.mode())
        return
    g = eng["g"].arr[::2, ::2, [2, 1, 0, 3]].copy()
    g[:, :, 3] = 255
    gdi_ms = (time.perf_counter() - t0) * 1000
    # GPU offscreen (viewport only), 1/2 region size
    t0 = time.perf_counter()
    w, h = reg.width // 4 * 2, reg.height // 4 * 2
    if eng["off"] is None or eng["off_size"] != (w, h):
        if eng["off"] is not None:
            eng["off"].free()
        eng["off"] = gpu.types.GPUOffScreen(w, h)
        eng["off_size"] = (w, h)
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    buf = gpu.types.Buffer('UBYTE', (h, w, 4), arr)
    sp = area.spaces.active
    r = sp.region_3d
    eng["off"].draw_view3d(win.scene, win.view_layer, sp, reg, r.view_matrix, r.window_matrix,
                           do_color_management=True)
    with eng["off"].bind():
        gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 4, 0, 'UBYTE', data=buf)
    off_ms = (time.perf_counter() - t0) * 1000
    enqueue(f"{n:05d}_{tag}_gdi.png", g[::-1])
    enqueue(f"{n:05d}_{tag}_off.png", arr)
    probe.log("cap", n=n, tag=tag, gdi_ms=round(gdi_ms, 2), off_ms=round(off_ms, 2),
              hash_gdi=hashlib.blake2b(g.tobytes(), digest_size=6).hexdigest(),
              hash_off=hashlib.blake2b(arr.tobytes(), digest_size=6).hexdigest(), mode=probe.mode())
    print(f"[timelapse-spike] frame {n} ({tag}) gdi {gdi_ms:.1f} ms, offscreen {off_ms:.1f} ms", flush=True)


def modal_ops():
    out = []
    for w in bpy.context.window_manager.windows:
        out += [o.bl_idname for o in w.modal_operators]
    return out


def arm():
    eng["last"] = time.perf_counter()
    if not eng["armed"]:
        eng["armed"] = True
        bpy.app.timers.register(settle, first_interval=SETTLE)


def settle():
    try:
        q = time.perf_counter() - eng["last"]
        if q < SETTLE:
            return SETTLE - q + 0.005
        m = modal_ops()
        if m:
            probe.log("wait_modal", ops=m)
            return 0.1
        eng["armed"] = False
        u = probe.snapshot("settle")
        tag = "undo" if eng["nu"] else ("redo" if eng["nr"] else "act")
        probe.log("settled", tag=tag, nu=eng["nu"], nr=eng["nr"])
        eng["nu"] = eng["nr"] = 0
        capture(tag)
    except Exception as e:
        probe.log("settle_err", err=repr(e))
        eng["armed"] = False
    return None


def on_dg(scene, depsgraph):
    arm()


def on_undo(*_):
    eng["nu"] += 1
    arm()


def on_redo(*_):
    eng["nr"] += 1
    arm()


def view_poll():
    # cheap: a few floats at 4 Hz; capture when the view settled after a change
    try:
        t = target()
        if t:
            r = t[1].spaces.active.region_3d
            v = tuple(round(x, 4) for row in r.view_matrix for x in row) + (round(r.view_distance, 4), r.is_perspective)
            if eng["view"] is not None and v != eng["view"]:
                eng["view_changed"] = time.perf_counter()
                probe.log("view_change", ops=modal_ops())
            elif eng.get("view_changed") and not modal_ops():
                eng["view_changed"] = None
                capture("view")
            eng["view"] = v
    except Exception as e:
        probe.log("view_err", err=repr(e))
    return 0.25


def begin():
    probe.start("manual_" + time.strftime("%H%M%S"))
    bpy.app.handlers.depsgraph_update_post.append(on_dg)
    bpy.app.handlers.undo_post.append(on_undo)
    bpy.app.handlers.redo_post.append(on_redo)
    threading.Thread(target=writer, daemon=True, name="spike-writer").start()
    bpy.app.timers.register(view_poll, first_interval=1.0)
    probe.snapshot("initial")
    capture("baseline")
    print("[timelapse-spike] recording. Frames go to D:\\TimelapseSpike\\frames\\manual", flush=True)
    return None


def on_exit():
    probe.log("exit", dropped=eng["dropped"])
    if eng["off"] is not None:
        eng["off"].free()
        eng["off"] = None
    if eng.get("g"):
        eng["g"].close()
    eng["q"].put(None)
    probe.stop()


def stop():
    """Unregister everything (used by the automated session)."""
    for lst, fn in ((bpy.app.handlers.depsgraph_update_post, on_dg), (bpy.app.handlers.undo_post, on_undo),
                    (bpy.app.handlers.redo_post, on_redo)):
        if fn in lst:
            lst.remove(fn)
    if bpy.app.timers.is_registered(view_poll):
        bpy.app.timers.unregister(view_poll)
    on_exit()


if __name__ == "__main__":
    bpy.app.handlers.exit_pre.append(lambda *_: on_exit())
    bpy.app.timers.register(begin, first_interval=2.0)
