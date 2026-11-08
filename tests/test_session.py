import os

import numpy as np

from timelapse_addon.core import session as S
from timelapse_addon.core.session import Session, session_key_for_path
from timelapse_addon.core.storage import SafeFS
from timelapse_addon.core.timeline import LIVE, UNDONE
from timelapse_addon.core.undo_track import UndoTracker


def frame(i, h=24, w=32):
    a = np.zeros((h, w, 3), dtype=np.uint8)
    a[i % h, :, :] = 200
    a[0, 0, 0] = i % 256
    return a


def new_session(tmp_path, key="k"):
    fs = SafeFS([str(tmp_path)])
    return Session(fs, str(tmp_path), key).open()


def test_add_and_decode_all(tmp_path):
    s = new_session(tmp_path)
    imgs = [frame(i) for i in range(10)]
    ids = [s.add_frame(im, "action", None, True) for im in imgs]
    for fid, im in zip(ids, imgs):
        assert np.array_equal(s.reader.decode(fid), im)
    s.close()


def test_identical_frames_skipped(tmp_path):
    s = new_session(tmp_path)
    assert s.add_frame(frame(1), "baseline", None, True) is not None
    assert s.add_frame(frame(1), "action", None, True) is None
    s.close()


def test_replay_resume_and_torn_tail(tmp_path):
    s = new_session(tmp_path)
    for i in range(5):
        s.add_frame(frame(i), "action", None, True)
    s.close()
    with open(os.path.join(s.sdir, "timeline.jsonl"), "ab") as f:
        f.write(b'{"e":"frame","id":99,"kin')            # crash mid-write
    s2 = new_session(tmp_path)
    assert s2.live_ids() == [1, 2, 3, 4, 5]
    assert all(f.pinned for f in s2.timeline.frames)
    fid = s2.add_frame(frame(7), "action", None, True)    # continues after resume
    assert fid == 6 and np.array_equal(s2.reader.decode(6), frame(7))
    s2.close()
    s3 = new_session(tmp_path)
    assert s3.live_ids() == [1, 2, 3, 4, 5, 6]
    s3.close()


def test_process_crash_loses_no_frames(tmp_path):
    """Regression: log lines sat in Python's buffer and were lost when Blender was killed."""
    s = new_session(tmp_path)
    for i in range(5):
        s.add_frame(frame(i), "action", None, True)
    # simulate a crash: the OS keeps what was flushed, Python buffers are dropped
    s._log.raw.close() if hasattr(s._log, "raw") else None
    s._seg_f.raw.close() if hasattr(s._seg_f, "raw") else None
    s2 = new_session(tmp_path)
    assert s2.live_ids() == [1, 2, 3, 4, 5]
    for i in range(5):
        assert np.array_equal(s2.reader.decode(i + 1), frame(i))
    s2.close()


def test_keyframe_cadence(tmp_path):
    old = S.KEY_EVERY
    S.KEY_EVERY = 4
    try:
        s = new_session(tmp_path)
        for i in range(10):
            s.add_frame(frame(i), "action", None, True)
        keys = [fid for fid, ix in s.reader.index.items() if ix.base == 0]
        assert keys == [1, 5, 9]
        s.close()
    finally:
        S.KEY_EVERY = old


def test_segment_rollover(tmp_path):
    old = S.SEG_LIMIT
    S.SEG_LIMIT = 600
    try:
        s = new_session(tmp_path)
        for i in range(12):
            s.add_frame(frame(i), "action", None, True)
        segs = {ix.seg for ix in s.reader.index.values()}
        assert len(segs) > 1
        for i in range(12):
            assert np.array_equal(s.reader.decode(i + 1), frame(i))
        s.close()
    finally:
        S.SEG_LIMIT = old


def test_undo_off_then_new_action_base_is_last_live(tmp_path):
    s = new_session(tmp_path)
    tr = UndoTracker()
    addrs = ["o"]
    tr.update(addrs, 0)
    s.add_frame(frame(0), "baseline", tr.active_id(), False)
    for i in range(1, 4):
        addrs.append(f"a{i}")
        tr.update(addrs, i, 0, 0)
        s.add_frame(frame(i), "action", tr.active_id(), False)
    u = tr.update(addrs, 1, 2, 0)                         # undo two
    s.apply_stack(tr, u.removed, False)
    assert [f.status for f in s.timeline.frames] == [LIVE, LIVE, UNDONE, UNDONE]
    addrs = addrs[:2] + ["n"]
    u = tr.update(addrs, 2, 0, 0)
    s.apply_stack(tr, u.removed, False)
    fid = s.add_frame(frame(9), "action", tr.active_id(), False)
    assert s.reader.index[fid].base == 2                  # last live, not the discarded frame 4
    ids, index = s.snapshot()
    assert ids == [1, 2, fid]
    r = S.open_reader(s.sdir, index)
    assert np.array_equal(r.decode(fid), frame(9))
    r.close()
    s.close()
    s2 = new_session(tmp_path)                            # statuses survive replay
    assert s2.live_ids() == [1, 2, fid]
    s2.close()


def test_view_change_stored_as_keyframe_and_chain_resets(tmp_path):
    s = new_session(tmp_path)
    rng = np.random.default_rng(0)
    s.add_frame(frame(1), "action", None, True)
    s.add_frame(frame(2), "action", None, True)
    view = rng.integers(0, 255, (24, 32, 3), dtype=np.uint8)
    fid = s.add_frame(view, "view", None, True)
    ix = s.reader.index[fid]
    assert ix.base == 0 and ix.chain == 0
    edited = view.copy()
    edited[2:4, 5:9] = 0                                 # small local change after the view move
    nxt = s.add_frame(edited, "action", None, True)
    assert s.reader.index[nxt].base == fid and s.reader.index[nxt].chain == 1
    assert np.array_equal(s.reader.decode(nxt), edited)
    s.close()


def test_session_key_stable():
    assert session_key_for_path("D:/a/b.blend") == session_key_for_path("D:\\a\\b.blend")
