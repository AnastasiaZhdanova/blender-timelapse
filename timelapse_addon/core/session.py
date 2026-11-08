"""Session store: on-disk layout, append-only event log, packed segments, replay/resume.

    <root>/sessions/<key>/meta.json
    <root>/sessions/<key>/timeline.jsonl   one JSON object per line (source of truth)
    <root>/sessions/<key>/seg-0001.bin     concatenated codec records

Single-owner rule: one Session object is used by one thread (the worker). Export reads the
files through its own SessionReader with separate file handles.
"""
import hashlib
import json
import os
import time

import numpy as np

from . import codec
from .settings import SessionSettings
from .timeline import Timeline, LIVE

SEG_LIMIT = 256 * 1024 * 1024
KEY_EVERY = 60
FORMAT_VERSION = 1


def session_key_for_path(blend_path):
    norm = os.path.normcase(os.path.abspath(blend_path))
    return "f-" + hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


def unsaved_key():
    return "u-" + time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"


def img_hash(img):
    return hashlib.blake2b(np.ascontiguousarray(img).data, digest_size=8).hexdigest()


class FrameIndex:
    __slots__ = ("seg", "off", "length", "base", "chain", "hash")

    def __init__(self, seg, off, length, base, chain, hash_):
        self.seg, self.off, self.length, self.base, self.chain, self.hash = seg, off, length, base, chain, hash_


def _replay(path):
    """Reads the event log; returns (events, valid_bytes). A torn last line is ignored."""
    events, valid = [], 0
    if not os.path.exists(path):
        return events, 0
    with open(path, "rb") as f:
        data = f.read()
    pos = 0
    while pos < len(data):
        nl = data.find(b"\n", pos)
        if nl < 0:
            break                       # torn tail without newline
        line = data[pos:nl]
        try:
            events.append(json.loads(line.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            break                       # corrupt line: stop here, truncate later
        pos = nl + 1
        valid = pos
    return events, valid


class SessionReader:
    """Read-only access to frames (used by export and by the worker for base frames)."""

    def __init__(self, sdir):
        self.sdir = sdir
        self._files = {}
        self._cache = {}                # small decode cache {frame_id: image}
        self.index = {}

    def _file(self, seg):
        f = self._files.get(seg)
        if f is None:
            f = open(os.path.join(self.sdir, f"seg-{seg:04d}.bin"), "rb")
            self._files[seg] = f
        return f

    def read_record(self, fid):
        ix = self.index[fid]
        f = self._file(ix.seg)
        f.seek(ix.off)
        blob = f.read(ix.length)
        if len(blob) != ix.length:
            raise codec.CodecError(f"short read for frame {fid}")
        return blob

    def decode(self, fid, cache_max=4):
        if fid in self._cache:
            return self._cache[fid]
        chain, cur = [], fid
        while cur and cur not in self._cache:
            chain.append(cur)
            cur = self.index[cur].base
        img = self._cache.get(cur) if cur else None
        for c in reversed(chain):
            img = codec.decode(self.read_record(c), img)
        self._cache[fid] = img
        while len(self._cache) > cache_max:
            self._cache.pop(next(iter(self._cache)))
        return img

    def close(self):
        for f in self._files.values():
            f.close()
        self._files.clear()
        self._cache.clear()


class Session:
    def __init__(self, fs, root, key, settings=None, blend_path=""):
        self.fs = fs
        self.key = key
        self.sdir = os.path.join(root, "sessions", key)
        self.meta_path = os.path.join(self.sdir, "meta.json")
        self.log_path = os.path.join(self.sdir, "timeline.jsonl")
        self.timeline = Timeline()
        self.reader = SessionReader(self.sdir)
        self.settings = settings or SessionSettings()
        self.blend_path = blend_path
        self.meta = {}
        self._log = None
        self._seg = 0
        self._seg_f = None
        self._unsynced = 0
        self.last_live_img = None
        self.last_live_id = None
        self.size = None                 # (w, h) fixed by the first frame

    # ---- lifecycle ----------------------------------------------------------------------------
    def open(self):
        self.fs.makedirs(self.sdir)
        if os.path.exists(self.meta_path):
            with open(self.meta_path, "r", encoding="utf-8") as f:
                self.meta = json.load(f)
            self.settings = SessionSettings.from_dict(self.meta.get("settings"))
            if self.meta.get("size"):
                self.size = tuple(self.meta["size"])
        else:
            self.meta = {"format": FORMAT_VERSION, "created": time.time(), "blend": self.blend_path,
                         "settings": self.settings.validate().to_dict(), "recording": False}
            self._write_meta()
        events, valid = _replay(self.log_path)
        self._apply_events(events)
        if os.path.exists(self.log_path) and valid < os.path.getsize(self.log_path):
            with self.fs.open(self.log_path, "r+b") as f:     # drop a torn tail
                f.truncate(valid)
        self._log = self.fs.open(self.log_path, "ab")
        segs = sorted(int(n[4:8]) for n in os.listdir(self.sdir) if n.startswith("seg-") and n.endswith(".bin"))
        self._seg = segs[-1] if segs else 0
        if events:
            self.append({"e": "resume", "t": time.time()})
        return self

    def _write_meta(self):
        tmp = self.meta_path + ".tmp"
        with self.fs.open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        self.fs.replace(tmp, self.meta_path)

    def set_meta(self, **kw):
        self.meta.update(kw)
        self._write_meta()

    def close(self):
        self.sync()
        for f in (self._log, self._seg_f):
            if f:
                f.close()
        self._log = self._seg_f = None
        self.reader.close()

    # ---- log -----------------------------------------------------------------------------------
    def append(self, ev, sync=False):
        self._log.write((json.dumps(ev, separators=(",", ":")) + "\n").encode("utf-8"))
        # Hand every line to the OS right away: a Blender crash then loses nothing.
        # fsync (power loss) stays batched.
        self._log.flush()
        self._unsynced += 1
        if sync or self._unsynced >= 16:
            self.sync()

    def sync(self):
        for f in (self._seg_f, self._log):
            if f:
                f.flush()
                os.fsync(f.fileno())
        self._unsynced = 0

    def _apply_events(self, events):
        tl = self.timeline
        resumed_before = []
        for ev in events:
            e = ev.get("e")
            if e == "frame":
                f = tl.add_frame(ev["kind"], ev.get("step"), ev.get("pinned", True), frame_id=ev["id"])
                f.pinned = ev.get("pinned", True)
                self.reader.index[ev["id"]] = FrameIndex(ev["seg"], ev["off"], ev["len"], ev["base"],
                                                        ev.get("chain", 0), ev.get("hash"))
                resumed_before.append(f)
            elif e == "status":
                for fid, st in ev["c"]:
                    tl.set_status(fid, st)
        # Undo steps of a previous Blender run no longer exist: old frames keep their status
        # for good (an undone frame from a crashed run stays hidden, a live one stays live).
        for f in resumed_before:
            f.pinned = True
            f.step = None
        tl._by_step.clear()          # undo steps of a previous run can never change again

    # ---- frames --------------------------------------------------------------------------------
    def _seg_file(self, need):
        if self._seg_f is None or self._seg_f.tell() + need > SEG_LIMIT:
            if self._seg_f:
                self._seg_f.close()
            if self._seg_f is not None or self._seg == 0:
                self._seg += 1
            path = os.path.join(self.sdir, f"seg-{self._seg:04d}.bin")
            self._seg_f = self.fs.open(path, "ab")
        return self._seg_f

    def _base(self):
        """The last live frame (decision D6) and its image."""
        f = self.timeline.last_live()
        if f is None:
            return None, None
        if self.last_live_id != f.id:
            self.last_live_img = self.reader.decode(f.id)
            self.last_live_id = f.id
        return f, self.last_live_img

    def add_frame(self, img, kind, step, record_undo, skip_identical=True):
        """Encodes and stores a frame. Returns the frame id, or None if skipped as identical."""
        h, w = img.shape[:2]
        if self.size is None:
            self.size = (w, h)
            self.set_meta(size=[w, h])
        elif (w, h) != self.size:
            raise codec.CodecError(f"frame size {w}x{h} differs from session size {self.size}")
        hsh = img_hash(img)
        base, base_img = self._base()
        if skip_identical and base is not None and self.reader.index[base.id].hash == hsh:
            return None
        fid = self.timeline.next_id
        chain = 0
        if base is not None:
            chain = self.reader.index[base.id].chain + 1
        if base is None or chain >= KEY_EVERY:
            blob, base_id, chain = codec.encode(fid, img), 0, 0
        else:
            blob = codec.encode(fid, img, base.id, base_img)
            base_id = codec.read_header(blob)["base"]          # the codec may choose a keyframe
            if base_id == 0:
                chain = 0
        sf = self._seg_file(len(blob))
        off = sf.tell()
        sf.write(blob)
        f = self.timeline.add_frame(kind, step, record_undo, frame_id=fid)
        self.reader.index[fid] = FrameIndex(self._seg, off, len(blob), base_id, chain, hsh)
        sf.flush()                                   # data before the log line that names it
        self.append({"e": "frame", "id": fid, "kind": kind, "step": step, "pinned": f.pinned,
                     "seg": self._seg, "off": off, "len": len(blob), "base": base_id, "chain": chain,
                     "hash": hsh, "t": round(time.time(), 3)})
        self.last_live_img, self.last_live_id = img, fid
        return fid

    def apply_stack(self, tracker, removed, record_undo):
        changes = self.timeline.apply_stack(tracker, removed, record_undo)
        if changes:
            self.append({"e": "status", "c": [list(c) for c in changes]}, sync=True)
        return changes

    # ---- queries -------------------------------------------------------------------------------
    def live_ids(self):
        return [f.id for f in self.timeline.frames if f.status == LIVE]

    def snapshot(self):
        """For export: list of live frame ids and a copy of the index. Flushes first."""
        self.sync()
        ids = self.live_ids()
        return ids, {i: self.reader.index[i] for i in self.reader.index}


def open_reader(sdir, index):
    r = SessionReader(sdir)
    r.index = index
    return r
