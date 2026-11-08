# Drives real input events through window.event_simulate (requires --enable-event-simulate).
# A script is a list of steps; each step is executed from a timer so Blender processes the
# events between steps exactly like real input.
import bpy
import probe


class Driver:
    def __init__(self, steps, on_done, tick=0.03):
        self.steps = list(steps)
        self.on_done = on_done
        self.tick = tick
        self.i = 0

    # geometry helpers --------------------------------------------------------------
    @staticmethod
    def view3d():
        win = bpy.context.window_manager.windows[0]
        area = max((a for a in win.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height)
        reg = next(r for r in area.regions if r.type == 'WINDOW')
        return win, area, reg

    @classmethod
    def center(cls, dx=0, dy=0):
        win, area, reg = cls.view3d()
        return reg.x + reg.width // 2 + dx, reg.y + reg.height // 2 + dy

    # step runner ---------------------------------------------------------------------
    def run(self):
        bpy.app.timers.register(self._next, first_interval=0.5)

    def _next(self):
        if self.i >= len(self.steps):
            self.on_done()
            return None
        step = self.steps[self.i]
        self.i += 1
        try:
            delay = step()
        except Exception as e:
            probe.log("driver_err", step=self.i, err=repr(e))
            delay = None
        return self.tick if delay is None else delay


def move_to(dx, dy):
    def f():
        win = bpy.context.window_manager.windows[0]
        x, y = Driver.center(dx, dy)
        win.event_simulate('MOUSEMOVE', 'NOTHING', x=x, y=y)
        _pos[0], _pos[1] = x, y
    return f


_pos = [0, 0]


def at_pos(type_, value, **mods):
    def f():
        win = bpy.context.window_manager.windows[0]
        win.event_simulate(type_, value, x=_pos[0], y=_pos[1], **mods)
    return f


def key(k, **mods):
    """Press and release a key at the current mouse position (one step each)."""
    return [at_pos(k, 'PRESS', **mods), at_pos(k, 'RELEASE', **mods)]


def path(dx0, dy0, dx1, dy1, n=8):
    return [move_to(int(dx0 + (dx1 - dx0) * i / n), int(dy0 + (dy1 - dy0) * i / n)) for i in range(n + 1)]


def drag(btn, dx0, dy0, dx1, dy1, n=8, **mods):
    return ([move_to(dx0, dy0), at_pos(btn, 'PRESS', **mods)]
            + path(dx0, dy0, dx1, dy1, n)
            + [at_pos(btn, 'RELEASE', **mods)])


def wait(s):
    return lambda: s


def mark(name, **kw):
    def f():
        probe.mark(name, **kw)
    return f


def snap(tag):
    def f():
        probe.snapshot(tag)
    return f


def call(fn):
    def f():
        fn()
    return f


def step_block(name, actions, settle=1.0):
    """mark start, actions, wait for quiet, mark end + undo-stack snapshot."""
    return [mark(name + ":begin")] + actions + [mark(name + ":actions_done"), wait(settle),
                                                 mark(name + ":end"), snap(name)]
