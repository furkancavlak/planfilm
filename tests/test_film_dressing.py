"""What the finished film adds round a sofa, on the walls and on the ground outside."""

import copy
import json
import types
import unittest
from pathlib import Path

import scene_stubs

from planfilm import film_style
from planfilm.agents import contract as agents
from planfilm.furniture import decor, styling
from planfilm.landscape import meadow, site_layout, yard

AVLU = json.loads((Path(__file__).parents[1] / "examples" / "avlu.json").read_text(encoding="utf-8"))


def room(rotation=0, sofa=(3.0, 1.2, 1.9, 0.86), table=(3.5, 2.5, 0.9, 0.5), extra=()):
    """One 8 x 6 m living room with a door on its left wall."""
    return {
        "name": "Zemin", "height": 2.8,
        "walls": [[0, 0, 8, 0, 0.2], [8, 0, 8, 6, 0.2], [8, 6, 0, 6, 0.2], [0, 6, 0, 0, 0.2]],
        "openings": [{"kind": "door", "wall": 3, "offset": 1.0, "width": 0.9, "height": 2.1}],
        "rooms": [{"name": "Salon", "kind": "living", "rect": [0, 0, 8, 6]}],
        "items": [
            {"kind": "sofa", "rect": list(sofa), "rotation": rotation},
            {"kind": "coffee", "rect": list(table), "rotation": 0},
            *extra,
        ],
    }


class SeatingGroup(unittest.TestCase):
    def test_a_bare_group_gets_a_rug_and_one_armchair(self):
        level = room()
        before = copy.deepcopy(level)
        full = styling.fill(level)
        self.assertEqual(level, before)
        self.assertEqual(full["items"][:2], level["items"])
        self.assertEqual([i["kind"] for i in full["items"][2:]], ["chair", "rug"])
        chair, rug = full["items"][2:]
        self.assertTrue(styling.inside(chair["rect"], [0, 0, 8, 6], 0.3))
        self.assertFalse(any(styling.overlap(chair["rect"], i["rect"], 0.1) for i in level["items"]))
        self.assertTrue(styling.overlap(rug["rect"], level["items"][0]["rect"]))
        self.assertTrue(styling.inside(level["items"][1]["rect"], rug["rect"], 0.0))
        self.assertEqual(styling.fill(full), full)

    def test_the_owner_s_rug_and_armchair_stay(self):
        chair = {"kind": "chair", "rect": [5.2, 2.3, 0.8, 0.8], "rotation": 90}
        rug = {"kind": "rug", "rect": [1.8, 1.4, 4.8, 3.0], "rotation": 0}
        level = room(extra=(chair, rug))
        self.assertIs(styling.fill(level), level)

    def test_a_full_room_stays_as_it_is(self):
        posts = [{"kind": "cabinet", "rect": r, "rotation": 0} for r in ([1.7, 2.2, 1.6, 1.0], [4.6, 2.2, 1.6, 1.0])]
        self.assertNotIn("chair", [i["kind"] for i in styling.fill(room(extra=posts))["items"]])

    def test_every_direction(self):
        for turn, sofa, table in (
            (180, (3, 4.0, 1.9, 0.86), (3.5, 2.9, 0.9, 0.5)),
            (90, (5, 2, 0.86, 1.9), (3.9, 2.5, 0.5, 0.9)),
            (270, (1.6, 2, 0.86, 1.9), (3.1, 2.5, 0.5, 0.9)),
        ):
            with self.subTest(turn=turn):
                level = room(turn, sofa, table)
                full = styling.fill(level)
                self.assertEqual([i["kind"] for i in full["items"][2:]], ["chair", "rug"])
                self.assertTrue(styling.overlap(full["items"][3]["rect"], list(sofa)))

    def test_film_plans_stay_valid_and_the_plan_itself_is_not_touched(self):
        plan = copy.deepcopy(AVLU)
        dressed = film_style.dress(plan)
        self.assertEqual(plan, AVLU)
        agents.validate(dressed)
        self.assertEqual(film_style.dress(dressed), dressed)


class Dressing(unittest.TestCase):
    def test_lamp_and_side_table_stand_free(self):
        level = styling.fill(room())
        extra = [p for p in decor.dress(level, True) if p["kind"] in ("lamp", "side")]
        self.assertEqual({p["kind"] for p in extra}, {"lamp", "side"})
        for piece in extra:
            self.assertTrue(styling.inside(piece["rect"], [0, 0, 8, 6], 0.0))
            for item in level["items"]:
                if item["kind"] != "rug":
                    self.assertFalse(styling.overlap(piece["rect"], item["rect"]))
        self.assertFalse({p["kind"] for p in decor.dress(level)} & {"lamp", "side"})

    def test_a_long_wall_carries_a_pair(self):
        art = [p for p in decor.dress(room()) if p["kind"] == "art"]
        self.assertEqual(art[0]["h"], art[1]["h"])
        self.assertGreater(art[0]["h"], max(art[0]["rect"][2:]))
        self.assertFalse(styling.overlap(art[0]["rect"], art[1]["rect"]))


    def test_a_kitchen_picture_never_hangs_over_the_units(self):
        level = room()
        level["rooms"][0]["kind"] = "kitchen"
        level["items"] = [{"kind": "counter", "rect": [2.0, 0.12, 2.4, 0.6], "rotation": 0}]
        art = [p for p in decor.dress(level) if p["kind"] == "art"]
        self.assertTrue(art)
        self.assertFalse(any(p["rect"][1] < 0.3 for p in art))


class Shrubs(unittest.TestCase):
    def test_no_leaf_or_twig_reaches_into_a_room(self):
        scene_stubs.isolate(self, "furniture.blend", "lighting.blend", "materials.blend", "building.blend")
        estate = scene_stubs.load("landscape.blend_estate")
        planting = estate.Planting(None, 1.0, [[0, 0, 5, 4]])
        spot = lambda x, y: types.SimpleNamespace(x=x, y=-y)  # noqa: E731
        self.assertTrue(planting.indoors(spot(2, 4.5), spot(2, 4.05)))
        self.assertFalse(planting.indoors(spot(2, 4.5), spot(6, 2)))


class Meadow(unittest.TestCase):
    def test_lawn_and_long_grass_keep_to_their_ground(self):
        site = site_layout.bounds(AVLU["floors"])
        house = [site[0], site[1], site[2] - site[0], site[3] - site[1]]
        lawn = meadow.lawn(site, lambda x, y, r: not styling.overlap([x - r, y - r, 2 * r, 2 * r], house))
        self.assertGreater(len(lawn), 500)
        self.assertFalse(any(styling.inside([x, y, 0, 0], house, 0) for x, y, *_ in lawn))
        tall = meadow.tall(site)
        self.assertGreater(len(tall), 3000)
        self.assertGreaterEqual(min(meadow.away(site, x, y) for x, y, *_ in tall), 2.3)
        self.assertEqual(meadow.tall(site), tall)
        self.assertLess(len(meadow.tall(site, 0.4)), len(tall) * 0.5)

    def test_grass_reaches_the_edge_of_a_path_and_no_further(self):
        site = site_layout.bounds(AVLU["floors"])
        for left in (3.0, 3.07, 3.14, 3.21, 3.28, 3.35, 3.42):
            path = [left, 8.5, 1.2, 9]
            lawn = meadow.lawn(site, lambda x, y, r: not styling.overlap([x - r, y - r, 2 * r, 2 * r], path))
            beside = [(left - x, scale, pick) for x, y, _, scale, pick in lawn if 9 < y < 17 and x < left]
            self.assertGreaterEqual(min(d for d, *_ in beside), meadow.EDGE)
            half = [0.25 if pick < meadow.KINDS else 0.125 * min(1, scale) for _, scale, pick in beside]
            self.assertLess(min(d - h for (d, *_), h in zip(beside, half)), 0.13)

    def test_the_soil_of_a_bed_ends_under_its_plants(self):
        self.assertEqual(yard.soil([1, 2, 3, 0.8]), [1.11, 2.11, 2.78, 0.58])
        self.assertEqual(yard.soil([0, 0, 0.2, 2]), [0.05, 0.05, 0.1, 1.9])

    def test_ground_is_never_below_the_lawn(self):
        site = site_layout.bounds(AVLU["floors"])
        for x, y, *_ in meadow.tall(site)[:800]:
            self.assertGreaterEqual(meadow.ground(lambda u, v: site_layout.rise(site, u, v), x, y, -0.43), -0.43)


if __name__ == "__main__":
    unittest.main()
