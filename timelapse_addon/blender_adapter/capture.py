"""Window-capture backend selection (decision D31). The engine only uses this module.

Contract every backend implements (see docs/PLATFORMS.md):
    AVAILABLE                       bool, False -> Record refuses with a message
    process_windows()               [(handle, client_w, client_h)] top-level Blender windows of this process
    client_size(handle)             (w, h) in pixels; (0, 0) when minimized
    is_minimized(handle)            bool
    is_window(handle)               bool, the handle is still valid
    cursor_in_client(handle)        (x, y) top-left origin, or None
    Grabber(handle, w, h)           .grab(x, y) -> bool fills .arr (h, w, 4) BGRA top-down; .close()
Windows: GDI BitBlt (capture_win). macOS and Linux: not implemented in this release.
"""
import sys

if sys.platform == "win32":
    from .capture_win import (AVAILABLE, Grabber, client_size, cursor_in_client,  # noqa: F401
                              is_minimized, is_window, process_windows)
else:
    AVAILABLE = False

    def process_windows():
        return []

    def client_size(handle):
        return 0, 0

    def is_minimized(handle):
        return True

    def is_window(handle):
        return False

    def cursor_in_client(handle):
        return None

    class Grabber:
        def __init__(self, *a, **k):
            raise OSError("window capture is not available on this platform yet")
