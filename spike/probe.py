# Spike probe: logs every candidate trigger signal to JSONL on D:. Reads only; never
# modifies scene data. Import from an experiment script and call probe.start(label).
import bpy, json, os, sys, time, ctypes

LOG_DIR = "D:/TimelapseSpike/logs/"
_crt = ctypes.CDLL("ucrtbase") if sys.platform == "win32" else None
_state = {"f": None, "t0": 0.0, "mm": 0, "owner": object(), "watch_running": False}


def now():
    return round((time.perf_counter() - _state["t0"]) * 1000, 1)


def log(kind, **kw):
    f = _state["f"]
    if f is None:
        return
    kw["t"] = now()
    kw["k"] = kind
    f.write(json.dumps(kw, default=str) + "\n")


def mode():
    try:
        return bpy.context.mode
    except Exception:
        return None


# ---------- handlers
def on_dg_pre(scene, depsgraph=None):
    log("dg_pre")


def on_dg_post(scene, depsgraph):
    ups = []
    for u in list(depsgraph.updates)[:6]:
        ups.append([type(u.id).__name__, u.id.name, int(u.is_updated_geometry),
                    int(u.is_updated_transform), int(u.is_updated_shading)])
    log("dg_post", n=len(depsgraph.updates), ups=ups, mode=mode())


def mk(name):
    def h(*args):
        log(name, args=[type(a).__name__ for a in args], mode=mode())
    h.__name__ = "probe_" + name
    return h


HANDLERS = {"depsgraph_update_pre": on_dg_pre, "depsgraph_update_post": on_dg_post}
for _n in ("undo_pre", "undo_post", "redo_pre", "redo_post", "load_pre", "load_post", "save_post"):
    HANDLERS[_n] = mk(_n)


# ---------- msgbus
def on_mode(*_):
    log("msgbus_mode", mode=mode())


def on_active(*_):
    ob = bpy.context.view_layer.objects.active
    log("msgbus_active", name=ob.name if ob else None)


# ---------- modal input watcher
INTERESTING = {"LEFTMOUSE", "RIGHTMOUSE", "MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE",
               "TRACKPADPAN", "TRACKPADZOOM", "NDOF_MOTION", "PEN", "ERASER"}


class SPIKE_OT_watch(bpy.types.Operator):
    bl_idname = "spike.watch"
    bl_label = "Spike input watcher"

    def modal(self, context, event):
        try:
            if event.type == 'MOUSEMOVE' or event.type == 'INBETWEEN_MOUSEMOVE':
                _state["mm"] += 1
            elif event.type in INTERESTING or (event.value in {'PRESS', 'RELEASE'} and len(event.type) <= 12):
                area = context.area.type if context.area else None
                log("in", ev=event.type, val=event.value, area=area, mm=_state["mm"],
                    sh=int(event.shift), ct=int(event.ctrl), x=event.mouse_x, y=event.mouse_y)
        except Exception as e:
            log("watch_err", err=repr(e))
        return {'PASS_THROUGH'}

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        _state["watch_running"] = True
        log("watch_started")
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        _state["watch_running"] = False
        log("watch_cancelled")


# ---------- undo stack ground truth (spike only: redirects C stdout briefly)
def undo_steps():
    path = LOG_DIR + "_undo_steps.txt"
    sys.stdout.flush()
    saved = os.dup(1)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    os.dup2(fd, 1)
    t = time.perf_counter()
    try:
        bpy.context.window_manager.print_undo_steps()
        if _crt is not None:
            _crt.fflush(None)
    finally:
        os.dup2(saved, 1)
        os.close(fd)
        os.close(saved)
    ms = (time.perf_counter() - t) * 1000
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip() for l in f if l.startswith("[")]
    os.remove(path)
    steps, active = [], None
    for l in lines:
        flags = l[1:l.index("]")]
        addr = l[l.index("{") + 1:l.index("}")]
        typ = l.split("type='")[1].split("'")[0]
        name = l.split("name='")[1].rsplit("'", 1)[0]
        steps.append((addr, typ, name))
        if "*" in flags:
            active = len(steps) - 1
    return {"n": len(steps), "active": active, "steps": steps, "ms": round(ms, 2)}


def snapshot(tag):
    u = undo_steps()
    log("undo_stack", tag=tag, n=u["n"], active=u["active"], ms=u["ms"],
        top=[s[1:] + (s[0][-6:],) for s in u["steps"][-4:]], undo_mem=bpy.app.memory_usage_undo(),
        mode=mode())
    return u


def mark(name, **kw):
    log("STEP", name=name, mm=_state["mm"], **kw)


# ---------- lifecycle
def start(label):
    os.makedirs(LOG_DIR, exist_ok=True)
    _state["f"] = open(LOG_DIR + f"probe_{label}.jsonl", "w", buffering=1)
    _state["t0"] = time.perf_counter()
    for name, fn in HANDLERS.items():
        getattr(bpy.app.handlers, name).append(fn)
    bpy.msgbus.subscribe_rna(key=(bpy.types.Object, "mode"), owner=_state["owner"], args=(), notify=on_mode)
    bpy.msgbus.subscribe_rna(key=(bpy.types.LayerObjects, "active"), owner=_state["owner"], args=(), notify=on_active)
    bpy.utils.register_class(SPIKE_OT_watch)
    log("probe_start", label=label, blender=bpy.app.version_string)


def start_watcher():
    win = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=win):
        bpy.ops.spike.watch('INVOKE_DEFAULT')


def stop():
    for name, fn in HANDLERS.items():
        lst = getattr(bpy.app.handlers, name)
        if fn in lst:
            lst.remove(fn)
    bpy.msgbus.clear_by_owner(_state["owner"])
    log("probe_stop")
    _state["f"].close()
    _state["f"] = None
