"""Engine: Blender callbacks -> settle -> capture -> worker. Main thread only.

Triggers (decision D1): depsgraph_update_post / undo_post / redo_post only mark activity and arm
a one-shot timer. When `settle_ms` of quiet has passed and no modal operator (stroke, transform,
navigation) is running, one frame is captured. The view poll (D2) is the only periodic task while
recording; it reads a few floats.
Capture (D3): GDI copy of the Blender window; viewport mode crops to the 3D view's free rectangle.
Undo (D4): the undo stack is read at every settle and sent with the frame to the worker.
"""
import collections
import os
import time

import bpy

from ..core import storage
from ..core.log import Log
from ..core.session import Session, session_key_for_path, unsaved_key
from ..core.settings import SessionSettings, Status
from ..core.settle import Settle
from ..core.worker import Worker
from . import capture_win, undo_reader
from .resources import Guard

LONG_MODAL_S = 10.0      # modal operators running longer than this are treated as background tools
VIEW_STABLE_S = 0.3      # view unchanged this long -> leave motion sampling
PAUSE_FREE_BYTES = 512 * 1024 ** 2      # stop recording below this much free space
WARN_FREE_BYTES = 2 * 1024 ** 3         # status warning below this
SYSTEM_PAUSE_FREE_BYTES = 5 * 1024 ** 3     # on the system drive: keep room for Windows (D29)
SYSTEM_WARN_FREE_BYTES = 10 * 1024 ** 3
NAV_OPS = {"VIEW3D_OT_rotate", "VIEW3D_OT_zoom", "VIEW3D_OT_move", "VIEW3D_OT_dolly", "VIEW3D_OT_walk",
           "VIEW3D_OT_fly", "VIEW3D_OT_view_roll", "VIEW3D_OT_zoom_border", "VIEW3D_OT_ndof_orbit",
           "VIEW3D_OT_ndof_orbit_zoom", "VIEW3D_OT_ndof_pan", "VIEW3D_OT_ndof_all"}


class Engine:
    def __init__(self, prefs_getter):
        self.prefs = prefs_getter            # returns the AddonPreferences (or None)
        self.log = Log()
        self.status = Status()
        self.guard = Guard(self.log, self._feature_disabled)
        self.settle = None
        self.worker = None
        self.session_key = None
        self.fs = None
        self.root = None
        self.recording = False
        self.timer_armed = False
        self.view_sig = None
        self.view_changed = False
        self.activity_kind = None            # "action" | "view"
        self.undo_ok = True
        self._grabber = None
        self._grab_key = None
        self._modal_seen = {}
        self._target_area_ptr = None
        self.export_job = None
        # wrapped callbacks (stable objects so they can be removed again)
        self.cb_depsgraph = self.guard.wrap("depsgraph", self._on_depsgraph)
        self.cb_undo = self.guard.wrap("undo", self._on_undo)
        self.cb_redo = self.guard.wrap("redo", self._on_redo)
        self.cb_settle = self.guard.wrap("settle", self._settle_tick)
        self.cb_view = self.guard.wrap("view", self._view_tick)
        self.cb_diag = self.guard.wrap("diag", self._diag_tick)
        self._cap_ms = collections.deque(maxlen=200)   # main-thread capture cost, ms

    # ------------------------------------------------------------------------------------------
    # storage / session
    # ------------------------------------------------------------------------------------------
    def _root(self):
        """The folder the user chose (decision D29). Never a silent default: Record asks first.
        A folder on the system drive is allowed because the user chose it (with a warning)."""
        p = self.prefs()
        root = p.storage_folder if p else ""
        if not root:
            raise storage.StorageError("Choose a storage folder first (press Record)")
        return storage.validate_root(bpy.path.abspath(root), allow_system=True)

    def on_system_drive(self):
        return bool(self.root) and storage.is_system_drive(self.root)

    def tmp_dir(self):
        return os.path.join(self.root, "tmp")

    def _ensure_fs(self):
        root = self._root()
        if root != self.root or self.fs is None:
            self.root = root
            self.fs = storage.SafeFS([root], log=None)
            self.fs.makedirs(root)
            self.log.attach(self.fs, os.path.join(root, "logs"))
        return self.fs

    def current_key(self):
        fp = bpy.data.filepath
        return session_key_for_path(fp) if fp else None

    def _session_settings(self):
        p = self.prefs()
        return SessionSettings(resolution=p.resolution, quality=p.quality, codec=p.codec,
                               full_window=p.record_full_window).validate() if p else SessionSettings()

    def _open_worker(self, key):
        fs = self._ensure_fs()
        sess = Session(fs, self.root, key, self._session_settings(), bpy.data.filepath).open()
        self.worker = Worker(sess, self.status, self.log, sess.settings.long_edge).start()
        self.session_key = key
        self.status.live_frames = sess.timeline.live_count

    def _close_worker(self):
        if self.worker is not None:
            ok = self.worker.stop(timeout=5.0)
            if not ok:
                self.log("worker.stop_timeout")
            self.worker = None

    def session_dir(self, key=None):
        return os.path.join(self.root, "sessions", key or self.session_key) if self.root else None

    # ------------------------------------------------------------------------------------------
    # recording control (called from operators and file handlers)
    # ------------------------------------------------------------------------------------------
    def start(self):
        if self.recording:
            return
        if not capture_win.AVAILABLE:
            raise RuntimeError("Recording is only supported on Windows in this version")
        if bpy.app.background:
            raise RuntimeError("Recording needs the Blender UI")
        key = self.current_key()
        if self.worker is not None and not self.worker.healthy():
            self.log("worker.restart", error=self.worker.storage_error or self.worker.last_error)
            self._close_worker()                    # start over after a storage problem
        if self.worker is None or (key and key != self.session_key):
            self._close_worker()
            self._open_worker(key or unsaved_key())
        p = self.prefs()
        self.settle = Settle((p.settle_ms if p else 300) / 1000.0)
        self.alert = ""
        self._space_checked = -1e9                  # check free space on the first capture
        self.recording = True
        self.undo_ok = undo_reader.available()
        self.worker.call(lambda s: s.set_meta(recording=True))
        if not bpy.app.timers.is_registered(self.cb_view):
            bpy.app.timers.register(self.cb_view, first_interval=0.25)
        if p and p.diagnostics and not bpy.app.timers.is_registered(self.cb_diag):
            bpy.app.timers.register(self.cb_diag, first_interval=10.0)
        self.view_sig = None
        self._capture(kind="baseline", undo=0, redo=0, counts_known=False)
        self._update_status()
        if self.on_system_drive():
            self.notify(f"Recording to the system drive ({storage.system_drive().rstrip(chr(92))})")
        self.log("recording.start", key=self.session_key, system_drive=self.on_system_drive())

    def pause(self, persist=True):
        if not self.recording:
            return
        self.recording = False
        for t in (self.cb_view, self.cb_settle, self.cb_diag):
            if bpy.app.timers.is_registered(t):
                bpy.app.timers.unregister(t)
        self.timer_armed = False
        if persist and self.worker is not None:
            try:
                self.worker.call(lambda s: s.set_meta(recording=False))
            except Exception as e:
                self.log("pause.meta_error", error=repr(e))
        self._update_status()
        self.log("recording.pause")

    def shutdown(self, keep_recording_flag=False):
        """Stop everything for the current file. keep_recording_flag=True on quit/file load so the
        session resumes when the file is opened again."""
        self.pause(persist=not keep_recording_flag)
        self._close_worker()
        self._release_grabber()
        self._last_hwnd = None
        self.session_key = None

    def resume_if_needed(self):
        """After a file load: resume automatically if that file's session was recording."""
        key = self.current_key()
        if not key or bpy.app.background:
            return
        try:
            self._ensure_fs()
        except storage.StorageError as e:
            self.status.text = str(e)
            return
        meta = os.path.join(self.root, "sessions", key, "meta.json")
        if os.path.exists(meta):
            import json
            with open(meta, "r", encoding="utf-8") as f:
                rec = json.load(f).get("recording")
            if rec:
                self.start()

    def rekey_after_save(self):
        """An unsaved session becomes the file's session on first save (keyed by path)."""
        if self.session_key is None or not self.session_key.startswith("u-") or not bpy.data.filepath:
            return
        new_key = self.current_key()
        was_recording = self.recording
        old_dir = self.session_dir()
        self.shutdown(keep_recording_flag=True)
        new_dir = os.path.join(self.root, "sessions", new_key)
        if not os.path.exists(new_dir):
            self.fs.replace(old_dir, new_dir)
            self.log("session.rekey", old=os.path.basename(old_dir), new=new_key)
        else:
            self.log("session.rekey_skipped", reason="target exists")
        if was_recording:
            self.start()

    # ------------------------------------------------------------------------------------------
    # callbacks
    # ------------------------------------------------------------------------------------------
    def _on_depsgraph(self, scene, depsgraph):
        if self.recording:
            self.activity_kind = "action"
            self.settle.activity(time.perf_counter())
            self._arm()

    def _on_undo(self, *args):
        if self.recording:
            self.activity_kind = "action"
            self.settle.undo(time.perf_counter())
            self._arm()

    def _on_redo(self, *args):
        if self.recording:
            self.activity_kind = "action"
            self.settle.redo(time.perf_counter())
            self._arm()

    def _arm(self):
        if not self.timer_armed:
            self.timer_armed = True
            bpy.app.timers.register(self.cb_settle, first_interval=self.settle.settle_s)

    def _busy(self):
        """True while a short-lived modal operator runs (stroke, transform, navigation)."""
        now = time.perf_counter()
        seen = {}
        busy = False
        for win in bpy.context.window_manager.windows:
            for op in win.modal_operators:
                k = op.as_pointer()
                first = self._modal_seen.get(k, now)
                seen[k] = first
                if now - first < LONG_MODAL_S:
                    busy = True
        self._modal_seen = seen
        return busy

    def _settle_tick(self):
        if not self.recording:
            self.timer_armed = False
            return None
        act, delay = self.settle.tick(time.perf_counter(), self._busy())
        if act is None:
            if delay is None:
                self.timer_armed = False
            return delay
        self.timer_armed = False
        kind = "action" if self.activity_kind == "action" else "view"
        self.activity_kind = None
        self._capture(kind=kind, undo=act["undo"], redo=act["redo"])
        return None

    def _view_tick(self):
        if not self.recording:
            return None
        t = self._target()
        if t is None:
            return 0.25
        r = t[1].spaces.active.region_3d
        sig = (tuple(round(x, 5) for row in r.view_matrix for x in row), round(r.view_distance, 5),
               r.is_perspective)
        now = time.perf_counter()
        p = self.prefs()
        hz = p.view_sample_hz if p else 15
        if self.view_sig is not None and sig != self.view_sig:
            self._view_changed_at = now
            if self.activity_kind is None:
                self.activity_kind = "view"
            self.settle.activity(now)          # the settled end view is captured by settle
            self._arm()
            # Phase 2 view motion: sample while only navigation runs (never during strokes/transforms)
            if hz > 0 and now - self._last_motion >= 0.9 / hz and self._only_navigation():
                self._last_motion = now
                self._capture(kind="view", undo=0, redo=0, motion=True)
        self.view_sig = sig
        sampling = hz > 0 and now - self._view_changed_at < VIEW_STABLE_S
        return (1.0 / hz) if sampling else 0.25

    _view_changed_at = -1e9
    _last_motion = -1e9

    def _only_navigation(self):
        """True if no modal operator other than view navigation (or long-running ones) is active."""
        now = time.perf_counter()
        for win in bpy.context.window_manager.windows:
            for op in win.modal_operators:
                if op.bl_idname in NAV_OPS:
                    continue
                if now - self._modal_seen.get(op.as_pointer(), now) < LONG_MODAL_S:
                    return False
        return True

    # ------------------------------------------------------------------------------------------
    # capture
    # ------------------------------------------------------------------------------------------
    def _target(self):
        """(window, area, region) of the 3D view under the cursor, else the largest one."""
        best, best_size, under = None, -1, None
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type != 'VIEW_3D':
                    continue
                reg = next((r for r in area.regions if r.type == 'WINDOW'), None)
                if reg is None:
                    continue
                if area.width * area.height > best_size:
                    best, best_size = (win, area, reg), area.width * area.height
                if self._cursor and win.as_pointer() == self._cursor[0]:
                    cx, cy = self._cursor[1]
                    if area.x <= cx < area.x + area.width and area.y <= cy < area.y + area.height:
                        under = (win, area, reg)
        return under or best

    _cursor = None

    def _hwnd_for(self, win):
        cands = [(h, w, hh) for h, w, hh in capture_win.process_windows() if (w, hh) == (win.width, win.height)]
        return cands[0][0] if cands else None

    def _free_rect(self, win, area, reg):
        """3D view WINDOW region minus overlapping header/toolbar/sidebar/asset shelf.
        Returns (x, y, w, h) in client coordinates (origin top-left)."""
        x0, y0, x1, y1 = reg.x, reg.y, reg.x + reg.width, reg.y + reg.height
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for r in area.regions:
            if r.type == 'WINDOW' or r.width <= 1 or r.height <= 1:
                continue
            rx0, ry0, rx1, ry1 = r.x, r.y, r.x + r.width, r.y + r.height
            if rx1 <= x0 or rx0 >= x1 or ry1 <= y0 or ry0 >= y1:
                continue
            if r.width >= 0.6 * (x1 - x0):          # horizontal strip
                if (ry0 + ry1) / 2 > cy:
                    y1 = min(y1, ry0)
                else:
                    y0 = max(y0, ry1)
            else:                                    # vertical strip
                if (rx0 + rx1) / 2 < cx:
                    x0 = max(x0, rx1)
                else:
                    x1 = min(x1, rx0)
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        return x0, win.height - (y0 + h), w, h

    def _release_grabber(self):
        if self._grabber is not None:
            self._grabber.close()
            self._grabber = None
            self._grab_key = None

    def _grab(self, hwnd, x, y, w, h):
        key = (hwnd, w, h)
        if self._grab_key != key:
            self._release_grabber()
            self._grabber = capture_win.Grabber(hwnd, w, h)
            self._grab_key = key
        if not self._grabber.grab(x, y):
            return None
        return self._grabber.arr.copy()

    def _capture(self, kind, undo, redo, counts_known=True, motion=False):
        """motion=True: a view-motion sample. No undo-stack read (same undo state as the last
        settle) and the previous target window is reused, so it costs only the grab + copy."""
        if self.worker is None:
            return
        if not self._can_record():
            return
        t_cap = time.perf_counter()
        p = self.prefs()
        record_undo = p.record_undo if p else True
        full = p.record_full_window if p else False
        stack = None
        if self.undo_ok and not motion:
            try:
                addrs, active, _ = undo_reader.read(self.tmp_dir(), self.fs)
                stack = (addrs, active)
            except Exception as e:
                self.undo_ok = False
                self.log("undo_reader.failed", error=repr(e))
        pixels = None
        try:
            if not motion or self._last_hwnd is None:
                # remember where the cursor is (window, client->blender coords) for target selection
                self._cursor = None
                for h, cw, ch in capture_win.process_windows():
                    pos = capture_win.cursor_in_client(h)
                    if pos and 0 <= pos[0] < cw and 0 <= pos[1] < ch:
                        for win in bpy.context.window_manager.windows:
                            if (win.width, win.height) == (cw, ch):
                                self._cursor = (win.as_pointer(), (pos[0], ch - pos[1]))
            t = self._target()
            if t is not None:
                win, area, reg = t
                if motion and self._last_hwnd is not None and self._last_hwnd[0] == win.as_pointer() \
                        and capture_win.user32.IsWindow(self._last_hwnd[1]):
                    hwnd = self._last_hwnd[1]
                else:
                    hwnd = self._hwnd_for(win)
                    self._last_hwnd = (win.as_pointer(), hwnd) if hwnd else None
                if hwnd and not capture_win.is_minimized(hwnd):
                    if full:
                        rect = (0, 0, win.width, win.height)
                    else:
                        rect = self._free_rect(win, area, reg)
                    if rect[2] >= 16 and rect[3] >= 16:
                        pixels = self._grab(hwnd, *rect)
                else:
                    self.status.extra["skipped_minimized"] = self.status.extra.get("skipped_minimized", 0) + 1
        except Exception as e:
            self.log("capture.error", error=repr(e))
            self._release_grabber()
        self._cap_ms.append((time.perf_counter() - t_cap) * 1000)
        self.worker.submit_settle({"pixels": pixels, "crop": None, "stack": stack, "reuse_stack": motion,
                                   "undo": undo if counts_known else None,
                                   "redo": redo if counts_known else None,
                                   "record_undo": record_undo, "kind_hint": kind})
        self._update_status()

    _last_hwnd = None

    def _diag_tick(self):
        """Diagnostics preference only: one log line every 10 s while recording. No pixels."""
        if not self.recording:
            return None
        from . import diag
        ms = sorted(self._cap_ms) or [0.0]
        ours = sum(1 for n in ("depsgraph_update_post", "undo_post", "redo_post")
                   for f in getattr(bpy.app.handlers, n) if getattr(f, "__name__", "").startswith("timelapse_"))
        w = self.worker
        self.log("diag", frames=self.status.live_frames, dropped=self.status.dropped, errors=self.status.errors,
                 queue=(w.q.qsize() + w.q2.qsize()) if w else None,
                 capture_ms_p50=round(ms[len(ms) // 2], 2), capture_ms_p95=round(ms[int(len(ms) * .95)], 2),
                 handlers=ours, **diag.process_stats())
        return 10.0

    def _can_record(self):
        """Stops recording (with a clear status) before the drive fills up or when storing keeps
        failing (disk full, drive removed). Free space is checked at most every 10 s."""
        if not self.worker.healthy():
            err = self.worker.storage_error or self.worker.last_error or "worker stopped"
            self._alert(f"Recording paused: storage problem ({err[:60]})")
            return False
        now = time.monotonic()
        if now - self._space_checked > 10.0:
            self._space_checked = now
            try:
                self._free = storage.free_bytes(self.root)
            except OSError as e:
                self._alert(f"Recording paused: storage folder unavailable ({e.__class__.__name__})")
                return False
        limit = SYSTEM_PAUSE_FREE_BYTES if self.on_system_drive() else PAUSE_FREE_BYTES
        if self._free < limit:
            self._alert("Storage full: recording paused" if limit == PAUSE_FREE_BYTES
                        else "System drive almost full: recording paused")
            return False
        return True

    _space_checked = -1e9
    _free = 1 << 62

    def _alert(self, text):
        self.log("alert", text=text)
        try:
            self.pause()
        finally:
            self.alert = text
            self.status.text = text

    alert = ""

    # ------------------------------------------------------------------------------------------
    def _feature_disabled(self, feature):
        self.status.text = f"Paused after repeated errors ({feature})"
        try:
            self.pause()
        except Exception:
            pass

    def _update_status(self):
        n = self.status.live_frames
        if self.export_job is not None and self.export_job.state == "running":
            pct = int(100 * self.export_job.done / max(1, self.export_job.total))
            self.status.text = f"Exporting {pct} %"
            return
        if self.alert and not self.recording:
            self.status.text = self.alert          # sticky until the next Record
            return
        if self._notice and time.monotonic() < self._notice[1]:
            self.status.text = self._notice[0]     # e.g. "Saved: name.mp4", shown for a few seconds
            return
        p = self.prefs()
        if not self.recording and p is not None and not p.storage_folder:
            self.status.text = "Press Record to choose a storage folder"
            return
        base = "Recording" if self.recording else "Paused"
        extra = "" if self.undo_ok or not self.recording else " · undo removal off"
        self.status.text = f"{base} · {n:,} frames{extra}"
        now = time.monotonic()
        if self.root and now - self._free_checked > 30.0:
            self._free_checked = now
            try:
                warn = SYSTEM_WARN_FREE_BYTES if self.on_system_drive() else WARN_FREE_BYTES
                self._low_space = storage.free_bytes(self.root) < warn
            except OSError:
                self._low_space = False
        if self._low_space:
            self.status.text = f"Storage almost full · {n:,} frames"

    _free_checked = -1e9
    _low_space = False
    _notice = None

    def notify(self, text, seconds=6.0):
        """Show a message in the status line for a few seconds (export results)."""
        self._notice = (text, time.monotonic() + seconds)
        self.status.text = text

    def status_text(self):
        if self.export_job is None or self.export_job.state != "running":
            self._update_status()
        return self.status.text
