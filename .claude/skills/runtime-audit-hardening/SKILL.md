---
name: runtime-audit-hardening
description: Procedure and checklists for auditing the Blender add-on for crashes, memory leaks, GPU resource leaks, handle and thread leaks, unbounded queues, race conditions, scene modification and data loss, with instrumentation, synthetic action generators, soak and chaos tests, thresholds and report format. Use this skill for any audit, hardening, stability or performance task, for "why does memory grow", and before declaring any phase done.
---

# Runtime audit and hardening

Rule: reproduce, fix, add a regression test. Never "fix" a failure by swallowing the error.
A crash of this add-on can take Blender down with the artist's unsaved work: treat every
Critical finding as a release blocker.

## Static review checklist
- **Registration:** `unregister()` removes every handler, timer, draw handler, msgbus
  subscription, offscreen object, thread and subprocess. Re-registration creates no duplicates.
- **Handlers and timers:** bodies wrapped (catch, log to ring buffer, count, disable the
  failing feature after repeated failures); no heavy work inside handlers (flags only);
  timers return sensible intervals and stop when idle.
- **GPU:** one reusable offscreen object, freed on every exit path; no per-frame
  allocation; buffers released right after copy; behavior when the GPU context is missing.
- **Python memory:** no growing lists or dicts, ring-buffer logs, no closures capturing
  frame arrays, numpy buffers reused with explicit ownership, bounded queue with backpressure.
- **Threads and processes:** worker stops cleanly (sentinel and join with timeout), ffmpeg
  child has exit handling, `BrokenPipe` handled, killed on cancel and on unregister, never
  orphaned.
- **Files:** handles closed in `finally`, atomic renames, torn-log tolerance, segment
  compaction crash-safe, `safe_write` guard on every write.
- **Blender safety:** scene unchanged (scene hash before/after), no extra undo steps, no
  saves, no changes to user viewport settings, works with Blender's background mode
  (disabled gracefully), file load/close mid-capture, multi-window setups.
- **Scale:** 5M-polygon sculpt, 16k-pixel viewports (clamped), very long sessions
  (20k+ frames), very long file paths and non-ASCII paths.

## Instrumentation (build first, keep behind a debug preference)
Every 10 s to the rotating log: Python `tracemalloc` top growth (when enabled), queue
depth, frames captured, `dropped_under_load`, capture time p50/p95, worker CPU time,
count of registered handlers/timers/threads, open file handles. An external sampler script
records Blender's RSS and GPU memory (if available) from outside the process.

## Synthetic load
`scripts/synthetic_actions.py` drives real operations inside Blender: add/extrude/bevel/
delete, modifiers, mode switches, sculpt strokes via operators, undo/redo chains, view
navigation, at configurable rates and for configurable counts. It is the basis for every
soak and chaos test and runs unattended.

## Tests and pass criteria
- **Soak:** 2 h synthetic (and 30 min of real work). Pass: RSS drift <= 5 % after warm-up,
  handler/timer/thread/handle counts flat, GPU memory flat.
- **Enable/disable x 50:** no residue.
- **Burst:** 10,000 handler calls in 10 s: bounded memory, no capture storms, no UI lag.
- **Idle:** 5 min without input: zero frames, zero readbacks, CPU ~0.
- **Chaos:** kill ffmpeg mid-export; kill Blender mid-session and resume; disk full during
  recording and export; unplug the storage drive; close the 3D viewport mid-capture; change
  the layout; load another .blend while recording; undo past the start; rapid undo/redo
  spam; very heavy sculpt; export while recording. Pass: no crash, no corrupted session,
  clear status message, recovery on restart, no partial output left behind.
- **Scene integrity:** scene hash identical before and after a recorded session.

## Severity
Critical: Blender crash or hang, data loss, corrupted session, scene modified, extra undo
steps. High: leak that exhausts memory within a work session, orphaned process, stuck
export, viewport/sculpt lag attributable to the add-on. Medium: slow growth, noisy logs,
poor error message. Low: cosmetic.

## Report (docs/AUDIT_REPORT.md)
Table: id, severity, component, evidence (log, trace, repro), fix, covering test, status.
Open with a three-line summary of residual risk and the measured baselines (memory,
disk per 1,000 frames, capture time p95).
