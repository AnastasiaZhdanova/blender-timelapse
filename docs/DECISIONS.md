# Decisions log
Format: date, decision, alternatives considered, reason.
Status: **Decided** (technical, within the brief), **Proposed** (needs the owner's OK), **Open**.
Evidence for every number: `docs/SPIKE_REPORT.md` and the scripts in `spike/`.

## D1 - Frame trigger: depsgraph dirty + settle + "no modal operator running" (Decided, 2026-11-08)
- **Decision:** `depsgraph_update_post`, `undo_post` and `redo_post` only set a dirty flag and a
  timestamp, and arm a one-shot `bpy.app.timers` callback. When it fires after `settle_ms` (300)
  of quiet, it checks `window.modal_operators` for every window. If any modal operator is running
  (sculpt stroke, transform, navigation), it re-arms in 100 ms. Otherwise it captures one frame.
  The timer is unregistered whenever nothing is pending, so idle work is zero.
- **Alternatives:** (a) depsgraph quiet time alone: captures mid-stroke when the pen rests (S2);
  (b) a pass-through modal operator watching mouse release: misses releases consumed by sculpt,
  box select and navigation, and `context.area` is None at window level (S1/S2);
  (c) polling: forbidden by the brief.
- **Reason:** `modal_operators` is public and verified for strokes, transforms and orbit,
  including a resting pen (5.1.2). One frame per committed action in all S1/S2/Checkpoint-A runs.
- **Consequences:** a cancelled transform produces a depsgraph update but no change; the frame is
  dropped by the identical-frame hash. Selection-only changes produce frames (they are visible
  user actions and push undo steps); revisit if the owner finds them noisy.

## D2 - View changes: 4 Hz view-matrix poll while recording (Decided, 2026-11-08)
- **Decision:** while recording, a 0.25 s timer reads the view matrix, distance and perspective
  flag of the target 3D view (a few floats, no pixels, no mesh data). On change it waits until
  the view is stable and no navigation operator runs, then captures. Navigation fires no
  depsgraph updates (S1/S2), so this is the only way to see orbit, zoom and pan.
- **Alternatives:** capture during navigation at `view_sample_hz` (planned for Phase 2 to show
  motion, not just end states).
- **Reason:** the brief allows this as the single periodic task; it reads floats only.

## D3 - Pixel capture path (Decided: approved by the owner 2026-11-08)
- **Finding:** `GPUOffScreen.draw_view3d` (fast, clean, no UI) **does not show sculpt strokes**
  in 5.1.2: it draws a stale mesh batch. Forcing a refresh (`mesh.update_tag()` + evaluation)
  costs ~110 ms per stroke at 1.3M faces and ~350 ms at 5.2M, and slows the next strokes.
  Draw-callback framebuffers only contain the overlay layer. `screen.screenshot` costs ~90 ms.
- **Proposal:** capture with **OS-level window capture** (Windows: GDI BitBlt of the Blender
  window's own surface via ctypes, no dependency): ~5.5 ms p50 for the full 2880x1694 window,
  ~3 ms for the viewport rectangle. Works on OpenGL and Vulkan, when covered by other windows,
  when partly off-screen and on a second monitor; returns nothing while minimized (skip).
  - Checkbox off ("viewport only"): crop to the 3D view's free rectangle (inside header,
    toolbar, sidebar and asset shelf). Overlays drawn inside the viewport stay visible (grid,
    navigation gizmo, header text, brush circle). This is "the viewport as the artist sees it",
    not a clean render.
  - Checkbox on: the whole window.
- **Alternatives:** (a) offscreen in Object/Edit and OS capture in Sculpt (inconsistent look
  between modes); (b) offscreen + forced refresh (fails the budget on big meshes);
  (c) clean viewport by temporarily hiding overlays (forbidden: changes user settings).
- **Cost:** platform code per OS (macOS ScreenCaptureKit needs a permission prompt; Linux X11
  is doable, Wayland is restricted). Needs an owner decision because it changes what
  "viewport only" looks like.

## D4 - Undo/redo identification (Decided: approved by the owner 2026-11-08)
- **Finding:** public signals are not enough. Counting handler calls against our own commit
  count diverged permanently after two quick actions inside one settle window. Pixel-hash
  matching chose the wrong frame when two states looked identical, and fails after the view
  changed. `wm.operators` is cleared on undo and ignores sculpt strokes.
- **Proposal:** read Blender's undo stack with `WindowManager.print_undo_steps()` (prints to C
  stdout; captured by briefly redirecting fd 1 to a file in our storage `tmp` and calling the C
  runtime `fflush`). Exact in every scenario tested: index of the active step, step address
  (identity), type and name. 0.13-0.55 ms per read, only on settle, undo and redo. Works
  without a console (`blender-launcher.exe`).
  Safety: isolated in one adapter function with a strict parser; if the output is missing or
  unparseable, `record_undo = OFF` degrades to "keep frames" and the status line says so.
  Re-verify on every supported Blender version.
- **Alternatives:** (a) public-only counting, best effort; (b) pixel/scene-hash matching;
  (c) make `record_undo = OFF` unsupported.
- **Risk:** `print_undo_steps` is a debug API and could change or vanish; briefly redirecting
  fd 1 could swallow a line another thread prints in that 0.2 ms.

## D5 - Readback buffers (Decided, 2026-11-08)
Never call `np.asarray()` on a multi-dimensional `gpu.types.Buffer` (5.1.2 exports reversed
strides and numpy can read past the end). Use `gpu.types.Buffer('UBYTE', shape, numpy_array)`,
which wraps a preallocated numpy array, or a 1-D Buffer. Applies only if the GPU path is used.

## D6 - Frame storage codec (Decided, 2026-11-08)
- **Decision:** frames are stored at the session's output size. Each frame is a **dirty-rectangle
  XOR delta** against the **last live frame**, compressed with `zlib` level 3, with a keyframe
  every 60 frames. Encoding runs in the worker thread.
- **Numbers (1080p tier, recorded sessions):** 60 KB avg (sculpt, full window), 81 KB (sculpt,
  viewport crop), 97 KB (modeling, full window), 117 KB (modeling, viewport crop). Budget is
  150 KB. Per-frame zlib alone: 310-740 KB. Worker CPU 16-23 ms per frame.
- **Reason for "last live frame" as base:** with `record_undo = OFF`, frames that are undone or
  discarded are never the base of a live frame, so retroactive removal never re-encodes a chain.
  Redo restores contiguous chains.

## D7 - Export encoder (Proposed, pending S7 measurements with a real ffmpeg)
- Verified: **Blender's own FFmpeg in a separate background Blender process** (factory startup,
  throwaway scene, VSE image strip) writes a correct H.264 mp4: 35-44 ms per frame, ~3 min for
  5,000 frames. Software encoders only (H.264, H.265, AV1); needs frames as temporary images on
  the storage drive. Kept as the zero-dependency fallback.
- Preferred, not yet measured (ffmpeg not installed): a user-provided or bundled ffmpeg fed
  raw frames through stdin (no temporary images; NVENC/AMF possible).

## D8 - Subprocess environment (Decided, 2026-11-08)
Every subprocess we start (Blender encoder, ffmpeg) gets `TEMP`/`TMP` pointing to
`<storage>/tmp`. A background Blender writes `quit.blend` (33 MB seen) into TEMP on exit; we
delete it after the job.

## D9 - Spike and test infrastructure (Decided, 2026-11-08)
- Isolated test profile: `BLENDER_USER_RESOURCES=D:\TimelapseSpike\profile` and
  `TEMP/TMP=D:\TimelapseSpike\tmp`; the owner's real Blender config is never touched.
- Faithful automation: `--enable-event-simulate` + `Window.event_simulate()` drives real input
  through Blender's event system. Plain `bpy.ops` calls push no undo steps and are not faithful.

# Phase 1 (2026-11-08)

## D10 - Panel controls are operators; settings live in Add-on Preferences (Decided)
The five panel controls are operators with no `UNDO` flag; "Record undo actions" and "Record
entire Blender interface" are stored in Add-on Preferences (Blender config), never in the .blend.
Verified: Record started through the real UI (F3 search) adds no undo step and leaves
`bpy.data.is_dirty` False. Alternative (scene or window-manager properties) would live in the
.blend and could push undo steps.

## D11 - Long-running modal operators are ignored after 10 s (Decided)
Some add-ons keep a modal operator running permanently, which would block every capture. A modal
operator counts as "action in progress" only during its first 10 s. Cost: a single stroke or
drag held longer than 10 s may get a mid-action frame.

## D12 - Session identity, unsaved files and resume (Decided, implements the Phase 0 proposals)
- Session key = hash of the .blend's absolute path. Moving/renaming the .blend starts a new session.
- Unsaved file: recording is allowed under a temporary key; on first save the session folder is
  renamed to the path key (if that key has no session yet).
- Recording starts only with the Record button. If a file's session was recording when Blender
  quit, crashed or loaded another file, it resumes automatically when that file is opened again
  (also when the add-on is enabled while the file is open).
- After a restart, frames from the previous run are pinned: their undo steps no longer exist.

## D13 - Identical frames are skipped for every kind, including the resume baseline (Decided)
Pause -> Record with nothing changed would otherwise add a duplicate frame.

## D14 - Event log lines are flushed to the OS immediately; fsync stays batched (Decided)
Found by the kill test: buffered log lines were lost when Blender was killed. Flushing each line
(cheap, no fsync) makes a Blender crash lose nothing; fsync every 16 lines covers power loss.

## D15 - Minimum Blender version 5.1 for now; Windows x64 only (Decided)
Only 5.1.2 is verified. 4.5 LTS stays the target after testing it. Window capture is Windows-only
in this version, so the manifest declares `platforms = ["windows-x64"]`.

## D16 - Full-window mode is in Phase 1 (Decided with the owner's "go")
Same capture path without the viewport crop. Output size is fixed by the first frame of the
session; frames of the other mode are letterboxed into it.

## D17 - Tests run without pytest for now (Decided)
`scripts/run_tests.py` runs the pytest-style tests on Blender's bundled Python, so nothing has to
be downloaded. With pytest installed, `pytest tests` runs the same tests.

# Phase 2 (2026-11-08)

## D18 - Software x264 stays the default; GPU encoder is an opt-in preference (Decided)
Measured with ffmpeg 9.0.2 (gyan.dev essentials) on real recorded frames (spike/s7_ffmpeg.py):

| 1080p, 600 frames | ms/frame | SSIM |
|---|---|---|
| libx264 crf 20 veryfast | 2.35 | 0.9974 |
| h264_nvenc, same bitrate | 2.46 | 0.9945 |
| h264_amf, same bitrate | 2.12 | 0.9942 |

| 4K, 300 frames | ms/frame | SSIM |
|---|---|---|
| libx264 crf 20 veryfast | 12.8 | 0.9984 |
| h264_nvenc same bitrate / cq 23 | 8.9 / 14.8 | 0.9909 / 0.9988 |
| libx265 crf 24 veryfast | 19.9 | 0.9974 |
| hevc_nvenc same bitrate | 8.4 | 0.9943 |

No clear win for H.264 (piping frames is the bottleneck; at matched quality NVENC is slower), so
per video-export-blender "adopt only for a clear win" the default is software. "Use GPU encoder
when available" (off by default) picks the first of NVENC / AMF / QSV that passes a 1 s test
encode (~0.2 s, cached) and uses quality-matched constant-quality settings; it mainly helps HEVC
at 4K. QSV fails on this machine (no Intel GPU) and is skipped by the test encode.

## D19 - View motion: sample while only navigation runs (Decided)
While the view changes and no modal operator other than view navigation (rotate, zoom, move,
dolly, walk, fly, roll, NDOF) is running, the 4 Hz view poll switches to `view_sample_hz`
(default 15, Preference; 0 = settled view only) and captures one frame per changed sample. It
returns to 4 Hz 300 ms after the view stops. Samples reuse the last undo state (no stack read)
and the cached window handle, so a sample costs only the GDI grab and copy (~5 ms). Measured:
2 s orbit -> 33 frames, 0 dropped; 10 ms timer p95 11.8 ms vs 10.0 ms without sampling.

## D20 - Worker split into prepare and store threads; motion samples dropped first (Decided)
Resize is the heaviest step. The worker became a two-stage pipeline (prepare: crop, BGRA->RGB,
resize; store: undo state, encode, write) in strict order. At most 4 frames in flight; a
view-motion sample is only accepted with fewer than 2 in flight, so action frames are never
dropped because of orbit samples.

## D21 - Fixed-point separable resize with fused channel swap (Decided)
Replaced the float32 bilinear resize: 99 ms -> 51 ms per 2361x1300 -> 1920x1056 frame, within
2 levels of the float reference (unit test). Deltas changing more than 25 % of the frame use
zlib level 1 (speed over size during view motion).

## D22 - Development ffmpeg (Decided with the owner)
ffmpeg 9.0.2 essentials (gyan.dev, SHA-256 60f46726...47ba, 114.8 MB zip) installed at
`D:\Tools\ffmpeg` for development and tests only; not on PATH and not bundled. Bundling and
licensing are Phase 4 (packaging-release).

## D23 - View-motion frames stay lossless; disk budget counts action frames (Decided by the owner, 2026-11-08)
Whole-image changes (orbit/zoom/pan samples) are stored losslessly as keyframes (~510 KB at
1080p); action frames stay ~30 KB. The 150 KB/frame budget applies to action frames; orbit-heavy
sessions may use ~1-2 GB per hour on the storage drive. Alternatives rejected: default
view_sample_hz 8, half-resolution motion frames.

# Phase 3 (2026-11-08)

## D24 - Stop recording before the storage drive fills; pause on storage errors (Decided)
Free space is checked at most every 10 s at capture time: < 2 GB shows "Storage almost full",
< 512 MB pauses with "Storage full: recording paused". Three consecutive storage failures (disk
full, drive removed) or a dead worker thread pause with "Recording paused: storage problem (...)".
The message stays until the next Record, which starts a fresh worker. Nothing is spilled to C:.

## D25 - Timeline status updates are incremental (Decided)
Frames are indexed by undo step; a stack read only touches steps still in Blender's stack (<= 34)
and cut-off steps; a running live count replaces list scans. Per-settle cost no longer grows with
session length (0.6 ms at 20k frames). Behavior is identical to the original algorithm (oracle test).
Side effect, intended: steps cut off while record_undo is ON no longer hide frames when undo
recording is switched OFF later (consistent with "never rewrite history").

## D26 - Status notices (Decided)
Export results ("Saved: name.mp4", "Export cancelled", errors) stay in the status line for 6 s
(errors 30 s) even while recording.

## D27 - Diagnostics logging preference (Decided)
Off by default. While recording, one log line every 10 s (frames, drops, errors, queue, capture
time p50/p95, handler/thread/handle/GDI counts, private memory). Debug-only periodic work; reads
no pixels.

## D28 - No-C: verification method (Decided)
Python audit hook (all Python-level writes, renames, deletes and subprocess launches with their
TEMP/cwd) plus a before/after listing of the C: temp and Blender config folders. Process Monitor
needs admin and stays a manual check for the owner.

## D29 - The user chooses the storage folder; the system drive is allowed with a warning (Decided by the owner, 2026-11-08)
- The first Record (no storage folder set) opens a folder picker instead of using a silent
  default. It opens at `D:\Timelapse` (or its nearest existing parent; else the largest fixed
  non-system drive; only if none exists, the user's home folder). Picking a bare drive root
  stores `<drive>\Timelapse`. The choice is saved in Add-on Preferences ("Choose..." changes it).
- A folder on the system drive is allowed after a confirmation that explains the risk; the
  Preferences show a warning box and recording shows "Recording to the system drive (C:)".
- On the system drive recording warns below 10 GB free and pauses below 5 GB (elsewhere 2 GB
  / 512 MB), so the timelapse cannot starve Windows.
- The add-on itself never picks the system drive. This amends CLAUDE.md requirement 7
  ("nothing on the system drive") for folders the user explicitly chooses.
- Replaces the open question A14 (memory-only mode is not needed).

# Phase 4 (2026-11-08)

## D30 - ffmpeg is not bundled; the fallback encodes in chunks (Decided by the owner)
The extension stays small (56 KB) and free of a GPL binary distribution. ffmpeg is used from
Preferences or PATH; the Preferences show whether it was found and link to ffmpeg.org. Without
it, Blender's own encoder runs in a background Blender in chunks of 600 frames: each chunk's PNGs
are encoded into a perceptually lossless part and deleted, and the parts are joined in one final
encode. Temporary space stays ~1.3 GB at 1080p regardless of length (was ~2 MB per frame).
Cost: one extra encode (tested: 100 frames in 3 s with 4 parts).

## D31 - Windows-only release; capture behind a backend interface (Decided by the owner)
`platforms = ["windows-x64"]`. The engine uses only `blender_adapter/capture.py`; other platforms
get a stub that makes Record refuse with a message. macOS (ScreenCaptureKit, permission) and Linux
(X11; Wayland via portal) are planned in docs/PLATFORMS.md and need test machines.

## D32 - Release metadata (Decided)
Version 1.0.0 (manifest = `core.__version__`, unit-tested), session format 1, GPL-3.0-or-later
LICENSE in the repo and the extension, `website` = GitHub repo, maintainer = the GitHub account,
no network permission, build excludes caches and tests.

# After 1.0.0 (2026-11-09)

## D33 - Smaller videos: better encoder settings, "Small file" quality, 720p, settings at export time (Decided with the owner's request)
Measured on the owner's own recording (260 frames, 73 % orbit samples, 1920x1470;
spike/s9_video_size.py), MB per 10 s of video:

| Path | 1.0.0 | 1.1.0 "Good" 1080p | "Good" 720p | "Small file" |
|---|---|---|---|---|
| Blender's own encoder | 5.0 | 3.1 | 1.5 | 1.8 (1080p) |
| ffmpeg x264 | 6.1 | 2.2 | 0.9 | 0.43 (720p) |

- x264: preset slow + `-tune animation` + keyframe every 10 s (same quality as before at ~40 %
  less size); CRF small 29 / good 26 / high 22 / max 18 (HEVC 31/28/24/20).
- Blender's encoder: preset BEST, keyframe every 10 s; CRF small VERYLOW / good LOW / high MEDIUM
  / max HIGH.
- New resolution 720p and quality "Small file".
- Quality and codec now apply at export (not fixed per session); resolution sets the recording
  size of new sessions and caps the export size (an existing session can be exported smaller).
- Cost: x264 slow is still fast (~4 s for 320 frames at 1080p); Blender's encoder time unchanged.

## D34 - Balanced defaults: 900p recording, 10 orbit samples per second (Decided with the owner's request, 2026-11-09)
Measured on the owner's recording (73 % orbit frames; spike/s10_storage_res.py and an export test):
- Storage by recording size: 1920 px 77.9 MB, 1600 px 61.6 MB (-21 %), 1280 px 42.2 MB (-46 %).
  A PNG-style "sub" predictor made it 4-7 % worse (flat UI colors), so it was not adopted.
- Video ("Good"): 1920 px / 15 per s 3.28 MB -> 1600 px / 10 per s 1.68 MB with Blender's encoder
  (-49 %), 2.32 -> 1.15 MB with ffmpeg (-50 %). Storage about -45 %.
New default resolution "900p" (1600 px long edge) and `view_sample_hz` 10 (was 15). 720p stays
available for the smallest files; 1080p and above for maximum detail. Existing sessions keep their
recording size; export can still downscale them. Preferences a user already changed keep their value.

## D35 - Default back to 1080p; keep the newer compression and 10 samples/s (Decided with the owner, 2026-11-09)
The owner found 1.2.0's videos too soft. Scored against the original 1920 px frames (every
export scaled back up; spike/s11_quality_middle.py, owner's recording, Blender's encoder):

| Setting | Size | SSIM | PSNR |
|---|---|---|---|
| 1.0.0: 1920 px, MEDIUM, preset GOOD, 2 s GOP | 4.11 MB | 0.984 | 33.7 dB |
| 1.2.0: 1600 px, LOW | 1.68 MB | 0.966 | 31.1 dB |
| 1600 px, HIGH | 3.64 MB | 0.977 | 31.3 dB |
| **1.3.0: 1920 px, LOW** | **2.44 MB** | 0.977 | **33.6 dB** |
| 1920 px, MEDIUM ("High") | 3.60 MB | 0.984 | 33.7 dB |

Downscaling to 1600 px, not compression, caused the softness (UI text, edges); more bitrate at
1600 px does not recover it. Default resolution is 1080p again; "Good" compression (D33) and
10 orbit samples per second (D34) stay. Result: about 40 % smaller than 1.0.0 at nearly the same
sharpness. 900p remains an option for the smallest files; "High" gives 1.0.0 quality at 3.6 MB.
