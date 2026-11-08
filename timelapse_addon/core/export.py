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

# Decision D33 (measured on real sessions, spike/s9_video_size.py): slow preset, x264 "animation"
# tuning and a keyframe every 10 s cut size ~40 % at equal quality; "good" moves to CRF 26.
_X264 = ["-preset", "slow", "-tune", "animation"]
_X265 = ["-preset", "medium", "-tag:v", "hvc1"]
PRESETS = {
    ("h264", "small"): ["-c:v", "libx264", "-crf", "29"] + _X264,
    ("h264", "good"): ["-c:v", "libx264", "-crf", "26"] + _X264,
    ("h264", "high"): ["-c:v", "libx264", "-crf", "22"] + _X264,
    ("h264", "max"): ["-c:v", "libx264", "-crf", "18"] + _X264,
    ("hevc", "small"): ["-c:v", "libx265", "-crf", "31"] + _X265,
    ("hevc", "good"): ["-c:v", "libx265", "-crf", "28"] + _X265,
    ("hevc", "high"): ["-c:v", "libx265", "-crf", "24"] + _X265,
    ("hevc", "max"): ["-c:v", "libx265", "-crf", "20"] + _X265,
}
KEYFRAME_EVERY_S = 10
# Blender's own encoder: its CRF names (LOW = 26, VERYLOW = 29, MEDIUM = 23, HIGH = 20)
BLENDER_CRF = {"small": "VERYLOW", "good": "LOW", "high": "MEDIUM", "max": "HIGH"}
FALLBACK_CHUNK = 600          # frames per temporary PNG chunk in the Blender-encoder fallback
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def find_ffmpeg(pref_path=""):
    if pref_path and os.path.isfile(pref_path):
        return pref_path
    return shutil.which("ffmpeg")


def estimate_export_bytes(n_frames, size, uses_ffmpeg, fps=30, hold_s=2.0):
    """Conservative free-space needs: (target drive, storage tmp). The mp4 is small (measured
    ~3-10 KB/frame at 1080p); the Blender fallback writes one PNG per frame (level 1 ~ 2 bytes/px)."""
    w, h = size
    n = n_frames + hold_frames(fps, hold_s)
    per_frame_video = max(20_000, w * h // 40)          # generous for 4K / busy frames
    need_target = 64 * 2**20 + n * per_frame_video
    # fallback: one chunk of PNGs (~1 byte/px each) + high-quality parts (~w*h/8 per frame)
    need_tmp = 0 if uses_ffmpeg else 256 * 2**20 + min(n, FALLBACK_CHUNK) * w * h + n * (w * h // 8)
    return need_target, need_tmp


def partial_path(target):
    root, ext = os.path.splitext(target)
    return root + ".partial" + (ext or ".mp4")


def hold_frames(fps, hold_s):
    return max(0, int(round(fps * hold_s)))


# Hardware encoders (decision D18): quality-matched constant-quality modes. Measured on RTX 4060 /
# Radeon 890M: no clear win over x264 at 1080p; HEVC at 4K is ~2.4x faster than libx265.
HW_CANDIDATES = {"h264": ["h264_nvenc", "h264_amf", "h264_qsv"],
                 "hevc": ["hevc_nvenc", "hevc_amf", "hevc_qsv"]}
_HW_Q = {"small": 0, "good": 1, "high": 2, "max": 3}


def hw_args(encoder, codec, quality):
    i = _HW_Q[quality]
    tag = ["-tag:v", "hvc1"] if codec == "hevc" else []
    if encoder.endswith("_nvenc"):
        cq = (31, 28, 24, 20)[i] if codec == "h264" else (33, 30, 26, 22)[i]
        return ["-c:v", encoder, "-preset", "p5", "-rc", "vbr", "-cq", str(cq), "-b:v", "0"] + tag
    if encoder.endswith("_amf"):
        qp = (30, 27, 23, 19)[i] if codec == "h264" else (32, 29, 25, 21)[i]
        return ["-c:v", encoder, "-rc", "cqp", "-qp_i", str(qp), "-qp_p", str(qp), "-quality", "quality"] + tag
    if encoder.endswith("_qsv"):
        return ["-c:v", encoder, "-global_quality", str((31, 28, 24, 20)[i])] + tag
    raise ValueError(f"unknown hardware encoder {encoder!r}")


_hw_cache = {}


def detect_hw_encoder(ffmpeg, codec, tmp_dir, timeout=15):
    """First hardware encoder that really encodes (1 s test encode to null), or None. Cached."""
    key = (ffmpeg, codec)
    if key in _hw_cache:
        return _hw_cache[key]
    found = None
    for enc in HW_CANDIDATES[codec]:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
               "testsrc2=size=256x256:rate=30:duration=1", "-pix_fmt", "yuv420p"] + \
              hw_args(enc, codec, "good") + ["-f", "null", "-"]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, env=child_env(tmp_dir),
                               cwd=tmp_dir, creationflags=NO_WINDOW)
            if p.returncode == 0:
                found = enc
                break
        except (OSError, subprocess.TimeoutExpired):
            continue
    _hw_cache[key] = found
    return found


def ffmpeg_cmd(ffmpeg, w, h, fps, codec, quality, out_path, hw_encoder=None):
    if w % 2 or h % 2:
        raise ValueError("dimensions must be even for yuv420p")
    venc = hw_args(hw_encoder, codec, quality) if hw_encoder else PRESETS[(codec, quality)]
    venc = venc + ["-g", str(fps * KEYFRAME_EVERY_S)]
    return ([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
             "-an"] + venc +
            ["-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path])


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
                self.encoder = "ffmpeg"     # refined in _run_ffmpeg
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
        hw = None
        if self.es.use_gpu_encoder:
            hw = detect_hw_encoder(ff, self.ss.codec, self.tmp_dir)
            self.log("export.hw_detect", codec=self.ss.codec, encoder=hw)
        self.encoder = "ffmpeg:" + (hw or ("libx264" if self.ss.codec == "h264" else "libx265"))
        cmd = ffmpeg_cmd(ff, self.w, self.h, self.es.playback_fps, self.ss.codec, self.ss.quality, self.partial,
                         hw_encoder=hw)
        self.log("export.ffmpeg", encoder=self.encoder)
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

    def _blender_job(self, args):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "blender_encode_job.py")
        cmd = [self.blender_bin, "--background", "--factory-startup", "--python", script, "--"] + args
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                      env=child_env(self.tmp_dir), cwd=self.tmp_dir, creationflags=NO_WINDOW)
        _, err = self._proc.communicate()
        if self._cancel.is_set():
            raise _Cancelled()
        out = args[2] if args[0] == "concat" else args[1]
        if self._proc.returncode != 0 or not os.path.exists(out):
            raise RuntimeError("Blender encoder failed: " + err.decode("utf-8", "replace")[-400:])

    def _run_blender(self):
        """Fallback without ffmpeg (decision D30): chunks of FALLBACK_CHUNK frames are written as
        PNGs, encoded into high-quality parts and deleted; parts are then joined in one final
        encode. Temporary space stays ~ one chunk regardless of the timelapse length."""
        from .imaging import png_bytes
        if not self.blender_bin:
            raise RuntimeError("no ffmpeg found and no Blender binary for the fallback encoder")
        job_dir = os.path.join(self.tmp_dir, f"export-{int(time.time())}-{os.getpid()}")
        self.fs.makedirs(job_dir)
        fps, codec = str(self.es.playback_fps), "H265" if self.ss.codec == "hevc" else "H264"
        size = [str(self.w), str(self.h)]
        final_crf = BLENDER_CRF[self.ss.quality]
        parts, chunk_dir, n_chunk, n_total = [], None, 0, 0
        try:
            def flush(last):
                nonlocal chunk_dir, n_chunk
                if n_chunk == 0:
                    return
                single = last and not parts
                out = self.partial if single else os.path.join(job_dir, f"part{len(parts):04d}.mp4")
                self._blender_job([chunk_dir, out] + size + [fps, final_crf if single else "PERC_LOSSLESS", codec])
                self.fs.rmtree(chunk_dir)                     # free the PNGs right away
                if not single:
                    parts.append(out)
                chunk_dir, n_chunk = None, 0

            for img in self._frames_with_hold():
                if chunk_dir is None:
                    chunk_dir = os.path.join(job_dir, f"chunk{len(parts):04d}")
                    self.fs.makedirs(chunk_dir)
                n_chunk += 1
                n_total += 1
                with self.fs.open(os.path.join(chunk_dir, f"{n_chunk:06d}.png"), "wb") as f:
                    f.write(png_bytes(img))
                self.done += 1
                if n_chunk >= FALLBACK_CHUNK:
                    flush(last=False)
            if self._cancel.is_set():
                raise _Cancelled()
            if n_total == 0:
                raise RuntimeError("nothing to export")
            flush(last=True)
            if parts:
                lst = os.path.join(job_dir, "parts.txt")
                with self.fs.open(lst, "w", encoding="utf-8") as f:
                    f.write("\n".join(parts))
                self._blender_job(["concat", lst, self.partial] + size + [fps, final_crf, codec])
        finally:
            self.fs.rmtree(job_dir)
            qb = os.path.join(self.tmp_dir, "quit.blend")     # written by the child into its TEMP
            if os.path.exists(qb):
                self.fs.remove(qb)


class _Cancelled(Exception):
    pass
