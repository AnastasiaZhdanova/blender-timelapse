# S8b: does reading region_3d.view_matrix leak? 20,000 reads per variant, live block delta.
import bpy, sys, gc, tracemalloc, json

N = 20000


def r3d():
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    return area.spaces.active.region_3d


VARIANTS = {
    "view_matrix_attr": lambda r: r.view_matrix,
    "view_matrix_copy": lambda r: r.view_matrix.copy(),
    "iterate_rows": lambda r: [x for row in r.view_matrix for x in row],
    "rows_round_tuple": lambda r: tuple(round(x, 4) for row in r.view_matrix for x in row),
    "flat_via_copy": lambda r: tuple(round(x, 4) for row in r.view_matrix.copy() for x in row),
    "view_distance": lambda r: r.view_distance,
    "view_rotation": lambda r: tuple(r.view_rotation),
}


def go():
    r = r3d()
    res = {}
    tracemalloc.start()
    for name, fn in VARIANTS.items():
        for _ in range(200):
            fn(r)
        gc.collect()
        b0 = sys.getallocatedblocks()
        s0 = tracemalloc.take_snapshot()
        for _ in range(N):
            fn(r)
        gc.collect()
        b1 = sys.getallocatedblocks()
        s1 = tracemalloc.take_snapshot()
        top = s1.compare_to(s0, "lineno")[:1]
        res[name] = {"blocks_delta": b1 - b0, "per_call": round((b1 - b0) / N, 3),
                     "top": str(top[0])[:150] if top else None}
        print("S8B", name, res[name], flush=True)
    json.dump(res, open("D:/TimelapseSpike/logs/s8_viewpoll_leak.json", "w"), indent=1)
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(go, first_interval=2.0)
