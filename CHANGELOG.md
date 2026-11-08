# Changelog

## 1.3.0 - 2026-11-09
- Sharper videos again: the default recording size is back to 1080p (900p made UI text and
  edges soft). The smaller compression settings and 10 orbit samples per second stay, so videos
  are still about 40 % smaller than in 1.0.0 at nearly the same sharpness.
- 900p remains available for the smallest files; Quality "High" gives 1.0.0 quality.

## 1.2.0 - 2026-11-09
- New default recording size "900p" (1600 px): about 45 % less disk space for recordings and
  about half the video size compared with 1.1.0, still sharp. 720p and 1080p+ remain available.
- Orbit/zoom/pan sampled 10 times per second by default (was 15): fewer heavy frames.

## 1.1.0 - 2026-11-09
- Much smaller videos: better encoder settings (about 40 % smaller at the same quality; the
  default "Good" is 40-65 % smaller than 1.0.0 on orbit-heavy recordings).
- New quality "Small file" and new resolution "720p" for the smallest videos.
- Quality and codec are applied when you export, and the resolution caps the export size, so an
  existing recording can be exported smaller.

## 1.0.0 - 2026-11-08
First release. Windows x64, Blender 5.1+.

- One frame per action in Object, Edit and Sculpt Mode; never mid-stroke or mid-drag, nothing
  while idle.
- Orbit, zoom and pan recorded as motion (15 samples/s by default, adjustable).
- "Record undo actions": on shows undo/redo in the video; off removes undone actions, redo brings
  them back, a new action after undo removes them for good.
- "Record entire Blender interface" or the 3D viewport only.
- Export: full-length H.264 or HEVC mp4 at 1080p, 1440p or 4K, always through a Save dialog;
  ffmpeg (optional GPU encoder) or Blender's own encoder when ffmpeg is missing.
- The first Record asks where to store session data; a folder on the system drive is allowed
  after a warning, with stricter free-space limits.
- Crash-safe: closing or crashing Blender loses no frames; reopening the .blend resumes recording.
- Never changes the scene, never adds undo steps, never saves the .blend; works offline.
- Stops recording before the storage drive fills up; clear status messages for storage problems.
