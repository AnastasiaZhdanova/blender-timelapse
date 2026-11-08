"""Panel, operators and Add-on Preferences.

Every operator has bl_options without 'UNDO', so clicking never adds an undo step, and no
operator touches scene data: settings live in Add-on Preferences (Blender config), never in
the .blend file.
"""
import os
import time

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ExportHelper

from .core import storage
from .core.export import ExportJob
from .core.session import open_reader
from .core.settings import ExportSettings

ADDON_ID = __package__


def prefs():
    a = bpy.context.preferences.addons.get(ADDON_ID)
    return a.preferences if a else None


def engine():
    from . import get_engine
    return get_engine()


def _redraw_panels():
    wm = bpy.context.window_manager
    if not wm:
        return
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type in {'VIEW_3D', 'PREFERENCES'}:
                area.tag_redraw()


# ----------------------------------------------------------------------------------------------
class TIMELAPSE_AP_prefs(bpy.types.AddonPreferences):
    bl_idname = ADDON_ID

    storage_folder: StringProperty(name="Storage folder", subtype='DIR_PATH', default="",
                                   description="Where session data lives. You are asked on the first Record. "
                                               "A folder on the system drive is allowed, with a warning")
    resolution: EnumProperty(name="Resolution", default="900p",
                             description="Recording size for new sessions and the maximum export size; "
                                         "a smaller value makes the exported video smaller",
                             items=[("720p", "720p", "Smallest files (1280 px)"),
                                    ("900p", "900p (balanced)", "Default: sharp video, ~45 % less storage than 1080p (1600 px)"),
                                    ("1080p", "1080p", "1920 px"), ("1440p", "1440p", "2560 px"), ("4k", "4K", "3840 px")])
    quality: EnumProperty(name="Quality", default="good",
                          description="Video quality vs file size, applied at export",
                          items=[("small", "Small file", "Smallest file, slightly softer image"),
                                 ("good", "Good", "Balanced (default)"),
                                 ("high", "High", "Larger file"),
                                 ("max", "Max", "Largest file")])
    codec: EnumProperty(name="Codec", default="h264", items=[("h264", "H.264", ""), ("hevc", "HEVC", "")])
    playback_fps: IntProperty(name="Playback fps", default=30, min=1, max=120)
    hold_last_frame_s: FloatProperty(name="Hold last frame (s)", default=2.0, min=0.0, max=30.0)
    settle_ms: IntProperty(name="Settle delay (ms)", default=300, min=100, max=3000)
    ffmpeg_path: StringProperty(name="ffmpeg executable", subtype='FILE_PATH', default="",
                                description="Optional. Empty = ffmpeg on PATH, else Blender's own encoder")
    use_gpu_encoder: BoolProperty(name="Use GPU encoder when available", default=False,
                                  description="NVENC/AMF/QSV through ffmpeg. Software x264 was as fast at 1080p "
                                              "and better at equal size; GPU mainly helps HEVC at 4K")
    view_sample_hz: IntProperty(name="View motion samples per second", default=10, min=0, max=30,
                                description="Frames per second captured while orbiting/zooming/panning. "
                                            "0 = only the settled view")
    diagnostics: BoolProperty(name="Diagnostics logging", default=False,
                              description="While recording, write performance and resource counters "
                                          "to the log every 10 s (for troubleshooting)")
    record_undo: BoolProperty(name="Record undo actions", default=True)
    record_full_window: BoolProperty(name="Record entire Blender interface", default=False)

    def draw(self, context):
        eng = engine()
        layout = self.layout

        box = layout.box()
        box.label(text="Storage", icon='FILE_FOLDER')
        row = box.row()
        row.prop(self, "storage_folder")
        row.operator(TIMELAPSE_OT_choose_storage.bl_idname, text="Choose...")
        try:
            root = eng._root()
            box.label(text=f"Session data: {root}")
            if storage.is_system_drive(root):
                warn = box.box()
                warn.label(text="This folder is on the system drive.", icon='ERROR')
                warn.label(text="Timelapse data can take several GB; recording pauses below 5 GB free.")
        except storage.StorageError as e:
            box.label(text=str(e), icon='INFO')

        box = layout.box()
        box.label(text="Video", icon='FILE_MOVIE')
        row = box.row()
        row.prop(self, "resolution")
        row.prop(self, "quality")
        row.prop(self, "codec")
        row = box.row()
        row.prop(self, "playback_fps")
        row.prop(self, "hold_last_frame_s")

        box = layout.box()
        box.label(text="Capture", icon='VIEW_CAMERA')
        row = box.row()
        row.prop(self, "settle_ms")
        row.prop(self, "view_sample_hz")

        box = layout.box()
        box.label(text="Export", icon='RENDER_ANIMATION')
        box.prop(self, "ffmpeg_path")
        ff = _ffmpeg_cached(self.ffmpeg_path)
        if ff:
            box.label(text=f"Using ffmpeg: {ff}", icon='CHECKMARK')
            box.prop(self, "use_gpu_encoder")
        else:
            row = box.row()
            row.label(text="No ffmpeg found: export uses Blender's own encoder (slower).", icon='INFO')
            row.operator("wm.url_open", text="Get ffmpeg", icon='URL').url = FFMPEG_URL

        box = layout.box()
        box.label(text="Advanced", icon='PREFERENCES')
        box.prop(self, "diagnostics")
        box.operator(TIMELAPSE_OT_delete_session.bl_idname, icon='TRASH')
        log = box.box()
        log.label(text="Log (newest last)")
        for line in list(eng.log.ring)[-8:]:
            log.label(text=line[:160])


FFMPEG_URL = "https://ffmpeg.org/download.html"
_ff_cache = {"key": None, "at": 0.0, "value": None}


def _ffmpeg_cached(pref_path):
    """ffmpeg lookup for the Preferences draw, refreshed at most every 5 s."""
    from .core.export import find_ffmpeg
    now = time.monotonic()
    if _ff_cache["key"] != pref_path or now - _ff_cache["at"] > 5.0:
        _ff_cache.update(key=pref_path, at=now,
                         value=find_ffmpeg(bpy.path.abspath(pref_path) if pref_path else ""))
    return _ff_cache["value"]


# ----------------------------------------------------------------------------------------------
class TIMELAPSE_OT_toggle_record(bpy.types.Operator):
    bl_idname = "timelapse.toggle_record"
    bl_label = "Record / Pause"
    bl_description = "Start or pause recording the timelapse"
    bl_options = set()

    def invoke(self, context, event):
        p = prefs()
        if not engine().recording and p is not None and not p.storage_folder:
            # First Record: ask where session data should live (D29), then start
            bpy.ops.timelapse.choose_storage('INVOKE_DEFAULT', start_after=True)
            return {'FINISHED'}
        return self.execute(context)

    def execute(self, context):
        eng = engine()
        try:
            if eng.recording:
                eng.pause()
            else:
                eng.start()
        except Exception as e:
            eng.status.text = str(e)[:120]
            eng.log("record.error", error=repr(e))
            self.report({'WARNING'}, str(e)[:200])
        _redraw_panels()
        return {'FINISHED'}


def apply_storage_choice(path, start_after):
    """Save the chosen storage folder and optionally start recording (D29)."""
    eng = engine()
    root = storage.validate_root(path, allow_system=True)
    p = prefs()
    p.storage_folder = root
    eng.log("storage.chosen", path=root, system_drive=storage.is_system_drive(root))
    if start_after:
        eng.start()
    _redraw_panels()


class TIMELAPSE_OT_choose_storage(bpy.types.Operator):
    bl_idname = "timelapse.choose_storage"
    bl_label = "Use this folder for timelapse data"
    bl_description = "Choose the folder where timelapse session data is stored"
    bl_options = set()
    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})
    start_after: BoolProperty(default=False, options={'HIDDEN'})

    def invoke(self, context, event):
        p = prefs()
        current = p.storage_folder if p and p.storage_folder else storage.suggested_folder()
        self.directory = storage.picker_start(current) + os.sep
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        path = storage.resolve_choice(bpy.path.abspath(self.directory))
        try:
            if storage.is_system_drive(path):
                bpy.ops.timelapse.confirm_storage('INVOKE_DEFAULT', path=path, start_after=self.start_after)
            else:
                apply_storage_choice(path, self.start_after)
        except Exception as e:
            engine().notify(str(e)[:120], seconds=30)
            self.report({'WARNING'}, str(e)[:200])
            return {'CANCELLED'}
        return {'FINISHED'}


class TIMELAPSE_OT_confirm_storage(bpy.types.Operator):
    bl_idname = "timelapse.confirm_storage"
    bl_label = "Use the system drive?"
    bl_description = "Confirm storing timelapse data on the system drive"
    bl_options = {'INTERNAL'}
    path: StringProperty()
    start_after: BoolProperty(default=False)

    def invoke(self, context, event):
        drive = storage.system_drive().rstrip("\\")
        message = (f"{self.path} is on the system drive ({drive}). Timelapse data can take several GB. "
                   f"Recording pauses when less than 5 GB is free.")
        try:
            return context.window_manager.invoke_confirm(self, event, title=self.bl_label, message=message,
                                                         confirm_text="Use this folder", icon='WARNING')
        except TypeError:                                   # older signature without title/message
            return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        try:
            apply_storage_choice(self.path, self.start_after)
        except Exception as e:
            engine().notify(str(e)[:120], seconds=30)
            self.report({'WARNING'}, str(e)[:200])
            return {'CANCELLED'}
        return {'FINISHED'}


class TIMELAPSE_OT_toggle_pref(bpy.types.Operator):
    bl_idname = "timelapse.toggle_pref"
    bl_label = "Toggle"
    bl_options = set()
    name: StringProperty()

    @classmethod
    def description(cls, context, props):
        return {"record_undo": "When off, undone actions vanish from the video; redo brings them back",
                "record_full_window": "Record the whole Blender window instead of the 3D viewport"}.get(props.name, "")

    def execute(self, context):
        p = prefs()
        if p and self.name in {"record_undo", "record_full_window"}:
            setattr(p, self.name, not getattr(p, self.name))
            engine().log("setting", name=self.name, value=getattr(p, self.name))
        _redraw_panels()
        return {'FINISHED'}


class TIMELAPSE_OT_export(bpy.types.Operator, ExportHelper):
    bl_idname = "timelapse.export"
    bl_label = "Export video"
    bl_description = "Export the full-length timelapse as an mp4 (asks where to save)"
    bl_options = set()
    filename_ext = ".mp4"
    filter_glob: StringProperty(default="*.mp4", options={'HIDDEN'})

    def invoke(self, context, event):
        eng = engine()
        job = eng.export_job
        if job is not None and job.state == "running":
            job.cancel()
            eng.notify("Export cancelled")
            return {'CANCELLED'}
        try:
            eng._ensure_fs()
            default_dir = os.path.join(eng.root, "Exports")
            eng.fs.makedirs(default_dir)
        except Exception as e:
            self.report({'WARNING'}, f"No default export folder: {e}")
            default_dir = ""
        name = bpy.path.display_name_from_filepath(bpy.data.filepath) or "untitled"
        self.filepath = os.path.join(default_dir, f"{name}-timelapse.mp4")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        eng = engine()
        target = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".mp4")
        try:
            start_export(eng, target)
        except Exception as e:
            eng.notify(f"Export failed: {e}"[:120], seconds=30)
            eng.log("export.error", error=repr(e))
            self.report({'WARNING'}, str(e)[:200])
            return {'CANCELLED'}
        return {'FINISHED'}


def start_export(eng, target):
    eng._ensure_fs()
    target_dir = os.path.dirname(target)
    if storage.is_system_drive(target):
        eng.log("export.system_drive_warning", target=target)
    eng.fs.allow(target_dir)                      # the user chose this folder
    eng.fs.makedirs(target_dir)                   # a folder typed into the file browser may not exist yet
    if eng.worker is None:
        key = eng.current_key()
        if not key or not os.path.exists(eng.session_dir(key)):
            raise RuntimeError("No timelapse recorded for this file yet")
        eng._open_worker(key)
    ids, index = eng.worker.call(lambda s: s.snapshot(), timeout=30)
    from .core.export import find_ffmpeg, estimate_export_bytes
    need_target, need_tmp = estimate_export_bytes(len(ids), eng.worker.call(lambda s: s.size) or (1920, 1080),
                                                  uses_ffmpeg=bool(find_ffmpeg(bpy.path.abspath(prefs().ffmpeg_path))))
    if storage.free_bytes(target_dir) < need_target:
        raise RuntimeError(f"Not enough free space in {target_dir} (needs ~{need_target // 2**20} MB)")
    if need_tmp and storage.free_bytes(eng.root) < need_tmp:
        raise RuntimeError(f"Not enough free space for the export's temporary images (~{need_tmp // 2**20} MB)")
    if not ids:
        raise RuntimeError("Nothing recorded yet")
    p = prefs()
    stored = eng.worker.call(lambda s: s.size)
    # D33: quality, codec and resolution apply at export time. The video is never larger than
    # what was recorded; a smaller resolution downscales while exporting.
    from .core.imaging import Resizer, output_size
    from .core.settings import SessionSettings, TIERS
    sess_settings = SessionSettings(resolution=p.resolution, quality=p.quality, codec=p.codec).validate()
    size = stored
    if max(stored) > TIERS[p.resolution]:
        size = output_size(stored[0], stored[1], TIERS[p.resolution])
    reader = open_reader(eng.session_dir(), index)

    def frames():
        rz = Resizer()
        try:
            for fid in ids:
                img = reader.decode(fid)
                yield img if (img.shape[1], img.shape[0]) == size else rz.resize(img, size[0], size[1])
        finally:
            reader.close()
    es = ExportSettings(playback_fps=p.playback_fps, hold_last_frame_s=p.hold_last_frame_s,
                        ffmpeg_path=bpy.path.abspath(p.ffmpeg_path) if p.ffmpeg_path else "",
                        use_gpu_encoder=p.use_gpu_encoder)
    eng.fs.makedirs(eng.tmp_dir())
    total = len(ids) + int(round(es.playback_fps * es.hold_last_frame_s))
    eng.export_job = ExportJob(eng.fs, frames(), total, size, target, es, sess_settings, eng.tmp_dir(),
                               blender_bin=bpy.app.binary_path, log=eng.log).start()
    eng.log("export.start", frames=len(ids), target=target)
    if not bpy.app.timers.is_registered(_poll_export):
        bpy.app.timers.register(_poll_export, first_interval=0.5, persistent=True)   # survives file loads


def _poll_export():
    eng = engine()
    job = eng.export_job
    if job is None:
        return None
    if job.state in ("pending", "running"):
        eng._update_status()
        _redraw_panels()
        return 0.5
    if job.state == "ok":
        eng.notify(f"Saved: {os.path.basename(job.target)}")
    elif job.state == "cancelled":
        eng.notify("Export cancelled")
    else:
        eng.notify(f"Export failed: {job.error}"[:120], seconds=30)
    eng.log("export.end", state=job.state, encoder=job.encoder, error=job.error)
    eng.export_job = None
    _redraw_panels()
    return None


class TIMELAPSE_OT_delete_session(bpy.types.Operator):
    bl_idname = "timelapse.delete_session"
    bl_label = "Delete session data for this file"
    bl_description = "Permanently delete the recorded timelapse frames of the current .blend file"
    bl_options = set()

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        eng = engine()
        key = eng.session_key or eng.current_key()
        if not key:
            self.report({'INFO'}, "No session for this file")
            return {'CANCELLED'}
        eng.shutdown()
        eng._ensure_fs()
        d = eng.session_dir(key)
        eng.fs.rmtree(d)
        eng.status.live_frames = 0
        eng.status.text = "Session data deleted"
        eng.log("session.deleted", key=key)
        return {'FINISHED'}


# ----------------------------------------------------------------------------------------------
class TIMELAPSE_PT_panel(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Timelapse"
    bl_label = "Timelapse"

    def draw(self, context):
        eng, p = engine(), prefs()
        col = self.layout.column(align=False)
        rec = eng.recording
        col.operator(TIMELAPSE_OT_toggle_record.bl_idname, text="Pause" if rec else "Record",
                     icon='PAUSE' if rec else 'REC', depress=rec)
        for name, text in (("record_undo", "Record undo actions"),
                           ("record_full_window", "Record entire Blender interface")):
            on = bool(p and getattr(p, name))
            op = col.operator(TIMELAPSE_OT_toggle_pref.bl_idname, text=text,
                              icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT', emboss=False)
            op.name = name
        job = eng.export_job
        running = job is not None and job.state == "running"
        col.operator(TIMELAPSE_OT_export.bl_idname, text="Cancel export" if running else "Export video",
                     icon='CANCEL' if running else 'RENDER_ANIMATION')
        col.label(text=eng.status_text())


CLASSES = (TIMELAPSE_AP_prefs, TIMELAPSE_OT_toggle_record, TIMELAPSE_OT_choose_storage, TIMELAPSE_OT_confirm_storage,
           TIMELAPSE_OT_toggle_pref, TIMELAPSE_OT_export,
           TIMELAPSE_OT_delete_session, TIMELAPSE_PT_panel)
