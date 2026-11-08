# S1: which signals fire for modeling actions driven by real (simulated) input events.
#   run_blender.sh --enable-event-simulate scenes/cube.blend --python spike/s1_modeling.py
import bpy, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from simdrive import Driver, step_block, key, drag, move_to, path, at_pos, wait, mark, snap, call

S = []
S += [move_to(0, 0)]
S += step_block("idle_baseline", [wait(2.0)])
S += step_block("grab_confirm", key('G') + path(0, 0, 120, 40) + key('LEFTMOUSE'))
S += step_block("grab_cancel", key('G') + path(120, 40, 200, 80) + key('RIGHTMOUSE'))
S += step_block("rotate_enter", [move_to(60, 60)] + key('R') + path(60, 60, 140, -20) + key('RET'))
S += step_block("box_select_empty", drag('LEFTMOUSE', -400, 250, -300, 150))
S += step_block("click_select_cube", [move_to(120, 40)] + key('LEFTMOUSE'))
S += step_block("subsurf_ctrl1", key('ONE', ctrl=True))
S += step_block("subsurf_ctrl2", key('TWO', ctrl=True))
S += step_block("tab_to_edit", key('TAB'))
S += step_block("select_all_A", key('A'))
S += step_block("extrude_E", [move_to(120, 40)] + key('E') + path(120, 40, 120, 160) + key('LEFTMOUSE'))
S += step_block("bevel_ctrlB", [move_to(200, 0)] + key('B', ctrl=True) + path(200, 0, 260, 0) + key('LEFTMOUSE'))
S += step_block("loopcut_ctrlR", [move_to(120, 40)] + key('R', ctrl=True) + path(120, 40, 125, 45, 2)
                + key('LEFTMOUSE') + key('RIGHTMOUSE'))
S += step_block("tab_to_object", key('TAB'))
S += step_block("add_menu_cube", [move_to(-250, -100)] + key('A', shift=True) + [wait(0.4)]
                + key('C') + key('U') + key('B') + key('E') + [wait(0.4)] + key('RET'))
S += step_block("delete_DEL", key('DEL'))
S += step_block("undo_x3", key('Z', ctrl=True) + [wait(0.3)] + key('Z', ctrl=True) + [wait(0.3)] + key('Z', ctrl=True))
S += step_block("redo_x2", key('Z', ctrl=True, shift=True) + [wait(0.3)] + key('Z', ctrl=True, shift=True))
S += step_block("orbit_MMB", drag('MIDDLEMOUSE', 0, 0, 150, 60, n=12))
S += step_block("zoom_wheel", [move_to(0, 0)] + [at_pos('WHEELUPMOUSE', 'PRESS'), wait(0.1)] * 3)
S += step_block("pan_shiftMMB", drag('MIDDLEMOUSE', 0, 0, -120, -40, n=10, shift=True))
S += step_block("idle_end", [wait(2.0)])

# ops path (less faithful): the same kind of action called from Python
def ops_actions():
    win, area, reg = Driver.view3d()
    with bpy.context.temp_override(window=win, area=area, region=reg):
        ob = bpy.context.active_object
        if ob is not None:
            mod = ob.modifiers.new("SpikeBool", 'BOOLEAN')   # spike test file only
            probe.mark("ops:modifier_new_done")
            bpy.ops.object.modifier_apply(modifier=mod.name)
            probe.mark("ops:modifier_apply_done")
        bpy.ops.mesh.primitive_uv_sphere_add(location=(0, 3, 0))
        probe.mark("ops:add_sphere_done")
S += step_block("ops_path", [call(ops_actions)])


def done():
    probe.stop()
    bpy.ops.wm.quit_blender()


def begin():
    probe.start(os.environ.get("PROBE_LABEL", "s1"))
    probe.start_watcher()
    probe.snapshot("initial")
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
