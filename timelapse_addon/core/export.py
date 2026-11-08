"""Export: live frames -> Full length mp4 (video-export-blender). No bpy here.

Two encoders:
  ffmpeg  - user-provided or found on PATH; raw RGB frames through stdin, no temp files.
  blender - fallback: temporary PNGs on the storage drive + a background Blender process
            (factory startup, throwaway scene) running `blender_encode_job.py`.
Both write `<target>.partial.mp4` next to the target and rename on success.
"""
import os
import shutil
import subprocess
import sys
import threading
import time

PRESETS = {
    ("h264", "good"): ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast"],
    ("h264", "high"): ["-c:v", "libx264", "-crf", "17", "-preset", "medium"],
    ("h264", "max"): ["-c:v", "libx264", "-crf", "14", "-preset", "slow"],
    ("hevc", "good"): ["-c:v", "libx265", "-crf", "24", "-preset", "veryfast", "-tag:v", "hvc1"],
    ("hevc", "high"): ["-c:v", "libx265", "-crf", "21", "-preset", "medium", "-tag:v", "hvc1"],
    ("hevc", "max"): ["-c:v", "libx265", "-crf", "18", "-preset", "slow", "-tag:v", "hvc1"],
}
BLENDER_CRF = {"good": "MEDIUM", "high": "HIGH", "max": "PERC_LOSSLESS"}
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def find_ffmpeg(pref_path=""):
    if pref_path and os.path.isfile(pref_path):
        return pref_path
    return shutil.which("ffmpeg")


def partial_path(target):
    root, ext = os.path.splitext(target)
    return root + ".partial" + (ext or ".mp4")


def hold_frames(fps, hold_s):
    return max(0, int(round(fps * hold_s)))


def ffmpeg_cmd(ffmpeg, w, h, fps, codec, quality, out_path):
    if w % 2 or h % 2:
        raise ValueError("dimensions must be even for yuv420p")
    return ([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
             "-an"] + PRESETS[(codec, quality)] +
            ["-pix_fmt", "yuv420p", "-movflags", "+faststart", "-progress", "pipe:2", "-nostats",
             out_path])


def child_env(tmp_dir):
    env = dict(os.environ)
    env["TEMP"] = env["TMP"] = env["TMPDIR"] = tmp_dir
    return env


class ExportJob:
    """Runs in its own thread. `frames` is an iterable of RGB images (all the same size).
    Progress: self.done / self.total. Cancel: self.cancel()."""

    def __init__(self, fs, frames, total, size, target, settings, session_settings, tmp_dir,
                 blender_bin=None, log=None):
        self.fs, self.frames, self.total = fs, frames, total
        self.w, self.h = size
        self.target = target
        self.partial = partial_path(target)
        self.es, self.ss = settings, session_settings
        self.tmp_dir = tmp_dir
        self.blender_bin = blender_bin
        self.log = log or (lambda *a, **k: None)
        self.done = 0
        self.state = "pending"        # pending | running | ok | failed | cancelled
        self.error = ""
        self.encoder = None
        self._cancel = threading.Event()
        self._proc = None
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._run, name="timelapse-export", daemon=True)
        self.thread.start()
        return self

    def cancel(self):
        self._cancel.set()
        p = self._proc
        if p and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass

    # ------------------------------------------------------------------------------------------
    def _frames_with_hold(self):
        last = None
        for img in self.frames:
            if self._cancel.is_set():
                return
            last = img
            yield img
        for _ in range(hold_frames(self.es.playback_fps, self.es.hold_last_frame_s) if last is not None else 0):
            yield last

    def _run(self):
        self.state = "running"
        try:
            self.fs.check(self.partial)
            ff = find_ffmpeg(self.es.ffmpeg_path)
            if ff:
                self.encoder = "ffmpeg"
                self._run_ffmpeg(ff)
            else:
                self.encoder = "blender"
                self._run_blender()
            if self._cancel.is_set():
                raise _Cancelled()
            self.fs.replace(self.partial, self.target)
            self.state = "ok"
        except _Cancelled:
            self.state = "cancelled"
        except Exception as e:            # report, never raise into Blender
            self.state = "failed"
            self.error = f"{type(e).__name__}: {e}"
            self.log("export.failed", error=self.error)
        finally:
            if self.state != "ok":
                try:
                    self.fs.remove(self.partial)
                except OSError:
                    pass

    def _run_ffmpeg(self, ff):
        cmd = ffmpeg_cmd(ff, self.w, self.h, self.es.playback_fps, self.ss.codec, self.ss.quality, self.partial)
        self.log("export.ffmpeg", cmd=" ".join(cmd[:3]) + " ...")
        err_tail = []
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.PIPE, env=child_env(self.tmp_dir),
                                      cwd=self.tmp_dir, creationflags=NO_WINDOW)

        def drain():
            for line in self._proc.stderr:
                err_tail.append(line.decode("utf-8", "replace").rstrip())
                del err_tail[:-20]
        t = threading.Thread(target=drain, daemon=True)
        t.start()
        try:
            for img in self._frames_with_hold():
                self._proc.stdin.write(memoryview(img.data if img.flags.c_contiguous else img.copy().data))
                self.done += 1
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                self._proc.stdin.close()
            except OSError:
                pass
        rc = self._proc.wait()
        t.join(timeout=2)
        if self._cancel.is_set():
            raise _Cancelled()
        if rc != 0:
            raise RuntimeError("ffmpeg failed: " + " | ".join(l for l in err_tail if "=" not in l)[-400:])

    def _run_blender(self):
        from .imaging import png_bytes
        if not self.blender_bin:
            raise RuntimeError("no ffmpeg found and no Blender binary for the fallback encoder")
        job_dir = os.path.join(self.tmp_dir, f"export-{int(time.time())}-{os.getpid()}")
        self.fs.makedirs(job_dir)
        try:
            n = 0
            for img in self._frames_with_hold():
                n += 1
                with self.fs.open(os.path.join(job_dir, f"{n:06d}.png"), "wb") as f:
                    f.write(png_bytes(img))
                self.done += 1
            if self._cancel.is_set():
                raise _Cancelled()
            if n == 0:
                raise RuntimeError("nothing to export")
            script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "blender_encode_job.py")
            cmd = [self.blender_bin, "--background", "--factory-startup", "--python", script, "--",
                   job_dir, self.partial, str(self.w), str(self.h), str(self.es.playback_fps),
                   BLENDER_CRF[self.ss.quality], "H265" if self.ss.codec == "hevc" else "H264"]
            self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                          env=child_env(self.tmp_dir), cwd=self.tmp_dir, creationflags=NO_WINDOW)
            _, err = self._proc.communicate()
            if self._cancel.is_set():
                raise _Cancelled()
            if self._proc.returncode != 0 or not os.path.exists(self.partial):
                raise RuntimeError("Blender encoder failed: " + err.decode("utf-8", "replace")[-400:])
        finally:
            self.fs.rmtree(job_dir)
            qb = os.path.join(self.tmp_dir, "quit.blend")     # written by the child into its TEMP
            if os.path.exists(qb):
                self.fs.remove(qb)


class _Cancelled(Exception):
    pass
