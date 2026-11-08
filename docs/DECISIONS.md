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
