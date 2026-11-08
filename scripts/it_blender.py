"""In-Blender integration test for the add-on (Windows, UI mode, event simulation).

    scripts/it_run.sh model|sculpt|toggle|resume1|resume2
Writes a JSON result to D:/TimelapseSpike/it/result_<case>.json and prints IT lines.
"""
import hashlib
import json
import os
import sys
import time
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from it_driver import Runner, grab, key, stroke, wait, call, move, text, path, ev, view3d  # noqa: E402

CASE = os.environ.get("IT_CASE", "model")
ROOT = os.environ.get("IT_ROOT", "D:/TimelapseSpike/it_root")
MOD = "bl_ext.user_default.blender_timelapse"
OUT = f"D:/TimelapseSpike/it/result_{CASE}.json"
res = {"case": CASE, "checks": {}, "errors": []}

# ---- no-C: verification: Python audit hook records every write/rename/delete/subprocess -------
WRITES = []
if os.environ.get("AUDIT_WRITES") == "1":
    _W = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def _audit(event, args):
        try:
            if event == "open":
                path, mode, flags = args
                if not isinstance(path, (str, bytes)):
                    return
                w = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                    (isinstance(flags, int) and flags & _W)
                if w:
                    WRITES.append(("open", os.fsdecode(path)))
            elif event in ("os.remove", "os.rename", "os.replace", "os.mkdir", "os.truncate", "shutil.rmtree",
                           "os.rmdir", "shutil.move"):
                WRITES.append((event, os.fsdecode(args[0]) if args and isinstance(args[0], (str, bytes)) else str(args)[:200]))
            elif event == "subprocess.Popen":
                exe, argv, cwd, env = args
                tmp = (env or {}).get("TEMP") if isinstance(env, dict) else None
                cmdline = argv if isinstance(argv, str) else " ".join(map(str, argv or []))
                WRITES.append(("popen", f"TEMP={tmp} cwd={cwd} cmd={cmdline[:160]}"))
            if len(WRITES) > 20000:
                del WRITES[:10000]
        except Exception:
            pass
    sys.addaudithook(_audit)


def check(name, cond, detail=None):
    res["checks"][name] = {"ok": bool(cond), "detail": detail}
    print("IT", "PASS" if cond else "FAIL", name, detail if detail is not None else "", flush=True)


def eng():
    return sys.modules[MOD].get_engine()


def p():
    return bpy.context.preferences.addons[MOD].preferences


def undo_n():
    from importlib import import_module
    ur = import_module(MOD + ".blender_adapter.undo_reader")
    e = eng()
    e._ensure_fs()
    addrs, active, _ = ur.read(e.tmp_dir(), e.fs)
    return len(addrs), active


def frames():
    return eng().worker.call(lambda s: [(f.id, f.kind, f.status) for f in s.timeline.frames])


def scene_sig():
    h = hashlib.sha1()
    for ob in sorted(bpy.data.objects, key=lambda o: o.name):
        h.update(ob.name.encode())
        h.update(repr([round(x, 6) for row in ob.matrix_world for x in row]).encode())
        if ob.type == 'MESH':
            h.update(f"{len(ob.data.vertices)}/{len(ob.data.polygons)}".encode())
    return h.hexdigest()


def setup():
    bpy.context.preferences.view.show_developer_ui = True    # test profile only: F3 finds operators
    bpy.ops.preferences.addon_enable(module=MOD)
    p().storage_folder = ROOT
    p().record_undo = True
    p().record_full_window = False
    p().resolution = os.environ.get("IT_RES", "1080p")      # export size cap (D33)
    win, area, reg = view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2 if CASE == "sculpt" else 12.0


def view3d_frame():
    win, area, reg = view3d()
    area.spaces.active.region_3d.view_distance = 12.0


def rec_on():
    eng().start()


def rec_off():
    eng().pause()


def set_undo(v):
    def f():
        p().record_undo = v
    return f


def export_and_wait(name):
    from importlib import import_module
    ui = import_module(MOD + ".ui")
    target = os.path.join(ROOT, "Exports", name)
    st = {}

    def start():
        st["t0"] = time.perf_counter()
        ui.start_export(eng(), target)

    def poll():
        job = eng().export_job
        if job is not None and job.state in ("pending", "running"):
            return ("repeat", 0.5)
        st["s"] = time.perf_counter() - st["t0"]
        return None
    return [call(start), poll, wait(0.6), call(lambda: res.__setitem__(f"export_{name}", {
        "target": target, "exists": os.path.exists(target), "seconds": round(st.get("s", -1), 1),
        "partial_left": os.path.exists(target.replace(".mp4", ".partial.mp4")), "status": eng().status.text}))]


def video_frames(path_):
    clip = bpy.data.movieclips.load(path_)
    n, size = clip.frame_duration, tuple(clip.size)
    bpy.data.movieclips.remove(clip)
    return n, size


# ----------------------------------------------------------------------------------------------
S = [call(setup), wait(1.0), move(0, 0)]
if CASE == "model":
    S += [call(lambda: res.__setitem__("dirty0", bpy.data.is_dirty)),
          call(lambda: res.__setitem__("sig0", scene_sig())),
          call(rec_on), wait(1.0),
          call(rec_off), call(rec_on), wait(1.0),
          call(lambda: res.__setitem__("dirty_after_toggle", bpy.data.is_dirty)),
          call(lambda: res.__setitem__("sig_after_toggle", scene_sig()))]
    # ON mode: 3 actions, undo, redo
    for dx, dy in ((40, 0), (0, 40), (-40, 0)):
        S += grab(dx, dy) + [wait(0.8)]
    S += key('Z', ctrl=True) + [wait(0.8)] + key('Z', ctrl=True, shift=True) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("frames_on", frames()))]
    # OFF mode: 2 actions, undo 2, redo 1, new action (discards one)
    S += [call(set_undo(False))]
    for dx, dy in ((30, 30), (-30, 30)):
        S += grab(dx, dy) + [wait(0.8)]
    S += key('Z', ctrl=True) + [wait(0.6)] + key('Z', ctrl=True) + [wait(0.8)]
    S += key('Z', ctrl=True, shift=True) + [wait(0.8)]
    S += grab(0, -50) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("frames_off", frames()))]
    # view change -> view frame
    S += [move(0, 0), ev('MIDDLEMOUSE', 'PRESS')] + path(0, 0, 120, 30, 10) + [ev('MIDDLEMOUSE', 'RELEASE'), wait(1.5)]
    S += [call(lambda: res.__setitem__("frames_view", frames()))]
    # idle: no frames
    S += [call(lambda: res.__setitem__("n_before_idle", len(frames()))), wait(5.0),
          call(lambda: res.__setitem__("n_after_idle", len(frames())))]
    S += export_and_wait("it_model.mp4")
elif CASE == "sculpt":
    S += [call(rec_on), wait(1.0)]
    for i in range(6):
        S += stroke(-150, -120 + 45 * i, 150, -100 + 45 * i) + [wait(0.7)]
    S += [move(-150, 170), ev('LEFTMOUSE', 'PRESS')] + path(-150, 170, 0, 175, 5) + [wait(1.0)] + \
         path(0, 175, 150, 180, 5) + [ev('LEFTMOUSE', 'RELEASE'), wait(0.8)]     # pen rests 1 s
    S += [call(lambda: res.__setitem__("frames_sculpt", frames()))]
    S += export_and_wait("it_sculpt.mp4")
elif CASE == "toggle":
    # Record via the real UI (F3 operator search) must not add an undo step or dirty the file
    S += [call(lambda: res.__setitem__("undo_before", undo_n())),
          call(lambda: res.__setitem__("dirty0", bpy.data.is_dirty))]
    S += key('F3') + [wait(0.6)] + text("record / pause") + [wait(0.6)] + key('RET') + [wait(1.0)]
    S += [call(lambda: res.__setitem__("recording_after_f3", eng().recording)),
          call(lambda: res.__setitem__("undo_after", undo_n())),
          call(lambda: res.__setitem__("dirty_after", bpy.data.is_dirty))]
elif CASE == "motion":
    FF = "D:/Tools/ffmpeg/bin/ffmpeg.exe"
    mst = {"gaps": [], "last": None, "on": False}

    def meter():
        t = time.perf_counter()
        if mst["on"] and mst["last"] is not None:
            mst["gaps"].append((t - mst["last"]) * 1000)
        mst["last"] = t
        return 0.01

    def meter_on():
        mst["gaps"], mst["last"], mst["on"] = [], None, True

    def meter_off(tag):
        def f():
            mst["on"] = False
            g = sorted(mst["gaps"]) or [0]
            res[f"gaps_{tag}"] = {"n": len(g), "p50": round(g[len(g) // 2], 1), "p95": round(g[int(len(g) * .95)], 1),
                                  "max": round(g[-1], 1), "over_33": sum(1 for x in g if x > 33)}
        return f

    def orbit(dx):
        return [move(0, 0), ev('MIDDLEMOUSE', 'PRESS')] + sum(
            [[move(int(dx * i / 40), int(10 * i / 40)), wait(0.05)] for i in range(41)], []) + \
            [ev('MIDDLEMOUSE', 'RELEASE'), wait(1.2)]

    S += [call(lambda: setattr(p(), "ffmpeg_path", FF)),
          call(lambda: bpy.app.timers.register(meter, first_interval=0.01)), call(rec_on), wait(1.0)]
    S += [call(lambda: setattr(p(), "view_sample_hz", 0)), call(meter_on)] + orbit(160) + [call(meter_off("hz0"))]
    S += [call(lambda: res.__setitem__("n_after_hz0", len(frames())))]
    S += [call(lambda: setattr(p(), "view_sample_hz", 15)), call(meter_on)] + orbit(-160) + [call(meter_off("hz15"))]
    S += [call(lambda: res.__setitem__("frames_motion", frames())),
          call(lambda: res.__setitem__("dropped", eng().status.dropped))]
    S += [call(lambda: bpy.app.timers.unregister(meter))]
    S += export_and_wait("it_motion_sw.mp4")
    S += [call(lambda: setattr(p(), "use_gpu_encoder", True))]
    S += export_and_wait("it_motion_gpu.mp4")
elif CASE == "4k":
    S += [call(lambda: setattr(p(), "resolution", "4k")),
          call(lambda: setattr(p(), "ffmpeg_path", "D:/Tools/ffmpeg/bin/ffmpeg.exe")), call(rec_on), wait(1.0)]
    S += grab(40, 0) + [wait(0.8)] + grab(0, 40) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("size_4k", eng().worker.call(lambda s: s.size))),
          call(lambda: res.__setitem__("frames_4k", frames()))]
    S += export_and_wait("it_4k.mp4")
elif CASE == "full":
    S += [call(lambda: setattr(p(), "record_full_window", True)), call(rec_on), wait(1.0)]
    S += grab(40, 0) + [wait(0.8)] + grab(0, 40) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("frames_full", frames())),
          call(lambda: res.__setitem__("size_full", eng().worker.call(lambda s: s.size))),
          call(lambda: res.__setitem__("win_size", (bpy.context.window_manager.windows[0].width,
                                                    bpy.context.window_manager.windows[0].height)))]
    S += export_and_wait("it_full.mp4")
elif CASE == "dialog":
    def find_browser():
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'FILE_BROWSER':
                    prm = area.spaces.active.params
                    res["dialog"] = {"directory": prm.directory.decode() if isinstance(prm.directory, bytes) else prm.directory,
                                     "filename": prm.filename}
                    return
        res["dialog"] = None
    S += [call(lambda: res.__setitem__("exports_dir_expected", os.path.join(ROOT, "Exports")))]
    S += key('F3') + [wait(0.6)] + text("export video") + [wait(0.6)] + key('RET') + [wait(1.5)]
    S += [call(find_browser), wait(0.3)] + key('ESC') + [wait(0.8)]
elif CASE == "reload":
    def our_handlers():
        return sum(1 for n in ("depsgraph_update_post", "undo_post", "redo_post", "load_pre", "load_post")
                   for fn in getattr(bpy.app.handlers, n) if getattr(fn, "__name__", "").startswith(("timelapse_", "on_")))
    S += [call(rec_on), wait(1.0)] + grab(40, 0) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("handlers_before", our_handlers())),
          call(lambda: res.__setitem__("key_before", eng().session_key)),
          call(lambda: bpy.ops.wm.open_mainfile(filepath="D:/TimelapseSpike/scenes/reload_other.blend")), wait(2.0),
          call(lambda: res.__setitem__("handlers_after", our_handlers())),
          call(lambda: res.__setitem__("recording_after_load", eng().recording)),
          call(lambda: res.__setitem__("worker_after_load", eng().worker is not None)),
          call(view3d_frame), wait(0.5), move(0, 0), call(rec_on), wait(1.0)] + grab(0, 40) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("key_after", eng().session_key)),
          call(lambda: res.__setitem__("frames_other", frames()))]
elif CASE == "resume1":
    S += [call(rec_on), wait(1.0)] + grab(40, 0) + [wait(0.8)] + grab(0, 40) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("frames_before_quit", frames()))]
elif CASE == "resume2":
    S += [wait(2.0), call(lambda: res.__setitem__("recording_on_open", eng().recording))]
    S += grab(-40, 0) + [wait(0.8)]
    S += [call(lambda: res.__setitem__("frames_after_resume", frames()))]


def evaluate():
    if CASE == "model":
        check("blend not dirty after record/pause", res["dirty0"] is False and res["dirty_after_toggle"] is False)
        check("scene unchanged by record/pause", res["sig0"] == res["sig_after_toggle"])
        on = res["frames_on"]
        check("ON: baseline + 3 actions + undo + redo", [k for _, k, _ in on] ==
              ["baseline", "action", "action", "action", "undo", "redo"], [k for _, k, _ in on])
        off = res["frames_off"][len(on):]
        check("OFF: undo/redo add no frames; new action discards", [(k, s) for _, k, s in off] ==
              [("action", "live"), ("action", "discarded"), ("action", "live")], off)
        check("view change adds a view frame", res["frames_view"][-1][1] == "view", res["frames_view"][-1])
        check("idle adds no frames", res["n_before_idle"] == res["n_after_idle"])
        ex = res["export_it_model.mp4"]
        live = sum(1 for f in res["frames_view"] if f[2] == "live")
        n, size = video_frames(ex["target"]) if ex["exists"] else (0, None)
        check("export written, no partial left", ex["exists"] and not ex["partial_left"], ex)
        check("video frames = live + 2 s hold", n == live + 60, {"video": n, "live": live, "size": size})
    elif CASE == "sculpt":
        fr = res["frames_sculpt"]
        check("one frame per stroke incl. resting pen", [k for _, k, _ in fr] == ["baseline"] + ["action"] * 7,
              [k for _, k, _ in fr])
        ex = res["export_it_sculpt.mp4"]
        n, size = video_frames(ex["target"]) if ex["exists"] else (0, None)
        check("sculpt export", ex["exists"] and n == len(fr) + 60, {"video": n, "size": size, **ex})
    elif CASE == "toggle":
        check("Record via F3 search started recording", res["recording_after_f3"])
        check("no undo step added by the panel operator", res["undo_before"] == res["undo_after"],
              [res["undo_before"], res["undo_after"]])
        check("file not dirty", not res["dirty0"] and not res["dirty_after"])
    elif CASE == "motion":
        import subprocess
        fr = res["frames_motion"]
        n0 = res["n_after_hz0"]
        motion = [f for f in fr[n0:] if f[1] == "view"]
        check("hz=0: orbit gives only the settled view", sum(1 for f in fr[:n0] if f[1] == "view") == 1,
              [f[1] for f in fr[:n0]])
        check("hz=15: orbit of ~2 s gives many view frames", len(motion) >= 10, len(motion))
        check("no frames dropped", res["dropped"] == 0, res["dropped"])
        g0, g15 = res["gaps_hz0"], res["gaps_hz15"]
        check("orbit responsiveness with sampling (p95 tick gap within 15 ms of hz=0)",
              g15["p95"] <= g0["p95"] + 15, {"hz0": g0, "hz15": g15})
        probe = "D:/Tools/ffmpeg/bin/ffprobe.exe"
        for name in ("it_motion_sw.mp4", "it_motion_gpu.mp4"):
            ex = res[f"export_{name}"]
            out = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                                  "stream=codec_name,pix_fmt,width,height,nb_read_frames", "-of", "json", ex["target"]],
                                 capture_output=True, text=True).stdout if ex["exists"] else "{}"
            st = (json.loads(out).get("streams") or [{}])[0]
            live = sum(1 for f in fr if f[2] == "live")
            check(f"{name}: h264 yuv420p, frames = live + hold",
                  st.get("codec_name") == "h264" and st.get("pix_fmt") == "yuv420p" and
                  int(st.get("nb_read_frames", 0)) == live + 60, {"probe": st, "live": live, "secs": ex["seconds"]})
        log = [l for l in eng().log.ring if "export.end" in l]
        res["encoders_used"] = [json.loads(l).get("encoder") for l in log]
        check("software then GPU encoder used", res["encoders_used"][-2:] == ["ffmpeg:libx264", "ffmpeg:h264_nvenc"],
              res["encoders_used"])
    elif CASE == "4k":
        import subprocess
        w, h = res["size_4k"]
        check("4K session: long edge 3840, even dims", max(w, h) == 3840 and w % 2 == 0 and h % 2 == 0, (w, h))
        ex = res["export_it_4k.mp4"]
        out = subprocess.run(["D:/Tools/ffmpeg/bin/ffprobe.exe", "-v", "error", "-select_streams", "v:0",
                              "-count_frames", "-show_entries", "stream=codec_name,pix_fmt,width,height,nb_read_frames",
                              "-of", "json", ex["target"]], capture_output=True, text=True).stdout if ex["exists"] else "{}"
        st = (json.loads(out).get("streams") or [{}])[0]
        live = sum(1 for f in res["frames_4k"] if f[2] == "live")
        check("4K export plays: h264 yuv420p 3840 wide, frames = live + hold",
              st.get("width") == w and st.get("pix_fmt") == "yuv420p" and int(st.get("nb_read_frames", 0)) == live + 60,
              {"probe": st, "secs": ex["seconds"]})
    elif CASE == "reload":
        check("handlers survive file load", res["handlers_before"] == res["handlers_after"] > 0,
              [res["handlers_before"], res["handlers_after"]])
        check("session closed on load (new file has none yet)",
              not res["recording_after_load"] and not res["worker_after_load"])
        check("recording works in the new file with its own session",
              res["key_after"] != res["key_before"] and [k for _, k, _ in res["frames_other"]] == ["baseline", "action"],
              res["frames_other"])
    elif CASE == "full":
        fr = res["frames_full"]
        (w, h), (ww, wh) = res["size_full"], res["win_size"]
        check("full window: frames recorded", [k for _, k, _ in fr] == ["baseline", "action", "action"], fr)
        check("full window: aspect matches the window", abs(w / h - ww / wh) < 0.01, {"size": (w, h), "window": (ww, wh)})
        ex = res["export_it_full.mp4"]
        check("full window export", ex["exists"], ex)
    elif CASE == "dialog":
        d = res["dialog"]
        exp = os.path.normcase(os.path.normpath(res["exports_dir_expected"]))
        got = os.path.normcase(os.path.normpath(d["directory"])) if d else None
        check("Save dialog opened", d is not None, d)
        check("default folder is <storage>/Exports on D:", got == exp and got.startswith("d:"), {"got": got, "expected": exp})
        check("suggested name", d is not None and d["filename"].endswith("-timelapse.mp4"), d)
    elif CASE == "resume1":
        check("frames before quit", len(res["frames_before_quit"]) == 3, res["frames_before_quit"])
    elif CASE == "resume2":
        check("recording resumed on open", res["recording_on_open"])
        fr = res["frames_after_resume"]
        check("old frames kept, new baseline + action appended",
              len(fr) == 5 and fr[3][1] == "baseline" and fr[4][1] == "action", fr)


def audit_report():
    if os.environ.get("AUDIT_WRITES") != "1":
        return
    sysdrive = (os.environ.get("SystemDrive") or "C:").upper()
    on_c = [w for w in WRITES if w[0] != "popen" and os.path.abspath(w[1]).upper().startswith(sysdrive)]
    popens = [w[1] for w in WRITES if w[0] == "popen"]
    by_root = {}
    for w in WRITES:
        if w[0] != "popen":
            r = os.path.abspath(w[1]).split(os.sep)[:3]
            by_root[os.sep.join(r)] = by_root.get(os.sep.join(r), 0) + 1
    res["audit"] = {"writes": len(WRITES), "by_root": by_root, "on_system_drive": on_c[:50], "subprocesses": popens}
    check("no Python-level writes on the system drive", not on_c, on_c[:10])
    ours = [p for p in popens if "ffprobe" not in p]          # ffprobe = this test's own checks
    bad = [p for p in ours if not p.startswith("TEMP=D:")]
    check("every add-on subprocess gets TEMP on the storage drive", ours and not bad, ours)


def done():
    try:
        evaluate()
        audit_report()
    except Exception:
        res["errors"].append(traceback.format_exc())
        print("IT ERROR", traceback.format_exc(), flush=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1, default=str)
    ok = all(c["ok"] for c in res["checks"].values()) and not res["errors"]
    print("IT RESULT", "OK" if ok else "FAILED", flush=True)
    if CASE == "resume1":
        bpy.ops.wm.quit_blender()                 # exit_pre keeps the recording flag
        return
    try:
        bpy.ops.preferences.addon_disable(module=MOD)
    finally:
        bpy.ops.wm.quit_blender()


def begin():
    try:
        Runner(S, done).start()
    except Exception:
        print("IT ERROR", traceback.format_exc(), flush=True)
        bpy.ops.wm.quit_blender()


bpy.app.timers.register(begin, first_interval=2.0)
