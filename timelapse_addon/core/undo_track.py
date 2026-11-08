"""Tracks Blender's undo stack across successive reads and gives every undo step a stable id.

Input per read: step identities (addresses) bottom-to-top, the active index, and how many
undo/redo handler calls happened since the previous read (None = unknown). Output: the id list,
the active position, and the ids cut off for good (redo branch discarded by a new action).

Facts this relies on (Blender 5.1.2, spike S1-S3 and Phase 1 soak):
- a committed action pushes one or more steps on top of the active one and frees the steps above
  it (the redo branch);
- undo/redo only move the active pointer;
- when the stack reaches its size limit, the *oldest* steps are freed, which need not be index 0
  (Blender keeps the initial step and removes the ones just above it);
- a freed step's address can be reused by a new step, so addresses alone are not identities.

Algorithm: align the new list to the old one by address, keeping old indices strictly increasing
(a reused address can never map backwards). New steps only exist above the last surviving old
step. Old steps missing *below* a survivor fell off as history; old steps missing *above* all
survivors were cut off (removed). When the undo/redo counts are known, a push after undo/redo is
detected and old steps above the expected active position cannot survive, even if an address was
reused.
"""
from dataclasses import dataclass, field


@dataclass
class TrackUpdate:
    ids: list
    active: int
    removed: set = field(default_factory=set)     # ids cut off above the active step (discarded)
    reset: bool = False                           # nothing survived (file load, memory limit)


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

    @staticmethod
    def _align(prev, addrs, limit=None):
        """Monotonic alignment: for each new position the old index or None. Once a position is
        new, every position above it is new too. `limit` = highest old index allowed to survive."""
        where = {}
        for j, a in enumerate(prev):
            where.setdefault(a, []).append(j)
        out, last, new_seen = [], -1, False
        for a in addrs:
            j = None
            if not new_seen:
                for cand in where.get(a, ()):
                    if cand > last:
                        j = cand
                        break
                if j is not None and limit is not None and j > limit:
                    j = None
            if j is None:
                new_seen = True
            else:
                last = j
            out.append(j)
        return out

    def update(self, addrs, active, n_undo=None, n_redo=None):
        addrs = list(addrs)
        if self.addrs is None:
            self.addrs, self.ids, self.active = addrs, self._fresh(len(addrs)), active
            return TrackUpdate(list(self.ids), active)
        prev, prev_ids, pa = self.addrs, self.ids, self.active

        m = self._align(prev, addrs)
        if n_undo is not None and n_redo is not None and prev:
            exp = min(max(pa - n_undo + n_redo, 0), len(prev) - 1)
            pure_move = 0 <= active < len(m) and m[active] == exp
            if not pure_move:
                m = self._align(prev, addrs, limit=exp)       # a push happened after position exp

        survivors = [j for j in m if j is not None]
        if not survivors:
            removed = set(prev_ids[pa + 1:])
            self.addrs, self.ids, self.active = addrs, self._fresh(len(addrs)), active
            return TrackUpdate(list(self.ids), active, removed, reset=True)
        top = max(survivors)
        fresh = iter(self._fresh(sum(1 for j in m if j is None)))
        ids = [prev_ids[j] if j is not None else next(fresh) for j in m]
        removed = set(prev_ids[top + 1:])                       # above every survivor: cut off
        self.addrs, self.ids, self.active = addrs, ids, active
        return TrackUpdate(list(ids), active, removed)
