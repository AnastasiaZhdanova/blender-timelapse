"""Worker: two threads in a pipeline, so preparing one frame overlaps storing the previous one
(numpy and zlib release the GIL). Main thread only enqueues messages (never blocks).

    main --q1--> prepare thread (crop, BGRA->RGB, resize) --q2--> store thread (owns the Session:
                                                                   undo tracker, timeline, encode)
Messages (tuples, first item is the type), order is preserved end to end:
  ("settle", payload)   payload = dict(pixels=BGRA ndarray or None, crop=(x, y, w, h) or None,
                                       stack=(addrs, active) or None, reuse_stack=bool,
                                       undo=n|None, redo=n|None, record_undo=bool,
                                       kind_hint="action"|"view"|"baseline")
  ("call", fn, done_event, box)  run fn(session) in the store thread
  ("stop",)
Back-pressure: at most MAX_FRAMES_IN_FLIGHT frames are queued; view-motion samples are dropped
first (only while fewer than MAX_MOTION_IN_FLIGHT are in flight), so action frames are kept.
Dropped frames still carry their undo-stack information, so the timeline stays correct.
"""
import queue
import threading
import traceback

from .imaging import Resizer, letterbox, output_size
from .undo_track import UndoTracker

MAX_FRAMES_IN_FLIGHT = 4
MAX_MOTION_IN_FLIGHT = 2
BGRA_TO_RGB = [2, 1, 0]


class Worker:
    def __init__(self, session, status, log, long_edge):
        self.session = session
        self.status = status
        self.log = log
        self.long_edge = long_edge
        self.q = queue.Queue(maxsize=256)
        self.q2 = queue.Queue(maxsize=256)
        self.tracker = UndoTracker()
        self.resizer = Resizer()
        self._frames_in_flight = 0
        self._lock = threading.Lock()
        self._size = session.size            # output size, fixed by the first frame
        self.prep_thread = threading.Thread(target=self._prep_run, name="timelapse-prepare", daemon=True)
        self.thread = threading.Thread(target=self._run, name="timelapse-worker", daemon=True)
        self.failures = 0
        self.stopped = False
        self.last_error = ""
        self.storage_error = ""

    def healthy(self):
        """False when a thread died or storing failed repeatedly; the engine then pauses."""
        if self.stopped:
            return True
        alive = self.thread.is_alive() and self.prep_thread.is_alive()
        return alive and self.failures < 3

    def start(self):
        self.prep_thread.start()
        self.thread.start()
        return self

    # ---- main-thread API (never blocks) ------------------------------------------------------
    def submit_settle(self, payload):
        motion = bool(payload.get("reuse_stack"))
        with self._lock:
            if payload.get("pixels") is not None:
                limit = MAX_MOTION_IN_FLIGHT if motion else MAX_FRAMES_IN_FLIGHT
                if self._frames_in_flight >= limit:
                    payload["pixels"] = None
                    self.status.dropped += 1
                else:
                    self._frames_in_flight += 1
        if motion and payload.get("pixels") is None:
            return                                   # a dropped motion sample carries nothing else
        try:
            self.q.put_nowait(("settle", payload))
        except queue.Full:
            self.status.dropped += 1
            if payload.get("pixels") is not None:
                with self._lock:
                    self._frames_in_flight -= 1

    def call(self, fn, timeout=5.0):
        """Run fn(session) in the store thread and wait for the result (outside hot paths)."""
        done, box = threading.Event(), {}
        self.q.put(("call", fn, done, box), timeout=timeout)
        if not done.wait(timeout):
            raise TimeoutError("worker did not answer")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box.get("result")

    def stop(self, timeout=5.0):
        if self.stopped:
            return True
        self.stopped = True
        try:
            self.q.put(("stop",), timeout=1.0)
        except queue.Full:
            pass
        self.prep_thread.join(timeout)
        self.thread.join(timeout)
        return not (self.thread.is_alive() or self.prep_thread.is_alive())

    # ---- prepare thread ----------------------------------------------------------------------
    def _prep_run(self):
        while True:
            msg = self.q.get()
            if msg[0] == "settle" and msg[1].get("pixels") is not None:
                p = msg[1]
                try:
                    p["image"] = self._prepare(p.pop("pixels"), p.get("crop"))
                except Exception:
                    p["image"] = None
                    self.status.errors += 1
                    self.log("prepare.error", trace=traceback.format_exc()[-1200:])
                p["had_pixels"] = True
            self.q2.put(msg)
            if msg[0] == "stop":
                return

    def _prepare(self, bgra, crop):
        """BGRA (top-down) -> cropped RGB letterboxed to the session's fixed size."""
        if crop is not None:
            x, y, w, h = crop
            bgra = bgra[y:y + h, x:x + w]
        if self._size is None:
            self._size = output_size(bgra.shape[1], bgra.shape[0], self.long_edge)
        ow, oh = self._size
        return letterbox(bgra, ow, oh, self.resizer, channels=BGRA_TO_RGB)

    # ---- store thread --------------------------------------------------------------------------
    def _run(self):
        try:
            while True:
                msg = self.q2.get()
                if msg[0] == "stop":
                    break
                if msg[0] == "call":
                    _, fn, done, box = msg
                    try:
                        box["result"] = fn(self.session)
                    except Exception as e:
                        box["error"] = f"{type(e).__name__}: {e}"
                    finally:
                        done.set()
                    continue
                p = msg[1]
                try:
                    self._settle(p)
                    self.failures = 0
                except Exception as e:
                    self.failures += 1
                    self.status.errors += 1
                    self.last_error = f"{type(e).__name__}: {e}"[:200]
                    if isinstance(e, OSError):
                        self.storage_error = self.last_error    # disk full, drive removed, ...
                    self.log("worker.error", trace=traceback.format_exc()[-1500:])
                finally:
                    if p.get("had_pixels"):
                        with self._lock:
                            self._frames_in_flight -= 1
        finally:
            try:
                self.session.close()
            except Exception:
                self.log("worker.close_error", trace=traceback.format_exc()[-800:])

    def _settle(self, p):
        s = self.session
        record_undo = p["record_undo"]
        kind = p.get("kind_hint", "action")
        step = None
        cu, cr = p.get("undo"), p.get("redo")          # None = unknown (baseline, resume)
        nu, nr = cu or 0, cr or 0
        undo_like = "undo" if nu >= nr else "redo"
        if p.get("reuse_stack"):
            step = self.tracker.active_id()          # navigation sample: same undo state as before
        elif p.get("stack") is not None:
            addrs, active = p["stack"]
            prev_ids = set(self.tracker.ids)
            upd = self.tracker.update(addrs, active, cu, cr)
            s.apply_stack(self.tracker, upd.removed, record_undo)
            step = self.tracker.active_id()
            if kind == "action" and (nu or nr):
                # a step we have never seen means a new action happened after the undo/redo
                if step is None or step in prev_ids:
                    kind = undo_like
        elif kind == "action" and (nu or nr):
            kind = undo_like
        self.status.live_frames = s.timeline.live_count
        img = p.get("image")
        if img is None:
            return
        if kind in ("undo", "redo") and not record_undo:
            return                                   # OFF: undo/redo leave no frame
        fid = s.add_frame(img, kind, step, record_undo)
        if fid is not None:
            self.status.live_frames = s.timeline.live_count
