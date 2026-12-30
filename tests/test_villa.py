"""The villa facade: every part fits the plan it is worked out from."""

import copy
import functools
import json
import unittest
from pathlib import Path

from test_yard import RECORDS, street

from planfilm.building import facades, villa
from planfilm.camera import edit
from planfilm.landscape import yard

AVLU = json.loads((Path(__file__).resolve().parents[1] / "examples/avlu.json").read_text(encoding="utf-8"))
T = 0.24


def two_storeys():
    """An invented house: a glazed ground floor, an upper storey that hangs 2 m over it, and a
    tower with the front door that runs through both."""
    def ring(x0, y0, x1, y1):
        return [[x0, y0, x1, y0, T], [x1, y0, x1, y1, T], [x1, y1, x0, y1, T], [x0, y1, x0, y0, T]]

    ground = dict(name="Zemin", height=3.1, items=[],
                  walls=[*ring(0, 2, 11, 9), *ring(11, 1, 17, 10)],
                  openings=[dict(wall=2, offset=3, width=3.4, kind="window", sill=0.05, height=2.6),
                            dict(wall=6, offset=4.6, width=1.1, kind="door", height=2.3),
                            dict(wall=6, offset=1.5, width=0.8, kind="window", sill=0.4, height=2.0)],
                  rooms=[dict(name="Salon", kind="living", rect=[0, 2, 11, 7]),
                         dict(name="Giriş", kind="hall", rect=[11, 1, 6, 9])])
    upper = dict(name="Üst", height=2.9, items=[],
                 walls=[*ring(3, 4, 11, 11), *ring(11, 1, 17, 10)],
                 openings=[dict(wall=2, offset=2, width=2.2, kind="window", sill=0.05, height=2.4),
                           dict(wall=2, offset=5.5, width=2.2, kind="window", sill=0.05, height=2.4),
                           dict(wall=6, offset=4.6, width=0.8, kind="window", sill=0.5, height=1.9)],
                 rooms=[dict(name="Yatak", kind="bedroom", rect=[3, 4, 8, 7]),
                        dict(name="Çalışma", kind="study", rect=[11, 1, 6, 9])])
    return dict(version=1, name="Villa", notes=[], floors=[ground, upper], look={"facade": "villa"},
                tour=dict(entry=1))


def variants():
    """The invented house with something in the way of a part."""
    def upper_door(plan):
        plan["floors"][1]["openings"].append(dict(wall=0, offset=4, width=1.0, kind="door"))

    def upper_terrace(plan):
        upper_door(plan)
        plan["floors"][1]["rooms"].append(dict(name="Teras", kind="terrace", rect=[3, 2, 8, 2]))

    def tall_glass(plan):
        plan["floors"][0]["openings"][0].update(height=3.0)

    def flush_tall_glass(plan):
        tall_glass(plan)
        for wall in plan["floors"][1]["walls"][:4]:
            wall[1], wall[3] = wall[1] - 2, wall[3] - 2
        plan["floors"][1]["rooms"][0]["rect"][1] -= 2

    def ground_terrace(plan):
        plan["floors"][0]["rooms"].append(dict(name="Veranda", kind="terrace", rect=[0, 9, 11, 3]))

    for change in (upper_door, upper_terrace, tall_glass, flush_tall_glass, ground_terrace):
        plan = two_storeys()
        change(plan)
        yield change.__name__, plan


def plans():
    yield from variants()
    yield "avlu", {**AVLU, "look": {"facade": "villa"}}
    yield "villa", two_storeys()
    for seed in range(60):
        yield f"house {seed}", {**street(seed), "look": {"facade": "villa"}}


@functools.cache
def houses():
    """[(name, house, its parts)] of all the plans, worked out once."""
    return [(name, house, list(everything(house))) for name, plan in plans() for house in [villa.house(plan)]]


def overlap(a, b):
    """The smallest side of the space two boxes (x0, y0, z0, x1, y1, z1) share; 0 when apart."""
    return max(0.0, min(min(a[k + 3], b[k + 3]) - max(a[k], b[k]) for k in range(3)))


def everything(house):
    """(storey, material, box) of every part, heights above the ground."""
    base = 0.0
    for i, level in enumerate(house.floors):
        slab, under = house.eaves(i)
        for mat, x0, y0, z0, x1, y1, z1 in [*slab, *under, *house.front_parts(i)]:
            yield i, mat, (x0, y0, z0 + base, x1, y1, z1 + base)
        base += level["height"]


class Parts(unittest.TestCase):
    def test_only_the_villa_has_them(self):
        for name in (None, "modern", "ege", "bodrum", "iskandinav"):
            self.assertIsNone(villa.house({**AVLU, "look": {"facade": name} if name else {}}))
        self.assertIsNone(villa.house(None))
        self.assertIsNone(villa.house({}))

    def test_every_part_appears_on_a_house_that_has_room_for_it(self):
        house = villa.house(two_storeys())
        self.assertTrue(house.wide(0))
        self.assertFalse(house.wide(1))
        (face, a, b), = house.hoods[1]
        self.assertAlmostEqual(face.at, 11 + T / 2)
        self.assertEqual({k for k, *_ in house.stone}, {0, 1})
        self.assertIsNotNone(house._canopy())
        for i, wanted in enumerate(({villa.WHITE, villa.TIMBER, villa.DARK, villa.SLABS, "light", "fx_gravel"},
                                    {villa.WHITE, villa.TIMBER, villa.DARK, villa.SLABS, "light", "glass"})):
            self.assertEqual({m for k, m, _ in everything(house) if k == i}, wanted)

    def test_a_single_storey_has_eaves_on_every_side(self):
        house = villa.house({**AVLU, "look": {"facade": "villa"}})
        slab, _ = house.eaves(0)
        self.assertAlmostEqual(min(p[1] for p in slab), -0.11 - villa.REACH, places=3)
        self.assertAlmostEqual(max(p[4] for p in slab), 12.11 + villa.REACH, places=3)
        self.assertAlmostEqual(max(p[5] for p in slab), 8.11 + villa.REACH, places=3)
        self.assertEqual(house.hoods, [[]])
        self.assertIsNone(house._canopy())  # the eave shelters the door

    def test_an_inclined_wall_keeps_the_plain_roof(self):
        plan = two_storeys()
        plan["floors"][1]["walls"][0] = [3, 4, 11, 5, T]
        plan["floors"][1]["rooms"][0]["poly"] = [[3, 4], [11, 5], [11, 11], [3, 11]]
        house = villa.House(plan["floors"], 1)
        self.assertIsNone(house.rings[1])
        self.assertEqual([house.wide(i) for i in (0, 1)], [False, False])
        self.assertEqual(house.hoods, [[], []])
        list(everything(house))

    def test_the_plan_is_not_changed(self):
        plan = two_storeys()
        before = copy.deepcopy(plan)
        list(everything(villa.house(plan)))
        self.assertEqual(plan, before)


class Fit(unittest.TestCase):
    def test_boxes_are_whole(self):
        for name, _, parts in houses():
            for i, mat, p in parts:
                self.assertGreater(min(p[k + 3] - p[k] for k in range(3)), 0, (name, i, mat, p))

    def test_no_part_covers_a_door_or_a_window(self):
        """The air before every opening, as far as the glass railing, is free."""
        for name, house, parts in houses():
            base = 0.0
            for i, level in enumerate(house.floors):
                for face in house.faces[i]:
                    for lo, hi, sill, head, kind, index in face.holes:
                        _, *air = face.box("", lo + 0.02, hi - 0.02, 0.01, 1.0, base + max(sill, 0.05) + 0.02, base + head - 0.02)
                        for k, mat, box in parts:
                            self.assertLess(overlap(air, box), 0.005, (name, i, index, kind, k, mat, box))
                base += level["height"]

    def test_no_part_stands_in_a_room(self):
        for name, house, parts in houses():
            base = 0.0
            for i, level in enumerate(house.floors):
                rooms = [(x + 0.2, y + 0.2, base + 0.1, x + w - 0.2, y + d - 0.2, base + level["height"] - 0.1)
                         for r in level["rooms"] if r["kind"] != "terrace" for x, y, w, d in [r["rect"]]]
                for room in rooms:
                    for k, mat, box in parts:
                        self.assertLess(overlap(room, box), 0.005, (name, i, k, mat, box))
                base += level["height"]

    def test_the_way_to_the_door_is_high_enough(self):
        for name, house, parts in houses():
            if not house.front:
                continue
            lo, hi, _, head = house.door[:4]
            _, *way = house.front.box("", lo, hi, 0.05, 4.0, 0.05, min(head, 2.1))
            for k, mat, box in parts:
                self.assertLess(overlap(way, box), 0.005, (name, k, mat, box))

    def test_the_volumes_hold_the_parts(self):
        """Cameras and palms keep clear of ``volumes``: nothing that reaches out is missing there."""
        for name, house, parts in houses():
            volumes = house.volumes()
            solid = [r for rects in house.solid for r in rects]
            for i, mat, (x0, y0, z0, x1, y1, z1) in parts:
                x, y, z = (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2
                if villa.within(villa.grow(solid, 0.2), x, y):
                    continue
                self.assertTrue(any(a - 0.02 <= x <= d + 0.02 and b - 0.02 <= y <= e + 0.02 and c - 0.1 <= z <= f + 0.1
                                    for a, b, c, d, e, f in volumes), (name, i, mat, x, y, z))


class Cameras(unittest.TestCase):
    def test_no_camera_of_the_film_stands_in_a_part(self):
        # The front door of the invented house stands at x 12.4 in the wall at y 10.
        way = dict(entry=1, path=[[12.4, 13.0, 1.56], [12.4, 9.0, 1.56], [12.5, 7.5, 1.5], [12.6, 6.0, 1.5]], target=[14.5, 3.0, 1.1])
        for plan in (AVLU, {**two_storeys(), "tour": way}):
            plan = {**plan, "look": {**plan.get("look", {}), "facade": "villa"}}
            volumes = villa.house(plan).volumes()
            self.assertTrue(volumes)
            cuts = edit.setups(plan)
            self.assertEqual(edit.problems(plan, cuts), [])
            for s in cuts:
                for i in {0, s.frames // 2, s.frames - 1}:
                    x, y, z = edit.pose(s, i)[0]
                    if s.outside:
                        self.assertFalse(any(a - 0.3 < x < d + 0.3 and b - 0.3 < y < e + 0.3 and c - 0.3 < z < f + 0.3
                                             for a, b, c, d, e, f in volumes), s.title)


class Garden(unittest.TestCase):
    def test_pergola_and_climbers_stay_under_the_canopy(self):
        for seed, height in ((3, 2.6), (3, 3.2), (7, 2.6), (7, 3.2), (21, 2.8)):  # 7 and 21 have a canopy
            plan = {**street(seed), "look": {"facade": "villa"}}
            plan["floors"][0]["height"] = height
            with self.subTest(seed=seed, height=height):
                laid = yard.lay(plan, RECORDS)
                volumes = villa.house(plan).volumes()
                self.assertTrue(volumes)
                pergola = laid["pergola"]
                if pergola:
                    x, y, w, d = pergola["rect"]
                    for a, b, c, e, f, _ in volumes:
                        if a < x + w and e > x and b < y + d and f > y:
                            self.assertLess(pergola["top"] + 0.05, c)
                for path, _, _ in laid["vines"]:
                    for x, y, z in path:
                        self.assertFalse(any(a < x < d and b < y < e and c - 0.1 < z < f + 0.1 for a, b, c, d, e, f in volumes))


class Colours(unittest.TestCase):
    def test_the_materials_are_known(self):
        source = (Path(villa.__file__).parents[1] / "materials/blend_cladding.py").read_text(encoding="utf-8")
        for name in (villa.WHITE, villa.TIMBER, villa.DARK, villa.SLABS, facades.CHARACTERS["villa"]["door_colour"]):
            self.assertIn(f'"{name}"', source)


if __name__ == "__main__":
    unittest.main()
