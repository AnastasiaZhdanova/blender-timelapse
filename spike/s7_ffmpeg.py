# S7 (completion): ffmpeg pipe encoders on real frames. Speed, availability, SSIM at equal bitrate.
#   <blender python> -I spike/s7_ffmpeg.py D:/TimelapseSpike/frames/s6_sculpt_long
import glob, json, os, subprocess, sys, time
import numpy as np

FF = "D:/Tools/ffmpeg/bin/ffmpeg.exe"
OUT = "D:/TimelapseSpike/videos/s7/"
os.makedirs(OUT, exist_ok=True)
src = sys.argv[1]
N = int(os.environ.get("S7_N", "600"))
env = dict(os.environ, TEMP="D:/TimelapseSpike/tmp", TMP="D:/TimelapseSpike/tmp")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from timelapse_addon.core.imaging import Resizer, letterbox, output_size  # noqa: E402
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "s6_storage.py")).read().split("def resize")[0])

files = sorted(glob.glob(os.path.join(src, "*_full.png")))
r = Resizer()
frames = []
for f in files:
    img = read_png(f)[:, :, :3]
    W, H = output_size(img.shape[1], img.shape[0], int(os.environ.get("S7_EDGE", "1920")))
    frames.append(letterbox(img, W, H, r))
W, H = frames[0].shape[1], frames[0].shape[0]
seq = [frames[i % len(frames)] for i in range(N)]
raw_path = OUT + "ref.rgb"
with open(raw_path, "wb") as fh:
    for fr in seq:
        fh.write(fr.tobytes())


def encode(name, vargs):
    out = OUT + name + ".mp4"
    cmd = [FF, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", "30", "-i", "-", "-an"] + vargs + ["-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    t = time.perf_counter()
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    try:
        for fr in seq:
            p.stdin.write(fr.data)
        p.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    err = p.stderr.read().decode(errors="replace")
    rc = p.wait()
    s = time.perf_counter() - t
    if rc != 0:
        return {"ok": False, "err": err[-300:]}
    return {"ok": True, "s": round(s, 2), "ms_per_frame": round(s * 1000 / N, 2), "bytes": os.path.getsize(out),
            "kbps": round(os.path.getsize(out) * 8 / (N / 30) / 1000)}


def ssim(name):
    out = OUT + name + ".mp4"
    cmd = [FF, "-hide_banner", "-i", out, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30",
           "-i", raw_path, "-lavfi", "[0:v][1:v]ssim", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, env=env)
    line = [l for l in p.stderr.decode(errors="replace").splitlines() if "SSIM" in l]
    return line[-1].split("All:")[1].split()[0] if line else None


res = {"frames": N, "size": [W, H]}
base = encode("x264_crf20_veryfast", ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast"])
res["x264_crf20_veryfast"] = base
kbps = base["kbps"]
res["x264_crf17_medium"] = encode("x264_crf17_medium", ["-c:v", "libx264", "-crf", "17", "-preset", "medium"])
res["x265_crf24_veryfast"] = encode("x265_crf24_veryfast", ["-c:v", "libx265", "-crf", "24", "-preset", "veryfast", "-tag:v", "hvc1"])
br = [f"-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.5)}k", "-bufsize", f"{kbps * 2}k"]
for enc in ("h264_nvenc", "hevc_nvenc", "h264_amf", "h264_qsv"):
    res[enc + "_eqbr"] = encode(enc + "_eqbr", ["-c:v", enc] + br + (["-tag:v", "hvc1"] if "hevc" in enc else []))
res["h264_nvenc_cq23"] = encode("h264_nvenc_cq23", ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0"])
for k, v in list(res.items()):
    if isinstance(v, dict) and v.get("ok"):
        v["ssim"] = ssim(k)
    print(k, v, flush=True)
os.remove(raw_path)
json.dump(res, open(f"D:/TimelapseSpike/logs/s7_ffmpeg_{W}.json", "w"), indent=1)
