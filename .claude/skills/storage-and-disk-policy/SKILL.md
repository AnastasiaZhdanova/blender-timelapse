---
name: storage-and-disk-policy
description: Policy and implementation rules for keeping the Blender add-on off the Windows system drive (C:), covering storage root selection, temp and cache redirection for Python and subprocesses, packed segment storage, memory-only fallback, low-space handling, a write guard, the export destination, and verification that no files are created on C:. Use this skill when touching any code that writes files, spawns ffmpeg, logs, exports video, or decides where session data lives.
---

# Storage and disk policy

Owner's goal: while the add-on runs, nothing it creates lives on the system drive: no
frames, temp files, caches, logs or partial exports.

## What is and is not in our control (tell the owner plainly)
- In our control: session data, event log, logs, temp files created by our Python code and
  subprocesses, partial exports, the default export location.
- Not in our control: Blender's own temp directory, autosave, quit.blend, recent-files and
  config files, the add-on's installed copy, Windows crash dumps. Keep ours minimal,
  document the rest. The owner can move Blender's temp and autosave folders in Blender
  Preferences (File Paths); mention it as a tip in the report.
- Resume-after-crash needs persistence, so session data goes to a non-system drive.

## Storage root
1. Preference "Storage folder" (directory picker in Add-on Preferences, not in the panel).
   Default: a folder on **D:** (for example `D:\Timelapse`); if D: does not exist, the
   fixed non-system drive with the most free space.
2. Validation: reject paths on the system drive (`%SystemDrive%`), reject network and
   removable drives unless explicitly allowed.
3. Only C: available -> **memory-only mode**: bounded compressed frames in RAM (cap default
   25 % of physical RAM), no resume across restarts, stop with a clear status message at the
   cap instead of spilling to C:. Ask the owner before enabling this fallback.
4. The add-on's own preference values live in Blender's config (outside our control, tiny).

## Temp and cache redirection
- At add-on start set `tempfile.tempdir` and `TMP/TEMP/TMPDIR` for **our** processes to
  `<root>/tmp`; pass the same env to every subprocess. Never call `tempfile` or
  `bpy.app.tempdir` for our data.
- ffmpeg: frames through stdin pipes; no 2-pass logs; no intermediate files.
- Full-window screenshots (if the screenshot operator needs a file): write inside
  `<root>/tmp`, delete immediately after reading.
- Logs: `<root>/logs`, rotating, size-capped (for example 5 x 2 MB).
- No caches of any kind written at runtime.

## Export destination
Always ask (Save dialog). Default folder on D: with the fallback order above, never C:. Partial
file next to the destination, renamed on success, removed on cancel or failure. See
`video-export-blender`.

## Guard and verification
- All file writes go through one `safe_write` layer that asserts the target is under the
  storage root, the user-chosen export folder or the logs folder, and raises otherwise.
  Unit-test it, including path tricks (`..`, junctions, drive letters, UNC paths).
- Free-space policy: estimate from frame count x average size; warn at a threshold, stop
  recording gracefully before the drive fills, check space before export.
- `scripts/verify_no_c_writes`: run a 10 minute scripted session plus an export while
  Sysinternals Process Monitor records file activity for blender.exe and ffmpeg; filter on
  our paths and temp patterns; fail on any create or write on the system drive that
  belongs to the add-on. Because Blender itself writes to C:, attribute events by path
  and by the add-on's own logging of every file it writes (cross-check both). Keep the result
  in `docs/AUDIT_REPORT.md`.
