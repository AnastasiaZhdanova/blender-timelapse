# S2: signals during sculpt strokes driven by simulated input.
#   run_blender.sh --enable-event-simulate scenes/sculpt_1m.blend --python spike/s2_sculpt.py
import bpy, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from simdrive import Driver, step_block, key, drag, move_to, path, at_pos, wait, mark, call


def stroke(dx0, dy0, dx1, dy1, n=16, pause_mid=None, **mods):
    acts = [move_to(dx0, dy0), at_pos('LEFTMOUSE', 'PRESS', **mods)]
    pts = path(dx0, dy0, dx1, dy1, n)
    if pause_mid:
        acts += pts[:n // 2] + [wait(pause_mid)] + pts[n // 2:]
    else:
        acts += pts
    return acts + [at_pos('LEFTMOUSE', 'RELEASE', **mods)]


def set_brush(name):
    def f():
        try:
            bpy.ops.brush.asset_activate(
                asset_library_type='ESSENTIALS',
                relative_asset_identifier=f"brushes/essentials_brushes-mesh_sculpt.blend/Brush/{name}")
            probe.log("brush_set", name=name, ok=True)
        except Exception as e:
            probe.log("brush_set", name=name, ok=False, err=repr(e))
    return f


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


S = [call(frame), wait(1.0), move_to(0, 0)]
S += step_block("idle_baseline", [wait(2.0)])
S += step_block("draw_stroke", stroke(-150, -50, 150, 50))
S += step_block("draw_stroke_fast", stroke(-150, 80, 150, 120, n=4))
S += step_block("draw_pause_mid", stroke(-150, -120, 150, -80, pause_mid=0.8))
S += step_block("smooth_shift", stroke(-100, 0, 100, 0, shift=True))
S += step_block("invert_ctrl", stroke(-100, 60, 100, 60, ctrl=True))
S += step_block("brush_to_grab", [call(set_brush("Grab"))])
S += step_block("grab_stroke", stroke(0, 0, 60, 40, n=8))
S += step_block("brush_to_mask", [call(set_brush("Mask"))])
S += step_block("mask_stroke", stroke(-80, -80, 80, -40))
S += step_block("brush_to_draw", [call(set_brush("Draw"))])
S += step_block("click_no_drag", [move_to(30, 30), at_pos('LEFTMOUSE', 'PRESS'), at_pos('LEFTMOUSE', 'RELEASE')])
S += step_block("stroke_off_mesh", stroke(-700, 300, -600, 320))
S += step_block("undo_x2", key('Z', ctrl=True) + [wait(0.4)] + key('Z', ctrl=True))
S += step_block("redo_x1", key('Z', ctrl=True, shift=True))
S += step_block("undo_then_stroke", key('Z', ctrl=True) + [wait(0.4)] + stroke(-120, 140, 120, 160))
S += step_block("orbit_MMB", drag('MIDDLEMOUSE', 0, 0, 150, 60, n=12))
S += step_block("zoom_wheel", [move_to(0, 0)] + [at_pos('WHEELUPMOUSE', 'PRESS'), wait(0.1)] * 3)
S += step_block("pan_shiftMMB", drag('MIDDLEMOUSE', 0, 0, -120, -40, n=10, shift=True))
S += step_block("dyntopo_toggle", key('D', ctrl=True), settle=1.5)
S += step_block("dyntopo_stroke", stroke(-100, 0, 100, 30))
S += step_block("idle_end", [wait(2.0)])


def done():
    probe.stop()
    bpy.ops.wm.quit_blender()


def begin():
    probe.start(os.environ.get("PROBE_LABEL", "s2"))
    probe.start_watcher()
    probe.snapshot("initial")
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
