# S3: compare undo/redo identification strategies against Blender's real undo stack.
#   A = ground truth / "exact" strategy: parse wm.print_undo_steps() (stdout redirect)
#   B = public-only mirror: count commits (settled + frame changed) and undo/redo handler calls
#   C = pixel hash matching: after undo/redo, find an earlier frame with an identical hash
# Trigger engine prototype: depsgraph_update_post -> dirty -> one-shot timer (settle) ->
# wait while any modal operator runs -> capture small frame -> classify.
#   S3_SCENARIO=model|sculpt run_blender.sh --enable-event-simulate <scene> --python spike/s3_compare.py
import bpy, gpu, sys, os, time, hashlib, json
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from simdrive import Driver, step_block, key, drag, move_to, path, at_pos, wait, mark, call

SCEN = os.environ.get("S3_SCENARIO", "model")
SETTLE = 0.3

eng = {"dirty": False, "pending_undo": 0, "pending_redo": 0, "armed": False,
       "off": None, "arr": None, "buf": None, "size": None,
       "frames": [],            # list of dict(id, hash, kind, b_pos, a_active, a_addr)
       "b_pos": 0, "b_top": 0, "last_hash": None, "dg_count": 0}


def capture_hash():
    win, area, reg = Driver.view3d()
    space = area.spaces.active
    if eng["off"] is None:
        s = 480 / max(reg.width, reg.height)
        w, h = int(reg.width * s) // 2 * 2, int(reg.height * s) // 2 * 2
        eng["size"] = (w, h)
        eng["off"] = gpu.types.GPUOffScreen(w, h)
        eng["arr"] = np.zeros((h, w, 4), dtype=np.uint8)
        eng["buf"] = gpu.types.Buffer('UBYTE', (h, w, 4), eng["arr"])
    w, h = eng["size"]
    r = space.region_3d
    eng["off"].draw_view3d(win.scene, win.view_layer, space, reg, r.view_matrix, r.window_matrix)
    with eng["off"].bind():
        gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 4, 0, 'UBYTE', data=eng["buf"])
    return hashlib.blake2b(eng["arr"].tobytes(), digest_size=8).hexdigest()


def modal_running():
    for win in bpy.context.window_manager.windows:
        if len(win.modal_operators):
            return [o.bl_idname for o in win.modal_operators]
    return None


def on_dg(scene, depsgraph):
    eng["dg_count"] += 1
    eng["dirty"] = True
    arm()


def on_undo(*_):
    eng["pending_undo"] += 1
    arm()


def on_redo(*_):
    eng["pending_redo"] += 1
    arm()


def arm():
    # (re)start the settle window; implemented as a one-shot timer re-registered on activity
    eng["last_activity"] = time.perf_counter()
    if not eng["armed"]:
        eng["armed"] = True
        bpy.app.timers.register(settle_tick, first_interval=SETTLE)


def settle_tick():
    quiet = time.perf_counter() - eng["last_activity"]
    if quiet < SETTLE:
        return SETTLE - quiet + 0.005
    m = modal_running()
    if m:
        probe.log("eng_wait_modal", ops=m)
        return 0.1
    eng["armed"] = False
    t = time.perf_counter()
    h = capture_hash()
    cap_ms = (time.perf_counter() - t) * 1000
    truth = probe.undo_steps()
    a_addr = truth["steps"][truth["active"]][0] if truth["active"] is not None else None
    # D: public commit counter candidate -> new entries in window_manager.operators
    wm_ops = bpy.context.window_manager.operators
    cur = [(o.bl_idname, o.as_pointer()) for o in wm_ops]
    seen = eng.setdefault("ops_seen", set())
    new_ops = [i for i, p in cur if p not in seen]
    seen.update(p for _, p in cur)
    nu, nr = eng["pending_undo"], eng["pending_redo"]
    eng["pending_undo"] = eng["pending_redo"] = 0
    eng["dirty"] = False
    if nu or nr:
        kind = "undo" if nu >= nr else "redo"
        eng["b_pos"] = max(0, eng["b_pos"] - nu + nr)
    elif h == eng["last_hash"]:
        kind = "noop"
    else:
        kind = "action"
        eng["b_pos"] += 1
        eng["b_top"] = eng["b_pos"]
    # C: pixel-hash match against earlier frames
    match = None
    if kind in ("undo", "redo"):
        for fr in reversed(eng["frames"]):
            if fr["hash"] == h and fr["cls"] in ("action", "baseline"):
                match = fr["id"]
                break
    fr = {"id": len(eng["frames"]), "hash": h, "cls": kind, "nu": nu, "nr": nr,
          "b_pos": eng["b_pos"], "a_active": truth["active"], "a_n": truth["n"],
          "a_addr": a_addr[-6:] if a_addr else None, "c_match": match, "cap_ms": round(cap_ms, 2),
          "stack_ms": truth["ms"], "d_new_ops": new_ops, "d_len": len(cur)}
    if kind != "noop":
        eng["frames"].append(fr)
    eng["last_hash"] = h
    probe.log("eng_settle", **fr)
    return None


def baseline():
    h = capture_hash()
    truth = probe.undo_steps()
    eng["frames"].append({"id": 0, "hash": h, "cls": "baseline", "b_pos": 0, "a_active": truth["active"],
                          "a_n": truth["n"], "a_addr": truth["steps"][truth["active"]][0][-6:], "c_match": None})
    eng["last_hash"] = h
    eng["b_off"] = truth["active"]
    probe.log("eng_baseline", hash=h, a_active=truth["active"])


def grab(dx, dy):
    return key('G') + path(0, 0, dx, dy, 3) + key('LEFTMOUSE')


def stroke(dx0, dy0, dx1, dy1, n=10):
    return [move_to(dx0, dy0), at_pos('LEFTMOUSE', 'PRESS')] + path(dx0, dy0, dx1, dy1, n) + [at_pos('LEFTMOUSE', 'RELEASE')]


def undo(n, gap=0.5):
    out = []
    for _ in range(n):
        out += key('Z', ctrl=True) + [wait(gap)]
    return out


def redo(n, gap=0.5):
    out = []
    for _ in range(n):
        out += key('Z', ctrl=True, shift=True) + [wait(gap)]
    return out


def frame_view():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2 if SCEN == "sculpt" else 12.0


S = [call(frame_view), wait(1.0), move_to(0, 0), call(baseline), wait(0.5)]
if SCEN == "model":
    for i, (dx, dy) in enumerate([(40, 0), (0, 40), (-40, 0), (0, -40), (30, 30)]):
        S += step_block(f"grab{i}", [move_to(0, 0)] + grab(dx, dy), settle=0.8)
    S += step_block("grab_cancel", [move_to(0, 0)] + key('G') + path(0, 0, 50, 50, 3) + key('RIGHTMOUSE'), settle=0.8)
    S += step_block("rapid_two_actions", [move_to(0, 0)] + grab(20, 0) + [move_to(0, 0)] + grab(0, 20), settle=0.8)
    S += step_block("tab_edit", key('TAB'), settle=0.8)
    S += step_block("extrude", [move_to(0, 0)] + key('E') + path(0, 0, 0, 60, 3) + key('LEFTMOUSE'), settle=0.8)
    S += step_block("tab_object", key('TAB'), settle=0.8)
    S += step_block("undo4_cross_mode", undo(4), settle=0.8)
    S += step_block("redo2", redo(2), settle=0.8)
    S += step_block("undo1", undo(1), settle=0.8)
    S += step_block("new_action_after_undo", [move_to(0, 0)] + grab(-30, 10), settle=0.8)
    S += step_block("undo_burst_x20_100ms", undo(20, gap=0.1), settle=0.8)
    S += step_block("redo_burst_x20_100ms", redo(20, gap=0.1), settle=0.8)
    S += step_block("orbit_then_undo", drag('MIDDLEMOUSE', 0, 0, 120, 30) + [wait(0.6)] + undo(1), settle=0.8)
    S += step_block("redo_after_orbit", redo(1), settle=0.8)
else:
    for i in range(5):
        S += step_block(f"stroke{i}", stroke(-150, -100 + 50 * i, 150, -80 + 50 * i), settle=0.8)
    S += step_block("rapid_two_strokes", stroke(-150, 160, 0, 170, 4) + stroke(0, 170, 150, 160, 4), settle=0.8)
    S += step_block("undo3", undo(3), settle=0.8)
    S += step_block("redo2", redo(2), settle=0.8)
    S += step_block("undo1", undo(1), settle=0.8)
    S += step_block("new_stroke_after_undo", stroke(-150, 200, 150, 220), settle=0.8)
    S += step_block("orbit_then_undo", drag('MIDDLEMOUSE', 0, 0, 120, 30) + [wait(0.6)] + undo(1), settle=0.8)
    S += step_block("redo_after_orbit", redo(1), settle=0.8)
    S += step_block("undo_past_start", undo(14, gap=0.15), settle=1.0)
    S += step_block("to_object_mode_tab", key('TAB'), settle=0.8)
    S += step_block("undo_back_into_sculpt", undo(1), settle=0.8)
    S += step_block("stroke_after_mode_undo", stroke(-100, 0, 100, 0), settle=0.8)


def done():
    for name, fn in (("depsgraph_update_post", on_dg), ("undo_post", on_undo), ("redo_post", on_redo)):
        getattr(bpy.app.handlers, name).remove(fn)
    if eng["off"] is not None:
        eng["off"].free()
    with open(f"D:/TimelapseSpike/logs/s3_frames_{SCEN}.json", "w") as f:
        json.dump(eng["frames"], f, indent=0)
    probe.stop()
    bpy.ops.wm.quit_blender()


def begin():
    probe.start(f"s3_{SCEN}")
    bpy.app.handlers.depsgraph_update_post.append(on_dg)
    bpy.app.handlers.undo_post.append(on_undo)
    bpy.app.handlers.redo_post.append(on_redo)
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
