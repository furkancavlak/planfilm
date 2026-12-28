"""The wall round the plot and its gate, in the materials of the house. Runs in Blender."""

import math

from mathutils import Matrix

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


def wall(model, levels, still=False):
    """The objects of the wall and its gate; none for a plan without a plot.

    ``still`` when only the view from a room is drawn: then the plain wall is enough."""
    spec = plot.wall({**model.plan, "floors": levels}) if getattr(model, "plan", None) else None
    if not spec:
        return []
    ring, cuts = spec["ring"], spec["cuts"]
    own = facades.character(getattr(model, "look", None))
    name = (getattr(model, "look", None) or {}).get("facade") if own else None
    face, cap, wood = FINISH.get(name, ("fx_render", "fx_limestone", "fx_old_oak"))
    mats = {key: model.materials[blend_cladding.ensure(model, key)] for key in {face, cap, wood, "fx_dark_metal", "fx_stone"}}
    stones = face == "fx_laid_stone" and not still
    core = "fx_stone" if face == "fx_laid_stone" else face
    top, made = plot.GROUND + spec["height"], []

    def keep(obj):
        obj["wall"] = True
        made.append(obj)
        return obj

    body = Shape()
    for quad in plot.stretches(ring, cuts):
        _prism(body, quad, plot.LOW, top - COPING, mats[core])
    keep(body.build("Plot wall", model.group))
    coping = Shape()
    for quad in plot.stretches(ring, cuts, LEDGE):
        _prism(coping, quad, top - COPING, top, mats[cap])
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

        high = top + 0.22
        blocks = Shape()
        for along in (u - PIER / 2 + 0.04, v + PIER / 2 - 0.04):
            piers.append(square(along, PIER / 2))
            _prism(blocks, piers[-1], plot.LOW, high - COPING, mats[core])
            _prism(coping, square(along, PIER / 2 + LEDGE), high - COPING, high, mats[cap])
        keep(blocks.build("Plot gate piers", model.group))
        wide = (v - u) / 2 - 0.05
        for along, turn in ((u + 0.04, 1), (v - 0.04, -1)):
            leaf = Shape()
            _leaf(leaf, wide, min(spec["height"] + 0.05, 1.5), mats[wood])
            for z in (0.26, min(spec["height"] + 0.05, 1.5) - 0.28):
                leaf.box(-0.03, 0.3, -0.018, -0.011, z, z + 0.035, mats["fx_dark_metal"])
            x, y = at(along, plot.THICK - 0.04)
            # Open: both leaves stand along the walk, a little less than square to the wall.
            swing = math.atan2(-inward[1], inward[0]) - turn * sign * math.radians(6)
            keep(leaf.build("Plot gate", model.group, Matrix.Translation((x, -y, plot.GROUND)) @ Matrix.Rotation(swing, 4, "Z")))
    keep(coping.build("Plot coping", model.group, bevel=0.008))
    if stones:
        from planfilm.building.blend import blend_laying

        faces = laying.faces(ring, [plot.inset(ring, plot.THICK)], plot.openings(ring, cuts))
        for part, sides, high in (("Plot wall stones", faces, top), ("Plot pier stones", [f for p in piers for f in laying.faces(p)], top + 0.22)):
            if sides:
                keep(blend_laying.stone_facing(model, sides, plot.GROUND + FOOT, high - COPING, part))
    return made
