"""Phase 3 fault injection: storage failures, encoder crashes."""
import errno
import os
import time

import numpy as np

from timelapse_addon.core import export as E
from timelapse_addon.core.log import Log
from timelapse_addon.core.session import Session
from timelapse_addon.core.settings import ExportSettings, SessionSettings, Status
from timelapse_addon.core.storage import SafeFS
from timelapse_addon.core.worker import Worker

FF = os.environ.get("TIMELAPSE_TEST_FFMPEG") or "D:/Tools/ffmpeg/bin/ffmpeg.exe"


def bgra(i, h=60, w=100):
    a = np.zeros((h, w, 4), dtype=np.uint8)
    a[(7 * i) % h, :, :3] = 200
    a[1, 1, 0] = i
    return a


def settle(w, i, stack):
    w.submit_settle({"pixels": bgra(i), "crop": None, "stack": stack, "undo": 0, "redo": 0,
                     "record_undo": True, "kind_hint": "action"})
    time.sleep(0.05)


def test_disk_full_makes_worker_unhealthy_and_keeps_earlier_frames(tmp_path):
    fs = SafeFS([str(tmp_path)])
    s = Session(fs, str(tmp_path), "full").open()
    st = Status()
    w = Worker(s, st, Log(), long_edge=50).start()
    addrs = ["o"]
    for i in range(3):
        addrs = addrs + [f"a{i}"]
        settle(w, i, (addrs, len(addrs) - 1))
    assert w.healthy()

    def no_space(need):
        raise OSError(errno.ENOSPC, "No space left on device")
    s._seg_file = no_space                         # the drive is now full
    for i in range(3, 7):
        addrs = addrs + [f"a{i}"]
        settle(w, i, (addrs, len(addrs) - 1))
    assert not w.healthy()
    assert "No space" in w.storage_error and st.errors >= 3
    assert w.stop()
    s2 = Session(SafeFS([str(tmp_path)]), str(tmp_path), "full").open()
    ids = s2.live_ids()
    assert len(ids) == 3
    for fid in ids:
        assert s2.reader.decode(fid) is not None
    s2.close()


def test_drive_removed_while_recording(tmp_path):
    fs = SafeFS([str(tmp_path)])
    s = Session(fs, str(tmp_path), "gone").open()
    w = Worker(s, Status(), Log(), long_edge=50).start()
    settle(w, 0, (["o"], 0))

    def gone(need):
        raise FileNotFoundError(errno.ENOENT, "The system cannot find the path specified")
    s._seg_file = gone
    for i in range(1, 5):
        settle(w, i, (["o"] + [f"x{j}" for j in range(i)], i))
    assert not w.healthy() and w.storage_error.startswith("FileNotFoundError")
    assert w.stop()                                 # stopping never hangs or raises


def test_ffmpeg_crash_mid_export_fails_cleanly(tmp_path):
    if not os.path.isfile(FF):
        return
    fs = SafeFS([str(tmp_path)])
    os.makedirs(str(tmp_path / "tmp"))

    def slow():
        for _ in range(2000):
            time.sleep(0.005)
            yield np.zeros((64, 64, 3), np.uint8)
    job = E.ExportJob(fs, slow(), 2000, (64, 64), str(tmp_path / "k.mp4"),
                      ExportSettings(ffmpeg_path=FF), SessionSettings(), str(tmp_path / "tmp")).start()
    for _ in range(100):
        if job._proc is not None:
            break
        time.sleep(0.02)
    time.sleep(0.3)
    job._proc.kill()                                # the encoder dies (not a user cancel)
    job.thread.join(20)
    assert job.state == "failed", job.state
    assert not os.path.exists(job.partial) and not os.path.exists(job.target)


def test_missing_ffmpeg_path_falls_back_to_path_or_blender(tmp_path):
    assert E.find_ffmpeg(str(tmp_path / "does_not_exist.exe")) in (None, E.shutil.which("ffmpeg"))
