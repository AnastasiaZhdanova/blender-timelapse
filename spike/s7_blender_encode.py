# S7 option C: encode an image sequence with Blender's own FFmpeg in a separate background
# Blender process (factory startup, throwaway scene; never the user's file).
#   blender --background --factory-startup --python spike/s7_blender_encode.py -- <frames_dir> <out.mp4> [crf] [W H]
import bpy, sys, os, glob, time, json

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
crf = argv[2] if len(argv) > 2 else "MEDIUM"
W, H = (int(argv[3]), int(argv[4])) if len(argv) > 4 else (1920, 1128)
files = sorted(glob.glob(os.path.join(src, "*_full.png")))
res = {"frames": len(files), "crf": crf, "size": [W, H]}

sc = bpy.context.scene
r = sc.render
codec_items = [i.identifier for i in r.ffmpeg.bl_rna.properties["codec"].enum_items]
fmt_items = [i.identifier for i in r.ffmpeg.bl_rna.properties["format"].enum_items]
res["codecs"], res["formats"] = codec_items, fmt_items
res["crf_items"] = [i.identifier for i in r.ffmpeg.bl_rna.properties["constant_rate_factor"].enum_items]
res["preset_items"] = [i.identifier for i in r.ffmpeg.bl_rna.properties["ffmpeg_preset"].enum_items]

se = sc.sequence_editor_create()
coll = se.strips if hasattr(se, "strips") else se.sequences
res["strips_api"] = "strips" if hasattr(se, "strips") else "sequences"
t0 = time.perf_counter()
strip = coll.new_image(name="frames", filepath=files[0], channel=1, frame_start=1)
for f in files[1:]:
    strip.elements.append(os.path.basename(f))
res["build_strip_s"] = round(time.perf_counter() - t0, 2)
src_img = bpy.data.images.load(files[0])
sw, sh = src_img.size
s = min(W / sw, H / sh)
strip.transform.scale_x = strip.transform.scale_y = s      # letterbox fit; the add-on stores output-size frames
res["src_size"], res["scale"] = [sw, sh], round(s, 4)
bpy.data.images.remove(src_img)
res["strip_dir"] = strip.directory
sc.frame_start, sc.frame_end = 1, len(files)
r.fps = 30
r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
if hasattr(r.image_settings, "media_type"):
    res["media_type_items"] = [i.identifier for i in r.image_settings.bl_rna.properties["media_type"].enum_items]
    r.image_settings.media_type = 'VIDEO'
r.image_settings.file_format = 'FFMPEG'
r.ffmpeg.format = 'MPEG4'
r.ffmpeg.codec = 'H264'
r.ffmpeg.constant_rate_factor = crf
r.ffmpeg.ffmpeg_preset = 'REALTIME' if 'REALTIME' in res["preset_items"] else res["preset_items"][0]
r.ffmpeg.gopsize = 60
r.filepath = out
r.use_file_extension = False
t0 = time.perf_counter()
bpy.ops.render.render(animation=True)
res["encode_s"] = round(time.perf_counter() - t0, 2)
res["ms_per_frame"] = round(res["encode_s"] * 1000 / len(files), 1)
res["out_bytes"] = os.path.getsize(out) if os.path.exists(out) else None
clip = bpy.data.movieclips.load(out)
res["readback"] = {"frames": clip.frame_duration, "size": list(clip.size), "fps": clip.fps}
print("S7C", json.dumps(res), flush=True)
