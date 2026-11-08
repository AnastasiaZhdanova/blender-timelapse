"""Frame codec: dirty-rectangle XOR delta against a base frame + zlib (decision D6).

Record layout (little endian):
    magic 'TLF1' | frame_id u32 | base_id u32 (0 = keyframe) | w u16 | h u16 |
    x0 u16 | y0 u16 | x1 u16 | y1 u16 | payload_len u32 | crc32 u32 | payload (zlib)
For a keyframe the rectangle is the whole frame and the payload is the raw RGB image.
For a delta the payload is XOR(frame, base) inside the rectangle; an empty rectangle
(x0 == x1) means "identical to the base".
Images are numpy uint8 arrays of shape (h, w, 3).
"""
import struct
import zlib

import numpy as np

MAGIC = b"TLF1"
HEADER = struct.Struct("<4sIIHHHHHHII")
LEVEL = 3


class CodecError(ValueError):
    pass


def dirty_rect(a, b):
    """Bounding box (x0, y0, x1, y1) of pixels that differ, or None if identical."""
    diff = np.any(a != b, axis=2)
    rows = np.flatnonzero(diff.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(diff.any(axis=0))
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def encode(frame_id, img, base_id=0, base_img=None, level=LEVEL):
    h, w = img.shape[:2]
    if img.dtype != np.uint8 or img.ndim != 3 or img.shape[2] != 3:
        raise CodecError("expected uint8 RGB image")
    if base_img is None or base_id == 0:
        base_id = 0
        x0, y0, x1, y1 = 0, 0, w, h
        raw = np.ascontiguousarray(img).tobytes()
    else:
        if base_img.shape != img.shape:
            raise CodecError("base size differs")
        r = dirty_rect(img, base_img)
        if r is None:
            x0 = y0 = x1 = y1 = 0
            raw = b""
        else:
            x0, y0, x1, y1 = r
            if (x1 - x0) * (y1 - y0) > 0.5 * w * h:
                # Whole-image change (view motion): a keyframe is smaller than the XOR delta and
                # faster to encode (Phase 2 measurement: 626 KB vs 722 KB at 1080p).
                return encode(frame_id, img, 0, None, level)
            raw = np.bitwise_xor(img[y0:y1, x0:x1], base_img[y0:y1, x0:x1]).tobytes()
    payload = zlib.compress(raw, level)
    head = HEADER.pack(MAGIC, frame_id, base_id, w, h, x0, y0, x1, y1, len(payload),
                       zlib.crc32(payload) & 0xffffffff)
    return head + payload


def read_header(blob):
    if len(blob) < HEADER.size:
        raise CodecError("truncated header")
    magic, fid, base, w, h, x0, y0, x1, y1, plen, crc = HEADER.unpack_from(blob, 0)
    if magic != MAGIC:
        raise CodecError("bad magic")
    return {"id": fid, "base": base, "w": w, "h": h, "rect": (x0, y0, x1, y1), "plen": plen, "crc": crc}


def decode(blob, base_img=None):
    hd = read_header(blob)
    payload = blob[HEADER.size:HEADER.size + hd["plen"]]
    if len(payload) != hd["plen"] or (zlib.crc32(payload) & 0xffffffff) != hd["crc"]:
        raise CodecError(f"corrupt payload for frame {hd['id']}")
    raw = zlib.decompress(payload)
    w, h = hd["w"], hd["h"]
    x0, y0, x1, y1 = hd["rect"]
    if hd["base"] == 0:
        return np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
    if base_img is None or base_img.shape != (h, w, 3):
        raise CodecError(f"frame {hd['id']} needs base {hd['base']}")
    out = base_img.copy()
    if x1 > x0 and y1 > y0:
        patch = np.frombuffer(raw, dtype=np.uint8).reshape(y1 - y0, x1 - x0, 3)
        out[y0:y1, x0:x1] ^= patch
    return out
