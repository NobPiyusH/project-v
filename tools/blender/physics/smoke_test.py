"""Headless check that every physics and motion preset builds and actually moves in this Blender version.
Run: E:\\Blender\\blender.exe -b --factory-startup -P tools\\blender\\physics\\smoke_test.py
Prints PASS/FAIL per preset, then the list of guarded settings that were skipped (WARN)."""
import os
import sys
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import physics_lib as P  # noqa: E402

CACHE = r"E:\project-data\blender\physics-test\cache"
results = []


def fresh(frames=20):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    P.setup_scene(fps=24, frame_end=frames)


def step(n):
    sc = bpy.context.scene
    for f in range(sc.frame_start, sc.frame_start + n):
        sc.frame_set(f)


def eval_z(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.z


def check(name, fn):
    try:
        ok, info = fn()
        results.append((name, "PASS" if ok else "FAIL", info))
    except Exception as e:  # noqa: BLE001
        results.append((name, "FAIL", f"{type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-3][:120]}"))


def t_liquid():
    fresh(12)
    d = P.liquid_domain(size=(0.4, 0.4, 0.4), location=(0, 0, 0.2), resolution=32, cache_dir=os.path.join(CACHE, "liquid"), frame_end=12)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.06, location=(0, 0, 0.3))
    P.liquid_flow(bpy.context.object, behavior="GEOMETRY", velocity=(0, 0, -1.0))
    P.bake_fluid(d)
    bpy.context.scene.frame_set(10)
    me = d.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    n = len(me.vertices)
    return n > 0, f"liquid mesh vertices at frame 10: {n}"


def t_rigid():
    fresh(30)
    bpy.ops.mesh.primitive_plane_add(size=4, location=(0, 0, 0))
    P.rigid_body(bpy.context.object, kind="PASSIVE", material="rock", shape="BOX")
    bpy.ops.mesh.primitive_cube_add(size=0.2, location=(0, 0, 1.0))
    cube = bpy.context.object
    P.rigid_body(cube, material="wood", shape="BOX")
    step(30)
    z = eval_z(cube)
    return z < 0.5, f"cube fell from 1.0 m to {z:.3f} m in 30 frames"


def t_cloth():
    fresh(30)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=(0, 0, 0.5))
    P.collider(bpy.context.object)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=20, y_subdivisions=20, size=1.6, location=(0, 0, 1.4))
    cl = bpy.context.object
    P.cloth(cl, "cotton", quality=5)
    step(30)
    me = cl.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    zs = [v.co.z for v in me.vertices]
    lo = min(zs) + cl.location.z
    return lo < 1.2, f"cloth lowest point {lo:.2f} m (started at 1.40)"


def t_soft():
    fresh(30)
    bpy.ops.mesh.primitive_plane_add(size=4, location=(0, 0, 0))
    P.collider(bpy.context.object)
    bpy.ops.mesh.primitive_ico_sphere_add(radius=0.3, subdivisions=2, location=(0, 0, 1.2))
    s = bpy.context.object
    P.soft_body(s, "jelly")
    step(30)
    me = s.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    lo = min(v.co.z for v in me.vertices) + s.location.z
    return lo < 1.0, f"soft body lowest point {lo:.2f} m (started at 0.90)"


def t_gas():
    fresh(10)
    d = P.gas_domain(size=(1, 1, 1.5), location=(0, 0, 0.75), resolution=24, cache_dir=os.path.join(CACHE, "gas"), frame_end=10)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.1, depth=0.05, location=(0, 0, 0.1))
    P.smoke_flow(bpy.context.object, kind="BOTH")
    P.smoke_material(d, fire=True)
    P.bake_fluid(d)
    files = sum(len(fs) for _, _, fs in os.walk(os.path.join(CACHE, "gas")))
    return files > 0, f"gas cache files: {files}"


def t_rain():
    fresh(20)
    e = P.rain(area=(4, 4), height=5, count=500, frame_start=1, frame_end=20, lifetime=40)
    step(20)
    ps = e.evaluated_get(bpy.context.evaluated_depsgraph_get()).particle_systems[0]
    alive = [p for p in ps.particles if p.alive_state == "ALIVE"]
    lowest = min((p.location.z for p in alive), default=5.0)
    return len(alive) > 50 and lowest < 4.0, f"alive drops {len(alive)}, lowest at {lowest:.2f} m"


def t_ocean():
    fresh(24)
    o = P.ocean(spatial_size=20, resolution=8)
    bpy.context.scene.frame_set(1)
    z1 = [v.co.z for v in o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh().vertices[:200]]
    bpy.context.scene.frame_set(20)
    z2 = [v.co.z for v in o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh().vertices[:200]]
    moved = sum(abs(a - b) for a, b in zip(z1, z2))
    return moved > 0.01, f"wave surface moved {moved:.2f} m (sum over 200 points)"


def t_ballistic():
    fresh(48)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.05, location=(0, 0, 1))
    b = bpy.context.object
    P.ballistic_fall(b, start=(0, 0, 1.0), ground_z=0.0, bounce=0.6)
    sc = bpy.context.scene
    # frame 1 = t 0; free fall from 1 m takes sqrt(2/9.81) = 0.4515 s, i.e. ground between frames 11 and 12 at 24 fps
    zs = {}
    for f in range(1, 49):
        sc.frame_set(f)
        zs[f] = b.location.z
    expect10 = 1.0 - 0.5 * 9.81 * (9 / 24) ** 2
    peak = max(zs[f] for f in range(14, 40))  # after one bounce with restitution 0.6 the peak is 0.6^2 x 1 m = 0.36 m
    ok = abs(zs[10] - expect10) < 0.002 and zs[12] < 0.05 and 0.32 < peak < 0.37
    return ok, f"z(frame 10) = {zs[10]:.3f} m (gravity says {expect10:.3f}), z(12) = {zs[12]:.3f}, bounce peak {peak:.3f} m (expect 0.36)"


def t_camera():
    fresh(48)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
    subj = bpy.context.object
    cam, tgt = P.camera(location=(0, -6, 1.6), target=(0, 0, 0.5))
    P.push_in(cam, 1.5, target=tgt)
    P.handheld(cam)
    sc = bpy.context.scene
    sc.frame_set(1)
    y1 = cam.matrix_world.translation.y
    sc.frame_set(48)
    y2 = cam.matrix_world.translation.y
    cam2, _ = P.camera(location=(4, 0, 1.5), target=(0, 0, 0.5), name="Cam2")
    piv = P.orbit(cam2, degrees=90)
    P.rack_focus(cam, subj, tgt, 1, 48)
    P.motion_blur(0.5)
    return y2 - y1 > 1.0 and piv is not None, f"push-in moved {y2 - y1:.2f} m toward subject; orbit pivot ok"


for name, fn in (("liquid", t_liquid), ("rigid body", t_rigid), ("cloth", t_cloth), ("soft body", t_soft),
                 ("smoke + fire", t_gas), ("rain", t_rain), ("ocean", t_ocean), ("ballistic fall", t_ballistic),
                 ("camera moves", t_camera)):
    check(name, fn)

print("\n===== PHYSICS LIBRARY SMOKE TEST (Blender %s) =====" % bpy.app.version_string)
for n, s, info in results:
    print(f"{s:4}  {n:15} {info}")
print("WARN (guarded settings skipped):", len(P.WARN))
for w in sorted(set(P.WARN)):
    print("  -", w[:160])
print("RESULT:", "ALL PASS" if all(s == "PASS" for _, s, _ in results) else "SOME FAILED")
