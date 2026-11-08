---
name: blender-event-capture
description: How the add-on decides when to capture a frame for modeling and sculpting, including handler and modal-operator triggers, settle-delay coalescing, suppressing frames during strokes and navigation, identifying undo and redo by content-hash state matching, and polling the viewport view cheaply. Use this skill when implementing or debugging frame triggers, sculpt stroke detection, undo/redo handling, the record_undo toggle on the Blender side, or view change sampling.
---

# Event capture for modeling and sculpting

Everything marked (verify) is unconfirmed until `phase0-spike` has tested it.

## Principle
A frame is taken only when the user has done something and then paused briefly
(`settle_ms`, default 300). There is no periodic capture. Idle = zero work.

## Trigger sources (combine, spike S1/S2 decides which are needed)
1. **Depsgraph handler** (`depsgraph_update_post`) marks "dirty" with a timestamp. It fires
   often during drags; it only sets a flag and a time, nothing else (verify behavior in
   sculpt mode).
2. **Input watcher**: a modal operator in pass-through mode (or equivalent) that sees mouse
   release and key events in the 3D viewport. A left-mouse release in sculpt mode marks a
   stroke end; a release after a transform or tool drag marks an action end.
3. **Undo and redo handlers** mark "undo" or "redo" events.
4. **Mode and selection changes** via msgbus subscriptions (verify), cheap flags only.
5. **File events**: `load_post` (start or resume session), `save_post` (re-key an unsaved
   session, never trigger a save ourselves).

## Settle logic (pure Python, unit-tested)
State machine: `idle -> dirty -> (quiet for settle_ms and no stroke/drag active) -> capture
-> idle`. While a stroke, transform or navigation is in progress (input watcher says
button held), never capture. Bursts of changes inside the settle window become one frame.
One capture in flight at a time; while busy keep only the newest request.
Identical frames (hash of the downscaled pixels) are skipped when `skip_identical_frames`.

## Undo and redo identification
Blender has its own undo systems for object, edit-mesh and sculpt, and (verify) may not
expose stable step ids. Do not assume one frame per undo step.
Approach to test in the spike: after an undo or redo handler fires, wait for settle, hash
the current downscaled view (and, if cheap, a scene signature) and **match it against
the hashes of existing frames** in our stack to find which state we returned to:
- match to an earlier live frame -> undo to that frame (frames after it become `undone`
  when `record_undo` is OFF, or an extra frame is added when ON)
- match to an `undone` frame -> redo (restore frames up to it)
- no match -> treat as a new action (the undo may have landed between our frames)
Because view changes alter pixels, hash a **view-independent** signature where possible
(for example capture the match hash with a fixed reference view, or hash geometry data;
decide in the spike) or compare only against frames recorded with the same view.
Emit semantic events to the timeline: `action | undo | redo | discard | baseline | view`.

## View changes (orbit, zoom, pan)
- Read `region_3d` view matrix, distance and perspective flag (cheap, no pixels). Check at
  ~4 Hz via a timer only while recording; when it changes, sample at `view_sample_hz` until
  stable for ~300 ms, capturing a frame per sample. When it does not change, do nothing.
- This is the only periodic work allowed; it reads a few floats, never pixels or mesh data.
  Document it in `docs/DECISIONS.md`.

## Sculpt specifics
Large meshes make anything per-vertex too expensive: never hash or copy mesh data in the
main thread. Capture cost is the GPU draw of the viewport; measure it at 1M and 5M
polygons and fall back to a smaller offscreen size or coalescing under load.

## Failure behavior
If a capture fails, log it and continue; three consecutive failures show a status warning
and pause the feature, never raise into Blender.

## Tests
State machine tests with a fake clock: burst coalescing, no capture during drag, undo/redo
matching with synthetic hash sequences, undo then new action, repeated undo to the
beginning, toggling `record_undo` mid-stream, pause/resume baseline.
