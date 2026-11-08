# S9: final video size vs quality on real recorded frames (~10 s at 30 fps + 2 s hold).
#   <blender python> -I spike/s9_video_size.py
import glob, json, os, subprocess, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from timelapse_addon.core.imaging import Resizer, letterbox, output_size  # noqa: E402
from timelapse_addon.core.imaging import png_bytes                       # noqa: E402
exec(open(os.path.join(HERE, "s6_storage.py")).read().split("def resize")[0])

FF = "D:/Tools/ffmpeg/bin/ffmpeg.exe"
BL = "D:/Blender/5/blender.exe"
OUT = "D:/TimelapseSpike/videos/s9/"
os.makedirs(OUT, exist_ok=True)
env = dict(os.environ, TEMP="D:/TimelapseSpike/tmp", TMP="D:/TimelapseSpike/tmp")

SRC = os.environ.get("S9_SESSION")
frames = []
if SRC:      # decode real session frames (e.g. an orbit-heavy soak session)
    from timelapse_addon.core.session import SessionReader, FrameIndex
    ev = [json.loads(l) for l in open(os.path.join(SRC, "timeline.jsonl"))]
    rd = SessionReader(SRC)
    for e in ev:
        if e["e"] == "frame":
            rd.index[e["id"]] = FrameIndex(e["seg"], e["off"], e["len"], e["base"], e["chain"], e["hash"])
    ids = [e["id"] for e in ev if e["e"] == "frame"][:300]
    frames = [rd.decode(i).copy() for i in ids]
    H, W = frames[0].shape[:2]
    if os.environ.get("S9_EDGE"):                     # e.g. 1280 = 720p tier
        W, H = output_size(W, H, int(os.environ["S9_EDGE"]))
        rz = Resizer()
        frames = [letterbox(f, W, H, rz) for f in frames]
else:
    files = sorted(glob.glob("D:/TimelapseSpike/frames/s6_model_long/*_full.png"))[:150] + \
        sorted(glob.glob("D:/TimelapseSpike/frames/s6_sculpt_long/*_full.png"))[:150]
    r = Resizer()
    for f in files:
        img = read_png(f)[:, :, :3]
        W, H = output_size(img.shape[1], img.shape[0], 1920)
        frames.append(letterbox(img, W, H, r))
frames += [frames[-1]] * 60                    # 2 s hold like the add-on
N = len(frames)
raw = OUT + "ref.rgb"
with open(raw, "wb") as fh:
    for fr in frames:
        fh.write(fr.tobytes())


def ssim(path):
    p = subprocess.run([FF, "-hide_banner", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                        "-r", "30", "-i", raw, "-lavfi", "[0:v][1:v]ssim", "-f", "null", "-"],
                       capture_output=True, env=env)
    l = [x for x in p.stderr.decode(errors="replace").splitlines() if "SSIM" in x]
    return float(l[-1].split("All:")[1].split()[0]) if l else None


def ff(name, vargs):
    out = OUT + name + ".mp4"
    t = time.perf_counter()
    p = subprocess.Popen([FF, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-an"] + vargs +
                         ["-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE, env=env)
    for fr in frames:
        p.stdin.write(fr.data)
    p.stdin.close()
    p.wait()
    return out, time.perf_counter() - t


def blender(name, crf, preset, gop):
    d = OUT + "png_" + name
    os.makedirs(d, exist_ok=True)
    for i, fr in enumerate(frames):
        with open(f"{d}/{i + 1:06d}.png", "wb") as fh:
            fh.write(png_bytes(fr))
    out = OUT + name + ".mp4"
    script = OUT + "job.py"
    open(script, "w").write(f'''
import bpy, os
src = {d!r}; files = sorted(os.listdir(src)); sc = bpy.context.scene
se = sc.sequence_editor_create(); s = se.strips.new_image(name="f", filepath=os.path.join(src, files[0]), channel=1, frame_start=1)
for f in files[1:]: s.elements.append(f)
sc.frame_start, sc.frame_end = 1, len(files); rr = sc.render; rr.fps = 30
rr.resolution_x, rr.resolution_y, rr.resolution_percentage = {W}, {H}, 100
rr.image_settings.media_type = 'VIDEO'; rr.image_settings.file_format = 'FFMPEG'
rr.ffmpeg.format = 'MPEG4'; rr.ffmpeg.codec = 'H264'; rr.ffmpeg.constant_rate_factor = {crf!r}
rr.ffmpeg.ffmpeg_preset = {preset!r}; rr.ffmpeg.gopsize = {gop}; rr.use_file_extension = False; rr.filepath = {out!r}
bpy.ops.render.render(animation=True)
''')
    t = time.perf_counter()
    subprocess.run([BL, "--background", "--factory-startup", "--python", script], capture_output=True, env=env)
    for f in os.listdir(d):
        os.remove(os.path.join(d, f))
    os.rmdir(d)
    return out, time.perf_counter() - t


runs = [
    ("ff_current_crf20_veryfast", lambda n: ff(n, ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast"])),
    ("ff_crf23_veryfast", lambda n: ff(n, ["-c:v", "libx264", "-crf", "23", "-preset", "veryfast"])),
    ("ff_crf23_slow_anim_g300", lambda n: ff(n, ["-c:v", "libx264", "-crf", "23", "-preset", "slow", "-tune", "animation", "-g", "300"])),
    ("ff_crf26_slow_anim_g300", lambda n: ff(n, ["-c:v", "libx264", "-crf", "26", "-preset", "slow", "-tune", "animation", "-g", "300"])),
    ("ff_x265_crf28_medium", lambda n: ff(n, ["-c:v", "libx265", "-crf", "28", "-preset", "medium", "-tag:v", "hvc1"])),
    ("bl_current_MEDIUM_GOOD_g60", lambda n: blender(n, "MEDIUM", "GOOD", 60)),
    ("bl_MEDIUM_BEST_g300", lambda n: blender(n, "MEDIUM", "BEST", 300)),
    ("bl_LOW_BEST_g300", lambda n: blender(n, "LOW", "BEST", 300)),
    ("bl_VERYLOW_BEST_g300", lambda n: blender(n, "VERYLOW", "BEST", 300)),
]
if os.environ.get("S9_ONLY"):
    keep = os.environ["S9_ONLY"].split(",")
    runs = [r for r in runs if r[0] in keep]
res = {"frames": N, "seconds": round(N / 30, 1), "size": [W, H]}
for name, fn in runs:
    out, secs = fn(name)
    kb = os.path.getsize(out) / 1024
    res[name] = {"KB": round(kb), "MB_per_10s": round(kb / 1024 * 10 / (N / 30), 2), "ssim": ssim(out),
                 "encode_s": round(secs, 1)}
    print(f"{name:30} {res[name]}", flush=True)
os.remove(raw)
json.dump(res, open("D:/TimelapseSpike/logs/s9_video_size%s.json" % ("_session" if SRC else ""), "w"), indent=1)
