# Audit report (Phase 3: hardening and optimization)

**Date:** 2026-11-08. **Blender:** 5.1.2, Windows 11, RTX 4060 Laptop. **Add-on:** 0.1.0 + Phase 3 fixes.

**Residual risk (summary):** no open Critical or High findings. Remaining risk: (1) undo
identification depends on a Blender debug API (`print_undo_steps`, decision D4) that a future
Blender may change; the add-on then falls back to "keep all frames"; (2) without ffmpeg, export
needs temporary space of ~1 byte per pixel per frame (checked up front); (3) machines with only
a system drive cannot record yet (owner decision pending).

**Measured baselines:** main-thread capture 11.9 ms p50 / 15.1 ms p95 (incl. undo-stack read);
worker per-settle bookkeeping 0.35 ms at 1k frames, 0.6 ms at 20k; Python memory ~470 B per
frame (2.3 MB per 5,000); disk ~30 KB per action frame, ~510 KB per view-motion frame at 1080p
(D23); export 5,000 frames ~12 s with ffmpeg x264.

## Findings

| Id | Sev | Component | Evidence | Fix | Covering test | Status |
|---|---|---|---|---|---|---|
| A1 | High | worker / engine | Static review: a dead worker or repeated storage errors (disk full, drive removed) were only counted; frames failed silently forever | `Worker.healthy()`; engine pauses with "Recording paused: storage problem (...)"; next Record starts a fresh worker | `test_faults.py` (disk full, drive gone); chaos `drive` | Fixed |
| A2 | High | engine | Static review: low space only showed a warning; recording could fill the drive | Free space checked every 10 s at capture; < 512 MB pauses with "Storage full: recording paused"; warning < 2 GB | chaos `lowspace` | Fixed |
| A3 | High | export / quit | Static review: quitting during export could leave `<name>.partial.mp4` | `exit_pre` cancels the job and waits up to 3 s; the job removes its partial | `test_export_cancel_removes_partial`, `test_ffmpeg_crash_mid_export_fails_cleanly` | Fixed |
| A4 | Medium | export | Static review: no free-space check before export | `estimate_export_bytes` checks target drive and (fallback) temp space; clear error | `test_export_space_estimate` | Fixed |
| A5 | High | timeline | Scale bench: per-settle status update and live count were O(frames) in pure Python, holding the GIL (quadratic; a 20k-frame run did not finish in 10 min) | Frames indexed by undo step; only steps in Blender's stack (<= 34) are touched; running live count | `test_incremental_timeline_matches_reference_on_random_sequences` (oracle, 60 x 300 steps); `scripts/scale_bench.py` | Fixed |
| A6 | Medium | UI | Chaos `export_rec`: "Saved: name.mp4" was overwritten by the next recording status within a second | Timed notices (6 s; errors 30 s) | chaos `export_rec` | Fixed |
| A7 | Medium | export | Chaos `unicode`: export to a folder typed into the file browser failed ("No such file or directory") | Export creates the chosen folder (through the write guard) | chaos `unicode` | Fixed |
| A8 | Low | session | Scale bench: reopening a 20k-frame session replays the log on the main thread (0.73 s; ~0.2 s at 5k) | - | `scale_bench.py` | Accepted (move replay to the worker if sessions get that long) |
| A9 | Low | capture | Static review: window handles are matched to Blender windows by client size; two windows of identical size could be confused | - | - | Accepted (rare; multi-window capture is not a v1 feature) |
| A10 | Medium | export | Static review: the Blender-FFmpeg fallback writes every frame as a temporary PNG before encoding (~10 GB for 5,000 frames at 1080p) | Space checked before export (A4) | `test_export_space_estimate` | Open -> Phase 4 ffmpeg bundling decision |
| A11 | Low | export | Static review: if a GPU encoder passes the test encode but fails mid-export, the export fails (no automatic software retry) | - | - | Accepted (detection test-encodes first; user can untick the preference) |
| A12 | Medium | engine | Static review: `shutdown()` joins worker threads on the main thread (up to 5 s each) at file load / quit / disable | - | cycle, reload, resume tests: shutdown observed well under 1 s | Accepted (bounded; normal case fast) |
| A13 | Info | undo | D4 relies on `WindowManager.print_undo_steps` | Fallback to pinned frames + status "undo removal off" when the reader fails | chaos `drive` showed the fallback when the tmp folder vanished | Monitor on every Blender upgrade |
| A14 | Info | storage | No non-system drive -> recording refused | User chooses the folder on first Record; system drive allowed after a confirmation, stricter free-space limits (D29) | chaos `storage` (7 checks), storage unit tests | Fixed |

## Tests run in Phase 3 (all passing)
- Unit: **68 passed** (new: fault injection for disk full and drive removal, ffmpeg killed
  mid-export, export space estimate, timeline oracle).
- In Blender (simulated input): model, toggle, dialog, full, reload, sculpt, motion, 4k,
  resume1/2; hardening: enable/disable x20 (0 handlers/threads left, engine collected 20/20),
  kill + reopen (all frames intact); chaos:

| Chaos case | Result |
|---|---|
| lowspace | stops before the drive fills, "Storage full: recording paused", Record works again when space returns |
| drive (storage folder vanishes, `subst` drive removed) | "Recording paused: storage folder unavailable (FileNotFoundError)", earlier frames intact |
| viewport (3D view switched to another editor mid-recording) | no frames, no errors; recording continues when the 3D view is back |
| spam (60 undo/redo events in < 2 s) | 0 errors; final frames match the undo stack |
| burst (10,000 depsgraph events in one tick) | one capture, 3.9 ms for the burst |
| export_rec (export while recording) | export finishes, recording continues |
| unicode (non-ASCII .blend, storage and export names) | records and exports |
| background mode | refuses to record ("Recording needs the Blender UI"), no handlers left after disable |

## No-C: verification
- **Python audit hook** (`AUDIT_WRITES=1`, `scripts/it_blender.py`) over the model run (Blender
  encoder fallback) and the motion run (ffmpeg x264 + NVENC): **0 Python-level writes on C:**
  (all writes under `D:\TimelapseSpike\profile` and the storage root); every subprocess the
  add-on starts runs with `TEMP` and `cwd` on the storage drive.
- **Before/after listing** of `%TEMP%`, `%APPDATA%\Blender Foundation` and
  `%LOCALAPPDATA%\Blender Foundation` around both runs (`scripts/c_drive_snapshot.ps1`): **no
  file created or changed**.
- Not covered: native writes by child processes outside their arguments (ffmpeg, the encoder
  Blender) are only checked by the directory listing; a Sysinternals Process Monitor trace
  (needs admin) remains the gold standard and is a manual step for the owner.
- Not ours, documented: Blender's own temp folder, `quit.blend`, autosave and recent files use
  Blender's paths; the owner can move them in Blender Preferences > File Paths.

## Soak
The planned 2-hour soaks (with and without recording) were stopped early at the owner's request
(long test sessions are not needed). Memory and resource behavior rest on the existing runs:
30-minute soak in Phase 2 with motion sampling (+4.1 % memory, handles/GDI/threads flat,
add-on Python growth ~0.9 MB per 2,000 frames), 10-minute soak after the keyframe change
(+2.1 %), and the Phase 3 changes, which only reduce per-settle work (D25). The open
attribution of Blender's slow memory creep (Phase 1 report) is not pursued further.

## Instrumentation
Preference "Diagnostics logging" (off by default): while recording, every 10 s one log line with
frames, dropped, errors, queue depth, capture time p50/p95, our handler count, threads, private
memory, OS handles and GDI objects. Example: `capture_ms_p50 11.86, p95 15.09, handlers 3,
threads 3, private_mb 1365.3, handles 1110, gdi 36`.
