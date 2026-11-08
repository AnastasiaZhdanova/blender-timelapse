# Phase 1 report (MVP)

**Date:** 2026-11-08. **Blender:** 5.1.2, Windows 11, RTX 4060 Laptop (OpenGL).
**Scope delivered:** viewport-only and full-window capture (GDI, decision D3), modeling and
sculpting triggers (D1), view changes (settled view, D2), undo toggle with retroactive removal
(D4, undo-stack reader), packed delta frame store with crash-safe event log and resume (D6, D14),
export to H.264 mp4 with the Save dialog defaulting to D: (Blender's own FFmpeg in a background
process; ffmpeg pipe implemented but untested), panel with the five controls, Add-on Preferences.

## Tests
- Unit tests (pure core): **53 passed** (`scripts/run_tests.py` on Blender's Python).
- In-Blender integration, simulated input (`scripts/it_blender.py`), all passing:

| Case | Checks |
|---|---|
| model | record/pause leaves `is_dirty` False and the scene unchanged; ON: baseline + 3 actions + undo + redo frames; OFF: undo/redo add no frames, new action discards; view frame after orbit; 5 s idle adds nothing; export writes the mp4, no partial left; video frames = live + 2 s hold (69) |
| sculpt | one frame per stroke including a 1 s resting pen; export (68 frames, 1920x1100) |
| toggle | Record through the real UI (F3) adds no undo step, file not dirty |
| full | whole-window frames, aspect = window aspect, export |
| dialog | Save dialog opens in `<storage>\Exports` on D: with `<file>-timelapse.mp4` |
| reload | open another file while recording: handlers survive, old session closed, new file gets its own session |
| resume1/2 | quit while recording, reopen: recording resumes, old frames kept, baseline + new frames appended |

## Leak, handle and stability checks (`scripts/it_hardening.py`)
| Check | Result |
|---|---|
| Enable -> record -> action -> disable, x20 | 0 handlers and 0 threads of ours after every disable; engine object garbage-collected 20/20; OS handles 1100 -> 1094; GDI objects 30 -> 33 once, then flat; private memory 1338-1505 MB with no trend |
| Kill Blender mid-session (no shutdown), reopen | all frames intact and decodable, recording resumed (after fix D14) |
| 30-minute soak (1.3M sculpt: strokes, undo x2, redo, orbit; record undo OFF) | 1,711 frames stored, 1,514 live; statuses exactly as expected (1,330 = 7 x 190 blocks, 189 discarded); 0 errors, 0 dropped; handles 1125 -> 1116, GDI 36 -> 36, threads 2 -> 2; disk 257 MB (~150 KB/frame) |
| 30-minute soak memory | **Strict endpoint metric: +5.85 % (limit 5 %), FAIL as written.** Memory oscillates between ~1,930 and ~2,090 MB; the endpoint compared a low point with a high point. Low points rose ~35 MB (~1.8 %) over 30 min. |
| 8-minute soak with tracemalloc (attribution) | add-on Python/numpy growth +0.2 MB (frame metadata, ~270 B per frame = ~1.6 MB per 5,000 frames); endpoint drift -0.15 %. The slow creep is not visible in Python allocations, so it is likely Blender's own (sculpt undo memory, allocator) - **not yet proven**. |

## Bugs found and fixed in this phase (each with a regression test)
1. **Critical - undo tracker at the undo-stack limit.** In Sculpt Mode Blender keeps the
   initial step and frees the oldest step above it. The tracker assumed trimming at index 0,
   fell back, and marked nearly every frame discarded with record undo OFF (a 10-minute soak
   kept 2 of 577 frames). Rewritten as a monotonic address alignment; 4 regression tests.
2. **Critical - frames lost on a crash.** Event-log lines sat in Python's buffer; a killed
   Blender lost them. Every line is now flushed to the OS (D14); regression test.
3. Duplicate baseline after Pause -> Record with no change (D13).
4. Enabling the add-on with a file already open did not resume a recording session.
5. Export progress timer was not persistent across file loads.

## Not done / open items
- **ffmpeg path untested** (no ffmpeg installed): command builder unit-tested only; the Blender
  fallback is what produced every video so far. GPU encoders are Phase 2.
- 4K export not tested. Low disk space only warns (`Storage almost full`); stopping before the
  drive fills and the memory-only fallback (system drive only) are not implemented (Phase 3).
- Human-only checks open: tablet pen, slider drag in Properties, the feel of sculpting,
  delete-session confirmation (docs/MANUAL_TESTS.md M1/M2).
- No-C: verification was a directory check, not a Process Monitor trace (Phase 3).
- Disk per frame is at the 150 KB budget for viewport crops with many view changes; consider
  zlib level 6 for keyframes or a longer keyframe interval in Phase 3.
- Minimum Blender version is 5.1 until 4.5 LTS is tested.

## Recommendation for the gate
Phase 1 functionality is complete and verified by automation. Before Phase 2, I suggest:
(1) you run M1/M2 by hand; (2) a 2-hour soak with and without recording in Phase 3 to settle the
memory question; (3) install ffmpeg so the main export path can be tested.
