"""The mountains and the sea of ``horizon.py``. Runs in Blender."""

import math

import bpy
from mathutils import Matrix

from planfilm.materials.blend import blend_cladding

from . import horizon, plot

STEP = 1.0  # degrees between two spokes of the far land
SIGHT = 6000.0  # metres after which most of a colour is lost in the air
WATER = 14000.0


def _air(n, shader):
    """Fade a surface into the sky behind it with distance."""
    seen = n.new("CameraData").outputs["View Distance"]
    lost = n.math("SUBTRACT", 1.0, n.math("POWER", 2.718, n.math("DIVIDE", seen, -SIGHT)))
    clear, mix = n.new("BsdfTransparent"), n.new("MixShader")
    n.set(mix.inputs[0], lost)
    n.set(mix.inputs[1], shader)
    n.set(mix.inputs[2], clear.outputs[0])
    out = next(node for node in n.tree.nodes if node.type == "OUTPUT_MATERIAL")
    n.set(out.inputs["Surface"], mix.outputs[0])


def _cover(n, place, up):
    """(colour, height for the bump) of open land: meadows, dry grass, bare soil, scrub and rock."""
    broad, patch, fine = n.noise(place, 0.0035, 5, 0.6), n.noise(place, 0.012, 9, 0.68), n.noise(place, 0.16, 4, 0.65)
    crowns = n.voronoi(place, 0.17)["Distance"]
    # Fields of their own colour, each 30 to 80 m wide, with ragged edges.
    field = n.noise(place, 0.021, 6, 0.62, 0.6)
    damp, worn = n.noise(place, 0.008, 4, 0.55), n.noise(place, 0.034, 7, 0.66)
    grass = n.mix(n.smooth(0.3, 0.7, fine), "7c7440", "a69859")
    grass = n.mix(n.smooth(0.47, 0.56, field), grass, n.mix(fine, "465a1f", "707d33"))
    grass = n.mix(n.math("MULTIPLY", n.smooth(0.52, 0.62, damp), 0.7), grass, n.mix(fine, "3d5420", "5f7a30"))
    grass = n.mix(n.math("MULTIPLY", n.smooth(0.59, 0.66, worn), 0.8), grass, n.mix(fine, "7d5f41", "a98b63"))
    # Scrub gathers in the hollows and thins out towards the crests; single bushes stand between.
    cover = n.math("ADD", n.math("MULTIPLY", patch, 0.72), n.math("MULTIPLY", broad, 0.4))
    scrub = n.math("MULTIPLY", n.smooth(0.54, 0.62, cover), n.smooth(0.62, 0.4, crowns))
    single = n.math("MULTIPLY", n.smooth(0.42, 0.56, cover), n.smooth(0.24, 0.16, crowns))
    green = n.math("MAXIMUM", scrub, single)
    leaves = n.scale_color(n.mix(fine, "1f2f16", "46562a"), n.remap(crowns, 0.0, 0.7, 1.2, 0.5))
    color = n.mix(green, grass, leaves)
    rock = n.math("MULTIPLY", n.smooth(0.14, 0.3, n.math("SUBTRACT", 1.0, up)), n.smooth(0.44, 0.62, n.noise(place, 0.02, 8, 0.7)))
    deep = n.math("MULTIPLY", n.math("MULTIPLY", n.math("MINIMUM", crowns, 0.7), green), 0.6)
    return n.mix(n.math("MULTIPLY", rock, 0.75), color, "9a9080"), n.math("SUBTRACT", n.math("MULTIPLY", fine, 0.6), deep)


def _land(model):
    """The open land, as it looks from hundreds of metres."""
    mat = bpy.data.materials.new("Far land")
    mat.use_nodes = True
    n = blend_cladding.Nodes(mat)
    geo = n.new("NewGeometry")
    color, height = _cover(n, geo.outputs["Position"], n.sep(geo.outputs["Normal"])[2])
    n.set(n.bsdf.inputs["Base Color"], color)
    n.set(n.bsdf.inputs["Roughness"], 0.95)
    # Blades and stones do not shine at a flat angle the way a smooth plain does.
    n.set(n.bsdf.inputs["Specular IOR Level"], 0.08)
    bump = n.new("Bump", Strength=0.8, Distance=3.0)
    n.set(bump.inputs["Height"], height)
    n.set(n.bsdf.inputs["Normal"], bump.outputs["Normal"])
    _air(n, n.bsdf.outputs[0])
    return mat


def blend_in(model, plan):
    """Let the ground near the plot take the colours of the open land on its way out to it."""
    if not horizon.views(plan):
        return
    n = blend_cladding.Nodes(model.materials["estate_lawn"])
    geo = n.new("NewGeometry")
    place, far = geo.outputs["Position"], horizon.Far(plan)
    x, y, _ = n.sep(place)
    off = n.math("SQRT", n.math("ADD", n.math("POWER", n.math("SUBTRACT", x, far.x), 2.0), n.math("POWER", n.math("ADD", y, far.y), 2.0)))
    # Ragged, or the change would draw a circle round the house.
    off = n.math("ADD", off, n.math("MULTIPLY", n.math("SUBTRACT", n.noise(place, 0.05, 5, 0.65), 0.5), 50.0))
    near = n.bsdf.inputs["Base Color"].links[0].from_socket
    color, _ = _cover(n, place, n.sep(geo.outputs["Normal"])[2])
    n.set(n.bsdf.inputs["Base Color"], n.mix(n.smooth(*horizon.FADE, off), near, color))


def scrub(model, plan, ground, models, level_z):
    """Bushes on the open land, linked copies of the wood's own."""
    from .blend_meadow import scatter

    bushes = [variants[-1] for variants in models if len(variants) > 2]
    places = horizon.scrub(plan, ground, len(bushes)) if bushes else []
    made = []
    for part, name in enumerate(("wood", "leaves")):
        sources = [bpy.data.objects.new(obj.name, obj.data) for obj in (pair[part] for pair in bushes)]
        if places:
            made.append(scatter(model, f"Open land | {name}", sources, places, lambda x, y: level_z + ground(x, y), sources[0].active_material))
    return made


def _water(model):
    mat = bpy.data.materials.new("Far sea")
    mat.use_nodes = True
    n = blend_cladding.Nodes(mat)
    place = n.new("NewGeometry").outputs["Position"]
    n.set(n.bsdf.inputs["Base Color"], n.mix(n.noise(place, 0.002, 3), "123f55", "1d5a70"))
    n.set(n.bsdf.inputs["Roughness"], n.remap(n.noise(place, 0.0016, 3), 0.35, 0.65, 0.14, 0.32))
    n.bsdf.inputs["IOR"].default_value = 1.33
    bump = n.new("Bump", Strength=0.35, Distance=0.5)
    n.set(bump.inputs["Height"], n.math("ADD", n.noise(place, 0.12, 4), n.noise(place, 0.6, 2)))
    n.set(n.bsdf.inputs["Normal"], bump.outputs["Normal"])
    _air(n, n.bsdf.outputs[0])
    return mat


def _mesh(model, name, points, faces, mat):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces)
    data.materials.append(mat)
    data.polygons.foreach_set("use_smooth", [True] * len(faces))
    data.update()
    obj = bpy.data.objects.new(name, data)
    obj.matrix_world = Matrix.Identity(4)
    model.group.objects.link(obj)
    return obj


def build(model, plan, ground, inner, level_z):
    """The land from the edge ``inner`` (x0, y0, x1, y1) of the modelled ground to the horizon."""
    far = horizon.Far(plan)
    x0, y0, x1, y1 = inner
    start = 0.85 * min(far.x - x0, x1 - far.x, far.y - y0, y1 - far.y)
    radii, count = horizon.rings(start), round(360 / STEP)
    points, faces = [], []
    for r in radii:
        for k in range(count):
            a = math.tau * k / count
            x, y = far.x + r * math.sin(a), far.y - r * math.cos(a)
            deep = min(x - x0, x1 - x, y - y0, y1 - y)  # it dives under the near ground
            points.append((x, -y, level_z - 0.034 + ground(x, y) - max(0.0, min(3.0, 0.25 * deep + 0.02))))
    for i in range(len(radii) - 1):
        for k in range(count):
            m = (k + 1) % count
            faces.append((i * count + k, (i + 1) * count + k, (i + 1) * count + m, i * count + m)[::-1])
    made = [_mesh(model, "Far land", points, faces, _land(model))]
    # A high mountain must not put the house in the shade: the film's sun is chosen for the rooms.
    made[0].visible_shadow = False
    for number, (level, begin, end, near) in enumerate(horizon.sea(plan), 1):
        spokes = max(8, math.ceil((end - begin) / 3))
        points = []
        for r in (near, WATER):
            for k in range(spokes + 1):
                a = math.radians(begin + (end - begin) * k / spokes)
                points.append((far.x + r * math.sin(a), -(far.y - r * math.cos(a)), plot.GROUND + level))
        n = spokes + 1
        faces = [(k, k + 1, n + k + 1, n + k) for k in range(spokes)]
        made.append(_mesh(model, f"Far sea {number}", points, faces, _water(model)))
    return made
