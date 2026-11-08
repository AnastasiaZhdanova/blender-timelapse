---
name: frame-store-and-timeline
description: Design of the add-on's session storage and timeline, including the on-disk layout, append-only event log, delta plus zlib packed segments written by a worker thread, frame statuses, the record_undo OFF retroactive-removal algorithm, deduplication, bounded memory, crash recovery and resume. Use this skill when working on core/ storage and timeline code, the worker thread, session creation, deletion, or anything about how frames are ordered, compressed, hidden or deleted.
---

# Frame store and timeline

Pure Python (numpy, zlib, struct), no `bpy` imports, heavily unit-tested. This is the heart
of the add-on; keep it small and boring. It runs in the worker thread.

## On-disk layout (per session, under the storage root on a non-system drive)
```
<storage-root>/sessions/<session-id>/
  meta.json            # settings (fixed part), .blend identity, created/updated times
  timeline.jsonl       # append-only event log, one JSON object per line
  seg-0001.bin ...     # packed frame segments (append-only) with a trailing index
```
No thousands of loose files. Segments roll over at a size limit (for example 256 MB).
Each index entry: frame id, offset, length, kind (key or delta), base frame id, hash.

## Compression (choose by spike S6 measurements, default proposal)
Frames are stored at final output size. Frame = XOR or subtract against the previous
**stored** frame, compressed with `zlib` level 1 to 3 (releases the GIL), with a full
keyframe every N frames and whenever the base frame is removed. Strokes change small
areas, so deltas compress very well. Compare against per-frame zlib and JPEG before
committing; record numbers in `docs/DECISIONS.md`.
Removing a frame (undo OFF) must not break chains: when a frame's successor depends on it,
re-encode that successor against the new base (decode, recompute delta) or promote it to a
keyframe. This logic needs the most tests.

## Event log (source of truth)
Events: `frame_added`, `undo`, `redo`, `discard`, `baseline`, `pause`, `resume`,
`settings_changed`. Append with batched fsync; tolerate and truncate a torn last line on
start. The in-memory timeline is rebuilt by replaying the log; crash recovery and resume
are the same code path.

## Frame statuses
Each frame has a sequence number and a status: `live` (in video), `undone` (hidden, can
return on redo), `discarded` (data eligible for removal).

## Applying events
- `frame_added` -> new frame, `live`.
- `undo` with `record_undo = true` -> add a frame showing the earlier state; earlier frames
  stay live. With OFF -> add no frame; mark frames of the undone states `undone`.
- `redo` with OFF -> mark those frames `live` again (original positions, sorted by sequence
  number). With ON -> add a frame.
- `discard` -> mark `discarded` and free space at the next compaction.
- Toggling `record_undo` applies to future events only; never rewrite history.
- Video timeline = `live` frames ordered by sequence number.

## Memory rules (bounded by design)
- RAM holds only small metadata per frame (id, status, hash, offset, length) and a fixed
  number of reusable buffers. O(frames) metadata only, a few tens of bytes each.
- The main-to-worker queue is bounded (for example 4 items). When full, coalesce and count
  `dropped_under_load`. Never let the queue or any list grow without limit.
- Never load a whole session into memory, not for export either: stream segments.

## Compaction
After purges or many discards, compact segments in the worker when idle (never while
exporting, never on the main thread). Crash-safe: write the new segment, fsync, atomically
swap, then delete the old one.

## Pause, deletion, resume
- Pause: ignore events but keep tracking state so undo/redo context stays correct; add a
  `baseline` frame on resume.
- Delete session data: only from Preferences, with confirmation, irreversible.
- Resume: identify the session from the .blend identity (path plus stored id). On open add
  a `baseline` frame; do not pretend old undo states still exist.

## Tests to write first
Log replay determinism, torn-log recovery, undo OFF then redo, undo OFF then new action,
delta chain integrity after removing any single frame, keyframe cadence, segment rollover,
compaction crash safety (kill mid-compaction), dedupe, bounded queue behavior, and a
property test: replaying any prefix of a log never throws or references missing data.
