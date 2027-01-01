"""Grow the finished film's lawn, meadow and field flowers from a few linked tufts."""

import math
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import blend_wind, meadow
from .environments import GARDENS, environment, tones

# The courtyard's own greens; the other gardens grow out of their ground colour.
_LAWN = ("#4f6b24", "#5f7d2b", "#71903a", "#86a047", "#9aa757")
_MEADOW = ("#5c7430", "#7a8d3f", "#95a04e", "#b0a75c", "#c7b573")
_POPPY = "#d42c1c"


def _shades(model, mown):
    key = environment(model)
    if key == "avlu":
        return [tones(c, 1, 1)[0] for c in (_LAWN if mown else _MEADOW)]
    ground = GARDENS[key].ground
    return [tones(ground, s, 1)[0] for s in ((0.55, 0.72, 0.9, 1.08, 1.25) if mown else (0.65, 0.88, 1.1, 1.35, 1.6))]


def _material(model, name, shades, through=0.42):
    """Every blade its own shade, lit through from behind."""
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*shades[len(shades) // 2], 1)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = 0.62
    shader.inputs["Specular IOR Level"].default_value = 0.3
    tuft, blade = tree.nodes.new("ShaderNodeObjectInfo"), tree.nodes.new("ShaderNodeNewGeometry")
    vary, total, wrap = (tree.nodes.new("ShaderNodeMath") for _ in range(3))
    vary.operation, total.operation, wrap.operation = "MULTIPLY", "ADD", "FRACT"
    vary.inputs[1].default_value = 0.65
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    stops = ramp.color_ramp.elements
    while len(stops) < len(shades):
        stops.new(0.5)
    for i, shade in enumerate(shades):
        stops[i].position = i / max(1, len(shades) - 1)
        stops[i].color = (*shade, 1)
    behind, light, mix = (tree.nodes.new("ShaderNode" + n) for n in ("HueSaturation", "BsdfTranslucent", "MixShader"))
    behind.inputs["Saturation"].default_value, behind.inputs["Value"].default_value = 1.15, 1.5
    mix.inputs[0].default_value = through
    link = tree.links.new
    link(blade.outputs["Random Per Island"], vary.inputs[0])
    link(tuft.outputs["Random"], total.inputs[0])
    link(vary.outputs[0], total.inputs[1])
    link(total.outputs[0], wrap.inputs[0])
    link(wrap.outputs[0], ramp.inputs[0])
    link(ramp.outputs[0], shader.inputs["Base Color"])
    link(ramp.outputs[0], behind.inputs["Color"])
    link(behind.outputs[0], light.inputs["Color"])
    link(shader.outputs[0], mix.inputs[1])
    link(light.outputs[0], mix.inputs[2])
    link(mix.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return mat


def _mesh(name, points, faces, mats, index=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    for mat in mats:
        mesh.materials.append(mat)
    if index:
        mesh.polygons.foreach_set("material_index", index)
    mesh.update()
    return bpy.data.objects.new(name, mesh)


def _tuft(name, mat, seed, side, count, height, lean, width):
    """Bent blades of seven points each, spread over a square."""
    rng = random.Random(seed)
    points, faces = [], []
    for _ in range(count):
        x, y = rng.uniform(-side, side) * 0.54, rng.uniform(-side, side) * 0.54
        turn, h, w, out = rng.uniform(0, math.tau), rng.uniform(*height), rng.uniform(*width), rng.uniform(0.08, lean)
        c, s, k = math.cos(turn), math.sin(turn), len(points)
        for u, share in ((0, 1.0), (0.45, 0.9), (0.8, 0.55)):
            o, z = h * out * u * u, h * (u - 0.18 * out * u * u)
            points += [(x + c * o - s * w * share, y + s * o + c * w * share, z), (x + c * o + s * w * share, y + s * o - c * w * share, z)]
        points.append((x + c * h * out, y + s * h * out, h * (1 - 0.18 * out)))
        faces += [(k, k + 1, k + 3, k + 2), (k + 2, k + 3, k + 5, k + 4), (k + 4, k + 5, k + 6)]
    return _mesh(name, points, faces, [mat])


def _flower(name, stem, petal, seed, petals, size):
    """A few stems, each with one open head of folded petals."""
    rng = random.Random(seed)
    points, faces, index = [], [], []
    for _ in range(4):
        x, y, h = rng.gauss(0, 0.12), rng.gauss(0, 0.12), rng.uniform(0.3, 0.52)
        top = Vector((x + rng.gauss(0, 0.04), y + rng.gauss(0, 0.04), h))
        k = len(points)
        points += [(x - 0.0016, y, 0), (x + 0.0016, y, 0), tuple(top)]
        faces.append((k, k + 1, k + 2))
        index.append(0)
        tilt = Matrix.Rotation(rng.uniform(0, 0.6), 4, Vector((rng.gauss(0, 1), rng.gauss(0, 1), 0.01)).normalized())
        for j in range(petals):
            a, k = math.tau * j / petals, len(points)
            wide = 2.3 / petals
            for r, da, z in ((0.12, 0, 0), (0.75, -wide, 0.28), (1.0, 0, 0.36), (0.75, wide, 0.28)):
                points.append(tuple(top + tilt @ (Vector((math.cos(a + da) * r, math.sin(a + da) * r, z)) * size)))
            faces.append((k, k + 1, k + 2, k + 3))
            index.append(1)
    return _mesh(name, points, faces, [stem, petal], index)


def _leaning(places, height, reach=0.25):
    """The turn of every patch, tilted so that it lies on the slope under it."""
    out = np.zeros((len(places), 3), np.float32)
    for i, (x, y, turn, *_) in enumerate(places):
        along = Vector((2 * reach, 0, height(x + reach, y) - height(x - reach, y)))
        across = Vector((0, 2 * reach, height(x, y - reach) - height(x, y + reach)))
        up = along.cross(across).normalized()
        out[i] = (Vector((0, 0, 1)).rotation_difference(up).to_matrix() @ Matrix.Rotation(turn, 3, "Z")).to_euler()
    return out


def scatter(model, name, sources, places, height, mat, leaning=False, sway=0.0):
    """One light object whose points carry linked copies of the sources.

    ``leaning`` tilts them with the land; the others stand upright.
    ``sway`` is how many degrees they give way to the wind."""
    if not places:
        return None
    kinds = bpy.data.collections.new(name + " | tufts")
    for i, obj in enumerate(sources):
        obj.name = f"{name} {i:02d}"
        kinds.objects.link(obj)
    data = np.asarray(places, np.float32)
    n = len(data)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(n)
    spots = np.stack([data[:, 0], -data[:, 1], np.asarray([height(x, y) - 0.004 for x, y, *_ in places], np.float32)], 1)
    mesh.vertices.foreach_set("co", spots.ravel())
    turns = _leaning(places, height) if leaning else np.stack([np.zeros(n), np.zeros(n), data[:, 2]], 1).astype(np.float32)
    mesh.attributes.new("turn", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", turns.ravel())
    for key, kind, values in (("size", "FLOAT", data[:, 3]), ("pick", "INT", data[:, 4].astype(np.int32))):
        mesh.attributes.new(key, kind, "POINT").data.foreach_set("value", values)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    model.group.objects.link(obj)
    group = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for way in ("INPUT", "OUTPUT"):
        group.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    new, link = group.nodes.new, group.links.new
    source, copies = new("GeometryNodeCollectionInfo"), new("GeometryNodeInstanceOnPoints")
    source.inputs["Collection"].default_value = kinds
    source.inputs["Separate Children"].default_value = source.inputs["Reset Children"].default_value = True
    copies.inputs["Pick Instance"].default_value = True

    def value(key, kind):
        node = new("GeometryNodeInputNamedAttribute")
        node.data_type = kind
        node.inputs["Name"].default_value = key
        return next(s for s in node.outputs if s.enabled and s.name == "Attribute")

    rotation = new("FunctionNodeEulerToRotation")
    link(value("turn", "FLOAT_VECTOR"), rotation.inputs[0])
    link(new("NodeGroupInput").outputs[0], copies.inputs["Points"])
    link(source.outputs[0], copies.inputs["Instance"])
    link(value("pick", "INT"), copies.inputs["Instance Index"])
    link(blend_wind.sway(group, rotation.outputs[0], sway) if sway else rotation.outputs[0], copies.inputs["Rotation"])
    link(value("size", "FLOAT"), copies.inputs["Scale"])
    link(copies.outputs[0], new("NodeGroupOutput").inputs[0])
    obj.modifiers.new("Grass", "NODES").node_group = group
    return obj


def _clear(levels, objects, level_z, taken=()):
    """Whether a spot is bare lawn: no room, step, path, bed or water above it."""
    from mathutils.bvhtree import BVHTree

    points, faces = [], []
    for obj in objects:
        name = obj.active_material.name if obj.type == "MESH" and obj.active_material else ""
        if "when" in obj or not name or name.startswith(("estate_lawn", "estate_sward", "estate_shrub", "estate_sage", "estate_grass", "estate_floret", "estate_bark", "leaf")):
            continue
        k, world = len(points), obj.matrix_basis
        points += [world @ v.co for v in obj.data.vertices]
        faces += [tuple(k + i for i in p.vertices) for p in obj.data.polygons]
    tree = BVHTree.FromPolygons(points, faces) if faces else None
    rooms = [*(r["rect"] for r in levels[0]["rooms"]), *taken]
    down = Vector((0, 0, -1))

    def free(x, y, reach):
        if any(u - reach < x < u + w + reach and v - reach < y < v + d + reach for u, v, w, d in rooms):
            return False
        if tree is None:
            return True
        for dx, dy in ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            # Leaves overhead do not count, only what lies on the ground.
            hit = tree.ray_cast(Vector((x + dx * reach, -y - dy * reach, level_z + 0.4)), down, 0.8)[0]
            if hit is not None and hit.z > level_z - 0.05:
                return False
        return True

    return free


def _wide(model):
    """Metres by which a planned garden wants its lawn wider than the level ground."""
    return (model.plan.get("yard") or {}).get("mown", 0.0)


def lawn(model, levels, objects, level_z, taken=()):
    """Mown grass over the level garden, up to the edges of what was built there.

    ``taken`` are further rectangles without grass."""
    from . import plot, site_layout

    site, wide = site_layout.bounds(levels), _wide(model)

    cover = GARDENS[environment(model)].grass
    if not cover:
        return None
    mat = _material(model, "meadow_lawn", _shades(model, True))
    look = dict(height=(0.035, 0.085), lean=0.7, width=(0.0016, 0.0032))
    sources = [_tuft("lawn", mat, 100 + q, meadow.PATCH, 640, **look) for q in range(meadow.KINDS)]
    sources += [_tuft("lawn edge", mat, 200 + q, meadow.PATCH / 2, 160, **look) for q in range(meadow.KINDS)]
    places = meadow.lawn(
        site, _clear(levels, objects, level_z, taken), min(1.0, cover * 1.3), plot.corners(model.plan), wide)

    def height(x, y):
        # Beyond the level garden the mown grass follows the land.
        return meadow.ground(lambda u, v: site_layout.rise(site, u, v), x, y, level_z) if wide else level_z

    return scatter(model, "Meadow | lawn", sources, places, height, mat, leaning=bool(wide))


def field(model, site, rise, level_z, sloping=False):
    """Long grass and field flowers on the rising ground around the garden."""
    from . import around, horizon, plot

    garden, ring = GARDENS[environment(model)], plot.corners(model.plan)
    if not garden.grass:
        return []
    mat = _material(model, "meadow_tall", _shades(model, False))
    sources = [
        _tuft("tall", mat, 300 + q, meadow.TUFT, 330, (0.12, 0.42), 0.6, (0.0018, 0.0038)) for q in range(meadow.KINDS)
    ]

    def height(x, y):
        return meadow.ground(rise, x, y, level_z, sloping)

    free = around.free(model.plan)

    def open_(spots):
        return [s for s in spots if free(s[0], s[1], 0.1, 0.25)]

    spots = meadow.tall(site, garden.grass, ring, _wide(model))
    if horizon.views(model.plan):
        spots += meadow.loose(site, ring, garden.grass)
    made = [scatter(model, "Meadow | long grass", sources, open_(spots), height, mat, sway=8.0)]
    pale = _material(model, "meadow_daisy", [tones(garden.flowers, 1, 1)[0]] * 2, 0.4)
    red = _material(model, "meadow_poppy", [tones(_POPPY, s, 1)[0] for s in (0.8, 1.1)], 0.5)
    heads = [_flower("daisy", mat, pale, q, 9, 0.026) for q in (1, 2)] + [_flower("poppy", mat, red, q, 5, 0.042) for q in (3, 4)]
    made.append(scatter(model, "Meadow | flowers", heads, open_(meadow.flowers(site, garden.grass, ring, _wide(model))), height, pale, sway=9.0))
    return [obj for obj in made if obj]
