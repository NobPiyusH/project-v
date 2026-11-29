"""Earth with Saturn-like rings, seen from the ground at dusk: physically placed geometry, not a painted halo.
Earth is a real-size sphere (1 unit = 1 km), the rings lie in the equatorial plane with Saturn's proportions
(C ring 1.24-1.53 R, B ring 1.53-1.95 R, Cassini gap, A ring 2.03-2.27 R), the sun sits a few degrees below
the horizon on a northern-summer evening, so the rings stay sunlit while Earth's own shadow cuts across them.
The viewer stands on a hill at latitude 28 N (north India) looking south.
Run: E:\\Blender\\blender.exe -b --factory-startup -P tools\\blender\\earth_rings\\ring_sky.py -- <out.png> [w h lens pitch samples sun_elev]
"""
import math
import sys

import bpy
from mathutils import Matrix, Vector

a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = a[0] if a else r"E:\project-data\blender\earth-rings\ring_sky.png"
W, H = (int(a[1]), int(a[2])) if len(a) > 2 else (1080, 1920)
LENS = float(a[3]) if len(a) > 3 else 22.0
PITCH = float(a[4]) if len(a) > 4 else 24.0
SAMPLES = int(a[5]) if len(a) > 5 else 128
SUN_EL = float(a[6]) if len(a) > 6 else -4.0

R = 6371.0
LAT = math.radians(28.0)
CAM_H = 0.3  # km above the sphere: a hilltop
DECL = math.radians(23.4)  # northern summer: the sun lights the north face of the rings, the face we see

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

# ---- local frame at the viewer: e = east, n = north, u = up (Earth frame: equator = XY, north pole = +Z)
u = Vector((math.cos(LAT), 0, math.sin(LAT)))
e = Vector((0, 1, 0))
n = u.cross(e)  # = (-sin, 0, cos); e x n = u, right-handed
M = Matrix((e, n, u))  # world = M * earth: viewer's east->X, north->Y, up->Z

# sun: hour angle so its elevation at the viewer is SUN_EL (evening, in the west = -e)
cosH = (math.sin(math.radians(SUN_EL)) - math.sin(DECL) * math.sin(LAT)) / (math.cos(DECL) * math.cos(LAT))
Hh = math.acos(max(-1, min(1, cosH)))
s_earth = Vector((math.cos(DECL) * math.cos(Hh), -math.cos(DECL) * math.sin(Hh), math.sin(DECL)))
s = (M @ s_earth).normalized()

earth_sys = bpy.data.objects.new("EarthSystem", None)
sc.collection.objects.link(earth_sys)
earth_sys.matrix_world = M.to_4x4()


def mat(name, color, rough=0.9):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    return m


# ---- Earth sphere (casts the shadow on the rings; its far side is the horizon)
bpy.ops.mesh.primitive_uv_sphere_add(segments=1024, ring_count=512, radius=R)
earth = bpy.context.object
bpy.ops.object.shade_smooth()
earth.data.materials.append(mat("ground", (0.02, 0.025, 0.02, 1)))
earth.parent = earth_sys

# ---- rings: annulus in the equatorial plane, banded by distance from the centre
SEG = 2048
verts, faces = [], []
for i in range(SEG):
    t = 2 * math.pi * i / SEG
    verts += [(1.20 * R * math.cos(t), 1.20 * R * math.sin(t), 0), (2.30 * R * math.cos(t), 2.30 * R * math.sin(t), 0)]
    j = (i + 1) % SEG
    faces.append((2 * i, 2 * i + 1, 2 * j + 1, 2 * j))
rme = bpy.data.meshes.new("rings")
rme.from_pydata(verts, [], faces)
ring = bpy.data.objects.new("rings", rme)
sc.collection.objects.link(ring)
ring.parent = earth_sys
rm = bpy.data.materials.new("rings")
rm.use_nodes = True
nt = rm.node_tree
N, L = nt.nodes, nt.links
bsdf = N["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (0.86, 0.82, 0.76, 1)
bsdf.inputs["Roughness"].default_value = 1.0
tc = N.new("ShaderNodeTexCoord")
ln = N.new("ShaderNodeVectorMath")
ln.operation = "LENGTH"
L.new(tc.outputs["Object"], ln.inputs[0])
div = N.new("ShaderNodeMath")
div.operation = "DIVIDE"
div.inputs[1].default_value = R
L.new(ln.outputs["Value"], div.inputs[0])
# coarse ring structure (density by radius in Earth radii)
ramp = N.new("ShaderNodeValToRGB")
ramp.color_ramp.interpolation = "LINEAR"
cr = ramp.color_ramp.elements
cr[0].color = (0, 0, 0, 1)
cr[1].color = (0, 0, 0, 1)
for pos, val in ((0.24, 0.0), (0.25, 0.18), (0.52, 0.30), (0.53, 0.85), (0.94, 0.95), (0.95, 0.04),
                 (1.02, 0.04), (1.03, 0.60), (1.24, 0.55), (1.26, 0.0)):
    cr.new(pos / 1.30).color = (val, val, val, 1)
sub = N.new("ShaderNodeMath")
sub.operation = "SUBTRACT"
sub.inputs[1].default_value = 1.0
L.new(div.outputs["Value"], sub.inputs[0])
norm = N.new("ShaderNodeMath")
norm.operation = "DIVIDE"
norm.inputs[1].default_value = 1.30
L.new(sub.outputs["Value"], norm.inputs[0])
L.new(norm.outputs["Value"], ramp.inputs["Fac"])
# fine ringlets: 1-D noise along the radius
cmb = N.new("ShaderNodeCombineXYZ")
L.new(div.outputs["Value"], cmb.inputs["X"])
nz = N.new("ShaderNodeTexNoise")
nz.inputs["Scale"].default_value = 60.0
nz.inputs["Detail"].default_value = 6.0
L.new(cmb.outputs["Vector"], nz.inputs["Vector"])
fine = N.new("ShaderNodeMapRange")
fine.inputs["From Min"].default_value = 0.3
fine.inputs["From Max"].default_value = 0.7
fine.inputs["To Min"].default_value = 0.55
fine.inputs["To Max"].default_value = 1.0
L.new(nz.outputs["Fac"], fine.inputs["Value"])
dens = N.new("ShaderNodeMath")
dens.operation = "MULTIPLY"
L.new(ramp.outputs["Color"], dens.inputs[0])
L.new(fine.outputs["Result"], dens.inputs[1])
L.new(dens.outputs["Value"], bsdf.inputs["Alpha"])
ring.data.materials.append(rm)

# ---- foreground hills (dark silhouette south of the viewer)
bpy.ops.mesh.primitive_grid_add(x_subdivisions=300, y_subdivisions=150, size=1)
hills = bpy.context.object
hills.scale = (160, 70, 1)
hills.location = (0, -38, R - 0.05)
tex = bpy.data.textures.new("hills", "CLOUDS")
tex.noise_scale = 0.18
tex.noise_depth = 4
dm = hills.modifiers.new("d", "DISPLACE")
dm.texture = tex
dm.texture_coords = "LOCAL"
dm.strength = 1.6
dm.mid_level = 0.25
hills.data.materials.append(mat("hills", (0.008, 0.01, 0.01, 1)))

# ---- sun lamp (rings and Earth's shadow) + physically based dusk sky
bpy.ops.object.light_add(type="SUN")
sun = bpy.context.object
sun.rotation_euler = Vector((0, 0, 1)).rotation_difference(s).to_euler()
sun.data.energy = 4.0
sun.data.angle = math.radians(0.53)

w = bpy.data.worlds.new("sky")
sc.world = w
w.use_nodes = True
sky = w.node_tree.nodes.new("ShaderNodeTexSky")
for t in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING"):
    try:
        sky.sky_type = t
        break
    except TypeError:
        continue
sky.sun_disc = False
sky.sun_elevation = math.asin(s.z)
sky.sun_rotation = math.atan2(s.y, s.x)  # Blender's sky: rotation 0 = +X, counter-clockwise (checked by render)
try:
    sky.altitude = CAM_H * 1000
except Exception:  # noqa: BLE001
    pass
w.node_tree.links.new(sky.outputs["Color"], w.node_tree.nodes["Background"].inputs["Color"])
w.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0

# ---- camera on the hilltop, looking south (-Y), tilted up
cam_d = bpy.data.cameras.new("cam")
cam_d.lens = LENS
cam_d.clip_start = 0.01
cam_d.clip_end = 200000
cam = bpy.data.objects.new("cam", cam_d)
sc.collection.objects.link(cam)
cam.location = (0, 0, R + CAM_H)
cam.rotation_euler = (math.radians(90 + PITCH), 0, math.radians(180))
sc.camera = cam

# ---- render
sc.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
for dev_type in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = dev_type
        prefs.get_devices()
        if any(d.type == dev_type for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == dev_type
            sc.cycles.device = "GPU"
            break
    except Exception:  # noqa: BLE001
        continue
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = True
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast" if "AgX - Medium High Contrast" in [
    i.identifier for i in sc.view_settings.bl_rna.properties["look"].enum_items] else "None"
sc.view_settings.exposure = 1.5
sc.render.resolution_x, sc.render.resolution_y = W, H
sc.render.filepath = OUT
print(f"sun dir (viewer frame) {tuple(round(x, 3) for x in s)}, elevation {math.degrees(math.asin(s.z)):.1f} deg, device {sc.cycles.device}", flush=True)
bpy.ops.render.render(write_still=True)
print("DONE", OUT, flush=True)
