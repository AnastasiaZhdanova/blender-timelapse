"""Tiny event-simulation driver for in-Blender integration tests (needs --enable-event-simulate)."""
import bpy

_pos = [0, 0]


def view3d():
    win = bpy.context.window_manager.windows[0]
    area = max((a for a in win.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height)
    reg = next(r for r in area.regions if r.type == 'WINDOW')
    return win, area, reg


def center(dx=0, dy=0):
    win, area, reg = view3d()
    return reg.x + reg.width // 2 + dx, reg.y + reg.height // 2 + dy


def move(dx, dy):
    def f():
        x, y = center(dx, dy)
        _pos[:] = [x, y]
        bpy.context.window_manager.windows[0].event_simulate('MOUSEMOVE', 'NOTHING', x=x, y=y)
    return f


def ev(t, v, **m):
    def f():
        bpy.context.window_manager.windows[0].event_simulate(t, v, x=_pos[0], y=_pos[1], **m)
    return f


def key(k, **m):
    return [ev(k, 'PRESS', **m), ev(k, 'RELEASE', **m)]


def text(s):
    out = []
    for ch in s:
        t = {" ": 'SPACE', "/": 'SLASH'}.get(ch, ch.upper())
        out += [ev(t, 'PRESS', unicode=ch), ev(t, 'RELEASE')]
    return out


def path(x0, y0, x1, y1, n=6):
    return [move(int(x0 + (x1 - x0) * i / n), int(y0 + (y1 - y0) * i / n)) for i in range(n + 1)]


def grab(dx, dy):
    return [move(0, 0)] + key('G') + path(0, 0, dx, dy, 4) + key('LEFTMOUSE')


def stroke(x0, y0, x1, y1, n=10):
    return [move(x0, y0), ev('LEFTMOUSE', 'PRESS')] + path(x0, y0, x1, y1, n) + [ev('LEFTMOUSE', 'RELEASE')]


def wait(s):
    return lambda: s


def call(fn):
    def f():
        fn()
    return f


class Runner:
    def __init__(self, steps, done, tick=0.03):
        self.steps, self.done, self.tick, self.i = list(steps), done, tick, 0

    def start(self):
        bpy.app.timers.register(self._next, first_interval=0.5, persistent=True)

    def _next(self):
        if self.i >= len(self.steps):
            self.done()
            return None
        s = self.steps[self.i]
        try:
            d = s()
        except Exception:
            import traceback
            print("IT STEP ERROR", traceback.format_exc(), flush=True)
            self.i = len(self.steps)            # fail fast: evaluate and quit
            return 0.1
        if isinstance(d, tuple) and d[0] == "repeat":      # wait-until steps
            return d[1]
        self.i += 1
        return self.tick if d is None else d
