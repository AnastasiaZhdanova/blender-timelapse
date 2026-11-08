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


def _axis(n_src, n_dst):
    """Sample positions for one axis: left index, right index, right weight in 1/256 units."""
    pos = (np.arange(n_dst, dtype=np.float64) + 0.5) * (n_src / n_dst) - 0.5
    pos = np.clip(pos, 0, n_src - 1)
    i0 = pos.astype(np.intp)
    i1 = np.minimum(i0 + 1, n_src - 1)
    w = np.rint((pos - i0) * 256).astype(np.uint16)
    return i0, i1, w


class Resizer:
    """Bilinear resize, separable, 8-bit fixed point (uint16 math), cached tables per size.
    Phase 2: ~4-6x faster than the float32 version it replaced; results within 1 level."""

    def __init__(self):
        self._key = None
        self._tab = None

    def _tables(self, sh, sw, dh, dw):
        key = (sh, sw, dh, dw)
        if key != self._key:
            x0, x1, wx = _axis(sw, dw)
            y0, y1, wy = _axis(sh, dh)
            self._key = key
            self._tab = (x0, x1, wx[None, :, None], (256 - wx)[None, :, None],
                         y0, y1, wy[:, None, None], (256 - wy)[:, None, None])
        return self._tab

    def resize(self, img, dw, dh, channels=None):
        """channels: optional channel index list applied while reading (e.g. [2, 1, 0] for BGRA->RGB),
        fused into the first pass instead of a separate copy."""
        sh, sw = img.shape[:2]
        if (sw, sh) == (dw, dh):
            return np.ascontiguousarray(img if channels is None else img[:, :, channels])
        x0, x1, wx, wx_inv, y0, y1, wy, wy_inv = self._tables(sh, sw, dh, dw)
        if channels is not None:
            ch = np.asarray(channels)
            top = img[y0][:, :, ch].astype(np.uint16)
            bot = img[y1][:, :, ch].astype(np.uint16)
            return self._finish(top, bot, x0, x1, wx, wx_inv, wy, wy_inv)
        # vertical pass first on the rows we need (fewer rows when shrinking), then horizontal
        top = img[y0].astype(np.uint16)
        bot = img[y1].astype(np.uint16)
        return self._finish(top, bot, x0, x1, wx, wx_inv, wy, wy_inv)

    @staticmethod
    def _finish(top, bot, x0, x1, wx, wx_inv, wy, wy_inv):
        top *= wy_inv
        bot *= wy
        top += bot
        top += 128
        top >>= 8                                  # (dh, sw, c), values 0..255
        left = top[:, x0]
        left *= wx_inv
        right = top[:, x1]
        right *= wx
        left += right
        left += 128
        left >>= 8
        return left.astype(np.uint8)



def letterbox(img, dw, dh, resizer, bg=(0, 0, 0), channels=None):
    """Fit img (h, w, c) into a (dh, dw, 3) canvas keeping aspect. channels: see Resizer.resize."""
    sh, sw = img.shape[:2]
    if (sw, sh) == (dw, dh):
        return np.ascontiguousarray(img if channels is None else img[:, :, channels])
    x, y, w, h = fit_rect(sw, sh, dw, dh)
    out = np.empty((dh, dw, 3), dtype=np.uint8)
    out[:] = bg
    out[y:y + h, x:x + w] = resizer.resize(img, w, h, channels=channels)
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
