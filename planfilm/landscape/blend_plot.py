"""The wall round the plot and its gate, in the materials of the house. Runs in Blender."""

import math

from mathutils import Matrix, Vector

from planfilm.building import facades, laying
from planfilm.materials.blend import blend_cladding
from planfilm.shared.blend import Shape

from . import plot

COPING = 0.055
LEDGE = 0.035  # how far the coping reaches over each face
PIER = 0.42
FOOT = -0.12  # the stones begin this far under the lawn
# (wall, coping, gate) by facade; stone for the house whose facing stones are laid one by one.
FINISH = {
    "ege": ("fx_laid_stone", "fx_limestone", "fx_old_oak"),
    "bodrum": ("fx_whitewash", "fx_whitewash", "fx_bodrum_blue"),
    "iskandinav": ("fx_render", "fx_concrete", "fx_pale_timber"),
    "modern": ("fx_render", "fx_concrete", "fx_anthracite"),
    "villa": ("fx_render", "fx_travertine", "fx_teak"),
    "tasvilla": ("fx_laid_stone", "fx_limestone", "fx_old_oak"),
    "japon": ("fx_basalt", "fx_concrete", "fx_teak"),
    "ciftlik": ("fx_laid_stone", "fx_limestone", "fx_teak"),
    "beton": ("fx_cast_concrete", "fx_concrete", "fx_teak"),
    "konak": ("fx_ashlar", "fx_limestone", "fx_dark_metal"),
}


def _prism(shape, quad, low, high, mat):
    points = [(x, -y, z) for z in (low, high) for x, y in quad]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), *((i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4))]
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(quad, [*quad[1:], quad[0]])) > 0:
        faces = [f[::-1] for f in faces]
    shape.add(points, faces, mat, smooth=False)


def _leaf(shape, width, height, mat):
    """A gate leaf of upright boards in its own frame: hinge at x 0, boards towards +x."""
    count = max(4, round(width / 0.11))
    for i in range(count):
        x = width * i / count
        # The boards follow a shallow arc, highest at the hinge.
        top = height - 0.1 * math.sin(math.pi / 2 * (i + 0.5) / count)
        shape.box(x + 0.005, x + width / count - 0.005, -0.011, 0.011, 0.07, top, mat)
    for z in (0.22, height - 0.32):
        shape.box(0, width, 0.011, 0.04, z, z + 0.085, mat)


def middle(ring):
    """The line in the middle of the wall: the garden and the land beyond meet under its stones."""
    return plot.inset(ring, plot.THICK / 2)


def surface(ring, points, holes, high, low):
    """(points, faces) of ground cut along the closed line ``ring``, in scene axes.

    ``points`` are further places it passes through. Inside it lies at ``low``, without the
    ``holes`` (rectangles); outside at ``high(x, y)``, or nowhere when that is None."""
    from mathutils.geometry import delaunay_2d_cdt

    places, edges = [Vector(p) for p in points], []
    for shape in (ring, *(plot.box(*h) for h in holes)):
        k, n = len(places), len(shape)
        places += [Vector(p) for p in shape]
        edges += [(k + i, k + (i + 1) % n) for i in range(n)]
    flat, _, parts, *_ = delaunay_2d_cdt(places, edges, [], 0, 1e-5)
    out, faces, known = [], [], {}
    for part in parts:
        x, y = (sum(flat[i][k] for i in part) / len(part) for k in (0, 1))
        inside = plot.room(ring, x, y) > 0
        if inside and any(u < x < u + w and v < y < v + d for u, v, w, d in holes) or not inside and high is None:
            continue
        face = []
        for i in part:
            if (i, inside) not in known:
                known[i, inside] = len(out)
                a, b = flat[i]
                out.append((a, -b, low if inside else high(a, b)))
            face.append(known[i, inside])
        a, b, c = (out[i] for i in face[:3])
        up = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) > 0
        faces.append(tuple(face if up else reversed(face)))
    return out, faces


def lawn(model, holes, level_z):
    """The level lawn of a plot on a slope: only the plot, without ``holes``."""
    ring = plot.corners(model.plan)
    steps = plot.walk_stairs(model.plan)
    points, faces = surface(middle(ring), [], [*holes, *([steps["rect"]] if steps and steps["rise"] < 0 else [])], None, level_z)
    shape = Shape()
    shape.add(points, faces, model.materials["estate_lawn"], smooth=False)
    return shape.build("estate_lawn", model.group)


def _steps(model, spec, mats, body, coping):
    """The steps of the front walk, up to the gate or down to it between two low walls."""
    x, y, w, d = spec["rect"]
    rise, count, base = spec["rise"], spec["count"], plot.GROUND
    end, foot = y + d, base + min(0.0, rise)
    stone = Shape()

    def slab(y0, y1, top, bottom, out=0.0):
        _prism(stone, plot.box(x - out, y0, w + 2 * out, y1 - y0), bottom, top, mats["step"])

    for i in range(count):
        y0 = y + i * plot.TREAD
        # Going down the first tread is one riser under the garden; going up one riser above it.
        slab(y0, y0 + plot.TREAD + 0.02, base + rise * (i + 1) / count, foot - 0.2)
    slab(y + count * plot.TREAD, end + 0.1, base + rise + 0.015, foot - 0.2)
    if rise < 0:
        slab(y - 0.1, y + 0.02, base + 0.03, foot - 0.2)  # the face of the garden above the first step
        rim = base + (0.45 if rise < -0.6 else 0.1)
        for u in (x - plot.CHEEK, x + w):
            quad = plot.box(u, y, plot.CHEEK, spec["gate"] - y + 0.02)
            _prism(body, quad, base + rise - 0.2, rim - COPING, mats["core"])
            _prism(coping, plot.box(u - LEDGE, y - LEDGE, plot.CHEEK + 2 * LEDGE, spec["gate"] - y + LEDGE), rim - COPING, rim, mats["cap"])
    return stone.build("Plot steps", model.group, bevel=0.01)


def wall(model, levels, still=False):
    """The objects of the wall and its gate; none for a plan without a plot.

    ``still`` when only the view from a room is drawn: then the plain wall is enough."""
    plan = {**model.plan, "floors": levels} if getattr(model, "plan", None) else None
    spec = plot.wall(plan if model.film else plot.level(plan)) if plan else None
    if not spec:
        return []
    ring, cuts = spec["ring"], spec["cuts"]
    own = facades.character(getattr(model, "look", None))
    name = (getattr(model, "look", None) or {}).get("facade") if own else None
    face, cap, wood = FINISH.get(name, ("fx_render", "fx_limestone", "fx_old_oak"))
    mats = {key: model.materials[blend_cladding.ensure(model, key)] for key in {face, cap, wood, "fx_dark_metal", "fx_stone", "fx_limestone"}}
    stones = face == "fx_laid_stone" and not still
    core = "fx_stone" if face == "fx_laid_stone" else face
    base, made = plot.GROUND, []
    # (foot, top) of every side; on level land they are all the same.
    sides = spec.get("sides") or [(None, spec["height"])] * len(ring)
    # The gate stands at the height of the street.
    stairs = spec.get("stairs")
    sill = base + (stairs["rise"] if stairs else 0.0)

    def foot(side):
        return plot.LOW + (sides[side][0] or 0.0)

    def keep(obj):
        obj["wall"] = True
        made.append(obj)
        return obj

    body = Shape()
    coping = Shape()
    for side, held in enumerate(sides):
        if not held:
            continue
        for quad in plot.stretches(ring, cuts, only=side):
            _prism(body, quad, foot(side), base + held[1] - COPING, mats[core])
        for quad in plot.stretches(ring, cuts, LEDGE, only=side):
            _prism(coping, quad, base + held[1] - COPING, base + held[1], mats[cap])
    if stairs:
        keep(_steps(model, stairs, {"step": mats["fx_limestone"], "core": mats[core], "cap": mats[cap]}, body, coping))
    keep(body.build("Plot wall", model.group))
    piers = []
    if spec["gate"]:
        side, u, v = spec["gate"]
        a, b = ring[side], ring[(side + 1) % len(ring)]
        long, sign = math.dist(a, b), 1 if plot.area(ring) > 0 else -1
        dx, dy = (b[0] - a[0]) / long, (b[1] - a[1]) / long
        inward = -dy * sign, dx * sign

        def at(along, deep):
            return a[0] + dx * along + inward[0] * deep, a[1] + dy * along + inward[1] * deep

        def square(along, half):
            m = plot.THICK / 2
            return [at(along - half, m - half), at(along + half, m - half), at(along + half, m + half), at(along - half, m + half)]

        top = max(base + (sides[side] or (0, 0))[1], sill + (spec["height"] or plot.HEIGHT))
        high = top + 0.22
        tall = min((spec["height"] or plot.HEIGHT) + 0.05, 1.5)
        blocks = Shape()
        for along in (u - PIER / 2 + 0.04, v + PIER / 2 - 0.04):
            piers.append(square(along, PIER / 2))
            _prism(blocks, piers[-1], foot(side), high - COPING, mats[core])
            _prism(coping, square(along, PIER / 2 + LEDGE), high - COPING, high, mats[cap])
        keep(blocks.build("Plot gate piers", model.group))
        # Beside steps that go down the low walls stand where open leaves would, so they hang inside.
        room = 0.1 if stairs and stairs["rise"] < 0 else 0.04
        wide = (v - u) / 2 - room - 0.01
        for along, turn in ((u + room, 1), (v - room, -1)):
            leaf = Shape()
            _leaf(leaf, wide, tall, mats[wood])
            for z in (0.26, tall - 0.28):
                leaf.box(-0.03, 0.3, -0.018, -0.011, z, z + 0.035, mats["fx_dark_metal"])
            x, y = at(along, plot.THICK - 0.04)
            # Open: both leaves stand along the walk, a little less than square to the wall.
            swing = math.atan2(-inward[1], inward[0]) - turn * sign * math.radians(6)
            keep(leaf.build("Plot gate", model.group, Matrix.Translation((x, -y, sill)) @ Matrix.Rotation(swing, 4, "Z")))
    keep(coping.build("Plot coping", model.group, bevel=0.008))
    if stones:
        from planfilm.building.blend import blend_laying

        faces, runs = laying.faces(ring, [plot.inset(ring, plot.THICK)], plot.openings(ring, cuts)), {}
        for run in faces:
            x, y = run.at(run.length / 2)
            held = sides[plot.side_at(ring, x, -y)]
            if held:
                runs.setdefault(((held[0] or 0.0) + base + FOOT, held[1] + base), []).append(run)
        parts = [("Plot wall stones", own, low, high) for (low, high), own in sorted(runs.items())]
        if piers:
            low = (sides[spec["gate"][0]] or (0, 0))[0] or 0.0
            parts.append(("Plot pier stones", [f for p in piers for f in laying.faces(p)], low + base + FOOT, high))
        for part, own, low, up in parts:
            keep(blend_laying.stone_facing(model, own, low, up - COPING, part))
    return made
