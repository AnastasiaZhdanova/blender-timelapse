# Phase 2 report: view motion, full window, GPU encoder

**Date:** 2026-11-08. **Blender:** 5.1.2, Windows 11, RTX 4060 Laptop. **ffmpeg:** 9.0.2 (dev only, D22).
"Record entire Blender interface" already shipped in Phase 1 (D16).

## Delivered
- **View motion (D19):** while orbiting/zooming/panning (and nothing else runs), frames are
  sampled at `view_sample_hz` (Preference, default 15, 0 = settled view only). Samples belong to
  the current undo state, so they disappear with it when undo recording is off.
- **GPU encoder (D18):** Preference "Use GPU encoder when available" (off by default). The first
  of NVENC / AMF / QSV that passes a 1 s test encode is used (here: `h264_nvenc`, `hevc_nvenc`,
  detection 0.2 s). Software x264/x265 stays the default because it was as fast at 1080p and
  better at equal size.
- **ffmpeg export path** tested end to end (it was untested in Phase 1): x264 0.5 s and NVENC
  1.0 s for 95 frames; 4K export (3840x2398) plays.
- **Worker pipeline (D20)** and **faster resize (D21)**: 99 -> 51 ms per frame; motion samples
  are dropped first under load so action frames are never lost.
- **Keyframes for whole-image changes:** a view-motion frame is stored as a keyframe when more
  than half the image changed (13 % smaller and faster than the XOR delta).

## Tests
- Unit tests: **62 passed** (incl. real ffmpeg exports checked with ffprobe, GPU export, cancel,
  hardware argument mapping, motion samples tied to the undo state, keyframe choice, resize accuracy).
- In Blender, all passing: model, sculpt, toggle, dialog, full, reload, resume, **motion** (new),
  **4k** (new).

| Motion case (2 s MMB orbit) | Result |
|---|---|
| view_sample_hz = 0 | settled view only (1 frame) |
| view_sample_hz = 15 | 33 view frames, 0 dropped |
| Main-thread 10 ms timer, p95 / max | 10.0 / 29-43 ms (hz 0) vs 11.7-11.8 / 38-52 ms (hz 15) |

## Leak, handle and stability checks
| Check | Result |
|---|---|
| Enable/disable x20 while recording | 0 handlers, 0 threads left; engine collected 20/20; handles 1100 -> 1092; GDI 30 -> 33 once, then flat |
| Kill Blender, reopen | all frames intact, recording resumed |
| 30-min soak with orbits (motion sampling on) | 1,867 frames, 0 errors; 54 dropped, all view-motion samples by design; statuses exact (1,323 live actions = 7 x 189 blocks, 188 discarded); handles 1126 -> 1120, GDI 36 -> 36, threads 3 -> 3; **memory +4.1 % (within 5 %)**; add-on Python growth ~0.9 MB per 2,000 frames |
| Disk in that soak | **557 MB for 2,065 frames (~270 KB/frame), over the 150 KB budget**; action frames 31 KB avg, view-motion frames 912 KB avg (before the keyframe change) |
| 10-min soak after the keyframe change | 715 frames, 0 errors, 4 dropped (motion); memory +2.1 %; handles/GDI/threads flat. **Disk: actions 30 KB, view frames 510 KB (was 912), overall 172 KB/frame** with 29 % view frames (orbit-heavy test) |

## Decision: disk use of view motion (owner chose option 1, D23)
Lossless storage of a frame where the whole image changed costs at least ~520-630 KB at 1080p
(measured: keyframe zlib 626 KB, best PNG-style filter 518 KB at 3x CPU). Action frames stay at
~31 KB. So the 150 KB/frame budget holds for modeling/sculpting but not for orbit-heavy sessions.
Options:
1. Keep lossless view frames and treat the budget as "per action frame"; an orbit-heavy hour
   might use ~1-2 GB on D:.
2. Lower the default `view_sample_hz` from 15 to 8: about half the motion frames and disk.
3. Store view-motion frames at half resolution (~150 KB) and upscale at export: motion looks
   slightly softer, action frames unchanged.

## Not done / open
- Human checks from Phase 1 (M1/M2) still open; now also: does orbiting feel the same with
  motion sampling on.
- Soak memory question from Phase 1 is answered for 30 min (+4.1 %); a 2 h soak with/without
  recording is still planned for Phase 3.
- Bundling ffmpeg (size, GPL) is Phase 4; users without ffmpeg get Blender's own encoder (software).
