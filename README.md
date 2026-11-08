# Blender Timelapse

Procreate-style timelapse for modeling and sculpting in Blender: one frame per user action,
undo-aware, exported as a Full length H.264 mp4. Everything stays local and off the system drive.
Status: Phase 1 (MVP), Windows x64, Blender 5.1+.

- `timelapse_addon/` the extension (`core/` is pure Python and tested without Blender)
- `tests/` unit tests; run `<blender>/5.1/python/bin/python.exe -I scripts/run_tests.py`
  (or `pytest tests` with pytest installed)
- `scripts/it_run.sh <case>` in-Blender integration tests with simulated input
  (cases: model, sculpt, toggle, full, dialog, reload, resume1/resume2; hardening via
  `IT_SCRIPT=it_hardening.py`: cycle, crash1/crash2, soak). Uses an isolated profile on D:.
- `spike/` Phase 0 research scripts (throwaway)
- `docs/` spike report, decisions, verified API notes, parity checklist, manual tests, phase reports

Build: `blender --command extension build --source-dir timelapse_addon --output-dir dist`.
Install steps: `docs/MANUAL_TESTS.md`.

Working agreements and requirements for contributors (and Claude Code): `CLAUDE.md`.
