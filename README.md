# Blender Timelapse

A Procreate-style timelapse for Blender: every modeling or sculpting action becomes one frame,
and you export the whole process as a finished mp4. Windows x64, Blender 5.1 or newer.
GPL-3.0-or-later.

## What it records
- One frame per action in Object, Edit and Sculpt Mode, taken after you let go (never in the
  middle of a stroke or drag). Nothing is recorded while you are idle.
- Orbiting, zooming and panning, as motion.
- Undo/redo: with **Record undo actions** on, undo and redo show in the video. With it off,
  undone actions disappear from the video, redo brings them back, and a new action after undo
  removes them for good.
- The 3D viewport only, or with **Record entire Blender interface** the whole Blender window.

The add-on never changes your scene, never adds undo steps, never saves your .blend and never
uses the network.

## Install
1. Download `blender_timelapse-1.3.0.zip` from the releases (or build it, see below).
2. Blender > Edit > Preferences > Get Extensions > the drop-down at the top right >
   **Install from Disk...** > pick the zip.
3. Optional, for faster export: install [ffmpeg](https://ffmpeg.org/download.html) and set
   "ffmpeg executable" in the add-on's preferences (or put it on PATH). Without ffmpeg, export
   uses Blender's own encoder: slower, and it needs some temporary space (about 1.3 GB at 1080p).

## Use
3D Viewport > sidebar (N) > **Timelapse** tab:

| Control | What it does |
|---|---|
| Record / Pause | Start or pause. The first time, you choose where session data is stored. |
| Record undo actions | See "What it records". |
| Record entire Blender interface | Whole window instead of the 3D viewport. |
| Export video | Asks where to save, then writes the full-length mp4. |
| Status line | e.g. `Recording · 1,284 frames`, `Exporting 43 %`, `Saved: name.mp4` |

Everything else (storage folder, resolution 720p/900p/1080p (default)/1440p/4K, quality, codec, playback speed,
motion samples, GPU encoder, deleting a session) is in the add-on's preferences.

**Smaller videos.** In the add-on's preferences choose Resolution "900p" or "720p" (softer
UI text) and/or Quality "Small file", then export again (works for recordings you already made). Orbiting/zooming makes
videos bigger; lower "View motion samples per second" to record less of it. Installing ffmpeg
also gives smaller files than Blender's own encoder.

**Storage.** Session data needs disk space: at the default 1080p about 30-100 KB per action and about 0.4 MB per
orbit/zoom frame. Choose a folder on a data drive (for example `D:\Timelapse`). A folder
on the system drive is allowed after a warning; recording then pauses when less than 5 GB is free.

**Closing Blender.** Closing or crashing Blender loses nothing. When you open the same .blend
again, recording continues where it stopped. Moving or renaming the .blend starts a new session.

## For developers
- `timelapse_addon/` the extension; `core/` is pure Python and tested without Blender.
- Unit tests: `<blender>/5.1/python/bin/python.exe -I scripts/run_tests.py` (or `pytest tests`).
- In-Blender tests with simulated input: `scripts/it_run.sh <case>` (see the script headers).
- Build: `blender --command extension build --source-dir timelapse_addon --output-dir dist`.
- Design and evidence: `docs/` (spike report, decisions, verified Blender API notes, phase and
  audit reports, platform plan). Working agreements: `CLAUDE.md`.
