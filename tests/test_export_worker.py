import os
import time

import numpy as np

from timelapse_addon.core import export as E
from timelapse_addon.core.session import Session
from timelapse_addon.core.settings import ExportSettings, SessionSettings, Status
from timelapse_addon.core.storage import SafeFS
from timelapse_addon.core.worker import Worker
from timelapse_addon.core.log import Log


def test_ffmpeg_cmd():
    cmd = E.ffmpeg_cmd("ffmpeg", 1920, 1128, 30, "h264", "good", "D:/x.partial.mp4")
    assert cmd[cmd.index("-s") + 1] == "1920x1128"
    assert "libx264" in cmd and "yuv420p" in cmd and cmd[-1] == "D:/x.partial.mp4"
    assert "-tag:v" in E.ffmpeg_cmd("ffmpeg", 2, 2, 30, "hevc", "max", "o.mp4")


def test_partial_and_hold():
    assert E.partial_path("D:/v/a.mp4") == "D:/v/a.partial.mp4"
    assert E.hold_frames(30, 2.0) == 60


def test_export_fails_cleanly_without_encoders(tmp_path):
    fs = SafeFS([str(tmp_path)])
    es = ExportSettings(ffmpeg_path=str(tmp_path / "nope.exe"))
    old = E.find_ffmpeg
    E.find_ffmpeg = lambda p="": None
    try:
        frames = [np.zeros((4, 4, 3), np.uint8)]
        job = E.ExportJob(fs, iter(frames), 1, (4, 4), str(tmp_path / "out.mp4"), es, SessionSettings(),
                          str(tmp_path / "tmp"), blender_bin=None).start()
        job.thread.join(5)
    finally:
        E.find_ffmpeg = old
    assert job.state == "failed" and "no ffmpeg" in job.error
    assert not os.path.exists(job.partial) and not os.path.exists(job.target)


def bgra(i, h=60, w=100):
    a = np.zeros((h, w, 4), dtype=np.uint8)
    a[i % h, :, :3] = 200
    a[1, 1, 0] = i
    return a


def run_worker(tmp_path, record_undo, script):
    fs = SafeFS([str(tmp_path)])
    s = Session(fs, str(tmp_path), "w").open()
    st = Status()
    w = Worker(s, st, Log(), long_edge=50).start()
    for p in script:
        p.setdefault("record_undo", record_undo)
        w.submit_settle(p)
        time.sleep(0.01)
    ids = w.call(lambda sess: sess.live_ids())
    kinds = w.call(lambda sess: [(f.kind, f.status) for f in sess.timeline.frames])
    size = w.call(lambda sess: sess.size)
    assert w.stop()
    return ids, kinds, size, st


def P(i, stack, undo=0, redo=0, kind="action"):
    return {"pixels": bgra(12 * i), "crop": None, "stack": stack, "undo": undo, "redo": redo, "kind_hint": kind}


def test_worker_undo_off_flow(tmp_path):
    a = ["o"]
    script = [P(0, (a, 0), kind="baseline"),
              P(1, (a + ["s1"], 1)),
              P(2, (a + ["s1", "s2"], 2)),
              P(1, (a + ["s1", "s2"], 1), undo=1),          # undo -> no frame, s2 hidden
              P(5, (a + ["s1", "n"], 2))]                    # new action discards s2
    ids, kinds, size, st = run_worker(tmp_path, False, script)
    assert kinds == [("baseline", "live"), ("action", "live"), ("action", "discarded"), ("action", "live")]
    assert size == (50, 30) and st.errors == 0


def test_worker_undo_on_flow(tmp_path):
    a = ["o"]
    script = [P(0, (a, 0), kind="baseline"),
              P(1, (a + ["s1"], 1)),
              P(0, (a + ["s1"], 0), undo=1),
              P(1, (a + ["s1"], 1), redo=1)]
    ids, kinds, size, st = run_worker(tmp_path, True, script)
    assert [k for k, _ in kinds] == ["baseline", "action", "undo", "redo"]
    assert all(s == "live" for _, s in kinds)


def test_worker_drops_frames_under_load_but_keeps_stack(tmp_path):
    from timelapse_addon.core import worker as W
    fs = SafeFS([str(tmp_path)])
    s = Session(fs, str(tmp_path), "x").open()
    st = Status()
    w = Worker(s, st, Log(), long_edge=50)        # not started: queue fills up
    for i in range(6):
        w.submit_settle(P(i, (["o"] + [f"s{j}" for j in range(i)], i), kind="action") | {"record_undo": True})
    assert st.dropped == 6 - W.MAX_FRAMES_IN_FLIGHT
    w.start()
    n = w.call(lambda sess: len(sess.timeline.frames))
    assert n == W.MAX_FRAMES_IN_FLIGHT
    assert w.stop()
