"""Build the garden that ``yard.py`` planned: paving, pool, pergola, furniture and plants.

Every object carries ``when`` (0..1, its turn in the garden's build) and ``how`` it comes;
``animate`` turns them into frames. Without it the finished garden stands from the start."""

import math
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector

from planfilm.furniture.blend import blend_packs
from planfilm.materials.blend import blend_cladding
from planfilm.shared import rects
from planfilm.shared.blend import Shape

from . import blend_planting, blend_scatter, blend_woodland, pets, yard as ground
from .blend_planting import face

Nodes, facade_coords, rgb = blend_cladding.Nodes, blend_cladding.facade_coords, blend_cladding.rgb

DEEP = -1.9
ALL = 1e6  # more bulbs than any garden has


def _plain(model, name, colour, rough=0.6, metal=0.0, relief=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*rgb(colour), 1)
    n = Nodes(mat)
    n.set(n.bsdf.inputs["Base Color"], rgb(colour))
    n.bsdf.inputs["Roughness"].default_value, n.bsdf.inputs["Metallic"].default_value = rough, metal
    if relief:
        scale, strength, depth = relief
        bump = n.new("Bump", Strength=strength, Distance=depth)
        n.set(bump.inputs["Height"], n.noise(n.new("TexCoord").outputs["Object"], scale, 5, 0.6))
        n.set(n.bsdf.inputs["Normal"], bump.outputs[0])
    model.materials[name] = mat
    return n


def _travertine(model, name="travertine", tones=("cbbd9f", "d9ceb6", "c4b594", "e0d7c4", "b9a988"), worn=0.4):
    n = _plain(model, name, "d3c6ab", 0.72)
    one = n.new("ObjectInfo").outputs["Random"]
    tone = n.ramp(one, [(i / 4, tone) for i, tone in enumerate(tones)])
    where = n.vec("ADD", n.new("NewGeometry").outputs["Position"], n.vec("MULTIPLY", n.comb(one, one, one), (13.0, 7.0, 0.0)))
    band = n.noise(n.vec("MULTIPLY", where, (1.0, 2.6, 1.0)), 3.2, 8, 0.68, 0.6)
    pits = n.smooth(0.62, 0.7, n.noise(where, 38, 4, 0.6))
    tone = n.scale_color(tone, n.remap(band, 0.3, 0.72, 0.78, 1.12))
    n.set(n.bsdf.inputs["Base Color"], n.mix(n.math("MULTIPLY", pits, worn), tone, rgb("8d7e62")))
    bump = n.new("Bump", Strength=0.35, Distance=0.006)
    n.set(bump.inputs["Height"], n.math("SUBTRACT", band, n.math("MULTIPLY", pits, 0.6)))
    n.set(n.bsdf.inputs["Normal"], bump.outputs[0])
    return n


def _clock(n):
    """Seconds of the film, for moving water."""
    node = n.new("Value")
    node.outputs[0].driver_add("default_value").driver.expression = "frame/24"
    return node.outputs[0]


def _mosaic(model, play=3.2):
    """Small glass tiles under moving light; ``play`` is how strong that light is."""
    n = _plain(model, "pool tile", "5fb7c4", 0.25)
    u, v = facade_coords(n)
    u, v = n.math("MULTIPLY", u, 20), n.math("MULTIPLY", v, 20)
    def near(value):
        return n.math("SUBTRACT", 0.5, n.math("ABSOLUTE", n.math("SUBTRACT", n.math("FRACT", value), 0.5)))
    joint = n.smooth(0.03, 0.08, n.math("MINIMUM", near(u), near(v)))
    tone = n.ramp(n.white(n.comb(n.math("FLOOR", u), n.math("FLOOR", v))), [(0, "1f7f99"), (0.25, "3596ac"), (0.5, "55aebd"), (0.75, "2a8aa2"), (0.95, "8fcfd6")], constant=True)
    tone = n.mix(n.math("SUBTRACT", 1.0, joint), tone, rgb("d9e6e4"))
    place, now, light = n.new("NewGeometry").outputs["Position"], _clock(n), 0.66
    for scale, speed in ((2.3, 0.55), (3.4, 0.7)):
        drift = n.comb(n.math("MULTIPLY", now, 0.06), n.math("MULTIPLY", now, 0.04))
        bend = n.noise(n.vec("ADD", place, drift), 1.6, 2)
        cells = n.new("TexVoronoi", Scale=scale)
        cells.voronoi_dimensions, cells.feature = "4D", "SMOOTH_F1"
        n.set(cells.inputs["Vector"], n.vec("ADD", n.vec("MULTIPLY", place, (1, 1, 0.6)), n.comb(bend, bend)))
        n.set(cells.inputs["W"], n.math("MULTIPLY", now, speed))
        light = n.math("ADD", light, n.math("MULTIPLY", n.math("POWER", cells.outputs["Distance"], 3.2), play))
    n.set(n.bsdf.inputs["Base Color"], n.scale_color(tone, n.math("MINIMUM", light, 1.9)))


def _water(model, strength=0.35):
    n = _plain(model, "pool water", "9fdbe3", 0.02)
    out = n.tree.nodes["Material Output"].inputs["Surface"]
    place, now, waves = n.new("NewGeometry").outputs["Position"], _clock(n), 0.0
    for scale, speed, share in ((1.4, 0.35, 0.55), (4.5, 0.7, 0.35), (13, 1.2, 0.1)):
        ripple = n.new("TexNoise", Scale=scale, Detail=2)
        ripple.noise_dimensions = "4D"
        n.set(ripple.inputs["Vector"], place)
        n.set(ripple.inputs["W"], n.math("MULTIPLY", now, speed))
        waves = n.math("ADD", waves, n.math("MULTIPLY", ripple.outputs["Fac"], share))
    bump = n.new("Bump", Strength=strength, Distance=0.06)
    n.set(bump.inputs["Height"], waves)
    under, shine, edge = n.new("BsdfRefraction", IOR=1.33, Roughness=0.0), n.new("BsdfGlossy", Roughness=0.015), n.new("Fresnel", IOR=1.33)
    n.set(under.inputs["Color"], (0.78, 0.95, 0.97))
    for node in (under, shine, edge):
        n.set(node.inputs["Normal"], bump.outputs[0])
    clear = n.new("BsdfTransparent")
    n.set(clear.inputs["Color"], (0.8, 0.95, 0.97))
    seen, surface = n.new("MixShader"), n.new("MixShader")
    for node, factor, a, b in ((seen, edge.outputs[0], under, shine), (surface, n.new("LightPath").outputs["Is Shadow Ray"], seen, clear)):
        for socket, value in zip(node.inputs, (factor, a.outputs[0], b.outputs[0])):
            n.set(socket, value)
    n.set(out, surface.outputs[0])


def _canvas(model):
    n = _plain(model, "garden canvas", "f1e8d6", 0.9)
    through, mix = n.new("BsdfTranslucent"), n.new("MixShader")
    n.set(through.inputs["Color"], rgb("f3dfb8"))
    for socket, value in zip(mix.inputs, (0.4, n.bsdf.outputs[0], through.outputs[0])):
        n.set(socket, value)
    n.set(n.tree.nodes["Material Output"].inputs["Surface"], mix.outputs[0])


def _grain(model, name, tones):
    n = _plain(model, name, tones[1], 0.72)
    where = n.vec("MULTIPLY", n.new("TexCoord").outputs["Object"], (6, 6, 0.8))
    grain = n.noise(where, 5, 6, 0.65, 1.2)
    n.set(n.bsdf.inputs["Base Color"], n.ramp(grain, [(0.28, tones[0]), (0.5, tones[1]), (0.75, tones[2])]))
    bump = n.new("Bump", Strength=0.35, Distance=0.004)
    n.set(bump.inputs["Height"], grain)
    n.set(n.bsdf.inputs["Normal"], bump.outputs[0])


def _clay(model):
    n = _plain(model, "garden clay", "b8683f", 0.85)
    where = n.new("TexCoord").outputs["Object"]
    tone = n.ramp(n.noise(where, 5, 6, 0.65), [(0.3, "9a5230"), (0.5, "ba6b42"), (0.72, "d2926a")])
    chalk = n.math("MULTIPLY", n.smooth(0.55, 0.75, n.noise(where, 9, 5, 0.7)), 0.5)
    n.set(n.bsdf.inputs["Base Color"], n.mix(chalk, tone, rgb("d9c7ae")))


def lamps(model):
    """(lit all through, lit in the closing view only) of the film's time of day."""
    lit = model.look.get("light") in ("dusk", "night")
    return lit, not lit and getattr(model, "nightfall", False)


def _palette(model, lit, calm=False, later=False):
    _travertine(model)
    _mosaic(model, 1.3 if calm else 3.2)
    _water(model, 0.1 if calm else 0.35)
    _canvas(model)
    _clay(model)
    _grain(model, "pergola wood", ("6f5237", "987450", "b99870"))
    _plain(model, "garden teak", "a87a4c", 0.55, relief=(18, 0.2, 0.002))
    _plain(model, "garden wood", "5b4a38", 0.85)
    _plain(model, "palm bark", "8b7a64", 0.95, relief=(40, 0.6, 0.01))
    _plain(model, "garden soil", "3a2a1d", 1.0)
    _plain(model, "garden box", "5d4129", 0.75, relief=(20, 0.3, 0.004))
    _plain(model, "garden cable", "141311", 0.8)
    _plain(model, "garden plate", "f3efe6", 0.25)
    _plain(model, "garden napkin", "b4552f", 0.95, relief=(420, 0.3, 0.0015))
    _plain(model, "garden runner", "e6dcc6", 0.95, relief=(350, 0.35, 0.0012))
    _plain(model, "garden lemon", "e8c21e", 0.42, relief=(180, 0.12, 0.0008))
    n = _plain(model, "garden bulb", "ffd9a0", 0.3)
    n.set(n.bsdf.inputs["Emission Color"], rgb("ffb45e"))
    n.bsdf.inputs["Emission Strength"].default_value = 14.0 if lit else 1.6
    if lit or later:
        # Each bulb knows its place on the cable; "Burning" is how many of them are on.
        burning, own = n.new("Value"), n.new("Attribute")
        burning.name, burning.outputs[0].default_value = "Burning", ALL
        own.attribute_name = "bulb"
        share = n.math("SUBTRACT", burning.outputs[0], own.outputs["Fac"], True)
        glow = n.math("MULTIPLY", share, 12.4 if later else 14.0)
        n.set(n.bsdf.inputs["Emission Strength"], n.math("ADD", glow, 1.6) if later else glow)
    # The lamps below light the garden; the glass only looks lit.
    if hasattr(model.materials["garden bulb"], "cycles"):
        model.materials["garden bulb"].cycles.emission_sampling = "NONE"
    n = _plain(model, "garden glass", "ffffff", 0.0)
    glass, clear, mix = n.new("BsdfGlass", IOR=1.45), n.new("BsdfTransparent"), n.new("MixShader")
    for socket, value in zip(mix.inputs, (n.new("LightPath").outputs["Is Shadow Ray"], glass.outputs[0], clear.outputs[0])):
        n.set(socket, value)
    n.set(n.tree.nodes["Material Output"].inputs["Surface"], mix.outputs[0])


def _at(x, y, z=0.0, turn=0.0):
    return Matrix.Translation((x, -y, z)) @ Matrix.Rotation(-math.radians(turn), 4, "Z")


class Builder:
    def __init__(self, model, yard):
        self.model, self.yard, self.mats = model, yard, model.materials
        self.lit = any(lamps(model))
        self.made = []
        self.hidden = getattr(model.front_tree, "hidden", ())
        self.top, self.water = yard.get("top", ground.PAVED), yard.get("water", ground.WATER)

    def note(self, obj, when, how="drop", fall=0.6):
        if obj:
            obj["when"], obj["how"], obj["fall"] = when, how, fall
            self.made.append(obj)
        return obj

    def put(self, shape, name, when, matrix=None, how="drop", fall=0.6, bevel=0.0):
        return self.note(shape.build(name, self.model.group, matrix, bevel), when, how, fall)

    def lamp(self, x, y, z, energy, when, size=0.03, colour=(1.0, 0.58, 0.24)):
        """A flame or a bulb. It is lit once the piece that carries it stands there."""
        if not self.lit:
            return
        light = bpy.data.lights.new("Garden lamp", "POINT")
        light.energy, light.color, light.shadow_soft_size = energy, colour, size
        obj = bpy.data.objects.new(light.name, light)
        obj.location = (x, -y, z)
        self.model.group.objects.link(obj)
        return self.note(obj, min(1, when + 0.1), "show")

    def lamps(self):
        """Light in the water and at the foot of the trees; the lamps themselves are not seen."""
        spots = self.yard.get("lamps") or {}
        for x, y, z, turn in spots.get("pool", ()):
            lamp = self.lamp(x, y, z, 45, 0.7, 0.06, (0.62, 0.9, 1.0))
            if lamp:
                self.beam(lamp, turn, 0, 150)
        roots = self.yard["palms"] or list(ground.accents(self.yard))
        for index, (x, y, z, _) in enumerate(spots.get("trees", ())):
            if index in self.hidden:
                continue
            lamp = self.lamp(x, y, z, 120, 0.7, 0.03, (1.0, 0.72, 0.42))
            if lamp:
                near = min(roots, key=lambda p: math.dist(p[:2], (x, y)))
                self.beam(lamp, math.degrees(math.atan2(near[0] - x, near[1] - y)), 72, 80)

    @staticmethod
    def beam(lamp, turn, up, wide):
        """Turn a lamp into a soft spot: ``turn`` from the plan's +y towards +x, ``up`` from level."""
        lamp.data.type = "SPOT"
        light = lamp.data = bpy.data.lights[lamp.data.name]
        light.spot_size, light.spot_blend = math.radians(wide), 1.0
        a, e = math.radians(turn), math.radians(up)
        way = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        lamp.rotation_euler = way.to_track_quat("-Z", "Y").to_euler()
        lamp.visible_glossy = lamp.visible_transmission = False

    # ----------------------------------------------------------------- stone and water

    def stones(self):
        rng, places = random.Random(21), []

        def lay(rect, top, thick, when, rows=(0.45, 0.6), lengths=(0.5, 1.05), gap=0.012, turn=False):
            x0, y0, w, d = rect if not turn else (rect[1], rect[0], rect[3], rect[2])
            y, end = y0, y0 + d
            while y < end - 0.02:
                row = min(rng.uniform(*rows), end - y)
                if end - y - row < 0.2:
                    row = end - y
                x, first = x0, rng.uniform(*lengths) * rng.uniform(0.4, 1)
                while x < x0 + w - 0.02:
                    long = min(first or rng.uniform(*lengths), x0 + w - x)
                    first = None
                    if x0 + w - x - long < 0.25:
                        long = x0 + w - x
                    a, b, p, q = x + long / 2, y + row / 2, long - gap, row - gap
                    if turn:
                        a, b, p, q = b, a, q, p
                    late = when + 0.12 * (b - self.yard["path"][1]) / 10 + rng.uniform(0, 0.04)
                    places.append(((a, -b, top - thick / 2 + rng.uniform(-0.002, 0.002)), (rng.gauss(0, 0.002), rng.gauss(0, 0.002), rng.gauss(0, 0.004)), (p, q, thick), late, 0))
                    x += long
                y += row

        for area in self.yard["paving"]:
            lay(area["rect"], ground.PAVED, 0.06, 0.0)
        x, y, w, d = ground.level_walk(self.yard)
        lay((x, y, w, d), ground.GROUND + 0.045, 0.06, 0.05, rows=(0.42, 0.7), lengths=(0.7, 1.2), gap=0.04)
        x, y, w, d = self.yard["steps"]
        for i in range(2):
            run, side = d / 2, 0.3 - 0.15 * (i + 1)
            top = -0.14 * (i + 1)
            lay((x + side, y + i * run, w - 2 * side, run + 0.012), top, top - ground.GROUND, 0.0, rows=(run + 0.02, run + 0.03), lengths=(0.9, 1.4), gap=0.006)
        if self.yard["pool"]:
            x, y, w, d = self.yard["pool"]
            k, top = ground.COPING, ground.GROUND + 0.075
            for rect in ((x - k, y - k, w + 2 * k, k), (x - k, y + d, w + 2 * k, k)):
                lay(rect, top, 0.1, 0.18, rows=(k, k), lengths=(0.6, 0.9))
            for rect in ((x - k, y, k, d), (x + w, y, k, d)):
                lay(rect, top, 0.1, 0.18, rows=(k, k), lengths=(0.6, 0.9), turn=True)
        unit = Shape()
        unit.box(-0.5, 0.5, -0.5, 0.5, -0.5, 0.5, self.mats["travertine"])
        block = unit.build("stone", self.model.group)
        # The copies are scaled, so the worn edge is cut into the block's own proportions.
        edge = block.modifiers.new("Edge", "BEVEL")
        edge.width, edge.segments = 0.014, 2
        bpy.context.view_layer.update()
        worn = bpy.data.meshes.new_from_object(block.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        block.modifiers.clear()
        block.data = worn
        self.note(blend_scatter.scatter(self.model.group, "Garden stones", [block], places, "drop"), 0.0, "scatter")
        bed = Shape()
        x, y, w, d = ground.level_walk(self.yard)
        for u, v, a, b in [(x - 0.02, y, w + 0.04, d), *(p["rect"] for p in self.yard["paving"])]:
            bed.box(u, u + a, -v - b, -v, ground.GROUND - 0.02, ground.GROUND + 0.012, self.mats["estate_grout"])
        self.put(bed, "Garden joints", 0.0, how="show")

    def pool(self):
        if not self.yard["pool"]:
            return
        x, y, w, d = self.yard["pool"]
        shell, tile = Shape(), self.mats["pool tile"]
        a, b, top = (x, x + w), (-y - d, -y), self.water - 0.006 if "water" in self.yard else ground.GROUND + 0.01
        points = [(u, v, z) for z in (DEEP, top) for u, v in ((a[0], b[0]), (a[1], b[0]), (a[1], b[1]), (a[0], b[1]))]
        shell.add(points, [(0, 1, 2, 3), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], tile, smooth=False)
        for i in range(3):
            shell.box(a[0], a[0] + 1.5 - 0.45 * i, b[1] - 1.1, b[1] - 0.001, DEEP if not i else -1.5 + 0.36 * (i - 1), -1.5 + 0.36 * i, tile)
        self.put(shell, "Garden pool", 0.0, how="show")
        water = Shape()
        water.add([(a[0], b[0], 0), (a[1], b[0], 0), (a[1], b[1], 0), (a[0], b[1], 0)], [(0, 1, 2, 3)], self.mats["pool water"])
        self.put(water, "Garden water", 0.28, Matrix.Translation((0, 0, self.water)), "fill")
        lid = Shape()
        lid.add([(a[0], b[0], 0), (a[1], b[0], 0), (a[1], b[1], 0), (a[0], b[1], 0)], [(0, 1, 2, 3)], self.mats["estate_lawn"])
        obj = self.put(lid, "Garden lid", 0.0, Matrix.Translation((0, 0, ground.GROUND)), "dig")
        obj.hide_render = True

    # ----------------------------------------------------------------- wood and cloth

    def pergola(self):
        spec = self.yard["pergola"]
        if not spec:
            return
        x, y, w, d = spec["rect"]
        top, wood = spec["top"], self.mats["pergola wood"]

        def beam(name, length, half, matrix, when, fall=0.9):
            shape = Shape()
            shape.box(-half[0], half[0], -half[1], half[1], 0, length, wood)
            self.put(shape, name, when, matrix, fall=fall, bevel=0.008)

        along = Matrix.Rotation(math.pi / 2, 4, "Y")
        across = Matrix.Rotation(math.pi / 2, 4, "X")
        front, lines = y + d - 0.3, {}
        for i, (u, v) in enumerate(spec["posts"]):
            foot = ground.PAVED - 0.01
            beam("Pergola post", top - 0.2 - foot, (0.075, 0.075), _at(u, v, foot), 0.2 + 0.02 * i, 1.6)
            lines.setdefault(round(v, 2), []).append(u)
        for v, xs in lines.items():
            for u in xs:
                for sign in (-1, 1):
                    if x + 0.4 < u + sign * 0.55 < x + w - 0.4:
                        beam("Pergola brace", 0.72, (0.035, 0.04), Matrix.Translation((u + sign * 0.06, -v, top - 0.9)) @ Matrix.Rotation(math.radians(45 * sign), 4, "Y"), 0.28)
            beam("Pergola beam", w + 0.2, (0.075, 0.06), Matrix.Translation((x - 0.1, -v, top - 0.275)) @ along, 0.27)
        for a, b in spec["wall"]:
            beam("Pergola wall beam", b - a, (0.075, 0.05), Matrix.Translation((a, -y - 0.2, top - 0.2)) @ along, 0.27)
        rafters = max(2, round((w - 0.3) / 0.44))
        reach = front - y + 0.45
        for i in range(rafters + 1):
            u = x + 0.15 + (w - 0.3) * i / rafters
            beam("Pergola rafter", reach, (0.028, 0.055), Matrix.Translation((u, -y - 0.12, top - 0.06)) @ across, 0.32 + 0.1 * i / rafters)
        rows = int((reach - 0.35) / 0.4)
        for i in range(rows + 1):
            beam("Pergola lath", w + 0.1, (0.014, 0.022), Matrix.Translation((x - 0.05, -y - 0.4 - 0.4 * i, top + 0.012)) @ along, 0.42 + 0.1 * i / max(1, rows))

    def parasol(self, x, y, turn):
        teak, high, reach = self.mats["garden teak"], 2.35, ground.CANOPY - 0.01
        pole = Shape()
        pole.lathe([(0.0, 0.0), (0.27, 0.0), (0.27, 0.05), (0.25, 0.07), (0.05, 0.08), (0.05, 0.22), (0.0, 0.22)], self.mats["travertine"])
        pole.tube([(0, 0, 0.05), (0, 0, high + 0.13)], 0.022, teak, 14)
        self.put(pole, "Parasol pole", 0.55, _at(x, y, self.top), fall=0.9)
        ribs, fine, rings = 8, 6, 9
        around, apex, hem = ribs * fine, high + 0.08, high - 0.42
        points, faces = [], []
        for k in range(rings + 1):
            u = k / rings
            for i in range(around):
                a, between = math.tau * i / around, math.sin(math.pi * (i % fine) / fine)
                r = reach * u * (1 - 0.045 * between * u)
                points.append((r * math.cos(a), r * math.sin(a), apex - (apex - hem) * u ** 1.25 - 0.035 * between * u))
        for i in range(around):
            px, py, pz = points[rings * around + i]
            points.append((px * 1.004, py * 1.004, pz - 0.13 - 0.022 * abs(math.cos(math.tau * (i % fine) / fine))))
        faces = [(k * around + i, (k + 1) * around + i, (k + 1) * around + (i + 1) % around, k * around + (i + 1) % around) for k in range(rings + 1) for i in range(around)]
        cloth = Shape()
        cloth.add(points, faces, self.mats["garden canvas"])
        for i in range(ribs):
            c, s = math.cos(math.tau * i / ribs), math.sin(math.tau * i / ribs)
            cloth.tube([(0.02 * c, 0.02 * s, apex - 0.03), (reach * 0.985 * c, reach * 0.985 * s, hem - 0.012)], 0.008, teak, 6)
            cloth.tube([(0.03 * c, 0.03 * s, high - 0.75), (reach * 0.52 * c, reach * 0.52 * s, apex - (apex - hem) * 0.52 ** 1.25 - 0.02)], 0.007, teak, 6)
        self.put(cloth, "Parasol", 0.62, _at(x, y, self.top, turn), "open")

    def table(self, x, y, long, deep, seats):
        teak, h = self.mats["garden teak"], 0.75
        shape = Shape()
        for i in range(6):
            shape.box(-long / 2, long / 2, -deep / 2 + i * deep / 6 + 0.003, -deep / 2 + (i + 1) * deep / 6 - 0.003, h - 0.042, h, teak)
        for s in (-1, 1):
            u = s * (long / 2 - 0.17 * long)
            shape.box(u - 0.045, u + 0.045, -deep / 2 + 0.06, deep / 2 - 0.06, h - 0.11, h - 0.042, teak)
            for q in (-1, 1):
                shape.box(-0.04, 0.04, -0.045, 0.045, -0.46, 0.46, teak, Matrix.Translation((u, 0, 0.36)) @ Matrix.Rotation(q * math.radians(40), 4, "X"))
        shape.box(-long * 0.33, long * 0.33, -0.03, 0.03, 0.32, 0.4, teak)
        shape.box(-long / 2 + 0.2, long / 2 - 0.2, -0.17, 0.17, h, h + 0.004, self.mats["garden runner"])
        base = _at(x, y, self.top)
        self.put(shape, "Garden table", 0.6, base, bevel=0.004)
        rng, china, glass = random.Random(8), Shape(), Shape()
        for u, s in seats:
            place = Matrix.Translation((u, s * 0.3, h + 0.002))
            china.lathe([(0.0, 0.0), (0.075, 0.0), (0.125, 0.014), (0.13, 0.018), (0.12, 0.016), (0.075, 0.006), (0.0, 0.006)], self.mats["garden plate"], place, 36)
            china.box(-0.045, 0.045, -0.075, 0.075, 0.012, 0.018, self.mats["garden napkin"], place @ Matrix.Rotation(rng.uniform(-0.2, 0.2), 4, "Z"))
            glass.lathe([(0.0, 0.001), (0.033, 0.001), (0.033, 0.004), (0.005, 0.01), (0.004, 0.075), (0.022, 0.095), (0.036, 0.125), (0.037, 0.155), (0.031, 0.19),
                         (0.0295, 0.19), (0.0345, 0.155), (0.0335, 0.127), (0.02, 0.099), (0.0, 0.094)], self.mats["garden glass"], Matrix.Translation((u + 0.16, s * 0.2, h + 0.004)), 24)
        if seats:
            self.put(china, "Garden plates", 0.75, base, fall=0.3)
            self.put(glass, "Garden glasses", 0.76, base, fall=0.3)
        top = self.top + h + 0.004
        for kind, dx, dy, turn, scale in (("bowl", 0.3 * long / 2, 0, 40, 0.94), ("garden_bottle", -0.34 * long / 2, 0.06, 20, 1.0), ("garden_lantern", -0.02, -0.02, 12, 0.62)):
            self.model_piece(kind, x + dx, y + dy, top, turn, scale, 0.77)

    def model_piece(self, kind, x, y, z, turn, scale, when, name=None):
        pack = self.model.pack or {"assets": {}, "slots": {}}
        name = name or next(iter(pack["slots"].get(kind, ())), None)
        if not name:
            return None
        size = pack["assets"][name]["size_m"]
        item = {"model": name, "rect": [x - size[0] / 2, y - size[1] / 2, size[0], size[1]], "yaw": turn, "scale": scale, "z": z}
        obj = self.note(blend_packs.exact(self.model, item), when, fall=0.45)
        if obj and kind == "garden_lantern":
            self.lamp(x, y, z + 0.19 * scale, 6 * scale, when, 0.02)
        return obj

    def pieces(self):
        rng, lift = random.Random(5), {}
        tree = 0
        seats = [i for i in self.yard["items"] if i.get("seat")]
        for index, item in enumerate(self.yard["items"]):
            x, y = item["rect"][0] + item["rect"][2] / 2, item["rect"][1] + item["rect"][3] / 2
            kind, when = item["kind"], 0.55 + 0.3 * index / max(1, len(self.yard["items"]))
            if kind == "garden_parasol":
                self.parasol(x, y, item["yaw"])
            elif kind == "garden_table":
                chairs = [(placement_middle(s)[0] - x, 1 if placement_middle(s)[1] < y else -1) for s in seats if s["kind"] == "garden_chair"]
                self.table(x, y, item["rect"][2], item["rect"][3], chairs)
            elif kind == "garden_bench":
                self.bench(x, y, item["rect"][2], when)
            elif kind == "garden_urn":
                self.lemon(x, y, when, index)
            elif kind == "garden_jar":
                shape = Shape()
                shape.lathe([(0.0, 0.0), (0.13, 0.0), (0.2, 0.08), (0.29, 0.3), (0.3, 0.45), (0.24, 0.62), (0.15, 0.72), (0.14, 0.78), (0.18, 0.83), (0.185, 0.86),
                             (0.16, 0.86), (0.12, 0.8), (0.13, 0.7), (0.22, 0.6), (0.27, 0.45), (0.0, 0.1)], self.mats["garden clay"], None, 44)
                self.put(shape, "Garden jar", when, _at(x, y, ground.PAVED))
            elif kind == "garden_palm":
                self.note(blend_planting.palm(self.model, self.model.group, x, y, ground.GROUND - 0.03, item["tall"], 11 + index), 0.3 + rng.uniform(0, 0.1), "grow")
            elif "tree" in item:
                when = 0.3 + rng.uniform(0, 0.1)
                if tree not in self.hidden:
                    for part in blend_woodland.accent(self.model, item):
                        part.location = (x, -y, ground.GROUND - 0.03)
                        self.note(part, when, "grow")
                tree += 1
            elif not item.get("model"):
                self.extra(item, x, y, when, index)
            else:
                z = item["z"]
                if "on" in item:
                    z = lift.get(item["on"], z)
                obj = self.note(blend_packs.exact(self.model, {**item, "z": z}), when, fall=0.5)
                if obj and kind == "garden_float":
                    obj["floats"] = True
                if obj and kind == "garden_dog":
                    enliven(obj)
                if obj and any(other.get("on") == index for other in self.yard["items"]):
                    guest = next(other for other in self.yard["items"] if other.get("on") == index)
                    lift[index] = self.surface(obj, *placement_middle(guest)) or z
                if obj and kind == "garden_lantern":
                    self.lamp(x, y, z + 0.19, 9, when, 0.02)
                mouth = (self.model.pack or {"assets": {}})["assets"].get(item["model"], {}).get("fire")
                if obj and mouth and self.lit:
                    self.fire(obj.matrix_world.copy(), Vector(mouth), when)

    def extra(self, item, x, y, when, index):
        """A piece that only one style of garden has."""

    def fire(self, base, mouth, when, size=1.0, glow=9.0):
        """Three sheets of moving flame, in the mouth of an oven or on a fire table."""
        if "garden flame" not in self.mats:
            n = _plain(self.model, "garden flame", "ff9d3c", 1.0)
            x, _, z = n.sep(n.new("TexCoord").outputs["Generated"])
            rise = n.math("SUBTRACT", n.math("MULTIPLY", z, 1.7), n.math("MULTIPLY", _clock(n), 1.5))
            tongue = n.noise(n.comb(n.math("MULTIPLY", x, 3.2), 0.0, rise), 1.6, 3)
            edge = n.math("SUBTRACT", 1.0, n.math("POWER", n.math("ABSOLUTE", n.math("SUBTRACT", n.math("MULTIPLY", x, 2.0), 1.0)), 2.2))
            heat = n.math("SUBTRACT", n.math("ADD", n.math("MULTIPLY", tongue, 1.75), n.math("MULTIPLY", edge, 0.42)), n.math("ADD", n.math("MULTIPLY", z, 1.15), 0.52))
            heat = n.math("MULTIPLY", heat, 2.6, True)
            light, clear, mix = n.new("Emission", Strength=glow), n.new("BsdfTransparent"), n.new("MixShader")
            n.set(light.inputs["Color"], n.ramp(heat, [(0, (0.55, 0.05, 0.0)), (0.45, (1.0, 0.26, 0.03)), (1, (1.0, 0.72, 0.28))]))
            for socket, value in zip(mix.inputs, (heat, clear.outputs[0], light.outputs[0])):
                n.set(socket, value)
            n.set(n.tree.nodes["Material Output"].inputs["Surface"], mix.outputs[0])
        shape = Shape()
        for i, (back, wide, high) in enumerate(((0.1, 0.44, 0.3), (0.02, 0.36, 0.24), (-0.05, 0.26, 0.17))):
            back, wide, high = back * size, wide * size, high * size
            a, b = -wide / 2 + 0.02 * i, wide / 2 + 0.02 * i
            shape.add([(a, back, 0), (b, back, 0), (b, back, high), (a, back, high)], [(0, 1, 2, 3)], self.mats["garden flame"], smooth=False)
        self.put(shape, "Garden fire", min(1, when + 0.1), base @ Matrix.Translation(mouth), "show").visible_shadow = False
        spot = base @ (mouth + Vector((0, -0.06, 0.13)))
        self.lamp(spot.x, -spot.y, spot.z, 45, when, 0.09, (1.0, 0.42, 0.12))

    @staticmethod
    def surface(obj, x, y):
        """Height of the thing's own top at a place."""
        back = obj.matrix_world.inverted()
        start, way = back @ Vector((x, -y, 5)), (back.to_3x3() @ Vector((0, 0, -1))).normalized()
        hit, where, *_ = obj.ray_cast(start, way)
        return (obj.matrix_world @ where).z if hit else None

    def bench(self, x, y, long, when):
        shape, teak = Shape(), self.mats["garden teak"]
        for i in range(3):
            shape.box(-long / 2, long / 2, -0.17 + 0.115 * i, -0.06 + 0.115 * i, 0.41, 0.45, teak)
        for s in (-1, 1):
            shape.box(s * (long / 2 - 0.2) - 0.03, s * (long / 2 - 0.2) + 0.03, -0.14, 0.14, 0, 0.41, teak)
        self.put(shape, "Garden bench", when, _at(x, y, self.top), bevel=0.004)

    # ----------------------------------------------------------------- plants

    def lemon(self, x, y, when, seed):
        rng, pot, z = random.Random(seed), Shape(), ground.PAVED
        pot.lathe([(0.0, 0.0), (0.15, 0.0), (0.165, 0.02), (0.215, 0.3), (0.225, 0.34), (0.245, 0.36), (0.25, 0.42), (0.235, 0.43), (0.215, 0.42), (0.205, 0.38), (0.0, 0.37)], self.mats["garden clay"], None, 44)
        pot.lathe([(0.0, 0.385), (0.206, 0.38)], self.mats["garden soil"], None, 30)
        pot.tube([(0, 0, 0.38), (0.02, 0, 0.75), (-0.01, 0, 1.15)], [0.024, 0.02, 0.016], self.mats["garden wood"], 9)
        self.put(pot, "Lemon pot", when, _at(x, y, z))
        middle, leaves, fruit = Vector((x, -y, z + 1.42)), [], []
        for _ in range(330):
            way = Vector([rng.gauss(0, 1) for _ in range(3)]).normalized()
            size = rng.uniform(0.75, 1.15)
            leaves.append((tuple(middle + way * 0.31 * rng.uniform(0.5, 0.95)), face(way + Vector((0, 0, 0.2)), rng.uniform(0, 6.28)), (size,) * 3, when + rng.uniform(0.05, 0.12), rng.randrange(3)))
        for _ in range(15):
            way = Vector((rng.gauss(0, 1), rng.gauss(0, 1) - 0.6, rng.gauss(-0.1, 0.7))).normalized()
            fruit.append((tuple(middle + way * 0.36), (rng.gauss(0, 0.5), rng.gauss(0, 0.5), 0), (1, 1, 1), when + 0.13, 0))
        self.lemons = getattr(self, "lemons", ([], []))
        self.lemons[0].extend(leaves)
        self.lemons[1].extend(fruit)

    def beds(self):
        rng, places, soil = random.Random(77), {}, Shape()
        flowers = self.yard.get("flowers", ("lavender",))
        for number, (x, y, w, d) in enumerate(self.yard["beds"]):
            a, b, c, e = ground.soil((x, y, w, d))
            soil.box(a, a + c, -b - e, -b, ground.GROUND - 0.02, ground.GROUND + 0.02, self.mats["garden soil"])
            rows, along = max(1, round(min(w, d) / 0.4)), max(1, round(max(w, d) / 0.42))
            for i in range(along):
                for j in range(rows):
                    u, v = (i + 0.5 + 0.25 * (j % 2)) / (along + 0.25), (j + 0.5) / rows
                    px, py = (x + u * w, y + v * d) if w > d else (x + v * w, y + u * d)
                    size = rng.uniform(0.95, 1.35)
                    group = places.setdefault(flowers[(number + i // 3) % len(flowers)], [])
                    group.append(((px + rng.gauss(0, 0.04), -py + rng.gauss(0, 0.04), ground.GROUND), (rng.gauss(0, 0.05), rng.gauss(0, 0.05), rng.uniform(0, 6.28)), (size,) * 3, 0.3 + 0.25 * u + rng.uniform(0, 0.05), rng.randrange(4)))
        if places:
            self.put(soil, "Garden beds", 0.1, how="show")
            for flower, group in places.items():
                made = blend_planting.bedding(self.model, flower)
                self.note(blend_scatter.scatter(self.model.group, flower.title(), made, group, sway=6.0), 0.0, "scatter")

    def boxes(self):
        if not self.yard["boxes"]:
            return
        rng, shape, places = random.Random(38), Shape(), []
        for x, y, w, sill in self.yard["boxes"]:
            top, half = sill - 0.07, min(0.75, w / 2)
            shape.box(x - half, x + half, -y - 0.27, -y - 0.05, top - 0.18, top, self.mats["garden box"])
            shape.box(x - half + 0.02, x + half - 0.02, -y - 0.25, -y - 0.07, top - 0.02, top + 0.005, self.mats["garden soil"])
            for _ in range(round(96 * half)):
                size = rng.uniform(0.8, 1.3)
                places.append(((x + rng.uniform(-half + 0.03, half - 0.03), -y - 0.16 + rng.gauss(0, 0.05), top - 0.01), face((rng.gauss(0, 0.45), rng.gauss(-0.35, 0.4), 1), rng.uniform(0, 6.28)), (size,) * 3, 0.62 + rng.uniform(0, 0.1), rng.randrange(4)))
        self.put(shape, "Window boxes", 0.55, fall=0.4, bevel=0.008)
        made = blend_planting.shoots(self.model, "vine leaf", 4, 0.17, 7, (0.05, 0.05), 38, ("geranium", 13, 0.02, 0.02, 0.86))
        self.note(blend_scatter.scatter(self.model.group, "Geraniums", made, places, sway=3.0), 0.0, "scatter")

    def vines(self):
        if not self.yard["vines"]:
            return
        rng, stems, places = random.Random(79), Shape(), []
        for number, (path, thick, share) in enumerate(self.yard["vines"]):
            points = [Vector((x, -y, z)) for x, y, z in path]
            if path[0][2] <= ground.GROUND + 0.01:
                for _ in range(3):
                    stems.tube([p + Vector((rng.gauss(0, 0.03), rng.uniform(-0.04, 0.0), 0)) for p in points], [0.03 - 0.02 * i / len(points) for i in range(len(points))], self.mats["garden wood"], 7)
            lengths = [(b - a).length for a, b in zip(points, points[1:])]
            total, over = sum(lengths), number == 2 and thick > 0.3
            out = Vector((0, -0.3, 0.9)) if over else Vector((0, -1, 0))
            for _ in range(round(total * (330 if thick > 0.3 else 240))):
                s = rng.uniform(0.9 if path[0][2] <= ground.GROUND + 0.01 else 0, total)
                at, k = s, 0
                while k < len(lengths) - 1 and at > lengths[k]:
                    at, k = at - lengths[k], k + 1
                spot = points[k].lerp(points[k + 1], min(1, at / lengths[k]))
                puff = Vector([rng.gauss(0, 1) for _ in range(3)]).normalized() * rng.random() ** 0.6 * thick
                if puff.dot(out) < 0:
                    puff -= out * puff.dot(out) * 1.6
                size = rng.uniform(0.75, 1.25)
                places.append((tuple(spot + puff), face(puff.normalized() * 0.9 + out * 0.6 + Vector((0, 0, rng.uniform(-0.4, 0.55))), rng.uniform(0, 6.28)), (size,) * 3,
                               0.45 + 0.35 * s / total + 0.05 * number, rng.randrange(5) if rng.random() < share else 5 + rng.randrange(3)))
        self.put(stems, "Vine stems", 0.42, how="show")
        bloom = blend_planting.shoots(self.model, "vine leaf", 5, 0.3, 11, (0.05, 0.03), 8, ("vine flower", 20, 0.034, 0.028, 0.25))
        green = blend_planting.shoots(self.model, "vine leaf", 3, 0.3, 20, (0.055, 0.032), 18)
        self.note(blend_scatter.scatter(self.model.group, "Bougainvillea", bloom + green, places, sway=4.0), 0.0, "scatter")

    def fruit(self):
        if not hasattr(self, "lemons"):
            return
        leaves, fruit = self.lemons
        self.note(blend_scatter.scatter(self.model.group, "Lemon leaves", blend_planting.shoots(self.model, "lemon leaf", 3, 0.16, 12, (0.07, 0.034), 28), leaves, sway=5.0), 0.0, "scatter")
        shape = Shape()
        shape.lathe([(0.0001, -0.038), (0.012, -0.034), (0.024, -0.018), (0.028, 0), (0.024, 0.018), (0.012, 0.033), (0.005, 0.039), (0.0001, 0.041)], self.mats["garden lemon"], None, 14)
        self.note(blend_scatter.scatter(self.model.group, "Lemons", [shape.build("lemon")], fruit), 0.0, "scatter")

    def strings(self):
        if not self.yard["strings"]:
            return
        cable, bulbs, number, ends = Shape(), Shape(), 0, []
        for start, end, sag, count in self.yard["strings"]:
            a, b = (Vector((x, -y, z)) for x, y, z in (start, end))
            path = [a.lerp(b, i / 24) - Vector((0, 0, sag * 4 * (i / 24) * (1 - i / 24))) for i in range(25)]
            cable.tube(path, 0.0045, self.mats["garden cable"], 5)
            for i in range(count):
                u = (i + 0.5) / count * 24
                spot = path[min(23, int(u))].lerp(path[min(23, int(u)) + 1], u - min(23, int(u)))
                cable.tube([spot, spot - Vector((0, 0, 0.055))], 0.011, self.mats["garden cable"], 7)
                bulbs.lathe([(0.0, 0.0), (0.012, 0.004), (0.026, 0.028), (0.03, 0.047), (0.024, 0.066), (0.0, 0.08)], self.mats["garden bulb"], Matrix.Translation(spot - Vector((0, 0, 0.13))), 14)
                ends.append(len(bulbs.points))
                number += 1
                if number % 3 == 1:
                    lamp = self.lamp(spot.x, -spot.y, spot.z - 0.1, 5, 0.8, 0.05)
                    if lamp:
                        lamp["bulb"], lamp["energy"] = number - 1, lamp.data.energy
        self.put(cable, "Bulb string", 0.8, fall=0.6)
        obj = self.put(bulbs, "Bulbs", 0.8, fall=0.6)
        if self.lit:
            own = obj.data.attributes.new("bulb", "FLOAT", "POINT")
            own.data.foreach_set("value", [float(sum(end <= i for end in ends)) for i in range(len(bulbs.points))])
            obj["bulbs"] = number


def placement_middle(item):
    x, y, w, d = item["rect"]
    return x + w / 2, y + d / 2


def lawn(model, bounds, yard, level_z):
    """The lawn around the pool, in place of one box under everything."""
    if ground.plot.land(model.plan):
        from . import blend_plot

        return blend_plot.lawn(model, [yard["pool"]] if yard["pool"] else [], level_z)
    left, rear, right, front = bounds
    whole = (left - 49, rear - 49, right - left + 98, front - rear + 98)
    shape = Shape()
    for x, y, w, d in rects.subtract(whole, [yard["pool"]] if yard["pool"] else []):
        shape.add([(x, -y - d, level_z), (x + w, -y - d, level_z), (x + w, -y, level_z), (x, -y, level_z)], [(0, 1, 2, 3)], model.materials["estate_lawn"], smooth=False)
    return shape.build("estate_lawn", model.group)


def dig(yard, obj):
    """Take the forest floor out from under the pool."""
    import bmesh

    if not yard or not yard.get("pool"):
        return
    x, y, w, d = yard["pool"]
    net = bmesh.new()
    net.from_mesh(obj.data)
    gone = [f for f in net.faces if max(v.co.x for v in f.verts) > x and min(v.co.x for v in f.verts) < x + w
            and max(-v.co.y for v in f.verts) > y and min(-v.co.y for v in f.verts) < y + d]
    bmesh.ops.delete(net, geom=gone, context="FACES")
    net.to_mesh(obj.data)
    net.free()


def build(model, yard):
    """Everything of the planned garden; returns the objects."""
    lit, later = lamps(model)
    _palette(model, lit, yard.get("style") == "villa", later)
    if yard.get("style") == "villa":
        from . import blend_villa_yard

        builder = blend_villa_yard.Builder(model, yard)
    else:
        builder = Builder(model, yard)
    for step in (builder.stones, builder.pool, builder.pergola, builder.pieces, builder.beds, builder.boxes, builder.vines, builder.fruit, builder.strings, builder.lamps):
        step()
    blend_packs.audit(yard["items"], lambda item: "Bahçe:")
    return builder.made


def move(yard, second=None):
    """Put the thing on the water where it is at a second of the film, or back in its place.

    Only its offsets are set. They are not keyed, so frames of a room cost what they did."""
    obj = next((o for o in bpy.data.objects if o.get("floats")), None)
    way = yard and obj and (0.0, 0.0, 0.0, 0.0) if second is None else yard and obj and ground.drift(yard, second)
    if not way:
        return
    x, y, z, turn = way
    if tuple(obj.delta_location) != (x, -y, z):
        obj.delta_location = (x, -y, z)
        obj.delta_rotation_euler.z = -math.radians(turn)


def enliven(obj):
    """Give the model of an animal the shapes between which it breathes and looks round."""
    points = np.empty(3 * len(obj.data.vertices), np.float32)
    obj.data = obj.data.copy()
    obj.data.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    obj.shape_key_add(name="still", from_mix=False)
    for name, shape in (("breath", pets.breathing(points)), ("turn", pets.turned(points))):
        key = obj.shape_key_add(name=name, from_mix=False)
        key.slider_min = -1.0
        key.data.foreach_set("co", shape.astype(np.float32).ravel())
    obj["alive"] = True


def live(second):
    """The animals at a second of the film. Like ``move`` it keys nothing."""
    for obj in bpy.data.objects:
        if obj.get("alive"):
            keys = obj.data.shape_keys.key_blocks
            keys["breath"].value, keys["turn"].value = pets.pose(second)


def light(second=None, middle=0.0):
    """Let the bulbs come on along the cable at a second of the closing view; None is all of them."""
    tree = bpy.data.materials.get("garden bulb")
    burning = tree and tree.node_tree.nodes.get("Burning")
    total = next((o["bulbs"] for o in bpy.data.objects if o.get("bulbs")), 0)
    if not burning or not total:
        return
    count = ALL if second is None else ground.burning(total, second, middle)
    if burning.outputs[0].default_value == count:
        return
    burning.outputs[0].default_value = count
    for obj in bpy.data.objects:
        if obj.type == "LIGHT" and "bulb" in obj:
            obj.data.energy = obj["energy"] * max(0.0, min(1.0, count - obj["bulb"]))


def animate(objects, start, end):
    """Let the garden come piece by piece between two frames."""
    def key(obj, field, value, frame):
        setattr(obj, field, value)
        obj.keyframe_insert(data_path=field, frame=frame)

    span = end - start - 12
    for obj in objects:
        how, t = obj["how"], round(start + obj["when"] * span)
        if how == "scatter":
            blend_scatter.time(obj, start, span)
            continue
        if how == "dig":
            place = obj.location.copy()
            key(obj, "location", place, start)
            key(obj, "location", place + Vector((0, 0, DEEP - ground.GROUND - 0.03)), start + 12)
            key(obj, "hide_render", False, start + 11)
            key(obj, "hide_render", True, start + 12)
            continue
        key(obj, "hide_render", True, t - 1)
        key(obj, "hide_render", False, t)
        if how == "drop":
            place = obj.location.copy()
            for i in range(9):
                key(obj, "location", place + Vector((0, 0, obj["fall"] * (1 - i / 8) ** 2)), t + i)
        elif how == "fill":
            place = obj.location.copy()
            key(obj, "location", Vector((0, 0, DEEP + 0.04)), t)
            key(obj, "location", place, t + round(0.4 * span))
        elif how in ("open", "grow"):
            whole, steps = obj.scale.copy(), 15 if how == "open" else 34
            for i in range(steps):
                w = i / (steps - 1) - 1
                size = 1 + 1.7 * w ** 3 + 0.7 * w * w if how == "open" else 1 + w ** 3
                size = 0.16 + 0.84 * size if how == "open" else max(0.001, size)
                key(obj, "scale", (whole.x * size, whole.y * size, whole.z * (1 if how == "open" else size)), t + i)
