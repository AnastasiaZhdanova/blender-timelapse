"""Worker thread: owns the Session. Main thread only enqueues messages (never blocks).

Messages (tuples, first item is the type):
  ("settle", payload)   payload = dict(pixels=BGRA ndarray or None, crop=(x, y, w, h) or None,
                                       stack=(addrs, active) or None, undo=n, redo=n,
                                       record_undo=bool, kind_hint="action"|"view"|"baseline")
  ("call", fn, done_event, box)  run fn(session) in the worker (snapshot for export, meta updates)
  ("stop",)
Frame payloads are limited (MAX_FRAMES_IN_FLIGHT); extra ones are dropped and counted, but their
undo-stack information is still applied so the timeline stays correct.
"""
import queue
import threading
import traceback

import numpy as np

from .imaging import Resizer, letterbox, output_size
from .undo_track import UndoTracker

MAX_FRAMES_IN_FLIGHT = 3


class Worker:
    def __init__(self, session, status, log, long_edge):
        self.session = session
        self.status = status
        self.log = log
        self.long_edge = long_edge
        self.q = queue.Queue(maxsize=256)
        self.tracker = UndoTracker()
        self.resizer = Resizer()
        self._frames_in_flight = 0
        self._lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, name="timelapse-worker", daemon=True)
        self.failures = 0
        self.stopped = False

    def start(self):
        self.thread.start()
        return self

    # ---- main-thread API (never blocks) ------------------------------------------------------
    def submit_settle(self, payload):
        with self._lock:
            if payload.get("pixels") is not None:
                if self._frames_in_flight >= MAX_FRAMES_IN_FLIGHT:
                    payload["pixels"] = None
                    self.status.dropped += 1
                else:
                    self._frames_in_flight += 1
        try:
            self.q.put_nowait(("settle", payload))
        except queue.Full:
            self.status.dropped += 1
            if payload.get("pixels") is not None:
                with self._lock:
                    self._frames_in_flight -= 1

    def call(self, fn, timeout=5.0):
        """Run fn(session) in the worker and wait for the result (used outside hot paths)."""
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
        self.thread.join(timeout)
        return not self.thread.is_alive()

    # ---- worker thread -------------------------------------------------------------------------
    def _run(self):
        try:
            while True:
                msg = self.q.get()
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
                try:
                    self._settle(msg[1])
                    self.failures = 0
                except Exception:
                    self.failures += 1
                    self.status.errors += 1
                    self.log("worker.error", trace=traceback.format_exc()[-1500:])
                finally:
                    if msg[1].get("pixels") is not None:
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
        if p.get("stack") is not None:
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
        self.status.live_frames = len(s.live_ids())
        if p.get("pixels") is None:
            return
        if kind in ("undo", "redo") and not record_undo:
            return                                   # OFF: undo/redo leave no frame
        img = self._prepare(p["pixels"], p.get("crop"))
        fid = s.add_frame(img, kind, step, record_undo)
        if fid is not None:
            self.status.live_frames = len(s.live_ids())

    def _prepare(self, bgra, crop):
        """BGRA (top-down) -> cropped RGB -> letterboxed to the session's fixed size."""
        if crop is not None:
            x, y, w, h = crop
            bgra = bgra[y:y + h, x:x + w]
        rgb = bgra[:, :, 2::-1]                     # BGRA -> RGB view
        if self.session.size is None:
            ow, oh = output_size(rgb.shape[1], rgb.shape[0], self.long_edge)
        else:
            ow, oh = self.session.size
        return letterbox(np.ascontiguousarray(rgb), ow, oh, self.resizer)
