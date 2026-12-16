"""Renders docs/img/<body>_lods.jpg panels: the full body, the head and the back of LOD0, side markers (vertex colour pure green) drawn red.
blender -b --factory-startup --python tools/doc_shots.py -- <kit body.glb> <png prefix>   writes <prefix>_0..2.png; paste them 367 px apart on a 1100x540 sheet."""
import bpy, sys, math
from mathutils import Vector
path, out = sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=path)
for n in ("LOD0","LOD1","LOD2"):
    ob = bpy.data.objects[n]
    for mat in ob.data.materials:
        nt = mat.node_tree
        tex = [x for x in nt.nodes if x.type == "TEX_IMAGE"][0]
        bsdf = [x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"][0]
        attr = nt.nodes.new("ShaderNodeVertexColor"); attr.layer_name = ob.data.color_attributes.active_color.name
        sep = nt.nodes.new("ShaderNodeSeparateColor"); nt.links.new(attr.outputs[0], sep.inputs[0])
        inv = nt.nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0; nt.links.new(sep.outputs[2], inv.inputs[1])
        mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; nt.links.new(sep.outputs[1], mul.inputs[0]); nt.links.new(inv.outputs[0], mul.inputs[1])
        mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
        nt.links.new(mul.outputs[0], mix.inputs[0]); nt.links.new(tex.outputs[0], mix.inputs[6]); mix.inputs[7].default_value = (0.75, 0.06, 0.04, 1)
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
sc = bpy.context.scene
sc.render.engine = "CYCLES"; sc.cycles.samples = 24; sc.cycles.use_denoising = False; sc.cycles.device = "CPU"
sc.render.resolution_x, sc.render.resolution_y = 366, 540
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; bgn=w.node_tree.nodes["Background"]; bgn.inputs[0].default_value=(0.55,0.58,0.62,1); bgn.inputs[1].default_value = 2.2
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sc.collection.objects.link(sun); sun.data.energy = 3.0; sun.rotation_euler = (math.radians(50), 0, math.radians(-30))
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"
for m in ("LOD1","LOD2"): bpy.data.objects[m].hide_render = True
head = max((bpy.data.objects["LOD0"].matrix_world @ v.co).z for v in bpy.data.objects["LOD0"].data.vertices)
for i, (ang, z, sc_) in enumerate(((15, 0.66, 1.45), (20, head - 0.11, 0.36), (180, head - 0.42, 0.6))):
    a = math.radians(ang); cam.data.ortho_scale = sc_
    cam.location = Vector((math.sin(a) * 3, -math.cos(a) * 3, z)); cam.rotation_euler = (math.radians(90), 0, a)
    sc.render.filepath = f"{out}_{i}.png"
    bpy.ops.render.render(write_still=True)
