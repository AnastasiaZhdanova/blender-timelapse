# S11: quality vs size between 1.0.0 (1920 px, Blender MEDIUM/GOOD/2 s GOP) and 1.2.0 (1600 px,
# Blender LOW). Every video is scaled back to the original 1920 px frames and scored with SSIM
# and PSNR against them, so resolution loss counts.   <blender python> -I spike/s11_quality_middle.py
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from timelapse_addon.core import export as E                      # noqa: E402
from timelapse_addon.core.session import SessionReader, FrameIndex  # noqa: E402
from timelapse_addon.core.settings import ExportSettings, SessionSettings  # noqa: E402
from timelapse_addon.core.storage import SafeFS                    # noqa: E402
from timelapse_addon.core.imaging import Resizer, output_size      # noqa: E402

FF = "D:/Tools/ffmpeg/bin/ffmpeg.exe"
root = "D:/TimelapseSpike/verify_size"
sd = root + "/session"
ev = [json.loads(l) for l in open(sd + "/timeline.jsonl")]
st, idx, kind = {}, {}, {}
for e in ev:
    if e["e"] == "frame":
        idx[e["id"]] = FrameIndex(e["seg"], e["off"], e["len"], e["base"], e["chain"], e["hash"])
        st[e["id"]] = "live"
        kind[e["id"]] = e["kind"]
    elif e["e"] == "status":
        for fid, s in e["c"]:
            st[fid] = s
ids, run = [], 0                     # current default: 10 orbit samples/s (drop every 3rd view frame)
for i in [i for i in idx if st[i] == "live"]:
    run = run + 1 if kind[i] == "view" else 0
    if kind[i] == "view" and run % 3 == 0:
        continue
    ids.append(i)
rd = SessionReader(sd)
rd.index = idx
src = [rd.decode(i).copy() for i in ids] + [None] * 60
src[-60:] = [src[len(ids) - 1]] * 60
H0, W0 = src[0].shape[:2]
ref = root + "/ref_full.rgb"
with open(ref, "wb") as f:
    for im in src:
        f.write(im.tobytes())
env = dict(os.environ, TEMP=root + "/tmp", TMP=root + "/tmp")
fs = SafeFS([root])


def score(path):
    filt = f"[0:v]scale={W0}:{H0}:flags=bicubic,format=rgb24[a];[a][1:v]"
    out = {}
    for name in ("ssim", "psnr"):
        p = subprocess.run([FF, "-hide_banner", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W0}x{H0}",
                            "-r", "30", "-i", ref, "-lavfi", filt + name, "-f", "null", "-"], capture_output=True, env=env)
        line = [l for l in p.stderr.decode(errors="replace").splitlines() if ("SSIM" in l or "PSNR" in l)][-1]
        out[name] = float(line.split("All:" if name == "ssim" else "average:")[1].split()[0])
    return out


def export(name, edge, crf_name, preset="BEST", gop_s=10):
    size = (W0, H0) if edge >= W0 else output_size(W0, H0, edge)
    rz = Resizer()
    old_find, old_crf = E.find_ffmpeg, dict(E.BLENDER_CRF)
    E.find_ffmpeg = lambda p="": None
    E.BLENDER_CRF["good"] = crf_name
    job_src = open(os.path.join(os.path.dirname(E.__file__), "..", "blender_encode_job.py")).read()
    try:
        if preset != "BEST" or gop_s != 10:          # 1.0.0 settings for the baseline
            patched = job_src.replace("'BEST'", repr(preset)).replace("10 * fps", f"{gop_s} * fps")
            open(os.path.join(os.path.dirname(E.__file__), "..", "blender_encode_job.py"), "w").write(patched)
        job = E.ExportJob(fs, (im if size == (W0, H0) else rz.resize(im, *size) for im in src[:len(ids)]),
                          len(ids) + 60, size, f"{root}/{name}.mp4", ExportSettings(), SessionSettings(quality="good"),
                          root + "/tmp", blender_bin="D:/Blender/5/blender.exe").start()
        job.thread.join(600)
    finally:
        E.find_ffmpeg = old_find
        E.BLENDER_CRF.clear()
        E.BLENDER_CRF.update(old_crf)
        open(os.path.join(os.path.dirname(E.__file__), "..", "blender_encode_job.py"), "w").write(job_src)
    mb = os.path.getsize(f"{root}/{name}.mp4") / 2**20
    q = score(f"{root}/{name}.mp4")
    print(f"{name:30} {size[0]}x{size[1]}  {mb:5.2f} MB   SSIM {q['ssim']:.4f}   PSNR {q['psnr']:5.2f} dB", flush=True)


print(f"{len(ids)} frames (+60 hold), source {W0}x{H0}, Blender's own encoder")
export("v100_1920_MEDIUM_GOOD_gop2", 1920, "MEDIUM", preset="GOOD", gop_s=2)
export("v120_1600_LOW", 1600, "LOW")
export("mid_1600_MEDIUM", 1600, "MEDIUM")
export("mid_1600_HIGH", 1600, "HIGH")
export("mid_1920_LOW", 1920, "LOW")
export("mid_1920_MEDIUM", 1920, "MEDIUM")
os.remove(ref)
