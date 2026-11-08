"""Hardening checks for the real add-on (UI mode, event simulation).

  HARD_CASE=cycle   enable -> record -> action -> disable, x20: handlers, threads, handles, GDI,
                    and the engine object must be garbage collected (nothing keeps it alive)
  HARD_CASE=crash1  record + actions, then kill the process without any shutdown
  HARD_CASE=crash2  reopen: session resumes, frames from before the crash are intact
  HARD_CASE=soak    SOAK_MIN minutes of sculpt strokes/undo/redo/orbit while recording
"""
import gc
import json
import os
import sys
import threading
import time
import weakref

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "spike"))
import procstats  # noqa: E402
from it_driver import Runner, grab, key, stroke, wait, call, move, path, ev, view3d  # noqa: E402

CASE = os.environ.get("HARD_CASE", "cycle")
MOD = "bl_ext.user_default.blender_timelapse"
ROOT = os.environ.get("IT_ROOT", "D:/TimelapseSpike/it_root")
OUT = f"D:/TimelapseSpike/it/hard_{CASE}{os.environ.get('IT_TAG', '')}.json"
res = {"case": CASE, "samples": []}


def enable():
    bpy.ops.preferences.addon_enable(module=MOD)
    p = bpy.context.preferences.addons[MOD].preferences
    p.storage_folder = ROOT
    p.record_undo = False


def eng():
    return sys.modules[MOD].get_engine()


def ours_in_handlers():
    n = 0
    for name in ("depsgraph_update_post", "undo_post", "redo_post", "load_pre", "load_post", "save_post", "exit_pre"):
        for fn in getattr(bpy.app.handlers, name, []):
            nm = getattr(fn, "__name__", "")
            if nm.startswith("timelapse_") or nm in ("on_load_pre", "on_load_post", "on_save_post", "on_exit"):
                n += 1
    return n


def sample(tag):
    gc.collect()
    s = procstats.stats()
    s.update(tag=tag, ours_handlers=ours_in_handlers(),
             our_threads=sum(1 for t in threading.enumerate() if t.name.startswith("timelapse-")))
    res["samples"].append(s)
    print("HARD", json.dumps(s), flush=True)


def frame_view():
    win, area, reg = view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2 if CASE in ("soak",) else 12.0


S = [call(frame_view), wait(1.0), move(0, 0)]
if CASE == "cycle":
    S += [call(lambda: sample("baseline"))]
    for i in range(int(os.environ.get("CYCLES", "20"))):
        S += [call(enable), wait(0.7), call(lambda: eng().start()), wait(0.4)] + grab(20 if i % 2 else -20, 0) + [wait(0.8)]
        S += [call(lambda: res.__setitem__("wref", weakref.ref(eng()))),
              call(lambda: bpy.ops.preferences.addon_disable(module=MOD)), wait(0.3),
              call(lambda: sample(f"disabled_{len(res['samples'])}")),
              call(lambda: res.setdefault("engine_alive_after_disable", []).append(
                  (gc.collect(), res["wref"]() is not None)[1]))]
elif CASE == "crash1":
    S += [call(enable), wait(0.7), call(lambda: eng().start()), wait(0.5)]
    for dx, dy in ((40, 0), (0, 40), (-40, 0), (0, -40)):
        S += grab(dx, dy) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("frames", eng().worker.call(lambda s: s.live_ids())))]
elif CASE == "crash2":
    S += [call(enable), wait(1.5),
          call(lambda: res.__setitem__("recording", eng().recording)),
          call(lambda: res.__setitem__("frames", eng().worker.call(lambda s: [(f.id, f.kind) for f in s.timeline.frames]))),
          call(lambda: res.__setitem__("decoded_ok", eng().worker.call(
              lambda s: all(s.reader.decode(i) is not None for i in s.live_ids()))))]
elif CASE == "soak":
    import random
    rnd = random.Random(5)
    soak_s = float(os.environ.get("SOAK_MIN", "10")) * 60
    st = {"t0": None}

    import tracemalloc

    def sampler():
        if MOD not in bpy.context.preferences.addons or eng() is None:
            return None                       # add-on disabled at the end of the run
        if st["t0"] is None:
            st["t0"] = time.perf_counter()
            if os.environ.get("TRACE") == "1":
                tracemalloc.start(8)
        el = time.perf_counter() - st["t0"]
        if os.environ.get("TRACE") == "1":
            if "snap" not in st and el >= 60:
                st["snap"] = tracemalloc.take_snapshot()
            if "snap" in st and el + 10 > soak_s:
                top = tracemalloc.take_snapshot().compare_to(st["snap"], "filename")
                res["trace_top"] = [f"{t.traceback[0].filename[-60:]} {t.size_diff / 1024:+.0f} KiB ({t.count_diff:+d})"
                                    for t in top[:10]]
                res["traced_mb"] = round(tracemalloc.get_traced_memory()[0] / 2**20, 2)
                print("TRACE", json.dumps(res["trace_top"]), res["traced_mb"], flush=True)
        sample(f"t={round(el)}")
        res["samples"][-1]["frames"] = eng().status.live_frames
        res["samples"][-1]["dropped"] = eng().status.dropped
        res["samples"][-1]["errors"] = eng().status.errors
        return 10.0

    def block():
        if time.perf_counter() - st["t0"] > soak_s:
            return [lambda: None]
        acts = []
        for _ in range(8):
            x0, y0 = rnd.randint(-250, 50), rnd.randint(-250, 250)
            acts += stroke(x0, y0, x0 + rnd.randint(80, 260), y0 + rnd.randint(-60, 60), n=8) + [wait(0.45)]
        acts += key('Z', ctrl=True) + [wait(0.45)] + key('Z', ctrl=True) + [wait(0.45)] + key('Z', ctrl=True, shift=True) + [wait(0.45)]
        acts += [move(0, 0), ev('MIDDLEMOUSE', 'PRESS')] + path(0, 0, rnd.randint(-100, 100), rnd.randint(-20, 20), 8) + \
                [ev('MIDDLEMOUSE', 'RELEASE'), wait(1.0)]
        return acts + [expand]

    def expand():
        r = RUN[0]
        r.steps[r.i + 1:r.i + 1] = block()

    rec = os.environ.get("SOAK_REC", "1") == "1"         # 0 = add-on enabled but not recording (baseline)
    S += [call(enable), wait(0.7), call(lambda: eng().start() if rec else None),
          call(lambda: bpy.app.timers.register(sampler, first_interval=0.0)), wait(0.5), expand]

RUN = []


def done():
    out = {k: v for k, v in res.items() if k != "wref"}
    if CASE == "cycle":
        sm = res["samples"]
        out["summary"] = {"handlers_after_disable": sorted({s["ours_handlers"] for s in sm[1:]}),
                          "threads_after_disable": sorted({s["our_threads"] for s in sm[1:]}),
                          "private_mb": [sm[0]["private_mb"], sm[1]["private_mb"], sm[-1]["private_mb"]],
                          "handles": [sm[0]["handles"], sm[1]["handles"], sm[-1]["handles"]],
                          "gdi": [sm[0]["gdi"], sm[1]["gdi"], sm[-1]["gdi"]],
                          "engine_alive_after_disable": res.get("engine_alive_after_disable")}
    if CASE == "soak":
        sm = [s for s in res["samples"]]
        warm = [s for s in sm if int(s["tag"][2:]) >= 60] or sm
        out["summary"] = {"duration_s": sm[-1]["tag"], "frames": sm[-1].get("frames"),
                          "dropped": sm[-1].get("dropped"), "errors": sm[-1].get("errors"),
                          "private_mb": [warm[0]["private_mb"], warm[-1]["private_mb"]],
                          "drift_pct": round((warm[-1]["private_mb"] - warm[0]["private_mb"]) / warm[0]["private_mb"] * 100, 2),
                          "handles": [warm[0]["handles"], warm[-1]["handles"]], "gdi": [warm[0]["gdi"], warm[-1]["gdi"]],
                          "threads": [warm[0]["threads"], warm[-1]["threads"]]}
    print("HARD RESULT", json.dumps(out.get("summary", {k: out[k] for k in out if k != "samples"}), default=str), flush=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, default=str)
    if CASE == "crash1":
        os._exit(9)                       # no exit handlers, no flush: like a crash
    try:
        if MOD in bpy.context.preferences.addons:
            bpy.ops.preferences.addon_disable(module=MOD)
    finally:
        bpy.ops.wm.quit_blender()


def begin():
    r = Runner(S, done)
    RUN.append(r)
    r.start()


bpy.app.timers.register(begin, first_interval=2.0)
