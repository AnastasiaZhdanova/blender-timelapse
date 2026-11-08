---
name: blender-viewport-capture
description: How the add-on captures pixels, covering GPU offscreen rendering of the 3D viewport with GPUOffScreen, drawing context rules, readback into numpy with reusable buffers, clean viewport output, multi-viewport selection, color management, and the full-window capture option (screenshot operator or OS-level capture). Use this skill when implementing or debugging frame capture, GPU resource handling, capture speed, resolution fitting, or the Record entire Blender interface checkbox.
---

# Viewport and full-window capture

Everything marked (verify) is unconfirmed until `phase0-spike` has tested it.

## Viewport-only mode (default, checkbox off)
- Render the 3D view into a `gpu.types.GPUOffScreen` at the **final output size** so the GPU
  does the scaling and nothing large is read back. Use the view's current view matrix and
  projection matrix from `region_3d` so zoom, rotation and pan are captured as seen
  (verify `draw_view3d` arguments in the installed version).
- No Blender UI appears in this mode: the offscreen image is the viewport content only.
  Check whether overlays, gizmos and the grid are drawn; decide whether to hide them for a
  clean result without touching the user's settings (never change user viewport settings).
- Fit non-matching aspect ratios into the fixed output size by letterboxing.
- Keep **one** offscreen object for the session and reuse it. Free it on resolution change,
  on pause if configured, and always on unregister. Never create one per frame.

## Where capture may run (verify in S4)
Offscreen drawing needs a valid GPU context. Try the timer callback first; if there is no
context there, flag a request and perform the capture inside a viewport draw callback
(`SpaceView3D.draw_handler_add`, post pixel) on the next redraw, then remove nothing:
the handler is registered once and checks the flag. Request a redraw of the target area
only when a capture is pending.

## Readback
- Read the offscreen color texture into a **preallocated** buffer and view it as numpy
  without copying where possible (verify buffer protocol). One reusable array per session.
- Convert to 8-bit sRGB RGB in the worker thread, never in a Python per-pixel loop.
- Hand the array to the worker through the bounded queue; the worker must copy or finish
  before the buffer is reused (double-buffer, two arrays, with an explicit ownership flag).
- Never keep references to GPU buffers after the copy; release them immediately.

## Color management
Decide whether the output matches the viewport as the artist sees it (view transform
applied) or raw linear data. Default: what the artist sees. Verify against a screenshot.

## Multiple 3D viewports
Capture the viewport the user last interacted with (tracked by the input watcher), with a
Preference to pin the largest one. If the target area disappears (layout change, closed
window), keep recording from the next available one and log a baseline marker.

## Full-window mode (checkbox on)
Goal: the entire Blender window with all editors and panels.
Options to test in spike S5:
1. `bpy.ops.screen.screenshot` (verify context needs, window targeting and that it
   captures the whole window). It writes a file: point it at the storage folder on a
   non-system drive, read it, pack it into the segment store, delete the file at once.
2. OS-level window capture (Windows Graphics Capture / ddagrab via ffmpeg; macOS
   ScreenCaptureKit later), only if option 1 is too slow or unreliable.
The same event triggers apply: capture only after an action settles, never periodically.
UI-only changes with no trigger (opening a panel) are intentionally not captured. Frames
are scaled into the session's fixed output size and mixed freely with viewport frames.
Show "recording the whole window" in the status line. GPU use: keep scaling on the GPU where
possible but never at the cost of viewport smoothness; measure.

## Failure behavior
No GPU context, background mode, device lost, or out-of-memory: skip the frame, count it,
show a status warning after repeated failures, never raise into Blender.

## Tests
Pure-logic tests for fit/letterbox math and buffer ownership. Scripted in-Blender tests
capture known scenes (cube with known colors) and compare to reference hashes; a leak test
creates and destroys the session 20 times and checks that no offscreen objects remain.
