import zlib

import numpy as np

from _compat import raises
from timelapse_addon.core import codec
from timelapse_addon.core.imaging import output_size, fit_rect, letterbox, Resizer, png_bytes


def img(h=40, w=64, seed=0):
    return np.random.default_rng(seed).integers(0, 255, (h, w, 3), dtype=np.uint8)


def test_keyframe_roundtrip():
    a = img()
    assert np.array_equal(codec.decode(codec.encode(1, a)), a)


def test_delta_roundtrip_and_small_rect():
    a = img()
    b = a.copy()
    b[10:12, 20:25] = 7
    blob = codec.encode(2, b, 1, a)
    hd = codec.read_header(blob)
    assert hd["base"] == 1 and hd["rect"] == (20, 10, 25, 12)
    assert np.array_equal(codec.decode(blob, a), b)


def test_whole_image_change_becomes_keyframe():
    a, b = img(seed=1), img(seed=2)                  # every pixel differs
    blob = codec.encode(2, b, 1, a)
    assert codec.read_header(blob)["base"] == 0
    assert np.array_equal(codec.decode(blob), b)


def test_identical_delta_is_empty():
    a = img()
    blob = codec.encode(2, a, 1, a)
    assert codec.read_header(blob)["rect"] == (0, 0, 0, 0)
    assert np.array_equal(codec.decode(blob, a), a)


def test_corruption_detected():
    blob = bytearray(codec.encode(1, img()))
    blob[-1] ^= 0xFF
    with raises(codec.CodecError):
        codec.decode(bytes(blob))


def test_delta_without_base_fails_loudly():
    a = img()
    with raises(codec.CodecError):
        codec.decode(codec.encode(2, a, 1, a))


def test_output_size_even_and_tier():
    assert output_size(2880, 1694, 1920) == (1920, 1128)
    w, h = output_size(1001, 3001, 1920)
    assert h <= 1920 and w % 2 == 0 and h % 2 == 0


def test_fit_rect_letterbox():
    assert fit_rect(200, 100, 100, 100) == (0, 25, 100, 50)


def test_letterbox_shape_and_resize_values():
    r = Resizer()
    a = np.full((50, 80, 3), 100, dtype=np.uint8)
    out = letterbox(a, 64, 64, r)
    assert out.shape == (64, 64, 3)
    assert out[32, 32, 0] == 100 and out[0, 0, 0] == 0


def _float_bilinear(img, dw, dh):
    sh, sw = img.shape[:2]
    ys = np.clip((np.arange(dh) + 0.5) * (sh / dh) - 0.5, 0, sh - 1)
    xs = np.clip((np.arange(dw) + 0.5) * (sw / dw) - 0.5, 0, sw - 1)
    y0, x0 = ys.astype(int), xs.astype(int)
    y1, x1 = np.minimum(y0 + 1, sh - 1), np.minimum(x0 + 1, sw - 1)
    fy, fx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    a = img.astype(np.float64)
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return top * (1 - fy) + bot * fy


def test_fixed_point_resize_matches_float_reference():
    src = img(301, 517, seed=3)
    for dw, dh in ((256, 149), (517, 301), (900, 524), (100, 60)):
        out = Resizer().resize(src, dw, dh)
        ref = _float_bilinear(src, dw, dh)
        assert out.shape == (dh, dw, 3) and out.dtype == np.uint8
        assert np.abs(out.astype(int) - ref).max() <= 2


def test_png_bytes_valid():
    data = png_bytes(img(4, 5))
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
    assert len(zlib.decompress(idat)) == 4 * (5 * 3 + 1)
