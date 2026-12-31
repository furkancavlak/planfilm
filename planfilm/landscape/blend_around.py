"""The neighbouring houses and the roads of ``around.py``. Runs in Blender."""

import math
import random

import bpy
from mathutils import Matrix

from planfilm.building import roofs
from planfilm.building.blend import blend_exterior, blend_laying
from planfilm.materials.blend import blend_cladding
from planfilm.shared.blend import Shape

from . import around, plot

DEEP = 0.16  # how far a window lies in the wall
TILED = 45.0  # metres from the plot within which roof tiles are laid one by one
FRAMED = 90.0  # and within which windows have frames, sills and curtains
WOOD = ("fx_white_frame", "fx_white_frame", "fx_oak_frame", "fx_oak_frame", "fx_shutter_green")


def _plain(model, name, colour, rough, light=0.0):
    if name not in model.materials:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*blend_cladding.rgb(colour), 1)
        bsdf.inputs["Roughness"].default_value = rough
        if light:
            bsdf.inputs["Emission Color"].default_value = (*blend_cladding.rgb("ffc680"), 1)
            bsdf.inputs["Emission Strength"].default_value = light
            mat.cycles.emission_sampling = "NONE"
        model.materials[name] = mat
    return model.materials[name]


def _plaster(model, colour):
    """The plaster of the house in another colour."""
    name = "Neighbour | " + colour
    if name not in model.materials:
        source = blend_cladding.build("fx_render")
        source.name = name
        n = blend_cladding.Nodes(source)
        base = n.bsdf.inputs["Base Color"]
        ratio = [a / b for a, b in zip(blend_cladding.rgb(colour), blend_cladding.rgb("eeebe3"))]
        if base.is_linked:
            n.set(base, n.vec("MULTIPLY", base.links[0].from_socket, ratio))
        else:
            base.default_value = (*[v * r for v, r in zip(base.default_value, ratio)], 1)
        model.materials[name] = source
    return model.materials[name]


def _asphalt(model):
    name = "Neighbour | asphalt"
    if name not in model.materials:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        n = blend_cladding.Nodes(mat)
        place = n.new("NewGeometry").outputs["Position"]
        broad, grain = n.noise(place, 0.5, 4), n.noise(place, 90, 2)
        n.set(n.bsdf.inputs["Base Color"], n.scale_color(blend_cladding.rgb("5b5853"), n.remap(broad, 0.3, 0.7, 0.8, 1.18)))
        n.set(n.bsdf.inputs["Roughness"], n.remap(broad, 0.3, 0.7, 0.78, 0.95))
        bump = n.new("Bump", Strength=0.35, Distance=0.004)
        n.set(bump.inputs["Height"], grain)
        n.set(n.bsdf.inputs["Normal"], bump.outputs["Normal"])
        model.materials[name] = mat
    return model.materials[name]


def _house(model, house, lanes, away):
    """The objects of one neighbour, standing on its own ground."""
    own = random.Random(house["number"])
    ring = [(x, -y) for x, y in house["corners"]]
    sides = plot._sides(ring)
    turned = plot.area(ring) < 0  # then the inside lies to the right of each side
    base = plot.GROUND + house["base"]
    foot, high = house["low"] - house["base"] - 0.8, around.tall(house)
    near = away < FRAMED
    wall = _plaster(model, house["wall"])
    glass = _plain(model, "Neighbour | glass", "1b2226", 0.04)
    evening = (getattr(model, "look", None) or {}).get("light") in ("dusk", "night")
    lamp = _plain(model, "Neighbour | lit room", "6b5a45", 0.6, 1.4) if evening else None
    # Rooms that are lit in the closing view only look like the other windows until then.
    later = _plain(model, "Neighbour | lit room", "1b2226", 0.04, 1.4) if not evening and getattr(model, "nightfall", False) else None
    home = random.Random(house["number"] + 1)
    cloth = _plain(model, "Neighbour | curtain", "d9d2c4", 0.9)
    plinth, iron = _plain(model, "Neighbour | plinth", "9a9284", 0.9), _plain(model, "Neighbour | iron", "26282a", 0.45)
    wood = model.materials[blend_cladding.ensure(model, WOOD[house["number"] % len(WOOD)])]
    shape = Shape()

    def frame(side):
        """Along the wall, out of it and up."""
        a, b = sides[side]
        long = math.dist(a, b)
        x, y = (b[0] - a[0]) / long, (b[1] - a[1]) / long
        out = (-y, x) if turned else (y, -x)
        return Matrix(((x, out[0], 0, a[0]), (y, out[1], 0, a[1]), (0, 0, 1, 0), (0, 0, 0, 1))), long

    def flat(mat, matrix, *corners):
        shape.add(corners, [tuple(range(len(corners)))], mat, matrix, smooth=False)

    holes = around.openings(house, lanes)
    for side in range(len(sides)):
        matrix, long = frame(side)
        own_holes = [h for h in holes if h[0] == side]
        xs = sorted({0.0, long, *(v for h in own_holes for v in h[1:3])})
        zs = sorted({foot, high, *(v for h in own_holes for v in h[3:5])})
        for u, v in zip(xs, xs[1:]):
            for low, up in zip(zs, zs[1:]):
                if not any(h[1] - 1e-6 <= u and v <= h[2] + 1e-6 and h[3] - 1e-6 <= low and up <= h[4] + 1e-6 for h in own_holes):
                    flat(wall, matrix, (u, 0, low), (v, 0, low), (v, 0, up), (u, 0, up))
        for _, u, v, low, up, kind in own_holes:
            for p, q in (((u, low), (u, up)), ((v, up), (v, low)), ((u, up), (v, up)), ((v, low), (u, low))):
                flat(wall, matrix, (p[0], 0, p[1]), (q[0], 0, q[1]), (q[0], -DEEP, q[1]), (p[0], -DEEP, p[1]))
            if kind == "door":
                shape.box(u, v, -DEEP - 0.04, -DEEP + 0.02, low, up, wood, matrix)
                shape.box(u - 0.15, v + 0.15, 0, 0.9, foot, low - 0.02, plinth, matrix)
                continue
            flat(lamp if lamp and own.random() < 0.4 else later if later and home.random() < 0.4 else glass, matrix, (u, -DEEP, low), (v, -DEEP, low), (v, -DEEP, up), (u, -DEEP, up))
            if near:
                c, middle = 0.06, (u + v) / 2
                bars = [(u, u + c, low, up), (v - c, v, low, up), (u, v, low, low + c), (u, v, up - c, up)]
                for a, b, s, t in (*bars, (middle - c / 2, middle + c / 2, low, up)):
                    shape.box(a, b, -DEEP, -DEEP + 0.05, s, t, wood, matrix)
                if own.random() < 0.5:
                    share = (v - u) * own.uniform(0.25, 0.5)
                    flat(cloth, matrix, *((x, -DEEP + 0.004, z) for x, z in (
                        (u + c, low + c), (u + share, low + c), (u + share, up - c), (u + c, up - c))))
                if kind == "window":
                    shape.box(u - 0.06, v + 0.06, -DEEP, 0.05, low - 0.05, low, plinth, matrix)
            if kind == "balcony":
                shape.box(u - 0.7, v + 0.7, 0, 1.3, low - 0.2, low - 0.03, wall, matrix)
                if near:
                    reach = v - u + 1.4
                    for i in range(int(reach / 0.12) + 1):
                        shape.box(u - 0.69 + i * 0.12, u - 0.675 + i * 0.12, 1.255, 1.27, low - 0.03, low + 0.95, iron, matrix)
                    for x in (u - 0.7, v + 0.685):
                        for i in range(11):
                            shape.box(x, x + 0.015, 0.05 + i * 0.12, 0.065 + i * 0.12, low - 0.03, low + 0.95, iron, matrix)
                    for x0, x1, y0, y1 in ((u - 0.7, v + 0.7, 1.24, 1.29), (u - 0.71, u - 0.67, 0, 1.29), (v + 0.67, v + 0.71, 0, 1.29)):
                        shape.box(x0, x1, y0, y1, low + 0.95, low + 1.0, iron, matrix)
                else:
                    shape.box(u - 0.7, v + 0.7, 1.22, 1.3, low - 0.03, low + 0.8, wall, matrix)
        if near:
            shape.box(-0.02, long + 0.02, 0, 0.02, foot, around.PLINTH - 0.02, plinth, matrix)
    place, made = Matrix.Translation((0, 0, base)), []
    made.append(shape.build(f"Neighbour {house['number'] + 1}", model.group, place))
    made += _roof(model, house, high, place, away < TILED)
    return made


def _roof(model, house, high, place, tiled):
    name, ring = f"Neighbour {house['number'] + 1}", house["corners"]
    kind = house["roof"]
    roof = None
    if kind == "gable":
        roof = roofs.gable(ring, overhang=0.5, pitch=26, base_height=high)
    if kind == "hip" or roof is not None and not roof.ok:
        roof = roofs.hip(ring, overhang=0.55, pitch=24, base_height=high)
    level = roof is None or not roof.ok
    if level:
        roof = roofs.flat(ring, base_height=high, parapet_height=0.6)
    if not roof.ok:
        print("PlanFilm: no roof for", name, "-", roof.reason, flush=True)
        return []
    roof, made = roofs.to_blender(roof), []
    plaster = _plaster(model, house["wall"]).name
    _plain(model, "Neighbour | deck", "b9b3a6", 0.9)
    if tiled and not level:
        made += blend_laying.tiled_roof(model, roof, name)
    parts = (
        ("slope", "fx_underlay" if made else "fx_clay_tile", True), ("soffit", "fx_timber_soffit", False),
        ("eave_fascia", "fx_timber_soffit", False), ("barge", "fx_timber_soffit", False), ("gable_end", plaster, False),
        ("deck", "Neighbour | deck", False), ("parapet", plaster, False), ("coping", plaster, False),
    )
    known = {tag for part in parts for tag in part[:1]}
    rest = set(roof.tags) - known
    for tag, mat, slopes in (*parts, *((tag, plaster, False) for tag in sorted(rest))):
        if mat not in model.materials:
            blend_cladding.ensure(model, mat)
        verts, faces, downs = blend_exterior._faces_by(roof, {tag})
        if not faces:
            continue
        obj = model.mesh(verts, faces, f"{name} {tag}", Matrix.Identity(4), mat)
        if slopes:
            blend_exterior._uv_slopes(obj.data, downs)
        made.append(obj)
    for obj in made:
        obj.matrix_world = place @ obj.matrix_world
        if blend_exterior.ROOF_TAG in obj:
            del obj[blend_exterior.ROOF_TAG]
    return made


def _edges(line, off):
    """The line moved sideways, mitred where it turns."""
    out = []
    for i, (x, y) in enumerate(line):
        before, after = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        ways = []
        for a, b in ((before, (x, y)), ((x, y), after)):
            long = math.dist(a, b)
            if long > 1e-6:
                ways.append((-(b[1] - a[1]) / long, (b[0] - a[0]) / long))
        nx, ny = sum(w[0] for w in ways), sum(w[1] for w in ways)
        size = max(nx * nx + ny * ny, 1.0) / len(ways)
        out.append((x + nx * off / size, y + ny * off / size))
    return out


def _roads(model, ground, level_z):
    """Every road as a strip that follows its own height, with its pavements beside it."""
    asphalt = _asphalt(model)
    stone, kerb = _plain(model, "Neighbour | pavement", "a29d92", 0.9), _plain(model, "Neighbour | kerb", "b7b4ac", 0.85)
    earth = _plain(model, "Neighbour | roadside", "8c7f69", 0.97)
    made = []

    def strip(shape, road, near, far, up, mat, deep, use=None):
        a, b = _edges(road["line"], near), _edges(road["line"], far)
        for i in range(len(a) - 1):
            if use and not use(i):
                continue
            low, high = (level_z + road["high"][k] + up for k in (i, i + 1))
            top = [(a[i], low), (b[i], low), (b[i + 1], high), (a[i + 1], high)]
            points = [(x, -y, z - d) for d in (0, deep) for (x, y), z in top]
            shape.add(points, [(0, 1, 2, 3), (0, 4, 5, 1), (2, 6, 7, 3), (1, 5, 6, 2), (3, 7, 4, 0)], mat, smooth=False)

    for number, road in enumerate(ground.roads):
        half, others = road["width"] / 2, [r for r in ground.roads if r is not road]

        def apart(i, side):
            """A pavement stops where another road comes in."""
            x, y = _edges(road["line"][i: i + 2], side * (half + road["pavement"] / 2))[0]
            return all(around._off(x, y, r["line"]) > r["width"] / 2 + 0.1 for r in others)

        shape = Shape()
        # Where two roads cross one lies a few millimetres higher, so neither flickers.
        strip(shape, road, -half, half, 0.03 + 0.004 * number, asphalt, 0.4)
        if not road["pavement"]:  # bare ground beside the asphalt
            strip(shape, road, -half - 0.4, half + 0.4, 0.008 + 0.004 * number, earth, 0.4)
        else:
            for side in (-1, 1):
                use = lambda i, side=side: apart(i, side)  # noqa: E731
                strip(shape, road, side * half, side * (half + 0.12), 0.03 + around.KERB, kerb, 0.4, use)
                strip(shape, road, side * (half + 0.12), side * (half + road["pavement"]), 0.02 + around.KERB, stone, 0.4, use)
        made.append(shape.build(f"Road {number + 1}", model.group))
    return made


def build(model, ground, level_z):
    """All objects round the plot; ``ground`` is the ``around.Ground`` they stand on."""
    ring, lanes = plot.corners(model.plan), around.roads(model.plan)
    model.datum = Matrix.Identity(4)
    made = _roads(model, ground, level_z)
    for house in ground.houses:
        away = min(-plot.room(ring, *p) for p in house["corners"])
        made += _house(model, house, lanes, away)
    return [obj for obj in made if obj]
