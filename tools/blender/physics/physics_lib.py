"""Physics and motion presets for Cinestack Blender scenes (Blender 5.3, runs inside Blender's Python).

Import inside a Blender script:
    import sys; sys.path.insert(0, r"C:\\dev\\project-v\\tools\\blender\\physics"); import physics_lib as P

Everything works in real-world units (metres, seconds, kilograms) with real gravity, so motion looks right:
    P.setup_scene(fps=24, frame_end=120)            # metric units, gravity -9.81 m/s2, fps
    P.slow_motion(0.1)                                # every simulation runs 10x slower (fluids, rigid, cloth)

Physics:
    liquid_domain / liquid_flow / liquid_effector / bake_fluid / water_material      (Mantaflow liquid: splashes, pours)
    rigid_world / rigid_body (+ RIGID presets: rubber, wood, glass, metal, rock, dice) (falling, colliding objects)
    cloth / collider (+ CLOTH presets: cotton, silk, denim, leather, rubber)           (fabric, flags, drapes)
    soft_body (+ SOFT presets: jelly, rubber_ball)                                     (wobbly objects)
    gas_domain / smoke_flow / smoke_material                                          (smoke, fire)
    rain                                                                              (falling drops as particles)
    ocean                                                                             (animated sea surface with foam)
    ballistic_fall                                                                    (keyframed fall + bounce with exact gravity, no sim needed)
Motion (camera):
    camera / push_in / pull_out / orbit / crane / truck / handheld / rack_focus / motion_blur
All moves use eased (smooth start and stop) curves unless ease=False; handheld adds gentle noise.

Rules of thumb (see REAL): a real raindrop (1-5 mm) is smaller than a simulation cell at any affordable resolution, so
splash shots are simulated at MACRO scale (drop about 2 cm, like a dripping tap) and slowed down; that reads correctly on
camera. Every setter is guarded: an attribute renamed in a future Blender version is recorded in WARN instead of crashing.
"""
import math
import os

import bpy

WARN = []

# Real-world reference values (SI units, standard physics tables). Used as defaults below.
REAL = {
    "gravity_ms2": 9.81,
    "water": {"density_kg_m3": 1000.0, "kinematic_viscosity_m2_s": 1.0e-6, "surface_tension_n_m": 0.072, "ior": 1.333},
    "raindrop": {"diameter_m": (0.001, 0.005), "terminal_velocity_ms": (4.0, 9.0)},
    "splash_duration_s": 0.05,                 # a crown splash lasts tens of milliseconds: needs strong slow motion
    "slow_motion_hint": {"splash": 0.05, "pour": 0.25, "falling_object": 0.5, "realtime": 1.0},
}

# Rigid body materials: mass is per object (kg) at about 10 cm size; friction 0-1; bounce (restitution) 0-1.
RIGID = {
    "rubber": {"friction": 0.9, "bounce": 0.8, "density": 1100},
    "wood": {"friction": 0.5, "bounce": 0.3, "density": 700},
    "glass": {"friction": 0.4, "bounce": 0.2, "density": 2500},
    "metal": {"friction": 0.4, "bounce": 0.15, "density": 7800},
    "rock": {"friction": 0.8, "bounce": 0.1, "density": 2600},
    "dice": {"friction": 0.5, "bounce": 0.45, "density": 1200},
}

# Cloth presets (Blender's own preset values, rounded).
CLOTH = {
    "cotton": {"mass": 0.3, "air_damping": 1.0, "tension_stiffness": 15, "compression_stiffness": 15, "shear_stiffness": 15, "bending_stiffness": 0.5},
    "silk": {"mass": 0.15, "air_damping": 1.0, "tension_stiffness": 5, "compression_stiffness": 5, "shear_stiffness": 5, "bending_stiffness": 0.05},
    "denim": {"mass": 1.0, "air_damping": 1.0, "tension_stiffness": 40, "compression_stiffness": 40, "shear_stiffness": 40, "bending_stiffness": 10},
    "leather": {"mass": 0.4, "air_damping": 1.0, "tension_stiffness": 80, "compression_stiffness": 80, "shear_stiffness": 80, "bending_stiffness": 150},
    "rubber": {"mass": 3.0, "air_damping": 1.0, "tension_stiffness": 15, "compression_stiffness": 15, "shear_stiffness": 15, "bending_stiffness": 25},
}

SOFT = {
    "jelly": {"mass": 1.0, "use_goal": False, "pull": 0.5, "push": 0.5, "bend": 0.5, "damping": 0.5},
    "rubber_ball": {"mass": 0.5, "use_goal": False, "pull": 0.9, "push": 0.9, "bend": 2.0, "damping": 0.3},
}


def _set(target, **kw):
    for k, v in kw.items():
        try:
            setattr(target, k, v)
        except Exception as e:  # noqa: BLE001
            WARN.append(f"{type(target).__name__}.{k}: {e}")


def _override(obj):
    return bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj])


def _activate(obj):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def fcurves(obj):
    """F-curves of an object's action, for both old and layered (slotted) action layouts."""
    ad = obj.animation_data
    if not ad or not ad.action:
        return []
    act = ad.action
    try:
        fcs = list(act.fcurves)
        if fcs:
            return fcs
    except Exception:  # noqa: BLE001
        pass
    out = []
    try:
        for layer in act.layers:
            for strip in layer.strips:
                bag = strip.channelbag(ad.action_slot) if ad.action_slot else None
                if bag:
                    out.extend(bag.fcurves)
    except Exception as e:  # noqa: BLE001
        WARN.append(f"fcurves: {e}")
    return out


def _ease_all(obj, mode="EASE_IN_OUT"):
    for fc in fcurves(obj):
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
            kp.easing = "AUTO" if mode == "AUTO" else mode


def _linear_all(obj):
    for fc in fcurves(obj):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


# ------------------------------------------------------------------ scene
def setup_scene(fps=24, frame_end=120, gravity=-REAL["gravity_ms2"], unit_scale=1.0):
    sc = bpy.context.scene
    _set(sc.unit_settings, system="METRIC", scale_length=unit_scale, length_unit="METERS", mass_unit="KILOGRAMS")
    _set(sc, use_gravity=True)
    sc.gravity = (0.0, 0.0, gravity)
    sc.render.fps = fps
    sc.frame_start = 1
    sc.frame_end = frame_end
    return sc


def slow_motion(factor):
    """Run every simulation `factor` times real speed (0.1 = 10x slow motion). Call after creating the simulations."""
    sc = bpy.context.scene
    if sc.rigidbody_world:
        _set(sc.rigidbody_world, time_scale=factor)
    for o in sc.objects:
        for m in o.modifiers:
            if m.type == "FLUID" and m.fluid_type == "DOMAIN":
                _set(m.domain_settings, time_scale=factor)
            elif m.type == "CLOTH":
                _set(m.settings, time_scale=factor)
            elif m.type == "PARTICLE_SYSTEM":
                _set(m.particle_system.settings, timestep=0.04 * factor)


def motion_blur(shutter=0.5):
    _set(bpy.context.scene.render, use_motion_blur=True, motion_blur_shutter=shutter)


# ------------------------------------------------------------------ liquid (Mantaflow)
def liquid_domain(size=(1.0, 1.0, 1.0), location=(0.0, 0.0, 0.5), resolution=96, cache_dir=None, frame_end=None,
                  mesh=True, viscosity=None, surface_tension=None, spray=False, name="LiquidDomain"):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    d = bpy.context.object
    d.name = name
    d.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    m = d.modifiers.new("Fluid", "FLUID")
    m.fluid_type = "DOMAIN"
    ds = m.domain_settings
    _set(ds, domain_type="LIQUID", resolution_max=resolution, use_mesh=mesh, cache_type="ALL", mesh_scale=1)
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        ds.cache_directory = cache_dir
    if frame_end:
        _set(ds, cache_frame_start=1, cache_frame_end=frame_end)
    if viscosity is not None:
        _set(ds, use_viscosity=True, viscosity_value=viscosity)
    if surface_tension is not None:
        _set(ds, surface_tension=surface_tension)
    if spray:
        _set(ds, use_spray_particles=True, use_foam_particles=True, use_bubble_particles=True)
    return d


def liquid_flow(obj, behavior="GEOMETRY", velocity=None, hide_render=True):
    """GEOMETRY = this shape becomes water once (a pool, a drop); INFLOW = keeps pouring; OUTFLOW = drain."""
    m = obj.modifiers.new("Fluid", "FLUID")
    m.fluid_type = "FLOW"
    fs = m.flow_settings
    _set(fs, flow_type="LIQUID", flow_behavior=behavior, flow_source="MESH")
    if velocity is not None:
        _set(fs, use_initial_velocity=True, velocity_coord=velocity)
    obj.hide_render = hide_render
    obj.display_type = "WIRE"
    return obj


def liquid_effector(obj):
    """Solid object the liquid collides with (a cup, a rock, a floor inside the domain)."""
    m = obj.modifiers.new("Fluid", "FLUID")
    m.fluid_type = "EFFECTOR"
    _set(m.effector_settings, effector_type="COLLISION", use_effector=True)
    return obj


def bake_fluid(domain):
    _activate(domain)
    with _override(domain):
        bpy.ops.fluid.bake_all()


def water_material(obj, tint=(0.85, 0.95, 1.0, 1.0)):
    mat = bpy.data.materials.new("Water")
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = tint
    b.inputs["Roughness"].default_value = 0.02
    b.inputs["IOR"].default_value = REAL["water"]["ior"]
    for k in ("Transmission Weight", "Transmission"):
        if k in b.inputs:
            b.inputs[k].default_value = 1.0
            break
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return mat


# ------------------------------------------------------------------ rigid bodies
def rigid_world(substeps=10, iterations=20, frame_end=None):
    sc = bpy.context.scene
    if sc.rigidbody_world is None:
        bpy.ops.rigidbody.world_add()
    w = sc.rigidbody_world
    _set(w, substeps_per_frame=substeps, solver_iterations=iterations)
    if w.collection is None:
        w.collection = bpy.data.collections.new("RigidBodyWorld")
    w.point_cache.frame_end = frame_end or sc.frame_end
    return w


def rigid_body(obj, kind="ACTIVE", material="wood", shape="CONVEX_HULL", mass=None):
    rigid_world()
    _activate(obj)
    with _override(obj):
        bpy.ops.rigidbody.object_add(type=kind)
    rb = obj.rigid_body
    p = RIGID.get(material, RIGID["wood"])
    if mass is None:
        d = obj.dimensions
        mass = max(0.001, p["density"] * d.x * d.y * d.z * 0.6)  # 0.6: rough fill factor for non-box shapes
    _set(rb, type=kind, collision_shape=shape, friction=p["friction"], restitution=p["bounce"], mass=mass,
         use_margin=True, collision_margin=0.002)
    return rb


# ------------------------------------------------------------------ cloth and soft bodies
def cloth(obj, preset="cotton", quality=8, self_collision=False, pin_group=None):
    m = obj.modifiers.new("Cloth", "CLOTH")
    _set(m.settings, quality=quality, **CLOTH.get(preset, CLOTH["cotton"]))
    if pin_group:
        _set(m.settings, vertex_group_mass=pin_group)
    _set(m.collision_settings, use_collision=True, use_self_collision=self_collision, distance_min=0.005)
    return m


def collider(obj, thickness=0.01, friction=5.0):
    obj.modifiers.new("Collision", "COLLISION")
    _set(obj.collision, thickness_outer=thickness, cloth_friction=friction)
    return obj


def soft_body(obj, preset="jelly"):
    m = obj.modifiers.new("Softbody", "SOFT_BODY")
    p = SOFT.get(preset, SOFT["jelly"])
    s = m.settings
    _set(s, mass=p["mass"], use_goal=p["use_goal"], pull=p["pull"], push=p["push"], bend=p["bend"], damping=p["damping"],
         use_edges=True, use_self_collision=False)
    return m


# ------------------------------------------------------------------ smoke and fire (Mantaflow gas)
def gas_domain(size=(2.0, 2.0, 3.0), location=(0.0, 0.0, 1.5), resolution=64, cache_dir=None, frame_end=None,
               noise=False, name="GasDomain"):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    d = bpy.context.object
    d.name = name
    d.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    m = d.modifiers.new("Fluid", "FLUID")
    m.fluid_type = "DOMAIN"
    ds = m.domain_settings
    _set(ds, domain_type="GAS", resolution_max=resolution, cache_type="ALL", use_noise=noise, use_adaptive_domain=True)
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        ds.cache_directory = cache_dir
    if frame_end:
        _set(ds, cache_frame_start=1, cache_frame_end=frame_end)
    return d


def smoke_flow(obj, kind="SMOKE", behavior="INFLOW", density=1.0, temperature=1.0, fuel=1.0, hide_render=True):
    """kind: SMOKE, FIRE or BOTH."""
    m = obj.modifiers.new("Fluid", "FLUID")
    m.fluid_type = "FLOW"
    _set(m.flow_settings, flow_type=kind, flow_behavior=behavior, flow_source="MESH", density=density,
         temperature=temperature, fuel_amount=fuel)
    obj.hide_render = hide_render
    return obj


def smoke_material(domain, fire=False):
    mat = bpy.data.materials.new("Smoke")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol.inputs["Density"].default_value = 5.0
    if fire:
        vol.inputs["Blackbody Intensity"].default_value = 1.0
    nt.links.new(vol.outputs[0], out.inputs["Volume"])
    domain.data.materials.clear()
    domain.data.materials.append(mat)
    return mat


# ------------------------------------------------------------------ rain (particles)
def raindrop_object(radius=0.0015, stretch=4.0):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, segments=12, ring_count=8, location=(0, 0, -100))
    drop = bpy.context.object
    drop.name = "RainDrop"
    drop.scale = (1.0, 1.0, stretch)  # motion streak look
    water_material(drop)
    return drop


def rain(area=(10.0, 10.0), height=8.0, count=20000, frame_start=-30, frame_end=None, drop=None,
         speed=-REAL["raindrop"]["terminal_velocity_ms"][1], lifetime=60):
    """Drops start at terminal velocity (about 9 m/s) and fall under gravity; frame_start < 1 so rain is already falling."""
    sc = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, height))
    e = bpy.context.object
    e.name = "RainEmitter"
    e.scale = (area[0], area[1], 1.0)
    e.hide_render = True
    drop = drop or raindrop_object()
    ps = e.modifiers.new("Rain", "PARTICLE_SYSTEM").particle_system
    st = ps.settings
    _set(st, count=count, frame_start=frame_start, frame_end=frame_end or sc.frame_end, lifetime=lifetime,
         emit_from="FACE", physics_type="NEWTON", normal_factor=0.0, object_align_factor=(0.0, 0.0, speed),
         render_type="OBJECT", instance_object=drop, particle_size=1.0, use_rotation_instance=True)
    _set(st.effector_weights, gravity=1.0)
    return e


# ------------------------------------------------------------------ ocean
def ocean(spatial_size=50.0, resolution=12, wave_scale=1.0, choppiness=1.2, wind_ms=10.0, foam=True, speed=1.0,
          location=(0.0, 0.0, 0.0)):
    sc = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=location)
    o = bpy.context.object
    o.name = "Ocean"
    m = o.modifiers.new("Ocean", "OCEAN")
    _set(m, geometry_mode="GENERATE", spatial_size=spatial_size, resolution=resolution, wave_scale=wave_scale,
         choppiness=choppiness, wind_velocity=wind_ms, use_normals=True)
    if foam:
        _set(m, use_foam=True, foam_layer_name="foam", foam_coverage=0.3)
    seconds = (sc.frame_end - sc.frame_start) / sc.render.fps
    m.time = 0.0
    m.keyframe_insert("time", frame=sc.frame_start)
    m.time = seconds * speed
    m.keyframe_insert("time", frame=sc.frame_end)
    for fc in fcurves(o):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    return o


# ------------------------------------------------------------------ keyframed physics (no simulation)
def ballistic_fall(obj, start, ground_z=0.0, bounce=0.5, slow=1.0, frames=None, min_bounce_height=0.002):
    """Exact gravity timing with bounces, keyed every frame. `start` = (x, y, z) in metres; slow < 1 = slow motion.
    Height drops to bounce^2 each bounce. Use for single objects where a full simulation is overkill."""
    sc = bpy.context.scene
    fps = sc.render.fps
    g = REAL["gravity_ms2"]
    n = frames or (sc.frame_end - sc.frame_start + 1)
    z0 = start[2] - ground_z
    t_phase, v_up, z_base = 0.0, 0.0, z0  # phase 0: free fall from rest at z0
    h = z0
    fell = True
    for i in range(n):
        t = i / fps * slow
        tt = t - t_phase
        if fell:
            z = z_base - 0.5 * g * tt * tt
            if z <= 0.0:
                v_impact = math.sqrt(2 * g * z_base)
                v_up = v_impact * bounce
                h = v_up * v_up / (2 * g)
                fell = False
                t_phase = t
                z = 0.0
        else:
            z = v_up * tt - 0.5 * g * tt * tt
            if z <= 0.0:
                if h < min_bounce_height:
                    z = 0.0
                else:
                    v_up *= bounce
                    h = v_up * v_up / (2 * g)
                    t_phase = t
                    z = 0.0
        obj.location = (start[0], start[1], ground_z + max(z, 0.0))
        obj.keyframe_insert("location", frame=sc.frame_start + i)
    _linear_all(obj)
    return obj


# ------------------------------------------------------------------ camera motion
def camera(location=(0.0, -6.0, 1.6), target=(0.0, 0.0, 1.0), lens=35, name="Camera"):
    bpy.ops.object.camera_add(location=location)
    cam = bpy.context.object
    cam.name = name
    cam.data.lens = lens
    tgt = bpy.data.objects.new(name + "_Target", None)
    bpy.context.collection.objects.link(tgt)
    tgt.location = target
    c = cam.constraints.new("TRACK_TO")
    c.target = tgt
    c.track_axis = "TRACK_NEGATIVE_Z"
    c.up_axis = "UP_Y"
    bpy.context.scene.camera = cam
    return cam, tgt


def _key_path(obj, points, ease=True):
    """points: [(frame, (x, y, z)), ...]"""
    for f, loc in points:
        obj.location = loc
        obj.keyframe_insert("location", frame=f)
    if ease:
        _ease_all(obj)
    else:
        _linear_all(obj)


def push_in(cam, distance=1.5, f0=None, f1=None, ease=True, target=None):
    """Move the camera `distance` metres toward its target (or along its view if no target)."""
    sc = bpy.context.scene
    f0, f1 = f0 or sc.frame_start, f1 or sc.frame_end
    a = cam.location.copy()
    if target is not None:
        d = (target.location - a).normalized()
    else:
        d = cam.matrix_world.to_quaternion() @ __import__("mathutils").Vector((0.0, 0.0, -1.0))
    _key_path(cam, [(f0, a), (f1, a + d * distance)], ease)


def pull_out(cam, distance=1.5, f0=None, f1=None, ease=True, target=None):
    push_in(cam, -distance, f0, f1, ease, target)


def orbit(cam, center=(0.0, 0.0, 0.0), degrees=60.0, f0=None, f1=None, ease=True):
    """Orbit the camera around `center` by `degrees` (parents the camera to a pivot)."""
    sc = bpy.context.scene
    f0, f1 = f0 or sc.frame_start, f1 or sc.frame_end
    piv = bpy.data.objects.new(cam.name + "_Pivot", None)
    bpy.context.collection.objects.link(piv)
    piv.location = center
    mw = cam.matrix_world.copy()
    cam.parent = piv
    cam.matrix_world = mw
    piv.rotation_euler = (0.0, 0.0, 0.0)
    piv.keyframe_insert("rotation_euler", frame=f0)
    piv.rotation_euler = (0.0, 0.0, math.radians(degrees))
    piv.keyframe_insert("rotation_euler", frame=f1)
    _ease_all(piv) if ease else _linear_all(piv)
    return piv


def crane(cam, rise=2.0, f0=None, f1=None, ease=True):
    sc = bpy.context.scene
    f0, f1 = f0 or sc.frame_start, f1 or sc.frame_end
    a = cam.location.copy()
    b = a.copy()
    b.z += rise
    _key_path(cam, [(f0, a), (f1, b)], ease)


def truck(cam, offset=(2.0, 0.0, 0.0), f0=None, f1=None, ease=True):
    """Sideways (truck) or forward (dolly) move by a fixed offset in metres."""
    sc = bpy.context.scene
    f0, f1 = f0 or sc.frame_start, f1 or sc.frame_end
    a = cam.location.copy()
    b = a.copy()
    b.x += offset[0]
    b.y += offset[1]
    b.z += offset[2]
    _key_path(cam, [(f0, a), (f1, b)], ease)


def handheld(cam, strength=0.015, rot_strength=0.004, scale=35.0):
    """Gentle human handheld shake: noise on location and rotation (add after the camera's other moves)."""
    if not cam.animation_data or not fcurves(cam):
        cam.keyframe_insert("location", frame=bpy.context.scene.frame_start)
    cam.keyframe_insert("rotation_euler", frame=bpy.context.scene.frame_start)
    for fc in fcurves(cam):
        if fc.data_path in ("location", "rotation_euler"):
            n = fc.modifiers.new("NOISE")
            n.strength = strength if fc.data_path == "location" else rot_strength
            n.scale = scale
            n.phase = 13.7 * (fc.array_index + 1) + (0 if fc.data_path == "location" else 51.0)


def rack_focus(cam, obj_a, obj_b, f0, f1, fstop=2.0):
    """Focus moves from obj_a to obj_b between frames f0 and f1 (depth of field on)."""
    d = cam.data.dof
    _set(d, use_dof=True, aperture_fstop=fstop)
    d.focus_object = None
    for f, o in ((f0, obj_a), (f1, obj_b)):
        bpy.context.scene.frame_set(f)
        d.focus_distance = (o.matrix_world.translation - cam.matrix_world.translation).length
        d.keyframe_insert("focus_distance", frame=f)
