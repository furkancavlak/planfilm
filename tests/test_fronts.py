"""The parts of a facade: what stands before the walls, tall glass and mixtures of parts. No Blender."""

import copy
import random
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm import film_style
from planfilm.agents.contract import validate
from planfilm.building import facades, fronts, parts, villa
from planfilm.materials import looks
from test_villa import AVLU, street, two_storeys

HOUSES = {"avlu": AVLU, "two storeys": two_storeys(), **{f"street {i}": street(i) for i in range(8)}}
RECIPES = set(re.findall(r'^    "(fx_\w+)": \(', (
    Path(looks.__file__).parent / "blend_cladding.py").read_text(encoding="utf-8"), re.M))
NEW = ("tasvilla", "japon", "ciftlik", "beton", "konak")


def built(plan, facade, picked=None):
    look = {"facade": facade, **({"parts": picked} if picked else {})}
    return villa.house(facades.glaze({**plan, "look": look}))


def pieces(house):
    """(storey, part) of everything a house has before its walls."""
    for i in range(len(house.floors)):
        for part in [*house.front_parts(i), *house.shapes(i)]:
            yield i, part


def material(part):
    return part[0] if fronts.is_box(part) else part[1]


class Solid(unittest.TestCase):
    def check(self, house, label):
        for i, part in pieces(house):
            x0, y0, z0, x1, y1, z1 = fronts.box_of(part)
            self.assertTrue(x1 > x0 and y1 > y0 and z1 > z0, (label, part))
            name = parts.plain(material(part))
            self.assertTrue(name in RECIPES or name in ("light", "glass"), (label, name))
        face, door = house.front, house.door
        if not face:
            return
        # A visitor walks up to the front door: nothing stands in the way below two metres.
        a, b, c, d = face.rect(door[0] + 0.02, door[1] - 0.02, 3.2)
        for part in house.shapes(0):
            x0, y0, z0, x1, y1, z1 = fronts.box_of(part)
            low = z0
            if part[0] == "profile" and part[2] == "x":  # one walks under the crown of an arch, between two piers
                under = [z for u, z in part[5][1:-1] if a <= u <= c]
                low = max(under) if under and min(under) > 0.5 else 0.0
            if x0 < c - 0.001 and x1 > a + 0.001 and y0 < d - 0.05 and y1 > b + 0.05:
                self.assertGreaterEqual(low, 1.95, (label, part))

    def test_the_new_houses_stand_on_every_plan(self):
        for name in NEW:
            for label, plan in HOUSES.items():
                with self.subTest(facade=name, plan=label):
                    self.check(built(plan, name), (name, label))

    def test_any_mixture_of_parts_builds(self):
        pick = random.Random(4)
        colours = ("d8c9a8", "2b2d2f", "8a5632", "ffffff", "000000")
        for n in range(80):
            facade = pick.choice(sorted(looks.FACADES))
            picked = {key: pick.choice(sorted(values)) for key, values in looks.PARTS.items() if pick.random() < 0.6}
            picked |= {key: pick.choice(colours) for key in looks.COLOURS if pick.random() < 0.4}
            label, plan = pick.choice(sorted(HOUSES.items(), key=lambda h: h[0]))
            with self.subTest(n=n, facade=facade, parts=picked, plan=label):
                look = looks.clean({"facade": facade, "parts": picked} if picked else {"facade": facade})
                spec = facades.character(look)
                self.assertTrue({parts.plain(v) for v in spec.values() if str(v).startswith("fx_")} <= RECIPES)
                for level in plan["floors"]:
                    facades.plan_roofs(level, spec)
                house = built(plan, facade, picked)
                if house:
                    self.check(house, label)

    def test_every_front_finds_its_place(self):
        for front in ("arcade", "veranda", "columns", "pergola"):
            houses = [built(plan, "tasvilla", {"front": front}) for plan in HOUSES.values()]
            self.assertGreater(sum(bool(h.shapes(0)) for h in houses), 2, front)

    def test_a_front_leaves_doors_and_terraces_free(self):
        for label, plan in HOUSES.items():
            for name in ("tasvilla", "ciftlik"):
                house = built(plan, name)
                if not house.run:
                    continue
                face, a, b, depth, piers = house.run
                self.assertTrue(house.open_air(0, face, a, b, depth), label)
                wide = fronts.RUNS[house.kit["front"]][1]
                for lo, hi, _, _, kind, _ in face.holes:
                    if kind != "window":
                        self.assertFalse([x for x in piers if lo - wide / 2 < x < hi + wide / 2], (label, name))


class Glass(unittest.TestCase):
    def test_the_saved_plan_keeps_its_windows(self):
        plan = film_style.apply(AVLU, "japon")
        drawn = [f["openings"] for f in AVLU["floors"]]
        with patch.object(film_style.packs, "full", return_value=None):  # no set for whole rooms here
            self.assertEqual([f["openings"] for f in film_style.settled(plan)["floors"]], drawn)
            self.assertNotEqual([f["openings"] for f in film_style.dress(plan)["floors"]], drawn)

    def test_only_a_facade_that_asks_for_it_gets_tall_glass(self):
        before = copy.deepcopy(AVLU)
        for name in ("modern", "ege", "villa"):
            plan = {**AVLU, "look": {"facade": name}}
            self.assertIs(facades.glaze(plan), plan)
        tall = facades.glaze({**AVLU, "look": {"facade": "japon"}})
        self.assertEqual(AVLU, before)
        validate({**tall, "look": {"facade": "japon"}})
        low = [o for o in tall["floors"][0]["openings"] if o.get("sill") == facades.TALL_SILL]
        self.assertTrue(low)
        for o in low:
            self.assertLess(o["sill"] + o["height"], AVLU["floors"][0]["height"] - 0.3)

    def test_a_kitchen_keeps_its_window(self):
        for plan in HOUSES.values():
            tall = facades.glaze({**plan, "look": {"facade": "konak"}})
            for old, new in zip(plan["floors"], tall["floors"]):
                for a, b in zip(old["openings"], new["openings"]):
                    if a != b:
                        self.assertEqual(a["kind"], "window")
                        self.assertTrue(facades._free(old, a))
                        self.assertEqual({k: v for k, v in a.items() if k not in ("sill", "height")},
                                         {k: v for k, v in b.items() if k not in ("sill", "height")})


class Parts(unittest.TestCase):
    def test_a_facade_without_parts_is_its_own_table(self):
        for name, spec in facades.CHARACTERS.items():
            self.assertIs(facades.character({"facade": name}), spec)
            self.assertIs(facades.character({"facade": name, "parts": {}}), spec)

    def test_parts_change_only_what_they_name(self):
        before = copy.deepcopy(facades.CHARACTERS)
        spec = facades.character({"facade": "modern", "parts": {"roof": "gable", "wall": "brick", "wall_colour": "884433"}})
        self.assertEqual((spec["roof"], spec["wall"]), ("gable", "fx_brick@884433"))
        self.assertEqual(spec["frame"], before["modern"]["frame"])
        self.assertEqual(facades.CHARACTERS, before)

    def test_every_choice_is_drawn(self):
        """No part of the list is silently ignored: each one changes some facade's table."""
        usual = {("gable", "none"), ("panes", "plain")}  # no ready-made house has the other choice
        for key, values in looks.PARTS.items():
            for value in (v for v in values if (key, v) not in usual):
                seen = [facades.character({"facade": name, "parts": {key: value}}) for name in facades.CHARACTERS]
                plain = [parts.compose(spec, {}) for spec in facades.CHARACTERS.values()]
                self.assertTrue(any(a != b for a, b in zip(seen, plain)), (key, value))

    def test_bad_parts_are_refused(self):
        for look in ({"parts": {"roof": "hip"}}, {"facade": "ege", "parts": {"roof": "dome"}},
                     {"facade": "ege", "parts": {"tower": "round"}}, {"facade": "ege", "parts": []},
                     {"facade": "ege", "parts": {"wall_colour": "#ffffff"}}, {"facade": "ege", "parts": {"wall_colour": "FFFFFF"}},
                     {"facade": "ege", "parts": {"roof": ["hip"]}}):
            with self.assertRaises(ValueError):
                looks.clean(look)

    def test_another_facade_drops_the_parts(self):
        look = {"facade": "ege", "parts": {"roof": "flat"}, "floor": "oak"}
        self.assertEqual(looks.merge(look, {"facade": "villa"}), {"facade": "villa", "floor": "oak"})
        self.assertEqual(looks.merge(look, {"light": "day"}), {**look, "light": "day"})


if __name__ == "__main__":
    unittest.main()
