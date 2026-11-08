# Blender Timelapse - Procreate-style timelapse for modeling and sculpting.
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Registration only. bpy is imported lazily so `timelapse_addon.core` stays importable (and
# testable) outside Blender.

_engine = None
_handlers = []          # (handler list, function)


def get_engine():
    return _engine


def register():
    global _engine
    import bpy
    from . import ui
    from .blender_adapter.engine import Engine

    if _engine is not None:          # defensive: never register twice
        unregister()
    for cls in ui.CLASSES:
        bpy.utils.register_class(cls)
    _engine = Engine(ui.prefs)
    eng = _engine

    @bpy.app.handlers.persistent
    def on_load_pre(*_):
        eng.guard.wrap("load_pre", lambda: eng.shutdown(keep_recording_flag=True))()

    @bpy.app.handlers.persistent
    def on_load_post(*_):
        eng.guard.wrap("load_post", eng.resume_if_needed)()

    @bpy.app.handlers.persistent
    def on_save_post(*_):
        eng.guard.wrap("save_post", eng.rekey_after_save)()

    def _exit():
        job = eng.export_job
        if job is not None and job.state in ("pending", "running"):
            job.cancel()                       # kills the encoder; the job removes its partial file
            if job.thread is not None:
                job.thread.join(3.0)
        eng.shutdown(keep_recording_flag=True)

    def on_exit(*_):
        eng.guard.wrap("exit", _exit)()

    for fn in (eng.cb_depsgraph, eng.cb_undo, eng.cb_redo):
        fn._bpy_persistent = True    # same marker bpy.app.handlers.persistent sets
    pairs = [(bpy.app.handlers.depsgraph_update_post, eng.cb_depsgraph),
             (bpy.app.handlers.undo_post, eng.cb_undo),
             (bpy.app.handlers.redo_post, eng.cb_redo),
             (bpy.app.handlers.load_pre, on_load_pre),
             (bpy.app.handlers.load_post, on_load_post),
             (bpy.app.handlers.save_post, on_save_post)]
    if hasattr(bpy.app.handlers, "exit_pre"):
        pairs.append((bpy.app.handlers.exit_pre, on_exit))
    for lst, fn in pairs:
        lst.append(fn)
        _handlers.append((lst, fn))

    # Enabled while a file is already open: resume its session if it was recording.
    def _resume_after_enable():
        if _engine is eng:
            eng.guard.wrap("enable_resume", eng.resume_if_needed)()
        return None
    bpy.app.timers.register(_resume_after_enable, first_interval=0.5)


def unregister():
    global _engine
    import bpy
    from . import ui
    try:
        if _engine is not None:
            if _engine.export_job is not None:
                _engine.export_job.cancel()
            _engine.shutdown(keep_recording_flag=False)
            _engine.log.detach()
    finally:
        while _handlers:
            lst, fn = _handlers.pop()
            if fn in lst:
                lst.remove(fn)
        for t in ("_poll_export",):
            f = getattr(ui, t, None)
            if f is not None and bpy.app.timers.is_registered(f):
                bpy.app.timers.unregister(f)
        for cls in reversed(ui.CLASSES):
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:
                pass
        _engine = None
