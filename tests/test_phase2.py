import json
import os
import shutil
import subprocess
import time

import numpy as np

from _compat import raises
from timelapse_addon.core import export as E
from timelapse_addon.core.log import Log
from timelapse_addon.core.session import Session
from timelapse_addon.core.settings import ExportSettings, SessionSettings, Status
from timelapse_addon.core.storage import SafeFS
from timelapse_addon.core.worker import Worker

FF = os.environ.get("TIMELAPSE_TEST_FFMPEG") or "D:/Tools/ffmpeg/bin/ffmpeg.exe"
HAVE_FF = os.path.isfile(FF)


def test_hw_args_quality_matched():
    a = E.hw_args("h264_nvenc", "h264", "good")
    assert a[:2] == ["-c:v", "h264_nvenc"] and a[a.index("-cq") + 1] == "28" and "-b:v" in a
    assert E.hw_args("hevc_nvenc", "hevc", "max")[-2:] == ["-tag:v", "hvc1"]
    assert "-qp_i" in E.hw_args("h264_amf", "h264", "high")
    with raises(ValueError):
        E.hw_args("h264_foo", "h264", "good")


def test_ffmpeg_cmd_uses_hw_encoder():
    cmd = E.ffmpeg_cmd("ffmpeg", 64, 32, 30, "h264", "good", "o.mp4", hw_encoder="h264_nvenc")
    assert "h264_nvenc" in cmd and "libx264" not in cmd


def _probe(path):
    fp = os.path.join(os.path.dirname(FF), "ffprobe.exe")
    out = subprocess.run([fp, "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                          "stream=codec_name,pix_fmt,width,height,nb_read_frames,avg_frame_rate",
                          "-of", "json", path], capture_output=True, text=True).stdout
    return json.loads(out)["streams"][0]


def _export(tmp_path, use_gpu, codec="h264", n=30, size=(96, 64)):
    fs = SafeFS([str(tmp_path)])
    frames = []
    for i in range(n):
        a = np.zeros((size[1], size[0], 3), dtype=np.uint8)
        a[:, : (i * 3) % size[0]] = (200, 80, 20)
        frames.append(a)
    es = ExportSettings(playback_fps=30, hold_last_frame_s=1.0, ffmpeg_path=FF, use_gpu_encoder=use_gpu)
    target = str(tmp_path / "out" / "v.mp4")
    os.makedirs(os.path.dirname(target))
    job = E.ExportJob(fs, iter(frames), n + 30, size, target, es, SessionSettings(codec=codec),
                      str(tmp_path / "tmp")).start()
    os.makedirs(str(tmp_path / "tmp"), exist_ok=True)
    job.thread.join(60)
    return job, target


def test_ffmpeg_export_end_to_end(tmp_path):
    if not HAVE_FF:
        return                                    # skipped: no ffmpeg
    job, target = _export(tmp_path, use_gpu=False)
    assert job.state == "ok", job.error
    assert job.encoder == "ffmpeg:libx264"
    s = _probe(target)
    assert s["codec_name"] == "h264" and s["pix_fmt"] == "yuv420p"
    assert (s["width"], s["height"]) == (96, 64) and int(s["nb_read_frames"]) == 60
    assert not os.path.exists(E.partial_path(target))


def test_gpu_export_end_to_end_or_software_fallback(tmp_path):
    if not HAVE_FF:
        return
    E._hw_cache.clear()
    job, target = _export(tmp_path, use_gpu=True, size=(256, 144))
    assert job.state == "ok", job.error
    assert job.encoder.startswith("ffmpeg:")
    s = _probe(target)
    assert int(s["nb_read_frames"]) == 60 and s["pix_fmt"] == "yuv420p"


def test_export_cancel_removes_partial(tmp_path):
    if not HAVE_FF:
        return
    fs = SafeFS([str(tmp_path)])

    def slow():
        for _ in range(1000):
            time.sleep(0.01)
            yield np.zeros((64, 64, 3), np.uint8)
    os.makedirs(str(tmp_path / "tmp"))
    job = E.ExportJob(fs, slow(), 1000, (64, 64), str(tmp_path / "c.mp4"),
                      ExportSettings(ffmpeg_path=FF), SessionSettings(), str(tmp_path / "tmp")).start()
    time.sleep(0.5)
    job.cancel()
    job.thread.join(10)
    assert job.state == "cancelled"
    assert not os.path.exists(job.partial) and not os.path.exists(job.target)


def bgra(i, h=60, w=100):
    a = np.zeros((h, w, 4), dtype=np.uint8)
    a[i % h, :, :3] = 200
    a[1, 1, 0] = i
    return a


def test_motion_samples_attach_to_current_undo_step(tmp_path):
    fs = SafeFS([str(tmp_path)])
    s = Session(fs, str(tmp_path), "m").open()
    w = Worker(s, Status(), Log(), long_edge=50).start()
    base = {"crop": None, "record_undo": False}

    def submit(payload):
        w.submit_settle(payload)
        time.sleep(0.07)                                   # like real samples (15 Hz)
    submit({**base, "pixels": bgra(0), "stack": (["o"], 0), "kind_hint": "baseline", "undo": None, "redo": None})
    submit({**base, "pixels": bgra(1), "stack": (["o", "a"], 1), "kind_hint": "action", "undo": 0, "redo": 0})
    for i in range(2, 5):                                  # orbit samples
        submit({**base, "pixels": bgra(12 * i), "stack": None, "reuse_stack": True, "kind_hint": "view"})
    submit({**base, "pixels": bgra(9), "stack": (["o", "a"], 0), "kind_hint": "action", "undo": 1, "redo": 0})
    frames = w.call(lambda sess: [(f.kind, f.status) for f in sess.timeline.frames])
    assert w.stop()
    # undoing 'a' hides the action frame AND the orbit samples taken while 'a' was the state
    assert frames == [("baseline", "live"), ("action", "undone"), ("view", "undone"),
                      ("view", "undone"), ("view", "undone")]


def test_export_space_estimate():
    t, tmp = E.estimate_export_bytes(5000, (1920, 1080), uses_ffmpeg=True)
    assert tmp == 0 and 100 * 2**20 < t < 2 * 2**30
    t2, tmp2 = E.estimate_export_bytes(5000, (1920, 1080), uses_ffmpeg=False)
    assert t2 == t
    # chunked fallback (D30): about one chunk of PNGs + small parts, not one PNG per frame
    assert 600 * 1920 * 1080 < tmp2 < 4 * 2**30


BLENDER = os.environ.get("TIMELAPSE_TEST_BLENDER") or "D:/Blender/5/blender.exe"


def _blender_export(tmp_path, n, chunk):
    old_chunk, old_find = E.FALLBACK_CHUNK, E.find_ffmpeg
    E.FALLBACK_CHUNK, E.find_ffmpeg = chunk, (lambda p="": None)     # force the Blender encoder
    try:
        fs = SafeFS([str(tmp_path)])
        frames = []
        for i in range(n):
            a = np.zeros((64, 96, 3), dtype=np.uint8)
            a[:, : (i * 2) % 96] = (30, 160, 220)
            frames.append(a)
        tmp = str(tmp_path / "tmp")
        os.makedirs(tmp)
        target = str(tmp_path / "out.mp4")
        job = E.ExportJob(fs, iter(frames), n + 30, (96, 64), target,
                          ExportSettings(playback_fps=30, hold_last_frame_s=1.0), SessionSettings(), tmp,
                          blender_bin=BLENDER).start()
        job.thread.join(300)
        return job, target, tmp
    finally:
        E.FALLBACK_CHUNK, E.find_ffmpeg = old_chunk, old_find


def test_blender_fallback_in_chunks_joins_parts(tmp_path):
    if not (os.path.isfile(BLENDER) and HAVE_FF):
        return
    job, target, tmp = _blender_export(tmp_path, 70, chunk=25)      # 100 frames -> 4 parts + concat
    assert job.state == "ok", job.error
    assert job.encoder == "blender"
    assert int(_probe(target)["nb_read_frames"]) == 100
    assert os.listdir(tmp) == []                                     # chunks, parts, quit.blend removed
    assert not os.path.exists(E.partial_path(target))


def test_blender_fallback_single_chunk(tmp_path):
    if not (os.path.isfile(BLENDER) and HAVE_FF):
        return
    job, target, tmp = _blender_export(tmp_path, 10, chunk=600)
    assert job.state == "ok", job.error
    assert int(_probe(target)["nb_read_frames"]) == 40


def test_smaller_video_presets():
    from timelapse_addon.core.settings import TIERS, QUALITIES, SessionSettings
    cmd = E.ffmpeg_cmd("ffmpeg", 1280, 720, 30, "h264", "good", "o.mp4")
    assert cmd[cmd.index("-crf") + 1] == "26" and "animation" in cmd and cmd[cmd.index("-g") + 1] == "300"
    small = E.ffmpeg_cmd("ffmpeg", 1280, 720, 30, "h264", "small", "o.mp4")
    assert int(small[small.index("-crf") + 1]) > 26
    assert TIERS["720p"] == 1280 and "small" in QUALITIES
    assert SessionSettings(resolution="720p", quality="small").validate()
    assert E.BLENDER_CRF["good"] == "LOW" and E.BLENDER_CRF["small"] == "VERYLOW"
    assert E.hw_args("h264_nvenc", "h264", "small")[3] == "p5"


def test_balanced_defaults():
    from timelapse_addon.core.settings import TIERS, SessionSettings, RuntimeSettings
    assert SessionSettings().resolution == "1080p" and TIERS["900p"] == 1600     # D35
    assert SessionSettings().long_edge == 1920
    assert RuntimeSettings().view_sample_hz == 10
