# Runs inside a *separate* background Blender (factory startup, throwaway scene). Never touches the
# user's file. Exits with code 1 on failure.
#   images mode:  ... -- <png_dir> <out.mp4> <w> <h> <fps> <crf> <codec>
#   concat mode:  ... -- concat <parts_list.txt> <out.mp4> <w> <h> <fps> <crf> <codec>
# (concat joins movie parts back to back and encodes once more; used by the chunked fallback.)
import os
import sys

import bpy


def strips_of(se):
    return se.strips if hasattr(se, "strips") else se.sequences


def configure_output(sc, out, w, h, fps, crf, codec, n_frames):
    sc.frame_start, sc.frame_end = 1, n_frames
    r = sc.render
    r.fps, r.fps_base = fps, 1.0
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    if hasattr(r.image_settings, "media_type"):          # Blender 5.x
        r.image_settings.media_type = 'VIDEO'
    r.image_settings.file_format = 'FFMPEG'
    r.ffmpeg.format = 'MPEG4'
    r.ffmpeg.codec = codec
    r.ffmpeg.constant_rate_factor = crf
    r.ffmpeg.ffmpeg_preset = 'BEST'              # slower, smaller (D33)
    r.ffmpeg.gopsize = 10 * fps                  # keyframe every 10 s
    r.use_file_extension = False
    r.filepath = out


def images(src, out, w, h, fps, crf, codec):
    files = sorted(f for f in os.listdir(src) if f.endswith(".png"))
    if not files:
        raise RuntimeError("no frames")
    sc = bpy.context.scene
    strip = strips_of(sc.sequence_editor_create()).new_image(
        name="frames", filepath=os.path.join(src, files[0]), channel=1, frame_start=1)
    for f in files[1:]:
        strip.elements.append(f)
    configure_output(sc, out, w, h, fps, crf, codec, len(files))


def concat(list_file, out, w, h, fps, crf, codec):
    with open(list_file, encoding="utf-8") as f:
        parts = [l.strip() for l in f if l.strip()]
    sc = bpy.context.scene
    coll = strips_of(sc.sequence_editor_create())
    start = 1
    for i, part in enumerate(parts):
        s = coll.new_movie(name=f"part{i}", filepath=part, channel=1, frame_start=start)
        start += s.frame_final_duration
    configure_output(sc, out, w, h, fps, crf, codec, start - 1)


def main():
    a = sys.argv[sys.argv.index("--") + 1:]
    if a[0] == "concat":
        concat(a[1], a[2], int(a[3]), int(a[4]), int(a[5]), a[6], a[7])
        out = a[2]
    else:
        images(a[0], a[1], int(a[2]), int(a[3]), int(a[4]), a[5], a[6])
        out = a[1]
    bpy.ops.render.render(animation=True)
    if not os.path.exists(out):
        raise RuntimeError("no output written")


try:
    main()
except Exception as e:
    print("ENCODE_ERROR", repr(e), file=sys.stderr, flush=True)
    sys.stdout.flush()
    os._exit(1)
