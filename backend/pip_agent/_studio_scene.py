"""Photograph the LDraw part assemblies using an orthographic product camera."""

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

p = Path(sys.argv[sys.argv.index("--") + 1])

data = json.loads((p / "geometry.json").read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
refined = data.get("refined", False)
s = bpy.context.scene
s.render.engine = "CYCLES"
s.cycles.samples = 30
# A view through both sides of a cabin crosses at least four transparent surfaces.
s.cycles.max_bounces = 8 if data["transparent"] else 4
# Some Linux builds ship without OpenImageDenoise.
s.cycles.use_denoising = bpy.app.build_options.cycles
s.render.threads_mode = "FIXED"
s.render.threads = 4
s.render.resolution_percentage = 100
s.render.resolution_x = 3000
s.render.image_settings.file_format = "PNG"

s.view_settings.view_transform = "AgX"
s.view_settings.look = "AgX - Medium High Contrast"
world = bpy.data.worlds.new("Sky")
world.use_nodes = True
world.node_tree.nodes.get("Background").inputs[0].default_value = (0.96, 0.97, 1, 1) if refined else (0.84, 0.9, 1, 1)
world.node_tree.nodes.get("Background").inputs[1].default_value = 0.83 if refined else 0.65
s.world = world


def mat(name, c, r):
    m = bpy.data.materials.new(str(name))
    m.use_nodes = True
    bs = m.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*c, 1)
    bs.inputs["Roughness"].default_value = r
    bs.inputs["IOR"].default_value = 1.5
    if name in data["transparent"]:
        transmission = "Transmission Weight" if "Transmission Weight" in bs.inputs else "Transmission"
        bs.inputs[transmission].default_value = 0.83
        bs.inputs["Roughness"].default_value = 0.12
    elif refined and name in (82, 297, 179):
        bs.inputs["Metallic"].default_value = 0.48
        bs.inputs["Roughness"].default_value = 0.29
    elif name in data["silver"]:
        bs.inputs["Metallic"].default_value = 0.5
    return m


colors = {int(k): mat(int(k), c, 0.27) for k, c in data["rgb"].items()}


def add(n, d):
    o = bpy.data.objects.new(n, d)
    s.collection.objects.link(o)
    return o


meshes = {}
for k, (v, f) in data["mesh"].items():
    m = bpy.data.meshes.new(k)
    m.from_pydata(v, [], f)
    m.validate()
    m.update()
    m.materials.append(next(iter(colors.values())))
    meshes[k] = m
lo, hi = Vector(data["bounds"][:3]) / 20, Vector(data["bounds"][3:]) / 20
origin = (lo + hi) / 2
scale = 240 / max(hi - lo)
# Map LDraw Y-down to Blender Z-up.
world_basis = Matrix(((1, 0, 0), (0, 0, 1), (0, -1, 0)))
if (hi - lo).z > (hi - lo).x:
    world_basis = Matrix.Rotation(-math.pi / 2, 3, "Z") @ world_basis
for k, c, t in data["parts"]:
    obj = add(k, meshes[k])
    obj.material_slots[0].link = "OBJECT"
    obj.material_slots[0].material = colors[c]
    turn = Matrix((t[3:6], t[6:9], t[9:]))
    a = (world_basis @ turn).to_4x4()
    a.translation = scale * (world_basis @ (Vector(t[:3]) / 20 - origin))
    obj.matrix_world = a
    # Narrow physical seams between adjacent blocks for legible brick courses.
    obj.scale = tuple(x * 0.996 * scale for x in obj.scale)
z = -scale * (hi.y - origin.y)
bpy.ops.mesh.primitive_plane_add(size=2000, location=(0, 0, z - 0.012))
table = (0.86, 0.88, 0.91) if refined else (0.67, 0.72, 0.78)
bpy.context.object.data.materials.append(mat("table", table, 0.72))


def light(xyz, e, w):
    d = bpy.data.lights.new("Silk", "AREA")
    d.energy = e
    d.shape = "DISK"
    d.size = w
    o = add("Silk", d)
    o.location = xyz
    o.rotation_euler = (-o.location).to_track_quat("-Z", "Y").to_euler()


light((-50, -65, 105), 190000, 74)
light((66, 48, 57), 190000, 56)
light((75, -55, 30), 52000, 55)


def shot(name, yaw, tilt):
    angle = math.radians(yaw)
    elev = math.radians(tilt)
    cam = add("Lens", bpy.data.cameras.new("Lens"))
    s.camera = cam
    cam.data.type = "ORTHO"
    cam.location = (
        Vector(
            (
                math.sin(angle) * math.cos(elev),
                -math.cos(angle) * math.cos(elev),
                math.sin(elev),
            )
        )
        * 340
    )
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 2000
    bpy.context.view_layer.update()
    view = cam.matrix_world.inverted()
    points = [
        view @ (obj.matrix_world @ Vector(c))
        for obj in s.objects
        if obj.type == "MESH" and obj.name != "Plane"
        for c in obj.bound_box
    ]
    low = [min(q[i] for q in points) for i in (0, 1)]
    high = [max(q[i] for q in points) for i in (0, 1)]
    width = (high[0] - low[0]) * 1.095
    height = (high[1] - low[1]) + width * 0.09
    size = max(width, height)
    cam.data.ortho_scale = size
    cam.location += cam.rotation_euler.to_matrix() @ Vector(
        ((high[0] + low[0]) / 2, (high[1] + low[1]) / 2, 0)
    )
    s.render.resolution_x = max(1, round(3000 * width / size))
    s.render.resolution_y = max(1, round(3000 * height / size))
    s.render.filepath = str(p / (name + ".png"))
    try:
        bpy.ops.render.render(write_still=True)
    except RuntimeError as exc:
        if "denois" not in str(exc).lower():
            raise
        s.cycles.use_denoising = False
        bpy.ops.render.render(write_still=True)


shot("Studio", -30, 15)
