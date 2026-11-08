# S6: frame storage options on real captured sequences. Pure Python + numpy + zlib.
#   <blender python> -I spike/s6_storage.py D:/TimelapseSpike/frames/s6_sculpt_long [crop]
import sys, os, glob, zlib, struct, time, json
import numpy as np


def read_png(path):
    """Decoder for the spike's own PNGs (8-bit RGBA, filter 0 only)."""
    d = open(path, "rb").read()
    pos, idat, w, h = 8, [], None, None
    while pos < len(d):
        ln, typ = struct.unpack(">I4s", d[pos:pos + 8])
        body = d[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        elif typ == b"IDAT":
            idat.append(body)
        pos += 12 + ln
    raw = np.frombuffer(zlib.decompress(b"".join(idat)), dtype=np.uint8).reshape(h, w * 4 + 1)
    return raw[:, 1:].reshape(h, w, 4)


def resize(img, W, H):
    """Separable bilinear resize (offline only)."""
    h, w = img.shape[:2]
    ys = np.linspace(0, h - 1, H)
    xs = np.linspace(0, w - 1, W)
    y0 = np.floor(ys).astype(int); y1 = np.minimum(y0 + 1, h - 1); fy = (ys - y0)[:, None, None]
    x0 = np.floor(xs).astype(int); x1 = np.minimum(x0 + 1, w - 1); fx = (xs - x0)[None, :, None]
    a = img.astype(np.float32)
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return (top * (1 - fy) + bot * fy + 0.5).astype(np.uint8)


def fit_even(w, h, long_edge=1920):
    s = long_edge / max(w, h)
    return int(w * s) // 2 * 2, int(h * s) // 2 * 2


src = sys.argv[1]
crop = len(sys.argv) > 2 and sys.argv[2] == "crop"
files = sorted(glob.glob(os.path.join(src, "*_full.png")))
frames = []
for f in files:
    img = read_png(f)[:, :, :3]
    if crop:   # approximate 3D viewport rectangle of the default Layout workspace
        h, w = img.shape[:2]
        img = img[int(h * 0.05):int(h * 0.90), int(w * 0.02):int(w * 0.82)]
    W, H = fit_even(img.shape[1], img.shape[0])
    if img.shape[1] != W or img.shape[0] != H:
        img = resize(img, W, H)
    frames.append(np.ascontiguousarray(img))
H, W = frames[0].shape[:2]
raw_bytes = frames[0].nbytes
res = {"src": os.path.basename(src), "crop": crop, "frames": len(frames), "size": [W, H], "raw_kb": raw_bytes // 1024}


def bench(name, encode, key_every=None):
    sizes, enc_ms, dec_ms = [], [], []
    prev = None
    for i, fr in enumerate(frames):
        is_key = prev is None or (key_every and i % key_every == 0)
        t = time.perf_counter()
        blob = encode(fr, None if is_key else prev)
        enc_ms.append((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        zlib.decompress(blob[1] if isinstance(blob, tuple) else blob)
        dec_ms.append((time.perf_counter() - t) * 1000)
        sizes.append(len(blob[1]) if isinstance(blob, tuple) else len(blob))
        prev = fr
    s = sorted(sizes)
    res[name] = {"avg_kb": round(sum(sizes) / len(sizes) / 1024, 1), "p50_kb": round(s[len(s) // 2] / 1024, 1),
                 "max_kb": round(s[-1] / 1024, 1), "enc_ms_avg": round(sum(enc_ms) / len(enc_ms), 2),
                 "dec_ms_avg": round(sum(dec_ms) / len(dec_ms), 2),
                 "total_mb_per_1000": round(sum(sizes) / len(sizes) * 1000 / 2**20, 1)}
    print(f"{name:28} avg {res[name]['avg_kb']:7.1f} KB  p50 {res[name]['p50_kb']:7.1f}  max {res[name]['max_kb']:7.1f}  "
          f"enc {res[name]['enc_ms_avg']:6.2f} ms  dec {res[name]['dec_ms_avg']:5.2f} ms", flush=True)


def full(level):
    return lambda fr, prev: zlib.compress(fr.tobytes(), level)


def xor(level):
    def e(fr, prev):
        if prev is None:
            return zlib.compress(fr.tobytes(), level)
        return zlib.compress(np.bitwise_xor(fr, prev).tobytes(), level)
    return e


def sub(level):
    def e(fr, prev):
        if prev is None:
            return zlib.compress(fr.tobytes(), level)
        return zlib.compress((fr - prev).tobytes(), level)     # uint8 wraparound
    return e


def rect(level):
    def e(fr, prev):
        if prev is None:
            return zlib.compress(fr.tobytes(), level)
        diff = np.any(fr != prev, axis=2)
        rows = np.flatnonzero(diff.any(axis=1))
        if rows.size == 0:
            return zlib.compress(b"", level)
        cols = np.flatnonzero(diff.any(axis=0))
        y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
        patch = np.bitwise_xor(fr[y0:y1, x0:x1], prev[y0:y1, x0:x1])
        return zlib.compress(struct.pack("<4H", y0, y1, x0, x1) + patch.tobytes(), level)
    return e


bench("zlib1_full", full(1))
bench("zlib3_full", full(3))
bench("zlib6_full", full(6))
bench("xor_zlib1_key60", xor(1), 60)
bench("xor_zlib3_key60", xor(3), 60)
bench("sub_zlib1_key60", sub(1), 60)
bench("rect_xor_zlib1_key60", rect(1), 60)
bench("rect_xor_zlib3_key60", rect(3), 60)
bench("xor_zlib1_key30", xor(1), 30)
bench("xor_zlib1_key120", xor(1), 120)
# changed-pixel fraction (how local the changes are)
fr_changed = [float(np.any(frames[i] != frames[i - 1], axis=2).mean()) for i in range(1, len(frames))]
res["changed_frac_p50"] = round(sorted(fr_changed)[len(fr_changed) // 2], 4)
res["changed_frac_max"] = round(max(fr_changed), 4)
print("changed pixel fraction p50", res["changed_frac_p50"], "max", res["changed_frac_max"])
out = f"D:/TimelapseSpike/logs/s6_{res['src']}{'_crop' if crop else ''}.json"
json.dump(res, open(out, "w"), indent=1)
