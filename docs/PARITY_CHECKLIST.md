# Parity checklist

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
