---
name: blender-addon-dev
description: How to build, structure, register, debug and test the Blender add-on as a Blender Extension, including the manifest, safe registration and unregistration, handler and timer hygiene, main-thread rules, error isolation, preferences and panel code, dev loop and testing with fakes. Use this skill for any work on the add-on package, manifest, UI panel, preferences, handlers, timers, or when Blender misbehaves after enabling the add-on.
---

# Blender add-on development

Everything marked (verify) must be confirmed in the installed Blender and noted in
`docs/BLENDER_API_NOTES.md`.

## Package layout
```
timelapse_addon/
  blender_manifest.toml      # id, version, blender_version_min, license GPL-3.0-or-later,
                             # permissions: files (write session data and exports)
  __init__.py                # register/unregister only
  core/                      # PURE Python: settings, timeline, codec, storage guard, hashing
  blender_adapter/           # the only code importing bpy/gpu: capture, handlers, timers, UI
  ui/                        # panel, preferences, operators
tests/                       # pytest for core/, fakes for the adapter
scripts/                     # soak, synthetic actions, verify tools
```
Follow the current extension documentation for manifest fields (verify). No network
permission. Build and install with Blender's extension build command or Install from Disk.

## Registration hygiene (leaks start here)
- `register()` is idempotent; `unregister()` removes **everything**: handlers, timers
  (`bpy.app.timers.unregister`), draw handlers (`remove`), msgbus subscriptions, GPU
  offscreen objects (`free()`), worker thread (signal and join), subprocesses, classes.
- Keep one `ResourceRegistry` that every acquired resource is added to; `unregister()`
  drains it. Test: enable/disable 20 times, count handlers, timers and threads (spike S8).
- Handlers that must survive file loads use the persistent flag (verify) and are removed on
  unregister. Guard against duplicates after "Reload Scripts".

## Threading and context rules
- `bpy` and `gpu` are main-thread only. Timers (`bpy.app.timers`) and draw callbacks run on
  the main thread. The worker thread never touches `bpy`/`gpu`.
- Hand data to the worker through a **bounded** queue; when full, coalesce and count drops.
- Never block the main thread: no joins, no sleeps, no disk writes, no subprocess waits.
- Operators that run long (export) use a modal operator with timer, or hand off to the
  worker/subprocess and report progress to the status line.

## Error isolation (a Python exception must never hurt the artist)
- Every handler, timer and draw callback body is wrapped: catch, log to a ring buffer,
  count; after N consecutive failures disable the failing feature, set the status line,
  keep Blender usable. Never raise out of a handler.
- Never modify scene data, never push undo steps, never call `bpy.ops` that changes state,
  never save the .blend. Reads only. Verify with a before/after scene hash test.
- Guard against: no active object, no 3D viewport, file load mid-capture, window closed,
  Blender in background mode (no GPU), different Blender versions.

## UI code
Panel in the 3D Viewport sidebar with exactly the controls in `blender-parity-spec`.
Preferences hold advanced settings. Use `AddonPreferences` with a `DIR_PATH` property for
the storage folder. The Export operator uses the file browser helper with the default
filepath on D: (see `video-export-blender`).

## Dev loop
1. Run Blender from a terminal to see the console; use a dedicated test profile.
2. Symlink the add-on folder into the extensions/user directory or use the extension dev
   repository workflow (verify) so edits reload quickly.
3. `blender --background --python tests/run_in_blender.py` for logic that needs `bpy` but no
   GPU; UI-mode scripted runs (`--python` with timers) for GPU paths.
4. Log with a `[timelapse]` prefix through one logger that writes to the storage folder,
   never to C:.

## Testing strategy
Unit-test everything in `core/` with pytest and fakes. Provide `FakeAdapter` implementing the
adapter interface (events, frames, clock). The adapter itself is covered by scripted
in-Blender tests (`scripts/synthetic_actions.py` performs real operations including
undo/redo and sculpt strokes) and by manual scripts in `docs/MANUAL_TESTS.md`.
