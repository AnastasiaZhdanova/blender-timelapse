# S5: bpy.ops.screen.screenshot (whole window) cost and behavior, for comparison with GDI.
import bpy, os, time, json


def go():
    win = bpy.context.window_manager.windows[0]
    area = win.screen.areas[0]
    res = {"window": [win.width, win.height], "runs": []}
    for i in range(6):
        p = f"D:/TimelapseSpike/tmp/s5_shot_{i}.png"
        t = time.perf_counter()
        try:
            with bpy.context.temp_override(window=win, area=area):
                r = bpy.ops.screen.screenshot(filepath=p, check_existing=False)
            ms = (time.perf_counter() - t) * 1000
            res["runs"].append({"ms": round(ms, 1), "ret": list(r), "bytes": os.path.getsize(p) if os.path.exists(p) else None})
        except Exception as e:
            res["runs"].append({"err": repr(e)})
        if os.path.exists(p):
            os.remove(p)
    try:
        props = [p.identifier for p in bpy.ops.screen.screenshot.get_rna_type().properties]
        res["props"] = props
    except Exception as e:
        res["props"] = repr(e)
    print("S5S", json.dumps(res), flush=True)
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
