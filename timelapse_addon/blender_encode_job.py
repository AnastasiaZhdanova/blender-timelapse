# Runs inside a *separate* background Blender (factory startup, throwaway scene):
#   blender --background --factory-startup --python blender_encode_job.py -- \
#       <png_dir> <out.mp4> <w> <h> <fps> <crf> <codec>
# Never touches the user's file. Exits with code 1 on failure.
import os
import sys

import bpy


def main():
    a = sys.argv[sys.argv.index("--") + 1:]
    src, out, w, h, fps, crf, codec = a[0], a[1], int(a[2]), int(a[3]), int(a[4]), a[5], a[6]
    files = sorted(f for f in os.listdir(src) if f.endswith(".png"))
    if not files:
        raise RuntimeError("no frames")
    sc = bpy.context.scene
    se = sc.sequence_editor_create()
    coll = se.strips if hasattr(se, "strips") else se.sequences
    strip = coll.new_image(name="frames", filepath=os.path.join(src, files[0]), channel=1, frame_start=1)
    for f in files[1:]:
        strip.elements.append(f)
    sc.frame_start, sc.frame_end = 1, len(files)
    r = sc.render
    r.fps, r.fps_base = fps, 1.0
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    if hasattr(r.image_settings, "media_type"):          # Blender 5.x
        r.image_settings.media_type = 'VIDEO'
    r.image_settings.file_format = 'FFMPEG'
    r.ffmpeg.format = 'MPEG4'
    r.ffmpeg.codec = codec
    r.ffmpeg.constant_rate_factor = crf
    r.ffmpeg.ffmpeg_preset = 'GOOD'
    r.ffmpeg.gopsize = 2 * fps
    r.use_file_extension = False
    r.filepath = out
    bpy.ops.render.render(animation=True)
    if not os.path.exists(out):
        raise RuntimeError("no output written")


try:
    main()
except Exception as e:
    print("ENCODE_ERROR", repr(e), file=sys.stderr, flush=True)
    sys.stdout.flush()
    os._exit(1)
