# Phase 0 spike report

**Date:** 2026-11-08. **Blender:** 5.1.2 (portable, `D:\Blender\5`), Python 3.13.9, numpy 2.3.4.
**Machine:** Windows 11, Ryzen AI 9 HX 370, 31 GB, RTX 4060 Laptop (driver 610.62) + Radeon 890M,
2 monitors (150 % and 100 % scaling). Blender runs on the NVIDIA GPU (OpenGL 4.6; Vulkan tested too).
**Method:** throwaway scripts in `spike/`, an isolated Blender profile and temp folder on D:, and
real input driven through `--enable-event-simulate` / `Window.event_simulate()`. Checkpoint A, the
hands-on session, was run as an automated equivalent at the owner's request (see "Not covered").
Test scenes: default cube, 1.3M-face and 5.2M-face sculpt spheres.

## Verdict: GO (owner approved D3 capture path and D4 undo identification on 2026-11-08)

| # | Experiment | Verdict | Chosen approach |
|---|---|---|---|
| S1 | Modeling triggers | PASS | depsgraph dirty + 300 ms settle + `window.modal_operators` empty (D1) |
| S2 | Sculpt triggers | PASS | same; one frame per stroke, also with a resting pen |
| S3 | Undo/redo identification | PASS with non-public API | read the undo stack via `print_undo_steps` (D4, proposed) |
| S4 | GPU offscreen capture | **FAIL in Sculpt Mode** | fast and clean, but shows stale sculpt geometry |
| S5 | Full-window capture | PASS | GDI window capture, 5.5 ms; also proposed for viewport mode (D3) |
| S6 | Frame storage | PASS | dirty-rect XOR delta + zlib 3, 60-117 KB/frame at 1080p (D6) |
| S7 | Encoding | PASS (fallback only) | Blender's FFmpeg in a background process works; ffmpeg pipe not yet measured |
| S8 | Resource behavior | PASS (see numbers) | single resource registry; clean after 20 enable/disable cycles |

## S1 Modeling triggers - PASS
- All tested actions are observable: grab, rotate, gizmo drag, duplicate, delete, add,
  subdivision set, edit toggle, extrude, bevel, loop cut, box and click select. Each pushes exactly
  one undo step and fires `depsgraph_update_post` (about one call per mouse move during drags,
  the last ~60 ms before confirm).
- A cancelled transform fires depsgraph updates but pushes nothing; the identical-frame hash
  drops its frame.
- Navigation (orbit, wheel zoom, pan) fires **zero** depsgraph updates; it needs the view poll (D2).
- A window-level pass-through modal operator is **not** usable: it misses releases consumed by
  other modal operators and has no area context. Dropped.
- Operators called from Python (`bpy.ops` in a timer) push no undo steps.
- Automated Checkpoint A (modeling): every one of the 15 scripted user actions gave exactly one
  frame, matching one undo push each. Two extra frames came from non-user steps: the script
  re-selecting the cube from Python, and a Python property change (frame but no undo push).
  3 undos and 1 redo gave one frame each; orbit, zoom and pan gave view frames once settled.

## S2 Sculpt triggers - PASS (highest risk)
- `depsgraph_update_post` fires about once per mouse move during strokes (geometry flag 0) and
  **stops while the pen rests mid-stroke**. A pure quiet-time rule would capture mid-stroke
  (reproduced with a 0.8 s pause).
- `window.modal_operators` lists `SCULPT_OT_brush_stroke` for the entire stroke, including the
  pause, and is empty right after release, when the undo step already exists. The trigger waits
  for it: the 1 s pause stroke gave exactly one frame, after release.
- Draw, smooth (Shift), invert (Ctrl), grab, mask and click-without-drag each give one undo step
  and one frame. Brush switches, strokes off the mesh and navigation give none.
- 120-stroke session on 1.3M faces: 120 stroke frames + orbit and undo frames, no misses or extras.
- Not verified: dyntopo (Ctrl+D did not toggle it in 5.1 in my script) and multires.

## S3 Undo/redo identification - PASS only with a non-public API
Scenarios: 5 actions, cancel, two actions inside one settle window, mode switches, undo across a
mode switch, redo, undo then new action, bursts of 20 undos and 20 redos at 100 ms, undo past
the start, orbit then undo, all in modeling and sculpting.

| Strategy | Result |
|---|---|
| A: read the undo stack (`print_undo_steps`) | **Exact in every scenario.** 0.13-0.55 ms per read. Works under `blender-launcher.exe` (no console). |
| B: count our commits and handler calls (public) | Off by one for good after two actions inside one settle window. |
| C: match pixel hashes | Picked the wrong frame when two states looked identical; no match after the view changed. |
| D: `wm.operators` as a commit counter | Cleared on undo, never lists sculpt strokes, and one Tab pushed 2 steps. |

`undo_post`/`redo_post` fire once per step, including bursts. Undo then a new action truncates
the redo branch (visible as new step addresses). `bpy.app.memory_usage_undo()` does not change
for Edit Mode steps.

## S4 GPU offscreen viewport capture - FAIL in Sculpt Mode
- `GPUOffScreen.draw_view3d` works from a plain timer callback on OpenGL and Vulkan. Readback
  into a preallocated buffer: 1080p 3.3-5.5 ms p50, 4K 12.2-12.4 ms. Output has grid and extras,
  no UI, header text or navigation gizmo. Pass `do_color_management=True` (default False is too dark).
- **Blocker:** in Sculpt Mode the offscreen render shows the mesh as it was before the strokes
  (0 changed pixels after a stroke; 3 distinct images in 17 sculpt frames). It uses its own mesh
  batch (first draw of 5.2M faces: 214-330 ms). Forcing an update (`update_tag()` + evaluation)
  shows strokes but costs ~110 ms (1.3M) / ~350 ms (5.2M) per stroke and slows the next strokes.
- Readback inside POST_PIXEL/POST_VIEW draw callbacks returns only the overlay layer (mesh is
  transparent), so it can't replace the offscreen render.
- Blender bug found: `np.asarray()` on a multi-dimensional `gpu.types.Buffer` gives wrong data
  and can read past the end (reversed strides). Safe pattern in D5.

## S5 Full-window capture - PASS (GDI)
| Method | Time | Notes |
|---|---|---|
| GDI `BitBlt` from the window DC (ctypes) | **5.5 ms p50** full res 2880x1694 (p95 6-10 ms); 2-3 ms viewport rect | Sees sculpt strokes; OpenGL and Vulkan; correct when covered or partly off-screen; works after moving to the second monitor (Windows resized the window: frame size changed); 0x0 while minimized. |
| `PrintWindow(PW_RENDERFULLCONTENT)` | 17-23 ms | Works, slower. |
| `bpy.ops.screen.screenshot` | 87-96 ms + 1.2 MB PNG on disk | Over budget. |
| `bpy.ops.screen.screenshot_area` | 70-75 ms + PNG | Over budget. |

Client size equals `window.width/height` at 150 % scaling, so Blender coordinates map 1:1.
In 5.x the 3D view's WINDOW region spans the whole area (header, toolbar and asset shelf overlap
it), so a viewport-only crop must exclude those regions.

## S6 Frame storage - PASS
216 real frames (141 sculpt, 75 modeling) scaled to the 1080p tier (1920x1128). Per frame, single thread:

| Codec | Sculpt full | Sculpt viewport | Model full | Model viewport | Encode ms |
|---|---|---|---|---|---|
| zlib 1, whole frame | 666 KB | 739 KB | 432 KB | 424 KB | 14-20 |
| zlib 6, whole frame | 524 KB | 544 KB | 339 KB | 314 KB | 38-50 |
| XOR delta + zlib 3, key 60 | 88 KB | 111 KB | 110 KB | 129 KB | 11-12 |
| **dirty-rect XOR + zlib 3, key 60** | **60 KB** | **81 KB** | **97 KB** | **117 KB** | 16-23 |

Median changed area per frame: 0.5 % (sculpt) to 3 % (modeling). Budget 150 KB/frame is met;
5,000 frames is about 0.3-0.6 GB. Keyframe interval 30 vs 120 changes size by under 15 %.
JPEG comparison skipped (no ffmpeg yet). Undo-OFF design: delta base = last live frame (D6).

## S7 Encoding - PASS for the fallback; main path pending
- Blender's own FFmpeg via a **separate background Blender process** (factory startup, VSE
  image strip, `media_type='VIDEO'` is new in 5.x): correct 1920x1128 H.264 mp4, 141 frames in 5.3 s
  (37 ms/frame including PNG decode), ~3 min for 5,000 frames. Codecs: H.264, H.265, AV1,
  software only. Needs temporary images on the storage drive; the subprocess writes `quit.blend`
  into its TEMP (D8). The VSE did not auto-fit frame sizes (frames must be stored at output size).
- Completed in Phase 2 with ffmpeg 9.0.2 (see DECISIONS D18): ffmpeg stdin pipe 2.35 ms/frame at
  1080p (5,000 frames ~12 s); NVENC/AMF give no clear win for H.264 at 1080p or 4K at matched
  quality; HEVC NVENC is ~2.4x faster than libx265 at 4K. Bundling ffmpeg is still open (Phase 4).

## S8 Resource behavior - PASS
- Probe extension holding every resource type (persistent handler, persistent timer, draw
  handler, msgbus, GPU offscreen, worker thread, log file, GDI DIB section) behind one registry.
- Enable/disable x20: after every disable 0 handlers, 0 timers, 0 threads, 0 open files; GDI
  objects 30 -> 30; OS handles 1100 -> 1090; private memory 1248-1267 MB (flat); no "unfreed
  memory" report at exit. Blender does print one for a leaked offscreen, so this confirms all 21 were freed.
- Reload Scripts: still exactly one depsgraph handler. File load: persistent handler and timer
  survive. Final disable clean.
- **10-minute synthetic soak** on 1.3M faces (strokes, undo/redo, orbit; GDI capture, frames
  not saved), with recording vs the same script without recording:

  | | Recording | No recording |
  |---|---|---|
  | Frames | 513 | - |
  | Private memory after 1-min warm-up (start -> end) | 1902 -> 1893 MB (-0.5 %) | 1988 -> 1970 MB (-0.9 %) |
  | OS handles / GDI objects / Python threads | 1118 -> 1108 / 36 -> 36 / 2 -> 2 | 1114 -> 1106 / 33 -> 33 / 1 -> 1 |
  | Python traced memory growth | +4.7 MB | +4.5 MB |
  | Main-thread stalls > 50 ms (max) | 26 (84 ms) | 11 (97 ms) |

  The Python growth is the same with and without recording: it is the spike harness's own
  lists (stall meter, driver step list). A 20,000-call test of the engine's view poll and of
  `region_3d.view_matrix` reads shows no retained objects. The extra stalls with recording
  (15 more in 10 minutes, about 3 % of captures, none over 100 ms) were measured with three
  Blender instances running at once; re-measure on a quiet machine in Phase 1.
- **5-minute idle test** (recording on, no input): 0 frames after the baseline, 0 readbacks;
  memory, handles, GDI objects and threads flat. The only periodic work is the 4 Hz view poll.

## Measured baselines
- Capture (GDI, full window, main thread): 5.5 ms p50. Undo-stack read: 0.2 ms.
- Stroke wall time on 5.2M faces with/without recording: 605 ms / 605 ms (identical).
- Main-thread stalls > 50 ms with GDI-only recording: 1 in 120 strokes in a quiet run (same as
  without recording); in the parallel 10-minute soak, 26 vs 11 (see S8).
- Memory: flat over 10 minutes (-0.5 %), no handle, GDI or thread growth.
- Disk: 60-117 KB per frame at 1080p (0.3-0.6 GB per 5,000 frames).

## Not covered / limitations (honest list)
- **Owner's hands-on session was not run**; everything used simulated input. Not covered:
  tablet pen pressure, dragging a slider in the Properties editor (a Python property change was
  used instead: it fires depsgraph but pushes no undo step), and the owner's subjective "feel".
- Only Blender 5.1.2. Minimum-version claims for 4.5 LTS are unverified (APIs to recheck:
  `Window.modal_operators`, `print_undo_steps`, `media_type`).
- Dyntopo and multires not exercised. Occlusion was tested with a window from the same process.
- ffmpeg-based encoding, hardware encoders and JPEG comparison: blocked until ffmpeg is installed.
- **C: drive:** my first environment check (18:02, before the isolated profile existed) ran
  Blender with the owner's real profile. It wrote `C:\Users\nasta\AppData\Local\Temp\quit.blend`
  (replacing any earlier recovery file there) and updated `recent-searches.txt` in the real 5.1
  config. Every later run used the D: profile and temp; nothing else of ours was found on C:.

## Proposed architecture changes (vs CLAUDE.md)
1. Capture by OS window capture instead of the GPU offscreen (D3), with a per-OS backend
   (Windows GDI now; macOS ScreenCaptureKit and Linux X11 later). The `gpu` module is then not
   needed for capture at all, which removes GPU-resource leak risk.
2. No input-watcher modal operator; `window.modal_operators` replaces it (D1).
3. An undo-stack reader in the adapter (D4) feeding the timeline with exact undo positions.
4. Scaling to output size happens in the worker thread (numpy), not on the GPU.

## Proposals for the open questions in CLAUDE.md
| Question | Proposal | Why |
|---|---|---|
| Recording start | Manual Record button; a session that was recording when Blender closed resumes automatically when that .blend is reopened. | Never surprises the artist; crash-safe resume is still automatic. |
| `record_undo = OFF` in full-window mode | Supported. | With D4 the undo logic uses the undo stack, not pixels, so it is the same in both modes. |
| Unsaved .blend | Allow recording; key the session by a temporary id and re-key on first save (`save_post`). | Requiring a save first adds friction; re-keying is cheap. |
| Several 3D viewports | Capture the 3D view under the mouse cursor at settle time; fallback the largest; Preference to pin the largest. | The input watcher was dropped; the cursor position is cheap via the OS. |
| Minimum Blender version | 4.5 LTS (4.2 LTS ended July 2026), test on 4.5 and the newest 5.x. Needs verification on 4.5 first. | |

## Revised Phase 1 plan (after the owner's decisions on D3 and D4)
1. Pure core (pytest, fakes): settings, settle state machine (fake clock), timeline + event log
   replay (undo OFF/ON, redo, discard, torn log), delta codec (dirty-rect XOR + zlib, keyframes,
   base = last live), storage guard (`safe_write`, no C:), session layout and resume.
2. Adapter: handlers + settle timer + `modal_operators` gate; undo-stack reader with fallback;
   Windows GDI capture of the 3D view free rectangle; resource registry; worker thread with a
   bounded queue (4) and drop counting.
3. UI: panel with exactly the five controls; Add-on Preferences (storage folder on D:, tier,
   quality, fps, settle).
4. Export: Save dialog defaulting to `D:\Timelapse\Exports`; ffmpeg pipe if available (after S7
   finishes), otherwise the background-Blender fallback; `.partial` then rename.
5. Exit criteria: tests pass; 30-minute synthetic soak flat; enable/disable x50 clean;
   scene-unchanged check; stroke timing unchanged on 5M faces; no C: writes of ours.
Full-window mode becomes nearly free with GDI (same code path, no crop), so it can move from
Phase 2 into Phase 1 if the owner wants.
