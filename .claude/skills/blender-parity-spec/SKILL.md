---
name: blender-parity-spec
description: Product specification for the Blender timelapse add-on, mapping Procreate-style behavior to Blender, with the panel and preference controls, settings schema, performance budgets and acceptance checklist. Use this skill at the start of any task, whenever deciding what to record, how undo or view changes behave, what UI controls exist, or whether a behavior is correct.
---

# Blender timelapse spec

## Behavior map
| Feature | Our decision | Phase |
|---|---|---|
| Frame model | One frame per user action (Procreate model), constant-rate playback | 1 |
| Modes covered | Object Mode, Edit Mode, Sculpt Mode. Texture paint out of scope | 1 |
| Undo | Toggle `record_undo`, default ON | 1 |
| View changes | Orbit, zoom, pan recorded (viewport capture follows the live view) | 2 |
| Capture mode | Checkbox `record_full_window`. Off = clean 3D viewport. On = entire Blender window | 1 / 2 |
| Trigger | Event-driven with a short settle delay. No periodic capture | 1 |
| Export | Full length only. Always opens a Save dialog, default on D: | 1 |
| Resolution, quality, codec | Fixed per session (Preferences), sensible defaults | 1 |
| Persistence | Session store keyed by .blend identity, survives restarts | 1 |
| Pause | Record toggle | 1 |
| Replay in Blender | Not in v1 | later |
| 30-second export | OUT OF SCOPE (owner) | never |

## Panel (3D Viewport sidebar, tab "Timelapse"). Exactly these controls
1. Record / Pause toggle button
2. Checkbox "Record undo actions"
3. Checkbox "Record entire Blender interface" (unchecked = viewport only)
4. Button "Export video"
5. One status line (label), for example `Recording · 1,284 frames`, `Paused`,
   `Exporting 43 %`, `Storage almost full`, `Saved: name.mp4`

Everything else lives in **Add-on Preferences**: storage folder, resolution tier, quality,
codec, playback fps, settle delay, view sampling rate, GPU encoder, which viewport,
logging, "Delete session data" (with confirmation). Errors never open modal dialogs;
they appear in the status line plus the Preferences log view.

## Settings schema (pure Python dataclasses in `core/settings.py`)
```python
@dataclass
class SessionSettings:      # fixed when the session is created
    resolution: str = "1080p"        # "1080p" | "1440p" | "4k" (max long edge)
    quality: str = "good"            # "good" | "high" | "max"
    codec: str = "h264"              # "h264" | "hevc"
@dataclass
class RuntimeSettings:
    recording: bool = False
    record_undo: bool = True
    record_full_window: bool = False
    skip_identical_frames: bool = True
    settle_ms: int = 300             # quiet time after the last change before capture
    view_sample_hz: int = 15         # only while the view is changing
@dataclass
class ExportSettings:
    playback_fps: int = 30
    hold_last_frame_s: float = 2.0
```

## Undo semantics
- `record_undo = True`: an undo or redo yields a frame, so the video shows the change
  disappearing or returning.
- `record_undo = False`: undo/redo steps emit no frame; frames of undone actions are
  removed from the timeline retroactively; redo restores them in place; a new action after
  undo discards the redo branch for good. Algorithm in `frame-store-and-timeline`;
  identifying which state undo returned to is in `blender-event-capture`.

## Performance budgets (validate in Phase 0, enforce afterwards)
- Sculpt strokes and viewport navigation feel identical with recording on. No capture ever
  starts while a stroke or transform is in progress.
- A capture on the main thread costs <= 50 ms for a 1080p target on a typical mesh;
  longer than that must be reported and mitigated (lower target size, skip, coalesce).
- Python-side memory of the add-on <= 150 MB after 5,000 frames (metadata and bounded
  buffers only). Disk <= 150 KB average per frame at 1080p with the chosen codec.
- Idle: zero frames, zero readbacks, no polling that reads pixels or mesh data.

## Acceptance checklist (copy to docs/PARITY_CHECKLIST.md and tick as built)
- [ ] Extrude, bevel, loop cut, boolean, modifiers, transform, delete, add, mode switch produce frames
- [ ] Sculpt strokes (draw, grab, smooth, etc.) produce one frame per stroke
- [ ] Undo/redo with `record_undo` ON shows the change; OFF removes it, redo restores it
- [ ] New action after undo (OFF) permanently removes the discarded frames
- [ ] Orbit, zoom and pan appear in the video; viewport-only mode shows no UI
- [ ] Full-window mode shows the entire Blender window
- [ ] Pause/resume; delete session data asks confirmation
- [ ] Close Blender mid-session, reopen the .blend, recording resumes, nothing lost
- [ ] Export at 1080p and 4K plays in common players; Save dialog appears every time, default on D:
- [ ] Disable then re-enable the add-on: no duplicate handlers, no leaked GPU objects
- [ ] The .blend is unchanged by recording (no data changes, no extra undo steps)
- [ ] 30-minute synthetic soak: memory and handles flat
