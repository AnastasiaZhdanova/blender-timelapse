"""Phase 3 chaos tests in Blender (UI mode, event simulation).

  CHAOS=lowspace|drive|viewport|spam|burst|export_rec
"""
import json
import os
import subprocess
import sys
import time
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from it_driver import Runner, grab, key, wait, call, move, view3d  # noqa: E402

CASE = os.environ.get("CHAOS", "lowspace")
MOD = "bl_ext.user_default.blender_timelapse"
ROOT = os.environ.get("IT_ROOT", "D:/TimelapseSpike/it_root")
OUT = f"D:/TimelapseSpike/it/chaos_{CASE}.json"
res = {"case": CASE, "checks": {}}


def check(name, cond, detail=None):
    res["checks"][name] = {"ok": bool(cond), "detail": str(detail)[:500]}
    print("IT", "PASS" if cond else "FAIL", name, detail if detail is not None else "", flush=True)


def eng():
    return sys.modules[MOD].get_engine()


def emod():
    return sys.modules[MOD + ".blender_adapter.engine"]


def p():
    return bpy.context.preferences.addons[MOD].preferences


def frames():
    return eng().worker.call(lambda s: [(f.id, f.kind, f.status) for f in s.timeline.frames])


def setup(root=ROOT):
    def f():
        bpy.ops.preferences.addon_enable(module=MOD)
        p().storage_folder = root
        p().record_undo = False
        p().ffmpeg_path = "D:/Tools/ffmpeg/bin/ffmpeg.exe"
        p().diagnostics = os.environ.get("DIAG") == "1"
        win, area, reg = view3d()
        area.spaces.active.region_3d.view_distance = 12.0
    return f


def stash(name, fn):
    return call(lambda: res.__setitem__(name, fn()))


S = []
if CASE == "lowspace":
    S += [call(setup()), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(0.8)]
    S += grab(30, 0) + [wait(0.8), stash("n_before", lambda: len(frames()))]
    S += [call(lambda: setattr(emod(), "PAUSE_FREE_BYTES", 1 << 60)),   # simulate a nearly full drive
          call(lambda: setattr(eng(), "_space_checked", -1e9))]
    S += grab(0, 30) + [wait(0.8)]
    S += [stash("recording_after", lambda: eng().recording), stash("status_after", lambda: eng().status_text()),
          stash("n_after", lambda: len(frames()))]
    S += [call(lambda: setattr(emod(), "PAUSE_FREE_BYTES", 512 * 1024 ** 2)), call(lambda: eng().start()), wait(0.8)]
    S += grab(-30, 0) + [wait(0.8), stash("recording_again", lambda: eng().recording),
                         stash("n_again", lambda: len(frames()))]
elif CASE == "drive":
    S += [call(lambda: subprocess.run(["subst", "X:", "D:\\TimelapseSpike\\subst_root"], check=True)),
          call(setup("X:/tl")), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(0.8)]
    S += grab(30, 0) + [wait(0.8)] + grab(0, 30) + [wait(0.8), stash("n_before", lambda: len(frames()))]
    S += [call(lambda: res.__setitem__("subst_removed", subprocess.run(["subst", "X:", "/d"]).returncode)), wait(11.0)]
    for dx, dy in ((-30, 0), (0, -30), (30, 30), (-30, -30)):
        S += grab(dx, dy) + [wait(0.8)]
    S += [stash("recording_after", lambda: eng().recording), stash("status_after", lambda: eng().status_text())]
    S += [call(lambda: subprocess.run(["subst", "X:", "D:\\TimelapseSpike\\subst_root"])),
          stash("frames_on_disk", lambda: _count_frames("D:/TimelapseSpike/subst_root/tl"))]
elif CASE == "viewport":
    def to_type(t):
        def f():
            win = bpy.context.window_manager.windows[0]
            area = max((a for a in win.screen.areas if a.type in ('VIEW_3D', 'OUTLINER') and a.width > 600),
                       key=lambda a: a.width * a.height)
            area.type = t                   # test file only: the user closes/changes the 3D view
        return f

    def nudge():
        ob = bpy.data.objects.get("Cube")
        ob.location.x += 0.1                 # test scene only: an edit while no 3D view exists
    S += [call(setup()), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(0.8)]
    S += grab(30, 0) + [wait(0.8), stash("n_before", lambda: len(frames()))]
    S += [call(to_type('OUTLINER')), wait(0.5), call(nudge), wait(1.0), call(nudge), wait(1.0),
          stash("n_no_view", lambda: len(frames())), stash("errors_no_view", lambda: eng().status.errors)]
    S += [call(to_type('VIEW_3D')), wait(0.8), move(0, 0)] + grab(0, 30) + [wait(0.8),
          stash("n_after", lambda: len(frames())), stash("recording", lambda: eng().recording)]
elif CASE == "spam":
    S += [call(setup()), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(0.8)]
    for dx in (20, -20, 20, -20, 20):
        S += grab(dx, 10) + [wait(0.6)]
    for i in range(30):                          # rapid undo/redo, 2 events per 60 ms
        S += key('Z', ctrl=True) + key('Z', ctrl=True, shift=True)
    S += key('Z', ctrl=True) + key('Z', ctrl=True) + [wait(1.0)]
    S += [stash("frames_spam", frames), stash("errors", lambda: eng().status.errors)]
elif CASE == "burst":
    def burst():
        t = time.perf_counter()
        for _ in range(10000):
            eng().cb_depsgraph(None, None)
        res["burst_ms"] = round((time.perf_counter() - t) * 1000, 1)
    S += [call(setup()), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(1.0),
          stash("n0", lambda: len(frames())), call(burst), wait(1.5), stash("n1", lambda: len(frames()))]
elif CASE == "unicode":
    UROOT = "D:/TimelapseSpike/it_root_ünïcødé Тест"
    S += [call(setup(UROOT)), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(0.8)]
    S += grab(30, 0) + [wait(0.8)] + grab(0, 30) + [wait(0.8)]

    def start_exp():
        from importlib import import_module
        res["target"] = os.path.join(UROOT, "Exports", "видео ü.mp4")
        import_module(MOD + ".ui").start_export(eng(), res["target"])

    def poll():
        j = eng().export_job
        return ("repeat", 0.3) if j is not None and j.state in ("pending", "running") else None
    S += [stash("session_dir", lambda: eng().session_dir()), stash("frames_u", frames), call(start_exp), poll,
          wait(0.5), stash("exists", lambda: os.path.exists(res["target"])), stash("status", lambda: eng().status_text())]
elif CASE == "storage":
    from it_driver import text
    SYS_ROOT = "D:/TimelapseSpike/it_sys_root"

    def stor():
        return sys.modules[MOD + ".core.storage"]

    def no_folder():
        bpy.context.preferences.view.show_developer_ui = True
        bpy.ops.preferences.addon_enable(module=MOD)
        p().storage_folder = ""
        p().record_undo = True

    def browser():
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'FILE_BROWSER':
                    d = area.spaces.active.params.directory
                    return d.decode() if isinstance(d, bytes) else d
        return None

    def pretend_d_is_system():                 # test only: no real writes to C:
        stor().system_drive = lambda: "D:\\"

    def choose(path):
        def f():
            bpy.ops.timelapse.choose_storage('EXEC_DEFAULT', directory=path, start_after=True)
        return f
    S += [call(no_folder), wait(1.0), move(0, 0), stash("status0", lambda: eng().status_text())]
    S += key('F3') + [wait(0.6)] + text("record / pause") + [wait(0.6)] + key('RET') + [wait(1.5)]
    def esc_in_browser_window():
        # the picker is a separate window: send Esc there, not to the main window
        for win in bpy.context.window_manager.windows:
            if any(a.type == 'FILE_BROWSER' for a in win.screen.areas):
                x, y = win.width // 2, win.height // 2
                win.event_simulate('MOUSEMOVE', 'NOTHING', x=x, y=y)
                win.event_simulate('ESC', 'PRESS', x=x, y=y)
                win.event_simulate('ESC', 'RELEASE', x=x, y=y)
    S += [stash("picker_dir", browser), call(esc_in_browser_window), wait(1.0),
          stash("picker_closed", lambda: browser() is None)]
    S += [stash("recording_after_cancel", lambda: eng().recording), stash("folder_after_cancel", lambda: p().storage_folder)]
    S += [call(pretend_d_is_system), call(choose(SYS_ROOT + "/")), wait(1.0)]
    S += [stash("recording_before_confirm", lambda: eng().recording)] + key('RET') + [wait(1.5)]
    S += [stash("recording_after_confirm", lambda: eng().recording), stash("folder", lambda: p().storage_folder),
          stash("status_sys", lambda: eng().status_text())]
    S += [call(lambda: setattr(emod(), "SYSTEM_PAUSE_FREE_BYTES", 1 << 60)),
          call(lambda: setattr(eng(), "_space_checked", -1e9)), stash("n_pre", lambda: len(frames())), stash("modal_ops", lambda: [o.bl_idname for w in bpy.context.window_manager.windows for o in w.modal_operators]), move(0, 0)] + grab(30, 0) + [wait(1.2), stash("n_post", lambda: len(frames()))]
    S += [stash("recording_low", lambda: eng().recording), stash("status_low", lambda: eng().status_text())]
elif CASE == "export_rec":
    S += [call(setup()), wait(1.0), move(0, 0), call(lambda: eng().start()), wait(0.8)]
    for dx in (20, -20, 20):
        S += grab(dx, 10) + [wait(0.6)]

    def start_exp():
        from importlib import import_module
        import_module(MOD + ".ui").start_export(eng(), os.path.join(ROOT, "Exports", "while_rec.mp4"))
        res["snapshot_live"] = sum(1 for f in frames() if f[2] == "live")
    S += [call(start_exp)] + grab(0, 30) + [wait(0.4)] + grab(0, -30) + [wait(1.5)]

    def poll():
        j = eng().export_job
        return ("repeat", 0.3) if j is not None and j.state in ("pending", "running") else None
    S += [poll, wait(0.5), stash("status", lambda: eng().status_text()), stash("recording", lambda: eng().recording),
          stash("n_total", lambda: len(frames()))]


def _count_frames(sdir_root):
    n = 0
    for d in os.listdir(os.path.join(sdir_root, "sessions")):
        with open(os.path.join(sdir_root, "sessions", d, "timeline.jsonl"), encoding="utf-8") as f:
            n += sum(1 for l in f if '"e":"frame"' in l)
    return n


def evaluate():
    if CASE == "lowspace":
        check("recording stops before the drive fills", res["recording_after"] is False and
              res["n_after"] == res["n_before"], {k: v for k, v in res.items() if k != 'checks'})
        check("clear status", "Storage full" in res["status_after"], res["status_after"])
        check("Record works again when space is back", res["recording_again"] and res["n_again"] > res["n_after"])
    elif CASE == "drive":
        check("subst removed", res["subst_removed"] == 0)
        check("recording pauses with a storage message", not res["recording_after"] and
              ("storage" in res["status_after"].lower()), res["status_after"])
        check("frames written before the drive vanished are on disk", res["frames_on_disk"] >= res["n_before"],
              {"on_disk": res["frames_on_disk"], "before": res["n_before"]})
    elif CASE == "viewport":
        check("no 3D view: no frames, no errors", res["n_no_view"] == res["n_before"] and res["errors_no_view"] == 0, res)
        check("3D view back: recording continues", res["recording"] and res["n_after"] > res["n_no_view"], res)
    elif CASE == "spam":
        fr = res["frames_spam"]
        live = [f for f in fr if f[2] == "live"]
        check("undo/redo spam: no errors", res["errors"] == 0, res["errors"])
        # 5 grabs, then net effect of the spam = 2 undos -> baseline + 3 live actions
        check("final state matches the undo stack", [f[1] for f in live] == ["baseline", "action", "action", "action"],
              fr)
    elif CASE == "burst":
        check("10,000 depsgraph events -> one capture", res["n1"] - res["n0"] <= 1, res)
        check("burst handled quickly", res["burst_ms"] < 500, res["burst_ms"])
    elif CASE == "unicode":
        check("records with non-ASCII .blend and storage paths",
              [f[1] for f in res["frames_u"]] == ["baseline", "action", "action"], res["frames_u"])
        check("session folder under the non-ASCII root", "ünïcødé Тест" in res["session_dir"], res["session_dir"])
        check("exports to a non-ASCII file name", res["exists"] and res["status"].startswith("Saved"), res["status"])
    elif CASE == "storage":
        check("no folder yet: status asks to press Record", res["status0"] == "Press Record to choose a storage folder",
              res["status0"])
        check("first Record opens the folder picker on a non-system drive",
              bool(res["picker_dir"]) and res["picker_dir"].upper().startswith("D:"), res["picker_dir"])
        check("cancelling the picker records nothing", not res["recording_after_cancel"] and
              res["folder_after_cancel"] == "", [res["recording_after_cancel"], res["folder_after_cancel"]])
        check("system-drive folder needs confirmation", not res["recording_before_confirm"])
        check("after confirming: folder saved and recording", res["recording_after_confirm"] and
              os.path.normcase(os.path.normpath(res["folder"])) == os.path.normcase(os.path.normpath(SYS_ROOT)),
              [res["recording_after_confirm"], res["folder"]])
        check("status shows the system-drive notice", "system drive" in res["status_sys"], res["status_sys"])
        check("stricter limit on the system drive pauses recording",
              not res["recording_low"] and "System drive almost full" in res["status_low"], res["status_low"])
    elif CASE == "export_rec":
        check("export while recording finished", res["status"].startswith("Saved"), res["status"])
        check("recording continued during export", res["recording"] and res["n_total"] > res["snapshot_live"], res)


def done():
    try:
        evaluate()
    except Exception:
        print("IT ERROR", traceback.format_exc(), flush=True)
        res["checks"]["evaluate"] = {"ok": False}
    try:
        with open(OUT, "w") as f:
            json.dump({k: v for k, v in res.items()}, f, indent=1, default=str)
    except Exception:
        print("IT ERROR writing result", traceback.format_exc(), flush=True)
    print("IT RESULT", "OK" if all(c["ok"] for c in res["checks"].values()) else "FAILED", flush=True)
    try:
        bpy.ops.preferences.addon_disable(module=MOD)
    finally:
        if CASE == "drive":
            subprocess.run(["subst", "X:", "/d"])
        bpy.ops.wm.quit_blender()


Runner(S, done).start() if False else bpy.app.timers.register(lambda: (Runner(S, done).start(), None)[1],
                                                               first_interval=2.0)
