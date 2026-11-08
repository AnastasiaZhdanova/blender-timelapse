# S3 part 1 + S1 prerequisite: can Python see the undo stack? Is event_simulate available?
# Run in UI mode with --enable-event-simulate.
import bpy


def p(*a):
    print("S3I", *a, flush=True)


def go():
    win = bpy.context.window_manager.windows[0]
    p("event_simulate attr", hasattr(win, "event_simulate"))
    wm = bpy.context.window_manager
    p("wm attrs with undo", [a for a in dir(wm) if "undo" in a.lower()])
    p("screen/window attrs with undo", [a for a in dir(win) if "undo" in a.lower()], [a for a in dir(win.screen) if "undo" in a.lower()])
    p("bpy.app attrs", [a for a in dir(bpy.app) if "undo" in a.lower()])
    p("prefs undo_steps", bpy.context.preferences.edit.undo_steps, "undo_memory_limit", bpy.context.preferences.edit.undo_memory_limit)
    # Do a few undoable things, then try reading the undo_history enum
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    reg = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=win, area=area, region=reg):
        bpy.ops.transform.translate(value=(1, 0, 0))
        bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
    try:
        rna = bpy.ops.ed.undo_history.get_rna_type()
        p("undo_history props", [pr.identifier for pr in rna.properties])
        items = rna.properties["item"].enum_items
        p("undo_history enum_items (static)", [(i.identifier, i.name) for i in items])
    except Exception as e:
        p("undo_history rna error", repr(e))
    try:
        with bpy.context.temp_override(window=win, area=area, region=reg):
            from bpy.types import ED_OT_undo_history  # noqa
        p("ED_OT_undo_history class available")
    except Exception as e:
        p("ED_OT class", repr(e))
    p("wm.operators", [o.bl_idname for o in wm.operators])
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
