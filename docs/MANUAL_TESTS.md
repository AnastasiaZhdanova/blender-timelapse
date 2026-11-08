# Manual test scripts
Step-by-step checks that need a live Blender. Add one per feature.

## Install the add-on (Phase 1 build)
1. Build: `blender --command extension build --source-dir timelapse_addon --output-dir dist`
   (or use the zip in `dist/`).
2. Blender 5.1 > Edit > Preferences > Get Extensions > drop-down (top right) > Install from Disk >
   `dist/blender_timelapse-0.1.0.zip`.
3. Leave "Storage folder" empty in the add-on's preferences.

## M1 Record, undo, export (5 minutes)
1. Open a saved .blend. 3D Viewport > N > tab "Timelapse". Status: `Press Record to choose a storage
   folder`. Press Record: a folder picker opens on D:. Choose a folder (or D:\ itself, which
   becomes D:\Timelapse). Recording starts: `Recording · 1 frames`.
   Optional: in Preferences press "Choose..." and pick a folder on C:; a warning asks to confirm,
   and the Preferences show a system-drive warning.
2. Do 5 actions (move, extrude, sculpt strokes). The count goes up by one after each, never mid-drag.
3. Turn off "Record undo actions", Ctrl+Z twice, Ctrl+Shift+Z once, then one new action.
4. Orbit the view and let go; one more frame appears after the view stops.
5. Export video. The Save dialog opens in `D:\Timelapse\Exports` with `<file>-timelapse.mp4`.
   Save. Status shows `Exporting N %`, then `Saved: <name>.mp4`. Play it: the two undone actions
   are not in the video except the one you redid.
6. Edit > Undo History: there is no step from the Timelapse panel.

## M2 Things only a person can judge
1. Sculpt with a tablet pen (pressure on) on a heavy mesh for a few minutes with Record on, then
   with Record off. Does anything feel different (stroke lag, hitch after release, orbit)?
2. Drag a modifier value slider in the Properties editor: exactly one frame after release.
3. Delete session data (Preferences): asks for confirmation; after OK the status shows `Session data deleted`.

## Phase 0 Checkpoint A (spike) - still to be done by hand
Automated equivalent ran on 2026-11-08 (`spike/auto_session.py`). Steps for a human run are
covered by M1 and M2 above.
