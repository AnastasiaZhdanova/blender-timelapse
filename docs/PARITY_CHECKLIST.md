# Parity checklist

Status after Phase 1 (2026-11-08, Blender 5.1.2, Windows). "Auto" = covered by
`scripts/it_blender.py` / `scripts/it_hardening.py` with simulated input; "Manual" = still needs
a person (see `docs/MANUAL_TESTS.md`).

- [x] Extrude, bevel, loop cut, transform, delete, add/duplicate, mode switch, subdivision set produce frames (Auto + spike). Boolean modifier and apply: frames via depsgraph, but only tested through Python calls; a UI test is still open.
- [x] Sculpt strokes produce one frame per stroke, also with a resting pen (Auto: draw; spike: draw, smooth, invert, grab, mask)
- [x] Undo/redo with `record_undo` ON shows the change; OFF removes it, redo restores it (Auto)
- [x] New action after undo (OFF) permanently removes the discarded frames (Auto, incl. 30-min soak past the undo-stack limit)
- [x] Orbit, zoom and pan appear in the video, including the motion (Phase 2: sampled at 15 Hz, Auto). Viewport-only mode excludes header, toolbar, sidebar and asset shelf; viewport overlays stay (decision D3).
- [x] Full-window mode shows the entire Blender window (Auto)
- [x] Pause/resume (Auto). [~] Delete session data asks for confirmation: implemented with `invoke_confirm`, not UI-tested.
- [x] Close Blender mid-session or kill it, reopen the .blend, recording resumes, nothing lost (Auto)
- [x] Export at 1080p and 4K plays (ffmpeg x264, NVENC and Blender's own FFmpeg, checked with ffprobe, Auto); Save dialog opens every time with the default folder on D: (Auto).
- [x] Disable then re-enable the add-on: no duplicate handlers, no threads left, engine garbage-collected (Auto, 20 cycles while recording)
- [x] The .blend is unchanged by recording: no dirty flag, no extra undo steps (Auto)
- [x] 30-minute synthetic soak: handles, GDI, threads flat; frames exact; memory +4.1 % (Phase 2 run, limit 5 %). Phase 1 run was +5.85 % (oscillation); 2 h soak planned in Phase 3.
- [~] Disk <= 150 KB/frame at 1080p: met for action frames (~31 KB); view-motion frames ~510 KB, overall 172 KB in an orbit-heavy test (open decision, docs/PHASE2_REPORT.md).
