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
    def __init__(self):
        self.frames = []           # ordered by id (= sequence)
        self._by_id = {}
        self.next_id = 1
        self.removed_steps = set() # step ids cut off for good

    # ---- frames ----------------------------------------------------------------------------
    def add_frame(self, kind, step, record_undo, frame_id=None):
        fid = self.next_id if frame_id is None else frame_id
        self.next_id = max(self.next_id, fid + 1)
        f = Frame(fid, kind, step, pinned=bool(record_undo) or step is None)
        self.frames.append(f)
        self._by_id[fid] = f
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

    # ---- undo state ----------------------------------------------------------------------
    def apply_stack(self, tracker, removed, record_undo):
        """Recompute statuses after an undo-stack read. Returns [(frame_id, new_status)].

        `tracker` must offer position(step_id) and .active; `removed` are step ids cut off.
        Only events processed while record_undo is OFF change statuses.
        """
        self.removed_steps |= set(removed)
        if record_undo:
            return []
        changes = []
        for f in self.frames:
            if f.pinned or f.status == DISCARDED or f.step is None:
                continue
            new = self._status_for(f, tracker)
            if new != f.status:
                f.status = new
                changes.append((f.id, new))
        return changes

    def _status_for(self, f, tracker):
        if f.step in self.removed_steps:
            return DISCARDED
        pos = tracker.position(f.step)
        if pos is None:              # fell off the bottom of the stack: history, keep it
            return LIVE if f.status == LIVE else f.status
        return LIVE if pos <= tracker.active else UNDONE

    def set_status(self, fid, status):
        """Replay helper."""
        f = self._by_id.get(fid)
        if f is not None:
            f.status = status
