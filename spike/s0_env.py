# S0: report where Blender puts its user resources and temp dir under the spike env.
import bpy, sys, os, tempfile
print("S0 version", bpy.app.version_string)
print("S0 USER_RESOURCES env", os.environ.get("BLENDER_USER_RESOURCES"))
for kind in ("CONFIG", "SCRIPTS", "EXTENSIONS", "DATAFILES"):
    print("S0 user_resource", kind, bpy.utils.user_resource(kind))
print("S0 bpy.app.tempdir", bpy.app.tempdir)
print("S0 tempfile.gettempdir", tempfile.gettempdir())
print("S0 prefs temp", bpy.context.preferences.filepaths.temporary_directory)
print("S0 handlers", [h for h in dir(bpy.app.handlers) if not h.startswith("_")])
print("S0 has event_simulate", hasattr(bpy.types.Window, "event_simulate"))
