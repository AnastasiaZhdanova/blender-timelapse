# Generates spike test scenes on D: (never touches user files).
import bpy, sys
out = "D:/TimelapseSpike/scenes/"
def build(name, subdiv):
    bpy.ops.wm.read_factory_settings(use_empty=False)
    for o in list(bpy.data.objects):
        if o.type == 'MESH':
            bpy.data.objects.remove(o)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdiv, radius=1.0)
    o = bpy.context.active_object
    o.name = name
    bpy.ops.object.shade_smooth()
    print("SCENE", name, "faces", len(o.data.polygons), "verts", len(o.data.vertices))
    bpy.ops.object.mode_set(mode='SCULPT')
    bpy.ops.wm.save_as_mainfile(filepath=out + name + ".blend", compress=False)
build("sculpt_1m", 9)
build("sculpt_5m", 10)
