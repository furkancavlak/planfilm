"""Build the villa garden that ``villa_yard.py`` planned: raised floor, overflowing pool, hedges."""

import math
import random

import bpy
from mathutils import Matrix, Vector

from planfilm.shared.blend import Shape

from . import blend_planting, blend_scatter, blend_yard, villa_yard, yard as ground
from .blend_planting import face

THICK = 0.05  # of the slabs
BACK = 0.04  # the wall under them stands back this far


TONES = ("cfc3ad", "d8cdb9", "cabda6", "ddd3c1", "c6b9a1")


def tones(colour):
    """Five slabs around a colour of the terrace, as different from it as ``TONES`` are from their first."""
    own, first = bytes.fromhex(colour), bytes.fromhex(TONES[0])
    return tuple(bytes(min(255, round(a * b / c)) for a, b, c in zip(own, bytes.fromhex(t), first)).hex() for t in TONES)


def _palette(model, lit, colour=None, pots=None):
    n = blend_yard._travertine(model, "terrace stone", tones(colour) if colour else TONES, 0.18)
    n.bsdf.inputs["Roughness"].default_value = 0.55
    blend_yard._plain(model, "terrace base", "b8ad99", 0.8, relief=(12, 0.2, 0.003))
    blend_yard._plain(model, "pool wall", "2f2d2a", 0.3, relief=(26, 0.25, 0.003))
    blend_yard._plain(model, "villa planter", "3a3733", 0.55, relief=(60, 0.12, 0.001))
    blend_yard._plain(model, "villa pot", pots or "3a3733", 0.7 if pots else 0.55, relief=(60, 0.12, 0.001))
    blend_yard._plain(model, "hedge shade", "1d2a14", 1.0)
    n = blend_yard._plain(model, "terrace light", "fff1dc", 0.4)
    n.set(n.bsdf.inputs["Emission Color"], blend_yard.rgb("ffc27a"))
    n.bsdf.inputs["Emission Strength"].default_value = 22.0 if lit else 0.0


class Builder(blend_yard.Builder):
    """The other garden's builder with its own floor, pool and plants."""

    def __init__(self, model, yard):
        super().__init__(model, yard)
        _palette(model, self.lit, yard.get("stone"), yard.get("pots"))
        self.leaves = []

    # ----------------------------------------------------------------- floor and water

    def stones(self):
        top, path = self.top, self.yard["path"][1]
        rng, places = random.Random(23), []

        def slab(x0, y0, x1, y1, z, thick, gap, when):
            a, b = (x0 + x1) / 2, (y0 + y1) / 2
            places.append(((a, -b, z - thick / 2), (0, 0, 0), (x1 - x0 - gap, y1 - y0 - gap, thick), when + rng.uniform(0, 0.03), 0))

        floor = villa_yard.slabs(self.yard)
        for x0, y0, x1, y1 in villa_yard.tiles(floor):
            slab(x0, y0, x1, y1, top, THICK, 0.004, 0.12 * max(0, y0 - path + 3) / 10)
        x, y, w, d = ground.level_walk(self.yard)
        rows = max(1, round(d / 1.2))
        for i in range(rows):
            slab(x, y + d * i / rows, x + w, y + d * (i + 1) / rows, ground.GROUND + 0.045, 0.06, 0.09, 0.05 + 0.1 * i / rows)
        x, y, w, d = self.yard["steps"]
        for i in range(2):
            side, high = 0.3 - 0.15 * (i + 1), -0.14 * (i + 1)
            slab(x + side, y + i * d / 2, x + w - side, y + (i + 1) * d / 2 + 0.012, high, high - ground.GROUND, 0.0, 0.0)
        unit = Shape()
        unit.box(-0.5, 0.5, -0.5, 0.5, -0.5, 0.5, self.mats["terrace stone"])
        self.note(blend_scatter.scatter(self.model.group, "Garden stones", [unit.build("terrace slab")], places, "drop"), 0.0, "scatter")
        base = Shape()
        for x0, y0, x1, y1 in villa_yard.footing(floor, self.yard["rims"], BACK):
            base.box(x0, x1, -y1, -y0, ground.GROUND - 0.1, top - THICK - 0.002, self.mats["terrace base"])
        self.put(base, "Terrace base", 0.0, how="show")
        self.glow()

    def glow(self):
        """The strip of light under the open edges of the floor."""
        strip, high = Shape(), self.top - THICK - 0.004
        for x0, y0, x1, y1, dx, dy in self.yard["rims"] if self.yard["glow"] else ():
            near, far = BACK - 0.002, BACK - 0.02
            a, b = sorted((x0 - dx * near, x1 - dx * far)) if dx else (x0 + 0.05, x1 - 0.05)
            c, e = sorted((y0 - dy * near, y1 - dy * far)) if dy else (y0 + 0.05, y1 - 0.05)
            strip.box(a, b, -e, -c, high - 0.012, high, self.mats["terrace light"])
        if strip.points:
            self.put(strip, "Terrace light", 0.5, how="show")

    def pool(self):
        super().pool()
        if not self.yard["pool"]:
            return
        x, y, w, d = self.yard["pool"]
        front, lip = y + d, villa_yard.LIP
        wall = Shape()
        wall.box(x, x + w, -front - lip, -front - 0.001, ground.GROUND - 0.3, self.water - 0.006, self.mats["pool wall"])
        wall.box(x, x + w, -front - ground.COPING, -front - lip, ground.GROUND - 0.1, ground.GROUND + 0.006, self.mats["pool wall"])
        self.put(wall, "Overflow wall", 0.0, how="show")
        # The film of water over the top and down the face of the wall.
        sheet, low = Shape(), ground.GROUND + 0.01 - self.water
        a, b, c = -front, -front - lip - 0.004, -front - lip - 0.006
        sheet.add([(x, a, 0), (x + w, a, 0), (x + w, b, 0), (x, b, 0), (x, c, low), (x + w, c, low)], [(3, 2, 1, 0), (4, 5, 2, 3)], self.mats["pool water"], smooth=False)
        self.put(sheet, "Overflow water", 0.62, Matrix.Translation((0, 0, self.water)), "show")

    # ----------------------------------------------------------------- pieces and plants

    def extra(self, item, x, y, when, index):
        kind, z = item["kind"], item["z"]
        if kind == "garden_planter":
            self.planter(x, y, z, when, index)
        elif kind == "garden_bollard":
            self.bollard(x, y, z, when)
        elif kind == "garden_fire":
            self.hearth(x, y, z, item["rect"], when)

    def planter(self, x, y, z, when, seed):
        """A dark square pot with a clipped ball."""
        half, high, pot = villa_yard.PLANTER[0] / 2 - 0.02, 0.52, Shape()
        pot.box(-half, half, -half, half, 0, high - 0.03, self.mats["villa pot"])
        for a, b, c, e in ((-half, half, -half, -half + 0.03), (-half, half, half - 0.03, half), (-half, -half + 0.03, -half + 0.03, half - 0.03), (half - 0.03, half, -half + 0.03, half - 0.03)):
            pot.box(a, b, c, e, high - 0.03, high, self.mats["villa pot"])
        pot.box(-half + 0.03, half - 0.03, -half + 0.03, half - 0.03, high - 0.03, high - 0.02, self.mats["garden soil"])
        radius = 0.33
        self.put(pot, "Planter", when, blend_yard._at(x, y, z))
        middle = Vector((x, -y, z + high + radius * 0.72))
        core = Shape()
        core.lathe([(0.0, -radius * 0.8), (radius * 0.55, -radius * 0.6), (radius * 0.82, 0), (radius * 0.55, radius * 0.6), (0.0, radius * 0.8)], self.mats["hedge shade"], None, 18)
        self.put(core, "Planter core", when, Matrix.Translation(middle))
        rng = random.Random(seed)
        for _ in range(620):
            way = Vector([rng.gauss(0, 1) for _ in range(3)]).normalized()
            if way.z > -0.75:
                self.leaves.append(self.shoot(rng, middle + way * radius * rng.uniform(0.82, 0.92), way, when + 0.1))

    @staticmethod
    def shoot(rng, spot, way, when):
        lean = Vector([rng.gauss(0, 0.45) for _ in range(3)])
        return tuple(spot), face(way + lean, rng.uniform(0, 6.28)), (rng.uniform(0.8, 1.2),) * 3, when, rng.randrange(4)

    def bollard(self, x, y, z, when):
        w, _, h = villa_yard.BOLLARD
        w /= 2
        post = Shape()
        post.box(-w, w, -w, w, 0, h - 0.09, self.mats["villa planter"])
        post.box(-w, w, -w, w, h - 0.03, h, self.mats["villa planter"])
        post.box(-w + 0.02, w - 0.02, -w + 0.02, w - 0.02, h - 0.09, h - 0.03, self.mats["terrace light"])
        self.put(post, "Bollard", when, blend_yard._at(x, y, z))
        self.lamp(x, y, z + h - 0.12, 7, when, 0.06, (1.0, 0.7, 0.42))

    def hearth(self, x, y, z, rect, when):
        """A long low table with a line of fire in its middle."""
        (_, _, w, d), high, trough = rect, villa_yard.FIRE[2], Shape()
        w, d, dark = w / 2, d / 2, self.mats["villa planter"]
        trough.box(-w, w, -d, d, 0.03, high - 0.05, dark)
        trough.box(-w, w, -d, -0.09, high - 0.05, high, dark)
        trough.box(-w, w, 0.09, d, high - 0.05, high, dark)
        for a, b in ((-w, -w + 0.16), (w - 0.16, w)):
            trough.box(a, b, -0.09, 0.09, high - 0.05, high, dark)
        self.put(trough, "Fire table", when, blend_yard._at(x, y, z), bevel=0.004)
        if self.lit:
            for u in (-0.3, 0.02, 0.34):
                self.fire(blend_yard._at(x + u, y, z), Vector((0, 0, high - 0.045)), when, 0.8, 2.2)

    def beds(self):
        """Clipped hedges: a dark core under a dense, even coat of short shoots."""
        rng, core, high = random.Random(83), Shape(), villa_yard.HEDGE[1]
        for x, y, w, d in self.yard["beds"]:
            low, top = ground.GROUND, ground.GROUND + high
            core.box(x + 0.07, x + w - 0.07, -y - d + 0.07, -y - 0.07, low - 0.02, top - 0.07, self.mats["hedge shade"])
            sides = (((w, d), lambda u, v: (x + u, -y - v, top), (0, 0, 1)), ((d, high), lambda u, v: (x, -y - u, low + v), (-1, 0, 0)), ((d, high), lambda u, v: (x + w, -y - u, low + v), (1, 0, 0)),
                     ((w, high), lambda u, v: (x + u, -y, low + v), (0, 1, 0)), ((w, high), lambda u, v: (x + u, -y - d, low + v), (0, -1, 0)))
            for (a, b), place, way in sides:
                way = Vector(way)
                for _ in range(round(a * b * 520)):
                    self.leaves.append(self.shoot(rng, Vector(place(rng.uniform(0, a), rng.uniform(0, b))) - way * rng.uniform(0.045, 0.075), way, 0.3 + rng.uniform(0, 0.2)))
        if core.points:
            self.put(core, "Hedge core", 0.3, how="show")

    def fruit(self):
        """The leaves of the hedges and of the clipped balls, in one object."""
        if self.leaves:
            made = blend_planting.shoots(self.model, "box leaf", 4, 0.07, 9, (0.026, 0.014), 52)
            self.note(blend_scatter.scatter(self.model.group, "Box leaves", made, self.leaves), 0.0, "scatter")
