# Release checklist - 1.0.0 (2026-11-08)

Build: `blender --command extension build --source-dir timelapse_addon --output-dir dist` ->
`blender_timelapse-1.0.0.zip` (56 KB, 25 files, no tests or caches); `extension validate` passes.
Blender 5.1.2, Windows 11.

| Item (packaging-release skill) | Result |
|---|---|
| Version bump and changelog | 1.0.0 in manifest and `core.__version__` (unit test keeps them equal); `CHANGELOG.md` |
| Clean-profile install test, no ffmpeg on PATH | New profile, `extension install-file` from the zip, no ffmpeg configured: model case passes in full (record, undo ON/OFF, view, idle, export with Blender's own encoder, frames = live + hold) |
| Minimum and newest Blender version | Only 5.1.2 available; `blender_version_min = 5.1.0`. 4.5 LTS untested (open) |
| Soak | Not repeated for the release (owner: no long test sessions). Phase 2: 30 min, memory +4.1 %, handles/GDI/threads flat; Phase 3 changes reduce per-settle work only |
| Enable/disable x50 | Release build: 0 handlers, 0 threads after every disable; engine collected 50/50; handles 1099 -> 1088; GDI 30 -> 33 once, then flat |
| Export 1080p and 4K | Phase 2: both play (ffprobe); x264, NVENC and Blender's encoder |
| Scene unchanged | `is_dirty` stays False, scene signature unchanged, no undo step from the panel (Auto) |
| verify_no_c_writes | Phase 3: Python audit hook + C: folder diff, no add-on writes on C:. Process Monitor trace: manual, optional |
| Uninstall test | `extension remove`: extension gone; session data and exports stay on the storage drive |
| ffmpeg | Not bundled (D30); Preferences show whether ffmpeg was found and link to ffmpeg.org |
| Platforms | windows-x64 only (D31); macOS/Linux plan in docs/PLATFORMS.md |

Open for a later release: Blender 4.5 LTS test, macOS/Linux capture backends, the owner's
hands-on checks in docs/MANUAL_TESTS.md (tablet pen, slider drag, feel).
