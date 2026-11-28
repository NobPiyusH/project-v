"""Raindrop splash demo, built only from physics_lib presets: a water drop falls into still water, makes a crown splash and
ripples, in 0.15x slow motion. Macro scale (2.4 cm drop) because a real 3 mm raindrop is smaller than an affordable
simulation cell; this is how splash shots are normally made.
Run: E:\\Blender\\blender.exe -b --factory-startup -P tools\\blender\\physics\\demo_raindrop.py -- <resolution> <out.mp4> [w h]
  resolution 96 = quick preview (minutes on the laptop), 192+ = final (long; better in the cloud)."""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import physics_lib as P  # noqa: E402

a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
RES = int(a[0]) if a else 96
OUT = a[1] if len(a) > 1 else r"E:\project-data\blender\physics-test\raindrop_splash.mp4"
W, H = (int(a[2]), int(a[3])) if len(a) > 3 else (540, 960)
CACHE = os.path.join(os.path.dirname(OUT), f"cache_raindrop_{RES}")

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = P.setup_scene(fps=24, frame_end=72)

# Water tank 30 x 30 cm, 25 cm tall; still water 6 cm deep; drop 2.4 cm wide released 22 cm up, already falling at 2.5 m/s.
dom = P.liquid_domain(size=(0.30, 0.30, 0.25), location=(0, 0, 0.125), resolution=RES, cache_dir=CACHE, frame_end=72)
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.03))
pool = bpy.context.object
pool.scale = (0.30, 0.30, 0.06)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
P.liquid_flow(pool, behavior="GEOMETRY")
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.012, location=(0, 0, 0.215))
P.liquid_flow(bpy.context.object, behavior="GEOMETRY", velocity=(0, 0, -2.5))
P.slow_motion(0.15)
# smoother water surface: finer mesh than the grid, plus smoothing
P._set(dom.modifiers["Fluid"].domain_settings, mesh_scale=2 if RES >= 160 else 1, mesh_smoothen_pos=2, mesh_smoothen_neg=2)
P.water_material(dom, tint=(0.80, 0.92, 1.0, 1.0))

# Look: dark studio, cool rim light behind the splash, soft key from the front-left.
w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.003, 0.005, 0.012, 1)
for loc, energy, color, size in (((0, 0.40, 0.40), 22, (0.6, 0.8, 1.0), 0.35), ((-0.35, -0.30, 0.35), 14, (1.0, 0.95, 0.9), 0.5), ((0.30, -0.10, 0.45), 6, (0.8, 0.9, 1.0), 0.6)):
    bpy.ops.object.light_add(type="AREA", location=loc)
    lt = bpy.context.object
    lt.data.energy, lt.data.color, lt.data.size = energy, color, size
    lt.rotation_euler = (lt.location - __import__("mathutils").Vector((0, 0, 0.06))).to_track_quat("Z", "Y").to_euler()

# camera just above the water line so the splash and rebound jet fill the frame (water line about 30% from the bottom)
cam, tgt = P.camera(location=(0, -0.45, 0.10), target=(0, 0, 0.10), lens=85)
P.push_in(cam, 0.04, target=tgt)
P.motion_blur(0.4)
cam.data.dof.use_dof = True
cam.data.dof.focus_object = tgt
cam.data.dof.aperture_fstop = 4.0

sc.render.engine = "BLENDER_EEVEE"
sc.view_settings.view_transform = "AgX"
for k, v in (("taa_render_samples", 64), ("use_raytracing", True)):
    try:
        setattr(sc.eevee, k, v)
    except Exception:  # noqa: BLE001
        pass
sc.render.resolution_x, sc.render.resolution_y = W, H
sc.render.image_settings.media_type = "VIDEO"
sc.render.image_settings.file_format = "FFMPEG"
sc.render.ffmpeg.format = "MPEG4"
sc.render.ffmpeg.codec = "H264"
sc.render.filepath = OUT

import time  # noqa: E402

t0 = time.time()
P.bake_fluid(dom)
print(f"BAKE DONE res {RES} in {time.time() - t0:.0f} s", flush=True)
t1 = time.time()
bpy.ops.render.render(animation=True)
print(f"RENDER DONE in {time.time() - t1:.0f} s -> {OUT}", flush=True)
print("WARN:", P.WARN)
