"""The garden of a villa: planned for many houses, with and without a plot, never rendered."""

import unittest

from test_plot import around, on
from test_yard import RECORDS, kinds, street

from planfilm.building import villa
from planfilm.furniture import placement
from planfilm.landscape import meadow, villa_yard, yard


def house(seed, **site):
    plan = {**street(seed), "look": {"facade": "villa"}}
    return {**plan, "site": site} if site else plan


def area(rects):
    return sum(w * d for _, _, w, d in rects)


class VillaYard(unittest.TestCase):
    def test_every_house_gets_terrace_and_pool_without_a_fault(self):
        long = 0
        for seed in range(60):
            with self.subTest(seed=seed):
                plan = house(seed)
                garden = yard.lay(plan, RECORDS)
                self.assertEqual(garden["style"], "villa")
                self.assertEqual(yard.faults(plan, garden), [])
                self.assertTrue(garden["pool"])
                self.assertGreaterEqual(kinds(garden).count("garden_lounger"), 2)
                for kind in ("garden_table", "garden_planter"):
                    self.assertIn(kind, kinds(garden))
                long += garden["pool"][2] > 8
        self.assertGreater(long, 5)

    def test_no_planter_hides_the_front_door(self):
        for seed in range(30):
            plan = house(seed)
            garden = yard.lay(plan, RECORDS)
            x, y, w, d = garden["steps"]
            for item in garden["items"]:
                u, v = placement.middle(item)
                if item["kind"] == "garden_planter" and v > y + 1.2 and garden["paving"][0]["rect"][1] < v:
                    dining = any(p["name"] == "dining" and p["rect"][0] <= u <= p["rect"][0] + p["rect"][2] for p in garden["paving"])
                    self.assertTrue(dining or abs(u - x - w / 2) > w / 2 + 1, (seed, u, v))

    def test_nothing_of_the_other_garden_is_left(self):
        for seed in range(20):
            garden = yard.lay(house(seed), RECORDS)
            self.assertIsNone(garden["pergola"])
            self.assertFalse(garden["vines"] or garden["strings"] or garden["boxes"])
            for kind in ("garden_oven", "garden_jar", "garden_urn", "garden_bicycle", "garden_barrow", "garden_boots", "garden_float"):
                self.assertNotIn(kind, kinds(garden))
            self.assertIsNone(yard.drift(garden, 3.0))
            other = yard.lay(street(seed), RECORDS)
            self.assertNotIn("style", other)
            self.assertTrue(other["pergola"])

    def test_the_floor_lies_under_the_boards_and_the_pieces_on_it(self):
        self.assertLess(villa_yard.WATER, villa_yard.TOP)
        self.assertLess(villa_yard.TOP, 0)
        for seed in range(20):
            garden = yard.lay(house(seed), RECORDS)
            floor = villa_yard.slabs(garden)
            for item in garden["items"]:
                if "on" in item:
                    continue
                x, y = placement.middle(item)
                raised = any(u <= x <= u + w and v <= y <= v + d for u, v, w, d in floor)
                self.assertEqual(item["z"], villa_yard.TOP if raised else yard.GROUND, (seed, item["kind"]))

    def test_the_slabs_cover_the_floor_once(self):
        for seed in range(12):
            garden = yard.lay(house(seed), RECORDS)
            floor = villa_yard.slabs(garden)
            tiles = villa_yard.tiles(floor)
            self.assertAlmostEqual(sum((c - a) * (d - b) for a, b, c, d in tiles), area(floor), delta=0.05)
            for a, b, c, d in tiles:
                self.assertLessEqual(c - a, villa.SLAB_SIZE[0] + 0.001)
                self.assertLessEqual(d - b, villa.SLAB_SIZE[1] + 0.001)

    def test_open_edges_look_away_from_house_floor_and_water(self):
        for seed in range(12):
            plan = house(seed)
            garden = yard.lay(plan, RECORDS)
            inside = [*villa_yard.slabs(garden), garden["pool"], *(r["rect"] for r in plan["floors"][0]["rooms"])]
            self.assertGreater(len(garden["rims"]), 3)
            for x0, y0, x1, y1, dx, dy in garden["rims"]:
                x, y = (x0 + x1) / 2 + 0.012 * dx, (y0 + y1) / 2 + 0.012 * dy
                self.assertFalse(any(u < x < u + w and v < y < v + d for u, v, w, d in inside), seed)
            for rect, foot in zip(villa_yard.slabs(garden), villa_yard.footing(villa_yard.slabs(garden), garden["rims"], 0.04)):
                x, y, w, d = rect
                for a, b in zip(foot, (x, y, x + w, y + d)):
                    self.assertLess(abs(a - b), 0.041)

    def test_hedges_stand_on_the_lawn_only(self):
        found = 0
        for seed in range(30):
            garden = yard.lay(house(seed), RECORDS)
            used = [*yard.taken(garden)]
            for x, y, w, d in garden["beds"]:
                found += 1
                self.assertFalse(any(x < u + p and u < x + w and y < v + q and v < y + d for u, v, p, q in used), seed)
        self.assertGreater(found, 20)

    def test_a_tight_plot_gets_what_fits(self):
        pools = 0
        for seed in range(20):
            for side, front in ((1.5, 3), (2.5, 7.5), (3, 9), (4, 11), (9, 14)):
                with self.subTest(seed=seed, side=side, front=front):
                    plan = house(seed)
                    plan = on(plan, around(plan, side, 3, front, 0.6))
                    garden = yard.lay(plan, RECORDS)
                    if garden:
                        self.assertEqual(yard.faults(plan, garden), [])
                        pools += bool(garden["pool"])
        self.assertGreater(pools, 30)

    def test_the_owner_switches_parts_off(self):
        self.assertIsNone(yard.lay(house(3, garden=False), RECORDS))
        dry = yard.lay(house(3, pool=False), RECORDS)
        self.assertIsNone(dry["pool"])
        self.assertEqual(dry["lamps"]["pool"], [])
        self.assertEqual(yard.faults(house(3), dry), [])
        for part, kind in (("dining", "garden_table"), ("loungers", "garden_lounger"), ("parasol", "garden_parasol"),
                           ("pots", "garden_planter"), ("oven", "garden_fire"), ("lights", "garden_bollard")):
            with self.subTest(part=part):
                self.assertTrue(any(kind in kinds(yard.lay(house(s), RECORDS)) for s in range(8)))
                self.assertFalse(any(kind in kinds(yard.lay(house(s, without=[part]), RECORDS)) for s in range(8)))
        dark = yard.lay(house(3, without=["lights"]), RECORDS)
        self.assertFalse(dark["glow"])
        self.assertEqual(dark["lamps"], {"pool": [], "trees": []})
        self.assertEqual(yard.lay(house(3, without=["flowers"]), RECORDS)["beds"], [])

    def test_the_lawn_is_wider_and_the_meadow_begins_behind_it(self):
        site, wide = (0, 0, 14, 9), villa_yard.MOWN
        self.assertGreater(len(meadow.lawn(site, wide=wide)), 1.5 * len(meadow.lawn(site)))
        self.assertGreaterEqual(min(meadow.away(site, x, y) for x, y, *_ in meadow.tall(site, wide=wide)), 2.3 + wide)
        self.assertGreater(min(meadow.away(site, x, y) for x, y, *_ in meadow.flowers(site, wide=wide)), 2.6 + wide)
        self.assertEqual(meadow.lawn(site, wide=0.0), meadow.lawn(site))
        ring = [(-8, -8), (22, -8), (22, 24), (-8, 24)]
        self.assertEqual(meadow.tall(site, 1.0, ring, wide), meadow.tall(site, 1.0, ring))


if __name__ == "__main__":
    unittest.main()
