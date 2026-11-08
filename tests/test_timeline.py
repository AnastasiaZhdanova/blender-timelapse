from timelapse_addon.core.timeline import Timeline, LIVE, UNDONE, DISCARDED
from timelapse_addon.core.undo_track import UndoTracker


def setup(n_actions, record_undo=False):
    """Base state 'o' plus n actions, one frame each."""
    tr, tl = UndoTracker(), Timeline()
    addrs = ["o"]
    tr.update(addrs, 0)
    tl.add_frame("baseline", tr.active_id(), record_undo)
    for i in range(n_actions):
        addrs = addrs + [f"s{i}"]
        u = tr.update(addrs, len(addrs) - 1, 0, 0)
        tl.apply_stack(tr, u.removed, record_undo)
        tl.add_frame("action", tr.active_id(), record_undo)
    return tr, tl, addrs


def stat(tl):
    return [f.status for f in tl.frames]


def test_undo_off_hides_and_redo_restores():
    tr, tl, addrs = setup(3)
    u = tr.update(addrs, 1, 2, 0)                 # undo twice
    tl.apply_stack(tr, u.removed, False)
    assert stat(tl) == [LIVE, LIVE, UNDONE, UNDONE]
    u = tr.update(addrs, 2, 0, 1)                 # redo once
    tl.apply_stack(tr, u.removed, False)
    assert stat(tl) == [LIVE, LIVE, LIVE, UNDONE]


def test_new_action_after_undo_discards_for_good():
    tr, tl, addrs = setup(3)
    u = tr.update(addrs, 1, 2, 0)
    tl.apply_stack(tr, u.removed, False)
    new = addrs[:2] + ["n"]
    u = tr.update(new, 2, 0, 0)
    tl.apply_stack(tr, u.removed, False)
    tl.add_frame("action", tr.active_id(), False)
    assert stat(tl) == [LIVE, LIVE, DISCARDED, DISCARDED, LIVE]
    u = tr.update(new, 1, 1, 0)                   # undo the new action; old ones stay gone
    tl.apply_stack(tr, u.removed, False)
    assert stat(tl) == [LIVE, LIVE, DISCARDED, DISCARDED, UNDONE]


def test_undo_on_keeps_everything_pinned():
    tr, tl, addrs = setup(2, record_undo=True)
    u = tr.update(addrs, 0, 2, 0)
    tl.apply_stack(tr, u.removed, True)
    tl.add_frame("undo", tr.active_id(), True)
    assert all(f.status == LIVE for f in tl.frames)


def test_toggle_mid_stream_never_rewrites_history():
    tr, tl, addrs = setup(2, record_undo=True)    # frames recorded while ON
    addrs = addrs + ["x"]
    tr.update(addrs, 3, 0, 0)
    tl.add_frame("action", tr.active_id(), False)  # recorded while OFF
    u = tr.update(addrs, 0, 3, 0)                 # undo everything, now OFF
    tl.apply_stack(tr, u.removed, False)
    assert stat(tl) == [LIVE, LIVE, LIVE, UNDONE]


def test_bottom_trim_keeps_old_frames_live():
    tr, tl, addrs = setup(3)
    trimmed = addrs[2:] + ["z"]                   # o and s0 fell off the bottom, z pushed
    u = tr.update(trimmed, 2, 0, 0)
    tl.apply_stack(tr, u.removed, False)
    assert stat(tl) == [LIVE] * 4


def test_frames_without_undo_reader_are_pinned():
    tl = Timeline()
    f = tl.add_frame("action", None, False)
    assert f.pinned and f.status == LIVE


def test_last_live_skips_hidden():
    tr, tl, addrs = setup(3)
    u = tr.update(addrs, 1, 2, 0)
    tl.apply_stack(tr, u.removed, False)
    assert tl.last_live().id == 2
