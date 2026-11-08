# S3 part 1b: what do wm.print_undo_steps() and bpy.app.memory_usage_undo() give us?
import bpy, os, sys, tempfile, ctypes
_crt = ctypes.CDLL("ucrtbase")


def p(*a):
    print("S3J", *a, flush=True)


def capture_c_stdout(fn):
    """Spike only: redirect C-level fd 1 into a file on D: to read what Blender prints."""
    path = "D:/TimelapseSpike/tmp/undo_steps.txt"
    sys.stdout.flush()
    saved = os.dup(1)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    os.dup2(fd, 1)
    try:
        fn()
        _crt.fflush(None)
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(fd)
        os.close(saved)
    with open(path, encoding="utf-8", errors="replace") as f:
        txt = f.read()
    os.remove(path)
    return txt


def go():
    wm = bpy.context.window_manager
    win = wm.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    reg = next(r for r in area.regions if r.type == 'WINDOW')
    p("print_undo_steps doc:", wm.print_undo_steps.__doc__)
    p("mem0", bpy.app.memory_usage_undo())
    p("steps0:\n" + capture_c_stdout(wm.print_undo_steps))
    with bpy.context.temp_override(window=win, area=area, region=reg):
        bpy.ops.transform.translate(value=(1, 0, 0))
        p("mem after translate", bpy.app.memory_usage_undo())
        bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
        p("mem after add", bpy.app.memory_usage_undo())
        bpy.ops.ed.undo_push(message="spike-push")
        p("mem after explicit push", bpy.app.memory_usage_undo())
    p("steps1:\n" + capture_c_stdout(wm.print_undo_steps))
    with bpy.context.temp_override(window=win, area=area, region=reg):
        bpy.ops.ed.undo()
    p("mem after undo", bpy.app.memory_usage_undo())
    p("steps2 (after undo):\n" + capture_c_stdout(wm.print_undo_steps))
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
