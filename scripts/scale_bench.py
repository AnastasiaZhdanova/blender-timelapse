"""Scale check: a 20,000-frame session (small images so it runs fast; the per-frame bookkeeping is
what is measured). Reports per-settle cost (stack update + status recompute + add_frame) as the
session grows, session open/replay time, and Python memory of the timeline/index.
    <blender python> -I scripts/scale_bench.py [N]
"""
import os
import shutil
import sys
import time
import tracemalloc

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from timelapse_addon.core.session import Session          # noqa: E402
from timelapse_addon.core.storage import SafeFS           # noqa: E402
from timelapse_addon.core.undo_track import UndoTracker   # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
root = "D:/TimelapseSpike/scale"
shutil.rmtree(root, ignore_errors=True)
os.makedirs(root)
fs = SafeFS([root])
tracemalloc.start()
s = Session(fs, root, "scale").open()
tr = UndoTracker()
stack = ["o"]
tr.update(stack, 0)
rng = np.random.default_rng(0)
base = rng.integers(0, 255, (40, 64, 3), dtype=np.uint8)
t_marks = {}
t0 = time.perf_counter()
chunk = time.perf_counter()
for i in range(1, N + 1):
    if i % 9 == 0 and len(stack) > 2:                      # undo every 9th step, then a new action
        upd = tr.update(stack, len(stack) - 2, 1, 0)
        s.apply_stack(tr, upd.removed, False)
        stack = stack[:-1]
    stack = stack + [f"s{i}"]
    if len(stack) > 33:
        stack = [stack[0]] + stack[2:]
    upd = tr.update(stack, len(stack) - 1, 0, 0)
    s.apply_stack(tr, upd.removed, False)
    img = base.copy()
    img[i % 40, (i * 7) % 64] = i % 255
    s.add_frame(img, "action", tr.active_id(), False)
    n_live = s.timeline.live_count                          # what the worker does per settle
    if i in (1000, 5000, 10000, 20000, N):
        t_marks[i] = round((time.perf_counter() - chunk) * 1000 / (1000 if i == 1000 else i - prev), 3)
    if i in (1000, 5000, 10000, 20000):
        prev, chunk = i, time.perf_counter()
cur, peak = tracemalloc.get_traced_memory()
s.close()
print("frames", N, "live", n_live, "total s", round(time.perf_counter() - t0, 1))
print("ms per settle (avg over the preceding chunk):", t_marks)
print("python traced MB:", round(cur / 2**20, 1), "peak", round(peak / 2**20, 1))
t = time.perf_counter()
s2 = Session(SafeFS([root]), root, "scale").open()
print("open/replay ms:", round((time.perf_counter() - t) * 1000), "frames", len(s2.timeline.frames))
s2.close()
shutil.rmtree(root, ignore_errors=True)
