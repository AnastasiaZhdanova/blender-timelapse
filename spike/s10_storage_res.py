# S10: session storage vs recording resolution and keyframe predictor, on a real session.
#   <blender python> -I spike/s10_storage_res.py <session_dir>
import json, os, sys, time, zlib
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from timelapse_addon.core.session import SessionReader, FrameIndex   # noqa: E402
from timelapse_addon.core.imaging import Resizer, output_size        # noqa: E402
from timelapse_addon.core import codec                               # noqa: E402

sd = sys.argv[1]
ev = [json.loads(l) for l in open(os.path.join(sd, "timeline.jsonl"))]
rd = SessionReader(sd)
fr = [e for e in ev if e["e"] == "frame"]
for e in fr:
    rd.index[e["id"]] = FrameIndex(e["seg"], e["off"], e["len"], e["base"], e["chain"], e["hash"])
kinds = {e["id"]: e["kind"] for e in fr}
imgs = [(kinds[e["id"]], rd.decode(e["id"]).copy()) for e in fr]
H0, W0 = imgs[0][1].shape[:2]


def sub_filter(a):
    """PNG 'sub' predictor per row (lossless, reversible): byte - left byte of same channel."""
    out = a.copy()
    out[:, 1:] -= a[:, :-1]            # uint8 wraparound
    return out


def encode(img, prev, use_sub):
    r = None if prev is None else codec.dirty_rect(img, prev)
    if prev is not None and r is None:
        return 40
    if prev is None or (r[2] - r[0]) * (r[3] - r[1]) > 0.5 * img.size / 3:
        data = sub_filter(img) if use_sub else img
        return len(zlib.compress(np.ascontiguousarray(data).tobytes(), 3))
    x0, y0, x1, y1 = r
    patch = np.bitwise_xor(img[y0:y1, x0:x1], prev[y0:y1, x0:x1])
    return len(zlib.compress(patch.tobytes(), 3))


print(f"session frames {len(imgs)} stored size {W0}x{H0}; on disk now",
      round(sum(os.path.getsize(os.path.join(sd, f)) for f in os.listdir(sd) if f.endswith('.bin')) / 2**20, 1), "MB")
for edge in (W0, 1600, 1280):
    w, h = output_size(W0, H0, edge) if edge != W0 else (W0, H0)
    rz = Resizer()
    scaled = [(k, im if (w, h) == (W0, H0) else rz.resize(im, w, h)) for k, im in imgs]
    for use_sub in (False, True):
        t = time.perf_counter()
        sizes = {"view": [], "action": []}
        prev = None
        for k, im in scaled:
            n = encode(im, prev, use_sub)
            sizes["view" if k == "view" else "action"].append(n)
            prev = im
        ms = (time.perf_counter() - t) * 1000 / len(scaled)
        tot = sum(sum(v) for v in sizes.values())
        print(f"{w}x{h} sub={use_sub!s:5}  total {tot / 2**20:6.1f} MB   view avg {np.mean(sizes['view']) / 1024:6.0f} KB"
              f"   action avg {np.mean(sizes['action']) / 1024:5.0f} KB   encode {ms:5.1f} ms/frame", flush=True)
rd.close()
