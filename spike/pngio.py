# Minimal PNG writer (spike only) so we never create Blender image datablocks.
import struct
import zlib


def write_png(path, rgba_bottom_up, w, h):
    import numpy as np
    a = np.ascontiguousarray(rgba_bottom_up[::-1, :, :4])  # GPU rows are bottom-up
    raw = b"".join(b"\x00" + a[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 3))
                + chunk(b"IEND", b""))
