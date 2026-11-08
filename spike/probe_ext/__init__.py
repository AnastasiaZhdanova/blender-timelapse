# S8 probe extension: acquires every resource type the add-on will use through one
# registry, and releases all of it in unregister(). An audit module that survives reloads
# (sys.modules["_tl_probe_audit"]) records every acquisition so a test can prove cleanup.
import bpy, gpu, sys, os, threading, queue, types, time

_AUDIT = sys.modules.setdefault("_tl_probe_audit", types.ModuleType("_tl_probe_audit"))
if not hasattr(_AUDIT, "acquired"):
    _AUDIT.acquired = []          # (kind, object) for every resource ever acquired
    _AUDIT.registers = 0
    _AUDIT.unregisters = 0
    _AUDIT.callback_calls = {"dg": 0, "timer": 0, "draw": 0, "msgbus": 0}

LOG = "D:/TimelapseSpike/logs/probe_ext.log"


class Registry:
    def __init__(self):
        self.items = []

    def add(self, kind, obj, release):
        self.items.append((kind, obj, release))
        _AUDIT.acquired.append((kind, obj))
        return obj

    def drain(self):
        errors = []
        while self.items:
            kind, obj, release = self.items.pop()
            try:
                release(obj)
            except Exception as e:      # keep draining; report
                errors.append((kind, repr(e)))
        return errors


REG = None
OWNER = object()


@bpy.app.handlers.persistent
def on_dg(scene, depsgraph):
    _AUDIT.callback_calls["dg"] += 1


def on_timer():
    _AUDIT.callback_calls["timer"] += 1
    return 1.0


def on_draw():
    _AUDIT.callback_calls["draw"] += 1


def on_msgbus(*_):
    _AUDIT.callback_calls["msgbus"] += 1


def worker(q, stop):
    while not stop.is_set():
        try:
            item = q.get(timeout=0.2)
        except queue.Empty:
            continue
        if item is None:
            return


def register():
    global REG
    _AUDIT.registers += 1
    REG = Registry()
    for name, fn in (("depsgraph_update_post", on_dg),):
        lst = getattr(bpy.app.handlers, name)
        lst.append(fn)
        REG.add("handler", (lst, fn), lambda o: o[0].remove(o[1]) if o[1] in o[0] else None)
    bpy.app.timers.register(on_timer, first_interval=1.0, persistent=True)
    REG.add("timer", on_timer, lambda f: bpy.app.timers.unregister(f) if bpy.app.timers.is_registered(f) else None)
    h = bpy.types.SpaceView3D.draw_handler_add(on_draw, (), 'WINDOW', 'POST_PIXEL')
    REG.add("draw_handler", h, lambda hh: bpy.types.SpaceView3D.draw_handler_remove(hh, 'WINDOW'))
    bpy.msgbus.subscribe_rna(key=(bpy.types.Object, "mode"), owner=OWNER, args=(), notify=on_msgbus)
    REG.add("msgbus", OWNER, lambda o: bpy.msgbus.clear_by_owner(o))
    if not bpy.app.background:
        off = gpu.types.GPUOffScreen(1920, 1080)
        REG.add("offscreen", off, lambda o: o.free())
    q, stop = queue.Queue(maxsize=4), threading.Event()
    t = threading.Thread(target=worker, args=(q, stop), name="tl_probe_worker", daemon=True)
    t.start()

    def stop_thread(o):
        o[1].set()
        o[0].put(None) if not o[0].full() else None
        o[2].join(timeout=2.0)
        if o[2].is_alive():
            raise RuntimeError("worker did not stop")
    REG.add("thread", (q, stop, t), stop_thread)
    f = open(LOG, "a", encoding="utf-8")
    f.write(f"register {_AUDIT.registers} {time.time()}\n")
    REG.add("file", f, lambda fh: fh.close())
    if sys.platform == "win32" and not bpy.app.background:
        sys.path.insert(0, "D:/development/blender-timelapse/spike")
        import wincap
        hw = [h for h, c in wincap.blender_hwnds() if c.startswith("GHOST")]
        if hw:
            g = wincap.Grabber(hw[0], 640, 360)
            REG.add("gdi", g, lambda gg: gg.close())


def unregister():
    global REG
    _AUDIT.unregisters += 1
    errs = REG.drain() if REG else []
    _AUDIT.last_unregister_errors = errs
    REG = None
