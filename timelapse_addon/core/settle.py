"""Settle state machine: decides *when* to capture. Pure logic with an injectable clock.

Spike S1/S2: Blender reports activity (depsgraph updates, undo/redo handlers) during an action
and is silent while a pen rests mid-stroke, so quiet time alone is not enough. A capture is
allowed only after `settle_s` of quiet *and* when no modal operator (stroke, transform,
navigation) is running.
"""


class Settle:
    IDLE, DIRTY = "idle", "dirty"

    def __init__(self, settle_s=0.3, busy_retry_s=0.1):
        self.settle_s = settle_s
        self.busy_retry_s = busy_retry_s
        self.state = self.IDLE
        self.last_activity = 0.0
        self.n_undo = 0
        self.n_redo = 0

    # --- inputs ------------------------------------------------------------------------
    def activity(self, now):
        self.state = self.DIRTY
        self.last_activity = now

    def undo(self, now):
        self.n_undo += 1
        self.activity(now)

    def redo(self, now):
        self.n_redo += 1
        self.activity(now)

    # --- timer tick ----------------------------------------------------------------------
    def tick(self, now, busy):
        """Returns (action, next_delay).

        action: None (nothing to do) or a dict {"undo": n, "redo": n} meaning "capture now".
        next_delay: seconds until the next tick, or None to stop the timer (idle).
        """
        if self.state == self.IDLE:
            return None, None
        quiet = now - self.last_activity
        if quiet < self.settle_s:
            return None, max(0.005, self.settle_s - quiet)
        if busy:
            return None, self.busy_retry_s
        out = {"undo": self.n_undo, "redo": self.n_redo}
        self.state = self.IDLE
        self.n_undo = self.n_redo = 0
        return out, None
