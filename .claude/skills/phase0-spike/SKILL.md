---
name: phase0-spike
description: The mandatory Phase 0 research spike for the Blender timelapse add-on, validating risky assumptions (action triggers in modeling and sculpting, undo/redo state identification, GPU offscreen capture outside draw callbacks, readback speed, full-window capture, encoding options, memory and resource behavior) and producing a go/no-go report. Use this before writing any production code and again whenever a Blender API assumption turns out to be wrong.
---

# Phase 0 spike

Goal: replace guesses with measurements. Throwaway prototypes go in `spike/`. Output is
`docs/SPIKE_REPORT.md`, `docs/BLENDER_API_NOTES.md` and `docs/DECISIONS.md`. Do not start
Phase 1 without the owner's "go".

First check and report: Blender versions installed (state them), Python version inside
Blender, Python and pytest on the host, `fake-bpy-module` for editor typing, a system
ffmpeg for comparison, GPU model and driver, which drives exist (D: for storage tests).

## Experiments (method, pass criteria, fallback)

**S1 Triggers in modeling.** Log `depsgraph_update_post`, undo/redo handlers, msgbus
subscriptions and the last-operator information (verify `window_manager.operators`) while
doing: extrude, bevel, loop cut, boolean modifier, transform drag, add/delete object, mode
switch, apply modifier. Pass: each action class is observable and a "settled" moment
(quiet for N ms) can be detected. Fallback: a modal operator that watches mouse release
and key events in the 3D viewport.

**S2 Triggers in sculpting.** Same for sculpt strokes (draw, grab, smooth, mask, dyntopo).
Hypothesis: depsgraph updates may be irregular in sculpt mode (verify). Test: (a) depsgraph
handler, (b) modal operator passing events through and treating mouse release in the
viewport as stroke end, (c) undo handler, (d) combinations. Pass: exactly one trigger per
stroke, no false positives while navigating the view. This is the highest risk item.

**S3 Undo/redo identification.** Does Blender expose stable ids or names of undo steps
(verify `ed.undo_history`)? If not, test matching the state after undo/redo by content
hash of the downscaled frame or a cheap scene hash against stored frame hashes. Test
chains of 20 undos, redo, undo then new action, undo inside Edit Mode and Sculpt Mode
(which use their own undo systems), and a step that fires several handler calls.

**S4 GPU capture.** `gpu.types.GPUOffScreen` with `draw_view3d` (verify signature for the
installed version): can it run from a timer callback or does it need a draw callback
context? Measure per-capture time on: simple scene, 1M-poly sculpt, 5M-poly sculpt, at 1080p
and 4K targets. Measure readback into numpy (verify buffer protocol), clean viewport
(no gizmos/overlays?) and color management. Pass: <= 50 ms at 1080p on a typical mesh and no
visible stroke lag afterwards. Fallbacks: capture inside a viewport draw callback flagged by
a timer; lower target size; skip frames under load.

**S5 Full-window capture.** Options: `bpy.ops.screen.screenshot` (verify context needs and
where it writes), OS-level capture of the Blender window (see `blender-viewport-capture`).
Measure time, whether it needs a file on disk, multi-monitor and DPI behavior.

**S6 Frame storage.** Using real captured frames, compare per-frame zlib, delta vs previous
frame + zlib (numpy), and JPEG through an external encoder. Report average bytes per
frame, CPU time, main-thread cost, and complexity of undo-OFF frame removal with each.

**S7 Encoding.** Options in `video-export-blender`: Blender's own FFmpeg via a movie
render of an image sequence, a bundled ffmpeg binary through an extension wheel (verify
`wheels` support and size), or a user-provided ffmpeg. Test hardware encoders (NVENC / QSV /
AMF) availability and quality vs software at equal bitrate. Report time for 5,000 frames.

**S8 Resource behavior.** Enable/disable/re-enable the add-on 20 times: handler count, timers,
offscreen objects, memory. Run 10 minutes of synthetic actions with `tracemalloc` and
external RSS sampling. Pass: no growth after warm-up, no leftover handlers or timers.

## Report format (docs/SPIKE_REPORT.md)
For each experiment: what was tried, Blender version, numbers, verdict (PASS / PASS with
fallback / FAIL), chosen approach. End with go/no-go, proposed architecture changes,
proposals for the open questions in CLAUDE.md, and a revised Phase 1 plan. Present it
briefly to the owner, then wait.
