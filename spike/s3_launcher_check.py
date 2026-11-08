# S3c: does reading print_undo_steps via fd-1 redirect work when Blender has no console
# (started through blender-launcher.exe)? Writes its verdict to a file on D:.
import bpy, sys, os, json, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def go():
    out = {"stdout_isatty": None}
    try:
        out["fd1_valid"] = True
        try:
            os.fstat(1)
        except OSError as e:
            out["fd1_valid"] = repr(e)
        out["sys_stdout"] = repr(sys.stdout)
        import probe
        probe.LOG_DIR = "D:/TimelapseSpike/logs/"
        win = bpy.context.window_manager.windows[0]
        area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
        reg = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=win, area=area, region=reg):
            bpy.ops.ed.undo_push(message="launcher-test")
        out["undo"] = probe.undo_steps()
    except Exception:
        out["error"] = traceback.format_exc()
    with open("D:/TimelapseSpike/logs/s3_launcher_check.json", "w") as f:
        json.dump(out, f, indent=1)
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
