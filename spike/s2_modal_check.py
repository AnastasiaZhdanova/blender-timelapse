# S2b: is there a public API telling whether a modal operator (stroke/transform) is running?
import bpy, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe
from simdrive import Driver, move_to, path, at_pos, wait, key, call

seen = []


def peek(tag):
    def f():
        win = bpy.context.window_manager.windows[0]
        ops = None
        if hasattr(win, "modal_operators"):
            ops = [o.bl_idname for o in win.modal_operators]
        u = probe.undo_steps()
        seen.append((tag, ops, u["n"], u["active"]))
        print("S2B", tag, "modal_operators:", ops, "undo n/act:", u["n"], u["active"], flush=True)
    return f


def frame():
    win, area, reg = Driver.view3d()
    r = area.spaces.active.region_3d
    r.view_location = (0, 0, 0)
    r.view_distance = 3.2


S = [call(frame), wait(1.0), move_to(0, 0), peek("idle")]
S += [move_to(-100, 0), at_pos('LEFTMOUSE', 'PRESS')] + path(-100, 0, 0, 0, 6) + [peek("mid_stroke"), wait(0.8), peek("mid_stroke_after_pause")]
S += path(0, 0, 100, 0, 6) + [at_pos('LEFTMOUSE', 'RELEASE'), peek("right_after_release"), wait(0.3), peek("after_release_300ms")]
S += [at_pos('MIDDLEMOUSE', 'PRESS')] + path(100, 0, 150, 40, 4) + [peek("mid_orbit")] + [at_pos('MIDDLEMOUSE', 'RELEASE'), wait(0.2), peek("after_orbit")]
S += [call(lambda: bpy.ops.object.mode_set(mode='OBJECT')), wait(0.5), move_to(0, 0)] + key('G') + path(0, 0, 40, 10, 3) + [peek("mid_grab_object_mode")] + key('RIGHTMOUSE') + [wait(0.2), peek("after_grab_cancel")]


def done():
    probe.stop()
    bpy.ops.wm.quit_blender()


def begin():
    probe.start("s2b")
    probe.start_watcher()
    print("S2B has Window.modal_operators:", hasattr(bpy.types.Window, "modal_operators"), flush=True)
    Driver(S, done).run()


bpy.app.timers.register(begin, first_interval=2.0)
