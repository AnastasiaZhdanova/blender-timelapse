"""Background mode (no UI): the add-on must enable, refuse to record with a message, and disable
cleanly.   blender --background --python scripts/it_background.py"""
import sys
import traceback

import bpy

MOD = "bl_ext.user_default.blender_timelapse"
ok = True
try:
    bpy.ops.preferences.addon_enable(module=MOD)
    eng = sys.modules[MOD].get_engine()
    try:
        eng.start()
        print("IT FAIL start() did not refuse in background mode", flush=True)
        ok = False
    except RuntimeError as e:
        print("IT PASS start() refuses in background:", e, flush=True)
    bpy.ops.wm.read_homefile(use_empty=True)          # a file load in background mode
    print("IT PASS file load with the add-on enabled", flush=True)
    bpy.ops.preferences.addon_disable(module=MOD)
    left = [f for n in ("depsgraph_update_post", "load_post") for f in getattr(bpy.app.handlers, n)
            if getattr(f, "__name__", "").startswith(("timelapse_", "on_load"))]
    print("IT", "PASS" if not left else "FAIL", "no handlers left after disable", left, flush=True)
    ok = ok and not left
except Exception:
    ok = False
    print("IT ERROR", traceback.format_exc(), flush=True)
print("IT RESULT", "OK" if ok else "FAILED", flush=True)
