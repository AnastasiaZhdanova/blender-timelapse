# Manual test scripts
Step-by-step checks that need a live Blender. Add one per feature.

## Phase 0 Checkpoint A (spike) - still to be done by hand
Automated equivalent ran on 2026-11-08 (`spike/auto_session.py`, simulated input). What only a
human can confirm:
1. Run `spike\manual_session.cmd` (isolated D: profile; your normal Blender is untouched).
2. Drag a modifier value slider in the Properties editor. Expected console line:
   `[timelapse-spike] frame N (act)` once, after you release.
3. `manual_session.cmd sculpt_5m`: sculpt with a tablet pen (pressure on) for a minute,
   including one stroke where the pen rests ~1 s. Expected: one frame per stroke, none mid-stroke.
4. Tell us whether sculpting and orbiting feel any different from normal Blender.
5. Optional: put a browser window over half of Blender and do one stroke; check the newest
   `D:\TimelapseSpike\frames\manual\*_gdi.png` shows Blender only.
