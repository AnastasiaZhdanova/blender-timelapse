"""Logger: in-memory ring buffer (shown in Preferences) + size-capped rotating file on the
storage drive. Thread-safe. Never raises into callers."""
import json
import os
import threading
import time
from collections import deque


class Log:
    def __init__(self, maxlen=200):
        self.ring = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._fs = None
        self._dir = None
        self._f = None
        self.max_bytes = 2 * 1024 * 1024
        self.keep = 5
        self.counts = {}

    def attach(self, fs, log_dir):
        with self._lock:
            self._close()
            self._fs, self._dir = fs, log_dir

    def detach(self):
        with self._lock:
            self._close()
            self._fs = self._dir = None

    def _close(self):
        if self._f:
            try:
                self._f.close()
            except OSError:
                pass
        self._f = None

    def _rotate(self):
        self._close()
        base = os.path.join(self._dir, "timelapse.log")
        for i in range(self.keep - 1, 0, -1):
            src = base if i == 1 else f"{base}.{i - 1}"
            if os.path.exists(src):
                self._fs.replace(src, f"{base}.{i}")

    def __call__(self, event, **kw):
        try:
            rec = {"t": round(time.time(), 3), "ev": event, **kw}
            line = json.dumps(rec, default=str)
            with self._lock:
                self.ring.append(line)
                self.counts[event] = self.counts.get(event, 0) + 1
                if self._fs is None:
                    return
                if self._f is None:
                    self._fs.makedirs(self._dir)
                    self._f = self._fs.open(os.path.join(self._dir, "timelapse.log"), "a", encoding="utf-8")
                self._f.write(line + "\n")
                self._f.flush()
                if self._f.tell() > self.max_bytes:
                    self._rotate()
        except Exception:
            pass
