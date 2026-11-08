from timelapse_addon.core.settle import Settle


def test_idle_does_nothing():
    s = Settle(0.3)
    assert s.tick(10.0, busy=False) == (None, None)


def test_burst_coalesces_into_one_capture():
    s = Settle(0.3)
    for t in (0.0, 0.05, 0.1, 0.2):
        s.activity(t)
    act, delay = s.tick(0.25, busy=False)
    assert act is None and abs(delay - 0.25) < 1e-6
    act, delay = s.tick(0.5, busy=False)
    assert act == {"undo": 0, "redo": 0} and delay is None
    assert s.tick(1.0, busy=False) == (None, None)


def test_no_capture_while_modal_operator_runs_even_when_quiet():
    s = Settle(0.3, busy_retry_s=0.1)
    s.activity(0.0)
    assert s.tick(1.0, busy=True) == (None, 0.1)      # pen resting mid-stroke
    assert s.tick(2.0, busy=True) == (None, 0.1)
    act, _ = s.tick(2.1, busy=False)
    assert act is not None


def test_new_activity_restarts_the_window():
    s = Settle(0.3)
    s.activity(0.0)
    s.activity(0.29)
    act, delay = s.tick(0.31, busy=False)
    assert act is None and delay > 0.2


def test_undo_redo_counts_are_reported_and_reset():
    s = Settle(0.3)
    s.undo(0.0)
    s.undo(0.1)
    s.redo(0.2)
    act, _ = s.tick(1.0, busy=False)
    assert act == {"undo": 2, "redo": 1}
    s.activity(2.0)
    act, _ = s.tick(3.0, busy=False)
    assert act == {"undo": 0, "redo": 0}
