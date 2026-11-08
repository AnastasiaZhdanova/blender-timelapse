# Windows window capture through GDI via ctypes (spike). No dependencies.
# Methods: 'bitblt_client' (BitBlt from the window's client DC) and
#          'printwindow' (PrintWindow with PW_RENDERFULLCONTENT).
import ctypes, os
from ctypes import wintypes
import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

SRCCOPY = 0x00CC0020
PW_CLIENTONLY = 0x1
PW_RENDERFULLCONTENT = 0x2
DIB_RGB_COLORS = 0

user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetDpiForWindow.argtypes = [wintypes.HWND]
user32.GetDpiForWindow.restype = wintypes.UINT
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
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]


def blender_hwnds():
    """Top-level visible GHOST windows of this process."""
    pid = os.getpid()
    out = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            out.append((hwnd, buf.value))
        return True
    user32.EnumWindows(PROC(cb), 0)
    return out


def client_size(hwnd):
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


class Grabber:
    """Reusable DIB section of fixed size; grab() fills self.arr (h, w, 4) BGRA top-down."""

    def __init__(self, hwnd, w, h):
        self.hwnd, self.w, self.h = hwnd, w, h
        self.hdc_win = user32.GetDC(hwnd)
        self.memdc = gdi32.CreateCompatibleDC(self.hdc_win)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth, bmi.biHeight = w, -h          # negative = top-down rows
        bmi.biPlanes, bmi.biBitCount = 1, 32
        self.bits = ctypes.c_void_p()
        self.hbmp = gdi32.CreateDIBSection(self.memdc, ctypes.byref(bmi), DIB_RGB_COLORS,
                                           ctypes.byref(self.bits), None, 0)
        self.old = gdi32.SelectObject(self.memdc, self.hbmp)
        self.arr = np.zeros((h, w, 4), dtype=np.uint8)

    def grab(self, method="bitblt_client", x=0, y=0):
        if method == "bitblt_client":
            ok = gdi32.BitBlt(self.memdc, 0, 0, self.w, self.h, self.hdc_win, x, y, SRCCOPY)
        else:
            ok = user32.PrintWindow(self.hwnd, self.memdc, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
        ctypes.memmove(self.arr.ctypes.data, self.bits, self.w * self.h * 4)
        return bool(ok)

    def close(self):
        gdi32.SelectObject(self.memdc, self.old)
        gdi32.DeleteObject(self.hbmp)
        gdi32.DeleteDC(self.memdc)
        user32.ReleaseDC(self.hwnd, self.hdc_win)
