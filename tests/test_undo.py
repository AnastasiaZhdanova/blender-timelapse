from _compat import raises
from timelapse_addon.core.undo_parse import parse_undo_steps, UndoParseError
from timelapse_addon.core.undo_track import UndoTracker

SAMPLE = """\
Undo 3 Steps (*: active, #=applied, M=memfile-active, S=skip)
[    ]   0 {000001FE79435E88} type='Global Undo', name='Original'
[* M ]   1 {000001FE78D82288} type='Global Undo', name='Move'
[    ]   2 {000001FE78D82999} type='Sculpt', name='Draw Brush, it''s'
"""


def test_parse_sample():
    steps, active = parse_undo_steps(SAMPLE)
    assert active == 1
    assert [s[0] for s in steps] == ["000001FE79435E88", "000001FE78D82288", "000001FE78D82999"]
    assert steps[2][1] == "Sculpt"


def test_parse_keeps_last_printout():
    steps, active = parse_undo_steps(SAMPLE + SAMPLE.replace("[* M ]   1", "[    ]   1").replace("[    ]   2", "[*   ]   2"))
    assert active == 2 and len(steps) == 3


def test_parse_rejects_garbage():
    with raises(UndoParseError):
        parse_undo_steps("hello")
    with raises(UndoParseError):
        parse_undo_steps("Undo 1 Steps (x)\n[*] weird line\n")
    with raises(UndoParseError):
        parse_undo_steps("Undo 1 Steps (x)\n[    ]   0 {AA} type='G', name='O'\n")   # no active


def A(*names):
    return list(names)


def test_tracker_push_undo_redo():
    t = UndoTracker()
    u = t.update(A("a"), 0)
    root = u.ids[0]
    u = t.update(A("a", "b"), 1, 0, 0)            # push
    b = u.ids[1]
    assert u.ids[0] == root and not u.removed
    u = t.update(A("a", "b"), 0, 1, 0)            # undo
    assert u.ids == [root, b] and t.active == 0
    u = t.update(A("a", "b"), 1, 0, 1)            # redo
    assert u.ids == [root, b] and t.active_id() == b


def test_tracker_new_action_after_undo_discards_branch_even_with_address_reuse():
    t = UndoTracker()
    t.update(A("a", "b", "c"), 2)
    ids = list(t.ids)
    t.update(A("a", "b", "c"), 1, 1, 0)           # undo c
    # new action: Blender frees step c and the new step reuses the same address
    u = t.update(A("a", "b", "c"), 2, 0, 0)
    assert u.removed == {ids[2]}
    assert u.ids[:2] == ids[:2] and u.ids[2] not in ids


def test_tracker_undo_then_action_in_one_window():
    t = UndoTracker()
    t.update(A("a", "b", "c"), 2)
    ids = list(t.ids)
    u = t.update(A("a", "b", "x"), 2, 1, 0)       # undo c, then a new action x
    assert u.removed == {ids[2]} and u.ids[2] not in ids


def test_tracker_bottom_trim_keeps_ids():
    t = UndoTracker()
    t.update(A("a", "b", "c"), 2)
    ids = list(t.ids)
    u = t.update(A("b", "c", "d"), 2, 0, 0)       # 'a' fell off the bottom, 'd' pushed
    assert u.ids[:2] == ids[1:] and not u.removed
    assert t.position(ids[0]) is None


def test_tracker_reset_on_file_load():
    t = UndoTracker()
    t.update(A("a", "b", "c"), 1)
    ids = list(t.ids)
    u = t.update(A("z"), 0, 0, 0)
    assert u.reset and u.removed == {ids[2]} and u.ids[0] not in ids


def test_tracker_burst_undo_clamped():
    t = UndoTracker()
    t.update(A("a", "b", "c"), 2)
    ids = list(t.ids)
    u = t.update(A("a", "b", "c"), 0, 20, 0)      # more presses than steps
    assert u.ids == ids and t.active == 0


def test_tracker_unknown_counts_fallback():
    t = UndoTracker()
    t.update(A("a", "b", "c"), 2)
    ids = list(t.ids)
    u = t.update(A("a", "b", "q"), 2)             # counts unknown (resume after pause)
    assert u.ids[:2] == ids[:2] and u.removed == {ids[2]}
