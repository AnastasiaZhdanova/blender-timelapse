# Blender API notes (verified behavior only)
Format: API / event, Blender version, observed behavior, date. Hypotheses stay in skills.
Machine: Windows 11, RTX 4060 Laptop (driver 610.62), OpenGL 4.6 unless noted. Scripts in `spike/`.

## Environment and process
| API / event | Version | Observed | Date |
|---|---|---|---|
| `BLENDER_USER_RESOURCES` env var | 5.1.2 | Moves config, scripts, extensions, datafiles to the given folder (test profile on D:). | 2026-11-08 |
| `TEMP`/`TMP` env vars | 5.1.2 | Move `bpy.app.tempdir` (`blender_<pid>`) and `quit.blend` to the given folder; `tempfile.gettempdir()` follows. | 2026-11-08 |
| `bpy.app.handlers` | 5.1.2 | No handler for undo push or operator execution. Has `undo_pre/post`, `redo_pre/post`, `depsgraph_update_pre/post`, `load_*`, `save_*`, `exit_pre`. | 2026-11-08 |
| `--enable-event-simulate` + `Window.event_simulate()` | 5.1.2 | Available only with the flag (attribute missing otherwise). Simulated events go through the real event system: transforms, modal tools, sculpt strokes, navigation all work. | 2026-11-08 |
| Python stdout under `blender-launcher.exe` (no console) | 5.1.2 | fd 1 is valid; fd-level redirection works. | 2026-11-08 |

## Undo
| API / event | Version | Observed | Date |
|---|---|---|---|
| `bpy.ops.*` called from a timer | 5.1.2 | Pushes **no** undo step (only `ed.undo_push` does). Scripted ops are not faithful for undo tests. | 2026-11-08 |
| `WindowManager.print_undo_steps()` | 5.1.2 | Prints the whole undo stack to C stdout: index, flags (`*` active, `#` applied, `M` memfile), step address, type (`Global Undo`, `Sculpt`, `Edit Mesh`...), name (`Move`, `Draw Brush`...). Readable via fd-1 redirect + CRT `fflush(NULL)`: 0.13-0.55 ms. Debug API, not documented as stable. | 2026-11-08 |
| Undo stack behavior | 5.1.2 | Every committed user action tested pushes exactly one step: transform, select, box select, subdivision set, edit toggle, extrude, bevel, loop cut, add, delete, sculpt stroke (incl. click without drag). Cancelled transform: none. Brush switch, navigation, stroke off-mesh: none. Undo then new action truncates the redo branch. Sculpt->Edit via Tab pushed 2 steps. | 2026-11-08 |
| `undo_post` / `redo_post` | 5.1.2 | Fire once per undo/redo step, including rapid bursts (8 of 20 presses valid -> 8 calls). | 2026-11-08 |
| `bpy.app.memory_usage_undo()` | 5.1.2 | Does not change for Edit Mode steps; useless as a push signal. | 2026-11-08 |
| `WindowManager.operators` | 5.1.2 | Lists user-invoked registered operators (both of two rapid grabs). Cleared on undo; sculpt strokes never listed. Not a reliable commit counter. | 2026-11-08 |
| `ed.undo_history` operator RNA | 5.1.2 | `item` is an IntProperty; no readable list of steps. | 2026-11-08 |

## Triggers
| API / event | Version | Observed | Date |
|---|---|---|---|
| `depsgraph_update_post` in Object/Edit Mode | 5.1.2 | ~1 call per mouse move during transform drags (11 for a 5-move grab), 1 per discrete action; geometry flag set in Edit Mode. Fires on cancelled transforms too. Last call ~60 ms before confirm. | 2026-11-08 |
| `depsgraph_update_post` in Sculpt Mode | 5.1.2 | ~1 call per mouse move during a stroke, `is_updated_geometry` = 0. **Silent while the pen rests mid-stroke** (0.8 s pause: no calls), so "quiet for N ms" alone captures mid-stroke. | 2026-11-08 |
| `depsgraph_update_post` on navigation | 5.1.2 | Zero calls for orbit, wheel zoom, shift-MMB pan. | 2026-11-08 |
| `Window.modal_operators` | 5.1.2 | Instance attribute (`hasattr(bpy.types.Window, ...)` is False). Lists running modal operators: `SCULPT_OT_brush_stroke` during strokes (also during a pause), `VIEW3D_OT_rotate` during orbit, `TRANSFORM_OT_translate` during grab. Empty right after release; the undo step exists at that moment. | 2026-11-08 |
| Window-level pass-through modal operator | 5.1.2 | `context.area` is None; misses releases consumed by other modal ops (sculpt LMB release, MMB release, box-select release). Not usable as a "button held" detector. | 2026-11-08 |
| msgbus `(Object, "mode")`, `(LayerObjects, "active")` | 5.1.2 | Fire on Tab mode switches and on add (active changes). | 2026-11-08 |

## GPU capture
| API / event | Version | Observed | Date |
|---|---|---|---|
| `GPUOffScreen.draw_view3d(scene, view_layer, view3d, region, view_matrix, projection_matrix, do_color_management=False, draw_background=True)` | 5.1.2 | Works from a `bpy.app.timers` callback (no draw-callback context needed), on OpenGL and Vulkan. Output: viewport content incl. grid/extras overlays, **no** header text, navigation gizmo or UI. `do_color_management` defaults to False (image too dark); pass True. | 2026-11-08 |
| Same, in **Sculpt Mode** | 5.1.2 | **Shows stale geometry**: strokes do not appear (also after redraw / `view_layer.update()`). Uses its own mesh batch: first draw of a 5.2M mesh 214-330 ms. `mesh.update_tag()` + `evaluated_depsgraph_get()` makes strokes appear but costs ~50 ms (1.3M) / ~250 ms (5.2M) plus 100 ms draw, and slows following strokes. | 2026-11-08 |
| `gpu.types.Buffer` multi-dim + `np.asarray()` | 5.1.2 | **Bug**: buffer protocol exports reversed strides `(1, h, w*h)`; numpy reads wrong bytes and indexes past the end (possible crash). Safe: 1-D Buffer, or `gpu.types.Buffer('UBYTE', shape, numpy_array)` which wraps numpy memory (GPU writes directly into it). | 2026-11-08 |
| `GPUFrameBuffer.read_color(..., data=prealloc)` | 5.1.2 | 1080p draw+read 3.3-5.5 ms p50, 4K 12.2-12.4 ms (OpenGL); Vulkan similar (3.7 / 12.0). `texture_color.read()` slower and allocates per call. Offscreen create 1.3 ms (1080p) / 13 ms (4K). | 2026-11-08 |
| POST_PIXEL / POST_VIEW draw callback framebuffer | 5.1.2 | Bound framebuffer is the **overlay** buffer: grid, text, gizmos; mesh area alpha 0. Scene color not readable from Python callbacks. | 2026-11-08 |
| `screen.screenshot_area` (temp_override window/area/region) | 5.1.2 | Works, shows sculpt strokes, ~70-75 ms, writes a PNG, includes area UI (header, toolbar, asset shelf, gizmos, brush circle). | 2026-11-08 |
| 3D view WINDOW region size | 5.1.2 | Spans the whole area; header/toolbar/asset shelf overlap it (region overlap). | 2026-11-08 |

## OS-level capture (Windows)
| API / event | Version | Observed | Date |
|---|---|---|---|
| GDI `BitBlt` from `GetDC(hwnd)` into reusable DIB section (ctypes) | 5.1.2 | Works on OpenGL and Vulkan, shows sculpt strokes; full window 2880x1694 2.7-3.2 ms p50, viewport rect 2.2-3.5 ms; occasional ~35 ms max. Client size == `window.width/height` at 150 % DPI (1:1 coordinates). Occlusion / minimized / multi-monitor: not yet tested. | 2026-11-08 |
| `PrintWindow(PW_CLIENTONLY|PW_RENDERFULLCONTENT)` | 5.1.2 | Works, 17-23 ms. | 2026-11-08 |

## Phase 1 findings
| API / event | Version | Observed | Date |
|---|---|---|---|
| Undo stack at its size limit (`edit.undo_steps` = 32) | 5.1.2 | Global steps only: the step at index 0 is freed (stack stays at 33). **Sculpt Mode: the initial "Original" Global Undo step stays at index 0 and the oldest sculpt step above it is freed** (stack stays at 34). Trimming is therefore not always at index 0. | 2026-11-08 |
| `bpy.app.timers.register(..., persistent=False)` | 5.1.2 | Timer is removed when a file is loaded; pass `persistent=True` for timers that must survive (export progress). | 2026-11-08 |
| `bpy.app.handlers.persistent` / `fn._bpy_persistent = True` | 5.1.2 | Handlers marked this way survive `wm.open_mainfile` (5 of 5 of ours kept). | 2026-11-08 |
| Operator with `bl_options = set()` run through the UI (F3 search) | 5.1.2 | Adds no undo step; `bpy.data.is_dirty` stays False. | 2026-11-08 |
| `bpy.data.is_dirty` | 5.1.2 | Stays False through record/pause/export when no user action happens. Usable as a "we changed nothing" check. | 2026-11-08 |
| F3 menu search | 5.1.2 | Finds add-on operators only with Developer Extras enabled (test profile only). | 2026-11-08 |
| ExportHelper file browser | 5.1.2 | Opens with `params.directory` / `params.filename` from the operator's `filepath` set in `invoke`. | 2026-11-08 |
| Python file buffers on crash | 5.1.2 | `os._exit` (like a crash) drops unflushed Python buffers; data handed to the OS with `flush()` survives. | 2026-11-08 |
| `blender --command extension build/validate` | 5.1.2 | Builds `blender_timelapse-0.1.0.zip` (34 KB) from `timelapse_addon/`; validate passes. | 2026-11-08 |
| Background Blender as encoder (VSE image strip) | 5.1.2 | Video output needs `image_settings.media_type = 'VIDEO'` before `file_format = 'FFMPEG'` (new in 5.x). The image strip does not auto-fit other sizes. | 2026-11-08 |

## Phase 2 findings
| API / tool | Version | Observed | Date |
|---|---|---|---|
| `Window.modal_operators` during navigation | 5.1.2 | MMB orbit shows `VIEW3D_OT_rotate` for the whole drag; wheel zoom runs no modal operator (view changes in steps). | 2026-11-08 |
| ffmpeg 9.0.2 essentials encoders | ffmpeg 9.0.2 | libx264, libx265, h264/hevc/av1_nvenc, h264/hevc/av1_amf, *_qsv listed; QSV fails at runtime without an Intel GPU (`-22 Invalid argument`), so detection must test-encode. | 2026-11-08 |
| ffmpeg rawvideo stdin pipe | ffmpeg 9.0.2 | 1080p libx264 veryfast 2.35 ms/frame incl. pipe; 87 frames exported in 0.5 s from the add-on. | 2026-11-08 |
