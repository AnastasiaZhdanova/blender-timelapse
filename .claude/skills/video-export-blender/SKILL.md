---
name: video-export-blender
description: How the add-on turns a session's live frames into a Full length mp4, covering resolution tiers and even dimensions, encoder options (Blender's own FFmpeg, a bundled ffmpeg binary, or a user-provided ffmpeg), quality presets, H.264 and HEVC, hardware encoders, the Save dialog that defaults to drive D:, progress, cancel and failure handling. Use this skill when implementing or tuning export, choosing encoder flags, or debugging playback or encoding problems.
---

# Video export

Export produces the **Full length** video only. There is no 30-second mode.

## Input and timing
Live frames from the timeline in sequence order. Every frame lasts `1 / playback_fps`
seconds (default 30 fps); real working time is not preserved. Hold the last frame for
`hold_last_frame_s`.

## Output size
Resolution tier = maximum long edge: `1080p -> 1920`, `1440p -> 2560`, `4k -> 3840`.
Dimensions follow the capture aspect ratio inside the tier, rounded down to even numbers
(yuv420p needs even sizes). Frames are already stored at this size, so export is a pure
encode.

## Encoder options (spike S7 decides, recommend in this order if viable)
A. **Bundled ffmpeg binary** shipped through an extension wheel (verify `wheels` support,
   size and licensing). Feed frames through stdin, supports GPU encoders if the build has
   them. Pipe raw frames (`-f rawvideo -pix_fmt rgb24 -s WxH -r fps -i -`).
B. **User-provided ffmpeg** path in Preferences (auto-detect on PATH). Same pipeline.
C. **Blender's own FFmpeg** through a movie render of an image sequence. No dependencies, but
   needs frames as images and writes temp data; use only if A and B fail, and keep any
   temporary images on the storage drive, deleted immediately after.
Always decode segments sequentially in the export worker (never on the main thread).

## Presets (starting points, tune in S7)
| quality | H.264 (libx264) | HEVC (libx265) |
|---|---|---|
| good | `-crf 20 -preset veryfast` | `-crf 24 -preset veryfast` |
| high | `-crf 17 -preset medium` | `-crf 21 -preset medium` |
| max  | `-crf 14 -preset slow`   | `-crf 18 -preset slow` |
Common: `-pix_fmt yuv420p -movflags +faststart`; HEVC adds `-tag:v hvc1`. Output `.mp4`.

## Hardware encoders
Detect by running a 1-second test encode, not by name. Windows candidates: `h264_nvenc`,
`h264_qsv`, `h264_amf` and the `hevc_` variants. Preference "Use GPU encoder when available",
software fallback. Benchmark speed and quality (SSIM or VMAF against software at equal
bitrate) and adopt only for a clear win. GPU encoding runs at export time, not while the
artist works, so it cannot compete with viewport drawing.

## Save dialog (always)
- Every export opens the file browser (the standard export helper operator, verify) with a
  suggested name `<blend-name>-timelapse.mp4`.
- The default folder is on **D:** (for example `D:\Timelapse\Exports`), else the fixed
  non-system drive with the most free space. Never default to C:. If the user picks C:,
  allow it with a one-line warning in the status line.
- Write `<name>.partial` in the chosen folder and rename on success; delete partials on
  cancel or failure.

## Progress and errors
Run ffmpeg with machine-readable progress, update the status line ("Exporting 43 %") from a
timer, support cancel (kill the process, delete the partial). Show the last stderr lines
in the Preferences log on failure. Recording may continue during export; the export covers
the timeline as of the click.

## Tests
Dimension math (odd sizes, portrait, extreme aspect), command builder, and an integration
test: 60 synthetic frames -> export -> `ffprobe` shows duration = frames / fps + hold,
codec, pix_fmt and even dimensions. Failure tests: ffmpeg missing, disk full, cancel.
