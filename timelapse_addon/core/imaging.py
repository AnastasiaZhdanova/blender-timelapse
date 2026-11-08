"""Image helpers (numpy only): output size, letterbox fit, fast cached bilinear resize, PNG write."""
import struct
import zlib

import numpy as np


def even(n):
    return max(2, int(n) // 2 * 2)


def output_size(src_w, src_h, long_edge):
    """Session output size: source aspect inside the tier, even dimensions (yuv420p)."""
    if src_w <= 0 or src_h <= 0:
        raise ValueError("empty source")
    s = long_edge / max(src_w, src_h)
    return even(src_w * s), even(src_h * s)


def fit_rect(src_w, src_h, dst_w, dst_h):
    """Letterbox: (x, y, w, h) of the source scaled into dst keeping aspect."""
    s = min(dst_w / src_w, dst_h / src_h)
    w, h = max(1, int(round(src_w * s))), max(1, int(round(src_h * s)))
    return (dst_w - w) // 2, (dst_h - h) // 2, w, h


class Resizer:
    """Bilinear resize with cached index/weight tables per (src, dst) size."""

    def __init__(self):
        self._key = None
        self._tab = None

    def _tables(self, sh, sw, dh, dw):
        key = (sh, sw, dh, dw)
        if key != self._key:
            ys = (np.arange(dh, dtype=np.float32) + 0.5) * (sh / dh) - 0.5
            xs = (np.arange(dw, dtype=np.float32) + 0.5) * (sw / dw) - 0.5
            ys = np.clip(ys, 0, sh - 1)
            xs = np.clip(xs, 0, sw - 1)
            y0 = ys.astype(np.int32)
            x0 = xs.astype(np.int32)
            y1 = np.minimum(y0 + 1, sh - 1)
            x1 = np.minimum(x0 + 1, sw - 1)
            fy = (ys - y0)[:, None, None].astype(np.float32)
            fx = (xs - x0)[None, :, None].astype(np.float32)
            self._key, self._tab = key, (y0, y1, x0, x1, fy, fx)
        return self._tab

    def resize(self, img, dw, dh):
        sh, sw = img.shape[:2]
        if (sw, sh) == (dw, dh):
            return np.ascontiguousarray(img)
        y0, y1, x0, x1, fy, fx = self._tables(sh, sw, dh, dw)
        top = img[y0]
        bot = img[y1]
        a = top[:, x0].astype(np.float32)
        b = top[:, x1].astype(np.float32)
        c = bot[:, x0].astype(np.float32)
        d = bot[:, x1].astype(np.float32)
        a += (b - a) * fx
        c += (d - c) * fx
        a += (c - a) * fy
        a += 0.5
        return a.astype(np.uint8)


def letterbox(img, dw, dh, resizer, bg=(0, 0, 0)):
    """Fit img (h, w, 3) into a (dh, dw, 3) canvas keeping aspect."""
    sh, sw = img.shape[:2]
    if (sw, sh) == (dw, dh):
        return np.ascontiguousarray(img)
    x, y, w, h = fit_rect(sw, sh, dw, dh)
    out = np.empty((dh, dw, 3), dtype=np.uint8)
    out[:] = bg
    out[y:y + h, x:x + w] = resizer.resize(img, w, h)
    return out


def png_bytes(img_rgb, level=1):
    """Minimal PNG encoder (RGB, filter 0), used for the export fallback's temporary images."""
    h, w = img_rgb.shape[:2]
    rows = np.empty((h, w * 3 + 1), dtype=np.uint8)
    rows[:, 0] = 0
    rows[:, 1:] = np.ascontiguousarray(img_rgb).reshape(h, w * 3)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows.tobytes(), level)) + chunk(b"IEND", b""))
