"""Timeline: frames, their statuses and the record_undo rules. Pure Python, replayable.

Rules (blender-parity-spec + decisions D4):
- Every frame belongs to the undo step that was active when it was captured (`step`).
- record_undo ON: undo/redo produce frames; frames created while ON are *pinned* and never
  hidden later ("toggling applies to future events only, never rewrite history").
- record_undo OFF: undo/redo produce no frame. Frames created while OFF whose step is above
  the active step are `undone`; when their step is cut off by a new action they become
  `discarded` (permanent). Redo makes them `live` again in their original place.
- Steps that fall off the bottom of Blender's stack (size limit) keep their frames live.
- Without a working undo reader (`step` is None) frames behave as pinned.
"""
from dataclasses import dataclass

LIVE, UNDONE, DISCARDED = "live", "undone", "discarded"


@dataclass
class Frame:
    id: int
    kind: str              # action | undo | redo | view | baseline
    step: object           # undo step id or None
    pinned: bool
    status: str = LIVE


class Timeline:
    """Phase 3: status updates touch only frames whose undo step is still in Blender's stack (at
    most ~34 steps) or was just cut off, so the cost per settle does not grow with session length."""

    def __init__(self):
        self.frames = []           # ordered by id (= sequence)
        self._by_id = {}
        self._by_step = {}         # step id -> frames that can still change status
        self.next_id = 1
        self.live_count = 0

    # ---- frames ----------------------------------------------------------------------------
    def add_frame(self, kind, step, record_undo, frame_id=None):
        fid = self.next_id if frame_id is None else frame_id
        self.next_id = max(self.next_id, fid + 1)
        f = Frame(fid, kind, step, pinned=bool(record_undo) or step is None)
        self.frames.append(f)
        self._by_id[fid] = f
        self.live_count += 1
        if not f.pinned:
            self._by_step.setdefault(step, []).append(f)
        return f

    def get(self, fid):
        return self._by_id.get(fid)

    def live(self):
        return [f for f in self.frames if f.status == LIVE]

    def last_live(self):
        for f in reversed(self.frames):
            if f.status == LIVE:
                return f
        return None

    def _set(self, f, status):
        if f.status == LIVE:
            self.live_count -= 1
        if status == LIVE:
            self.live_count += 1
        f.status = status

    # ---- undo state ----------------------------------------------------------------------
    def apply_stack(self, tracker, removed, record_undo):
        """Recompute statuses after an undo-stack read. Returns [(frame_id, new_status)].

        `tracker` must offer .ids and .active; `removed` are step ids cut off for good.
        Only events processed while record_undo is OFF change statuses.
        """
        changes = []
        for step in removed:                        # cut off: discarded for good (even if ON now)
            for f in self._by_step.pop(step, ()):
                if record_undo:
                    continue
                if f.status != DISCARDED:
                    self._set(f, DISCARDED)
                    changes.append((f.id, DISCARDED))
        if record_undo:
            self._prune(tracker)
            return changes
        for pos, step in enumerate(tracker.ids):
            new = LIVE if pos <= tracker.active else UNDONE
            for f in self._by_step.get(step, ()):
                if f.status != new and f.status != DISCARDED:
                    self._set(f, new)
                    changes.append((f.id, new))
        self._prune(tracker)
        return changes

    def _prune(self, tracker):
        """Steps that left the stack (fell off the bottom) can never change again."""
        if len(self._by_step) > len(tracker.ids):
            keep = set(tracker.ids)
            for step in [s for s in self._by_step if s not in keep]:
                del self._by_step[step]

    def set_status(self, fid, status):
        """Replay helper."""
        f = self._by_id.get(fid)
        if f is not None and f.status != status:
            self._set(f, status)
