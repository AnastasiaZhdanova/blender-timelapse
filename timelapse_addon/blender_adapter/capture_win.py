"""Windows window capture via GDI (decision D3). ctypes only, no dependencies.

BitBlt from the Blender window's own DC copies the window's surface (verified 5.1.2: works on
OpenGL and Vulkan, when covered by other windows, partly off-screen, on a second monitor; the
client size is 0x0 while minimized). Coordinates: client area, origin top-left; Blender window
coordinates map 1:1 (origin bottom-left).
"""
import ctypes
import os
import sys
from ctypes import wintypes

import numpy as np

AVAILABLE = sys.platform == "win32"

if AVAILABLE:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    SRCCOPY = 0x00CC0020

    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    _ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def process_windows():
    """Visible top-level Blender (GHOST) windows of this process: [(hwnd, client_w, client_h)]."""
    pid, out = os.getpid(), []

    def cb(hwnd, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value.startswith("GHOST"):
                w, h = client_size(hwnd)
                out.append((hwnd, w, h))
        return True
    user32.EnumWindows(_ENUMPROC(cb), 0)
    return out


def client_size(hwnd):
    r = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(r)):
        return 0, 0
    return r.right - r.left, r.bottom - r.top


def is_minimized(hwnd):
    return bool(user32.IsIconic(hwnd))


def is_window(hwnd):
    return bool(user32.IsWindow(hwnd))


def cursor_in_client(hwnd):
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)) or not user32.ScreenToClient(hwnd, ctypes.byref(pt)):
        return None
    return pt.x, pt.y


class Grabber:
    """One reusable DIB section of a fixed size. grab() fills .arr (h, w, 4) BGRA, top-down."""

    def __init__(self, hwnd, w, h):
        self.hwnd, self.w, self.h = hwnd, w, h
        self.hdc_win = self.memdc = self.hbmp = self.old = None
        self.hdc_win = user32.GetDC(hwnd)
        if not self.hdc_win:
            raise OSError("GetDC failed")
        try:
            self.memdc = gdi32.CreateCompatibleDC(self.hdc_win)
            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth, bmi.biHeight, bmi.biPlanes, bmi.biBitCount = w, -h, 1, 32
            bits = ctypes.c_void_p()
            self.hbmp = gdi32.CreateDIBSection(self.memdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
            if not self.hbmp:
                raise OSError("CreateDIBSection failed")
            self.old = gdi32.SelectObject(self.memdc, self.hbmp)
            # numpy view of the DIB memory (valid until close())
            buf = (ctypes.c_uint8 * (w * h * 4)).from_address(bits.value)
            self.arr = np.ctypeslib.as_array(buf).reshape(h, w, 4)
        except Exception:
            self.close()
            raise

    def grab(self, x=0, y=0):
        """Copy the client rect starting at (x, y) into .arr. Returns False on failure."""
        return bool(gdi32.BitBlt(self.memdc, 0, 0, self.w, self.h, self.hdc_win, x, y, SRCCOPY))

    def close(self):
        if self.memdc:
            if self.old:
                gdi32.SelectObject(self.memdc, self.old)
            gdi32.DeleteDC(self.memdc)
        if self.hbmp:
            gdi32.DeleteObject(self.hbmp)
        if self.hdc_win:
            user32.ReleaseDC(self.hwnd, self.hdc_win)
        self.hdc_win = self.memdc = self.hbmp = self.old = None
        self.arr = None
