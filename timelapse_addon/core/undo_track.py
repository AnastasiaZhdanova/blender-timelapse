"""Tracks Blender's undo stack across successive reads and gives every undo step a stable id.

Input per read: the step identities (addresses) bottom-to-top, the active index, and how many
undo/redo handler calls happened since the previous read. Output: the id list, the active
position and the ids that were cut off for good (redo branch discarded by a new action).

Facts this relies on (verified in Blender 5.1.2, spike S1-S3):
- every committed action pushes one or more steps on top of the active one and discards the
  steps above it (the redo branch);
- undo/redo move the active pointer without changing the stack;
- old steps fall off the bottom when the stack reaches its size limit;
- a freed step's address can be reused by a new step, so addresses alone are not identities.
"""
from dataclasses import dataclass, field


@dataclass
class TrackUpdate:
    ids: list
    active: int
    removed: set = field(default_factory=set)     # ids cut off above the active step (discarded)
    reset: bool = False                           # stack was replaced (file load, memory limit)


class UndoTracker:
    def __init__(self):
        self.addrs = None
        self.ids = []
        self.active = -1
        self._next = 1

    def _fresh(self, n):
        out = list(range(self._next, self._next + n))
        self._next += n
        return out

    def position(self, step_id):
        """Index of a step id in the current stack, or None if it is gone."""
        try:
            return self.ids.index(step_id)
        except ValueError:
            return None

    def active_id(self):
        return self.ids[self.active] if 0 <= self.active < len(self.ids) else None

    def update(self, addrs, active, n_undo=None, n_redo=None):
        addrs = list(addrs)
        if self.addrs is None:
            self.addrs, self.ids, self.active = addrs, self._fresh(len(addrs)), active
            return TrackUpdate(list(self.ids), active)
        prev, prev_ids, pa = self.addrs, self.ids, self.active

        # 1) bottom trim: how many old steps fell off the bottom?
        t = None
        if addrs and addrs[0] in prev:
            t = prev.index(addrs[0])       # the bottom step is long-lived; first match is it
        if t is None:
            removed = set(prev_ids[pa + 1:])
            self.addrs, self.ids, self.active = addrs, self._fresh(len(addrs)), active
            return TrackUpdate(list(self.ids), active, removed, reset=True)

        if n_undo is None or n_redo is None:
            ids, removed = self._match_by_address(prev, prev_ids, pa, addrs, t)
        else:
            # 2) where should the active pointer be after the undo/redo calls (prev coordinates)?
            exp = min(max(pa - n_undo + n_redo, 0), len(prev) - 1)
            pushes = (active + t) - exp
            ids, removed = None, set()
            if pushes > 0:
                # new action(s) after position exp: keep prev[t..exp], everything above is new
                keep = exp - t + 1
                if keep < 0 or prev[t:exp + 1] != addrs[:keep]:
                    ids = None
                else:
                    ids = prev_ids[t:exp + 1] + self._fresh(len(addrs) - keep)
                    removed = set(prev_ids[exp + 1:])
            else:
                # pure undo/redo: the stack itself must be unchanged apart from the bottom trim
                if prev[t:] == addrs:
                    ids = prev_ids[t:]
            if ids is None:
                ids, removed = self._match_by_address(prev, prev_ids, pa, addrs, t)
        self.addrs, self.ids, self.active = addrs, ids, active
        return TrackUpdate(list(ids), active, removed)

    def _match_by_address(self, prev, prev_ids, pa, addrs, t):
        """Fallback when the counts do not explain the change: keep the longest common prefix
        (after the bottom trim), treat the rest as new; old steps above it are removed."""
        common = 0
        for a, b in zip(prev[t:], addrs):
            if a != b:
                break
            common += 1
        ids = prev_ids[t:t + common] + self._fresh(len(addrs) - common)
        removed = set(prev_ids[t + common:])
        return ids, removed
