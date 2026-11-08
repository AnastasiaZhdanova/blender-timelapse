"""Reads Blender's undo stack (decision D4).

WindowManager.print_undo_steps() prints to C stdout. We redirect file descriptor 1 to a file in
our storage tmp folder for the duration of the call, flush the C runtime, restore fd 1 and parse.
Only called on the main thread, at settle time (not periodically). ~0.2 ms (Blender 5.1.2).
Any failure raises; the caller falls back to "undo removal unavailable".
"""
import ctypes
import os
import sys

import bpy

from ..core.undo_parse import parse_undo_steps

_crt = None


def _flush_c_stdout():
    global _crt
    if _crt is None:
        if sys.platform == "win32":
            _crt = ctypes.CDLL("ucrtbase")
        else:
            _crt = ctypes.CDLL(None)
    _crt.fflush(None)


def available():
    wm = bpy.context.window_manager
    return wm is not None and hasattr(wm, "print_undo_steps")


def read(tmp_dir, fs):
    """Returns (addrs, active, steps). Raises on any problem."""
    path = os.path.join(tmp_dir, "undo_steps.txt")
    fs.check(path)
    os.makedirs(tmp_dir, exist_ok=True)
    wm = bpy.context.window_manager
    sys.stdout.flush()
    _flush_c_stdout()
    saved = os.dup(1)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    try:
        os.dup2(fd, 1)
        try:
            wm.print_undo_steps()
            _flush_c_stdout()
        finally:
            os.dup2(saved, 1)
    finally:
        os.close(fd)
        os.close(saved)
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    steps, active = parse_undo_steps(text)
    return [s[0] for s in steps], active, steps
