"""Throwaway contact sheet of planfilm.building.roofs: hip, gable, shed and flat on five outlines.

blender --background --factory-startup --python tools/roof_sheet.py -- --out local/yonetmen-1217/cati/ozet.png
"""

import json
import math
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from planfilm.building import footprint, roofs

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.join(ROOT, argv[argv.index("--out") + 1]) if "--out" in argv else os.path.join(
    ROOT, "local", "yonetmen-1217", "cati", "ozet.png")
WALL = 3.0


def villa():
    path = os.path.join(ROOT, "local/opus-qa-1217/checks/revfinal/villa/model.json")
    with open(path, encoding="utf-8") as fh:
        plan = json.load(fh)
    ring = footprint.outline(plan["floors"][0])["rings"][0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    # plan +y is down: mirror into a y-up frame
    return [(x - min(xs), max(ys) - y) for x, y in ring], []


SHAPES = [
    ("dikdortgen", [(0, 0), (12, 0), (12, 8), (0, 8)], []),
    ("L", [(0, 0), (12, 0), (12, 5), (5, 5), (5, 11), (0, 11)], []),
    ("U", [(0, 0), (14, 0), (14, 10), (10, 10), (10, 4), (4, 4), (4, 10), (0, 10)], []),
    ("avlulu", [(0, 0), (14, 0), (14, 12), (0, 12)], [[(4, 4), (10, 4), (10, 8), (4, 8)]]),
    ("villa",) + villa(),
]
KINDS = [("hip", roofs.hip, dict(pitch=30)), ("gable", roofs.gable, dict(pitch=35)),
         ("shed", roofs.shed, dict(pitch=10)), ("flat", roofs.flat, dict())]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def material(name, rgb, rough=0.85):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = rough
    return m


MATS = {
    "slope": material("roof", (0.62, 0.42, 0.34)),
    "soffit": material("soffit", (0.55, 0.53, 0.5)),
    "eave_fascia": material("fascia", (0.32, 0.3, 0.28)),
    "gable_end": material("gable", (0.86, 0.84, 0.8)),
    "deck": material("deck", (0.55, 0.55, 0.55)),
    "parapet": material("parapet", (0.86, 0.84, 0.8)),
    "coping": material("coping", (0.4, 0.4, 0.42)),
    "wall": material("wall", (0.9, 0.88, 0.84)),
    "ground": material("ground", (0.7, 0.72, 0.68)),
    "fail": material("fail", (0.8, 0.1, 0.1)),
}
TAG_ORDER = list(MATS)


def add_mesh(name, verts, faces, mats, at):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x + at[0], y + at[1], z) for x, y, z in verts], [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    used = []
    for tag in mats:
        if tag not in used:
            used.append(tag)
    for tag in used:
        ob.data.materials.append(MATS[tag])
    for poly, tag in zip(me.polygons, mats):
        poly.material_index = used.index(tag)
    return ob


def walls(rings, at, top):
    verts, faces = [], []
    for R in rings:
        n = len(R)
        for i in range(n):
            a, b = R[i], R[(i + 1) % n]
            k = len(verts)
            verts += [(a[0], a[1], 0), (b[0], b[1], 0), (b[0], b[1], top), (a[0], a[1], top)]
            faces.append([k, k + 1, k + 2, k + 3])
    add_mesh("walls", verts, faces, ["wall"] * len(faces), at)


def label(text, x, y, size=2.2):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body = text
    cu.size = size
    ob = bpy.data.objects.new("t", cu)
    ob.location = (x, y, 0.05)
    scene.collection.objects.link(ob)
    ob.data.materials.append(MATS["coping"])


SPACE_X, SPACE_Y = 30, 26
report = []
for r, (sname, P, holes) in enumerate(SHAPES):
    for c, (kname, fn, kw) in enumerate(KINDS):
        at = (c * SPACE_X, -r * SPACE_Y)
        roof = fn(P, holes, base_height=WALL, **kw)
        report.append("%s %s ok=%s %s %s" % (sname, kname, roof.ok, roof.reason, roof.notes))
        if not roof.ok:
            label("%s: %s" % (kname, "yok"), at[0], at[1] + 4, 1.6)
            continue
        walls(roof.footprint, at, WALL)
        add_mesh("%s_%s" % (sname, kname), roof.vertices, roof.faces, roof.tags, at)
    label(sname, -16, -r * SPACE_Y + 4)
for c, (kname, _, _) in enumerate(KINDS):
    label(kname, c * SPACE_X + 3, 24)

bpy.ops.mesh.primitive_plane_add(size=1, location=(55, -45, -0.01))
g = bpy.context.object
g.scale = (200, 200, 1)
g.data.materials.append(MATS["ground"])

sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 3.5
sun.data.angle = math.radians(3)
sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(-35))
scene.collection.objects.link(sun)
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.75, 0.78, 0.82, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
scene.world = world

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.type = "ORTHO"
cam.data.ortho_scale = 158
scene.collection.objects.link(cam)
cx, cy = 1.5 * SPACE_X + 8, -2 * SPACE_Y + 2
d = 120
cam.location = (cx + d * 0.55, cy - d * 0.65, d * 0.75)
direction = (cx - cam.location[0], cy - cam.location[1], 3 - cam.location[2])
from mathutils import Vector  # noqa: E402

cam.rotation_euler = Vector(direction).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam
scene.render.engine = "CYCLES"
scene.cycles.samples = 24
scene.cycles.use_denoising = True
scene.render.resolution_x = 2000
scene.render.resolution_y = 1700
scene.render.filepath = OUT
scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.render.render(write_still=True)
print("\n".join(report))
print("WROTE", OUT)
