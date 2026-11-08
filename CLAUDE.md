# Blender Timelapse — Procreate-style timelapse for modeling and sculpting

## Goal
A Blender add-on (Python, `bpy`, packaged as a Blender Extension) that records a timelapse
of the modeling and sculpting process and exports a finished video. It is the Blender
counterpart of the owner's Photoshop timelapse plugin and follows the same philosophy:
**one frame per user action, event-driven, never periodic.** Windows first; macOS and
Linux must not be designed out.
Scope: Object Mode, Edit Mode and Sculpt Mode. Texture painting is out of scope for now.

## Who you are working with
The owner is an experienced iOS/Swift developer and digital artist, new to Blender
scripting. Be concrete, direct and brief; explain Blender-specific concepts in a sentence
when first used. **Everything about this project is in English: conversation with the
owner, code, comments, commit messages and docs.**

## Non-negotiable requirements
1. Every user action becomes a frame (Procreate model). Playback is constant-rate
   (default 30 fps), not real time. See skill `blender-parity-spec`.
2. Undo recording is a toggle (`record_undo`, default ON). With it OFF, undone actions
   vanish from the video as if they never happened (retroactive removal; redo restores).
3. Viewport view changes (orbit / zoom / pan) are recorded.
4. Two capture modes, one checkbox: unchecked = the clean 3D viewport only; checked =
   the entire Blender window (all editors and panels). Frames from both are fitted into
   the session's fixed output size.
5. Capture is **event-driven only**. No timer-based or per-second capture. With no user
   activity there are zero frames, zero pixel readbacks, near-zero CPU/GPU.
6. Export is **Full length only** (no 30-second mode) and always **asks where to save**.
   The default location is on drive D:.
7. **Nothing the add-on creates may live on the system drive** (frames, temp files,
   caches, logs, partial exports). See `storage-and-disk-policy`. Exception (owner decision
   D29): the user chooses the storage folder on the first Record; if they explicitly pick a
   folder on the system drive, it is allowed after a warning, with stricter free-space limits.
   The add-on itself never picks the system drive.
8. The add-on must never crash or slow down Blender, never modify the user's scene or
   data, never add undo steps, never save the user's .blend, never leak memory or GPU
   resources. A crash of the add-on can destroy the artist's unsaved work, so reliability
   outranks features.
9. Crash-safe and resumable: closing Blender mid-session loses nothing; reopening the
   same .blend continues the session.
10. 100% local. No telemetry, no network.
11. The panel has a tiny, fixed set of controls (see `blender-parity-spec`). Everything
    else lives in Add-on Preferences.
12. Output is a finished, playable H.264 `.mp4`.

## Architecture (default, confirm in Phase 0)
```
Blender process
 ├─ Add-on (Python, main thread)    triggers, viewport capture, UI, timers
 │     └─ bounded queue (small, backpressure)
 ├─ Worker thread                   diff + compress + write packed segments (numpy, zlib)
 └─ ffmpeg subprocess (export)      encoding, optional GPU encoder
```
No separate companion app. Everything that touches `bpy` or the GPU runs on the main
thread; only pure-Python/numpy/zlib work and file I/O run in the worker.

## Skills (in .claude/skills, load the one that matches the task)
| Skill | Use for |
|---|---|
| blender-parity-spec | What to record, panel and preference settings, budgets, acceptance checklist. Read first. |
| phase0-spike | The mandatory research spike and go/no-go report. |
| blender-addon-dev | Extension manifest, registration hygiene, handlers, threading rules, dev loop, tests. |
| blender-event-capture | Triggers for modeling and sculpting, settle logic, undo/redo detection, view polling. |
| blender-viewport-capture | GPU offscreen viewport capture, full-window capture, readback, multi-viewport. |
| frame-store-and-timeline | Session layout, delta + zlib packed segments, event log, undo-OFF algorithm, resume. |
| video-export-blender | Encoding options, GPU encoders, resolution tiers, Save dialog defaults. |
| storage-and-disk-policy | Keeping everything off the system drive, temp redirection, write guard. |
| runtime-audit-hardening | Crash, leak and stability audits, soak/chaos tests, report format. |
| packaging-release | Extension packaging, ffmpeg licensing, platforms, release checklist. |

## Working agreements
- **Phases with gates.** Phase 0 spike → Phase 1 MVP → Phase 2 view motion + full-window
  mode + GPU assembly → Phase 3 hardening and optimization pass → Phase 4 polish and
  packaging. Stop at each gate, summarize briefly, wait for the owner's "go".
- **Hardening is not a late phase only.** Every phase's exit criteria include: tests pass,
  no leak in a 30-minute synthetic soak, no orphaned resources after disable/enable of the
  add-on, drawing and sculpting feel unchanged.
- **Do not trust memory for Blender APIs.** Anything marked "(verify)" in a skill is a
  hypothesis. Test it in a real Blender (state the version) and record the result in
  `docs/BLENDER_API_NOTES.md` (API, Blender version, observed behavior, date).
- Log every architectural choice in `docs/DECISIONS.md` (decision, alternatives, why).
- Keep logic that needs no Blender (timeline, undo filter, delta codec, storage guard,
  settings) in pure Python modules with pytest tests. Use a thin adapter over `bpy` and
  `gpu` so the logic can be tested with fakes.
- Minimize dependencies. numpy ships with Blender; anything else needs the owner's OK.
- Small commits, imperative messages. License the add-on GPL-3.0-or-later (required for
  Blender extensions). Do not copy code from other add-ons.
- When a requirement can't be met as written, say so plainly and propose options; don't
  silently degrade.

## Open questions to raise with the owner (don't decide alone)
- Recording start: manual Record button (default proposal) or auto-start per .blend?
- `record_undo = OFF` in full-window mode: best effort, unsupported or disabled?
- Unsaved .blend files: require a save first, or re-key the session on first save?
- Several 3D viewports open: which one is captured (last used, largest, or chosen)?
- Minimum Blender version (proposal: 4.2 LTS) and which newer versions to test.

## Definition of done (any phase)
Tests pass, `docs/PARITY_CHECKLIST.md` updated, manual test notes added, a leak/handle
check recorded, no regression in viewport or sculpting responsiveness, DECISIONS and
BLENDER_API_NOTES updated.
