# Platforms

**Release 1.0: Windows x64 only** (owner decision D31). The manifest declares
`platforms = ["windows-x64"]`. Everything except window capture is platform-neutral: the pure
`core/` package, the undo reader (uses the C runtime's `fflush`, `ctypes.CDLL(None)` on POSIX),
the worker, storage (system-drive checks are Windows-specific and return False elsewhere), export
(ffmpeg or Blender's own encoder in a background process).

## Capture backend contract
`timelapse_addon/blender_adapter/capture.py` selects the backend; the engine uses only:

| Function | Meaning |
|---|---|
| `AVAILABLE` | False -> Record refuses with a message |
| `process_windows()` | top-level Blender windows of this process: `(handle, client_w, client_h)` |
| `client_size(h)`, `is_minimized(h)`, `is_window(h)` | window state |
| `cursor_in_client(h)` | cursor position, top-left origin, or None |
| `Grabber(h, w, h)` | `.grab(x, y)` fills `.arr` (h, w, 4) BGRA top-down; `.close()` releases everything |

Requirements carried over from Windows: a grab of the full window <= ~10 ms; works when the window
is covered; the captured pixels are what the artist sees (Blender's offscreen render shows stale
sculpt geometry, spike S4); never leaves OS resources behind (enable/disable x50 test).

## macOS plan (needs a Mac to implement and test)
- API: ScreenCaptureKit (`SCScreenshotManager.captureImage` with an `SCContentFilter` for the
  Blender window, macOS 14+). `CGWindowListCreateImage` is deprecated and no longer works on
  current macOS.
- Needs the user's Screen Recording permission (System Settings > Privacy). The first Record
  must explain this; without permission, Record refuses with a message.
- Access from Python: a tiny bridge is needed (PyObjC is not shipped with Blender; ctypes on the
  Objective-C runtime is possible but fragile). Evaluate shipping a small compiled helper per
  architecture (arm64, x64) as an extension wheel.
- Coordinates: Retina scale factor between points and pixels; check against `window.width`.
- Encoders: VideoToolbox (`h264_videotoolbox`) through ffmpeg.

## Linux plan
- X11: `XGetImage` / `XShmGetImage` on the Blender window through ctypes `libX11` (+ `libXext`
  for shared memory). Comparable to GDI; no permission prompt.
- Wayland: clients cannot read other surfaces; capture goes through the xdg-desktop-portal
  ScreenCast (PipeWire) with a user prompt per session. Blender often runs under XWayland, where
  the X11 path works; native Wayland would need the portal.
- Encoders: VAAPI / NVENC through ffmpeg.

## Test plan per platform
Unit tests run unchanged. Port `scripts/it_blender.py` cases (model, sculpt, motion, dialog,
resume, chaos) by replacing the Windows-only bits (subst drive, PowerShell snapshot).
