"""Neighbouring houses and roads round the plot. All of them are invented. Never rendered."""

import copy
import json
import math
import unittest
from pathlib import Path

from planfilm.agents import brief, contract
from planfilm.camera import edit
from planfilm.landscape import around, meadow, plot
from planfilm.shared import lang, orient

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
RING = [[-5.2, -6.4], [16.3, -4.9], [17.6, 16.2], [-4.1, 18.3]]
SLOPE = [1.2, 1.4, -1.7, -1.5]
HOUSE = {"corners": [[-18, 2], [-8, 2], [-8, 11], [-18, 11]], "storeys": 2, "roof": "hip"}
BENT = {"corners": [[0, 28], [12, 28], [12, 38], [6, 38], [6, 34], [0, 34]], "storeys": 3, "roof": "gable", "wall": "E9dcc2"}
ROAD = {"line": [[-50, 24], [0, 22], [60, 21]], "width": 4.5}


def with_(plan, houses=(HOUSE, BENT), roads=(ROAD,), **more):
    site = {"plot": {"corners": copy.deepcopy(RING), **more}, "around": copy.deepcopy({"houses": list(houses), "roads": list(roads)})}
    return {**plan, "site": {**(plan.get("site") or {}), **site}}


class Around(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def refused(self, houses=(), roads=()):
        with self.assertRaises(ValueError) as caught:
            contract.validate(with_(self.plan, houses, roads))
        # English Studio has a text of its own for every reason.
        self.assertNotRegex(lang.translate(str(caught.exception), "en"), "[çğışöüİ]")
        return str(caught.exception)

    def test_what_is_accepted_and_what_is_refused_with_its_reason(self):
        contract.validate(with_(self.plan))
        contract.validate(with_(self.plan, ({"corners": HOUSE["corners"][::-1]},), ()))
        self.assertIn("1. komşu evin 3–40 köşesi", self.refused([{"corners": [[-18, 2], [-8, 2]]}]))
        self.assertIn("2. komşu evin kat sayısı", self.refused([HOUSE, {**BENT, "storeys": 2.5}]))
        self.assertIn("çatısı", self.refused([{**HOUSE, "roof": "dome"}]))
        self.assertIn("duvar rengi", self.refused([{**HOUSE, "wall": "white"}]))
        self.assertIn("bilgileri yalnız", self.refused([{**HOUSE, "owner": "x"}]))
        self.assertIn("tabanı bir ev tabanı değil", self.refused([{"corners": [[-18, 2], [-8, 11], [-8, 2], [-18, 11]]}]))
        self.assertIn("arsanın içine giriyor", self.refused([{"corners": [[-9, 2], [-3, 2], [-3, 9], [-9, 9]]}]))
        self.assertIn("arsanın içine giriyor", self.refused([{"corners": [[-8, -9], [20, -9], [20, 21], [-8, 21]]}]))
        self.assertIn("120 metreden fazla", self.refused([{"corners": [[-318, 2], [-308, 2], [-308, 11]]}]))
        self.assertIn("1. yolun genişliği", self.refused(roads=[{**ROAD, "width": 1}]))
        self.assertIn("1. yolun kaldırımı", self.refused(roads=[{**ROAD, "pavement": 9}]))
        self.assertIn("1. yolun kenarı arsanın içine", self.refused(roads=[{"line": [[-50, 17], [60, 17]]}]))
        self.assertIn("1. yolun çizgisi", self.refused(roads=[{"line": [[1, 30]]}]))
        alone = {**self.plan, "site": {"around": {"houses": [HOUSE]}}}
        with self.assertRaisesRegex(ValueError, "arsanın sınırı gerekir"):
            contract.validate(alone)

    def test_the_garden_choices_of_a_brief_keep_the_neighbours(self):
        plan = with_(self.plan)
        self.assertEqual(brief._site(plan, {"pool": False}, False)["around"], plan["site"]["around"])

    def test_neighbours_turn_with_the_house(self):
        plan = with_(self.plan)
        for quarter in range(4):
            turned = orient.Frame.of(plan, quarter).plan(plan)
            for a, b in zip(around.houses(plan), around.houses(turned)):
                self.assertAlmostEqual(abs(plot.area(a["corners"])), abs(plot.area(b["corners"])))
                before, after = plot.corners(plan)[0], plot.corners(turned)[0]
                self.assertAlmostEqual(math.dist(a["corners"][0], before), math.dist(b["corners"][0], after))
            for a, b in zip(around.roads(plan), around.roads(turned)):
                self.assertAlmostEqual(math.dist(a["line"][0], plot.corners(plan)[0]), math.dist(b["line"][0], plot.corners(turned)[0]))

    def test_roads_are_flat_across_and_houses_stand_level(self):
        for more in ({}, {"heights": SLOPE}):
            plan = with_(self.plan, **more)
            ground = plot.rising(plan)
            road = ground.roads[0]
            for x, y in road["line"][5:-5:7]:
                self.assertAlmostEqual(ground(x, y + 1.8), ground(x, y - 1.8), delta=0.12)
                self.assertLess(ground.bed(x, y), ground(x, y) - 0.05)
            for a, b in zip(road["high"], road["high"][1:]):
                self.assertLess(abs(a - b), 0.4)
            for house in ground.houses:
                for x, y in house["corners"]:
                    self.assertAlmostEqual(ground(x, y), house["base"], delta=0.7)
            # Far from everything the land is as it was.
            bare = plot.rising({**plan, "site": {"plot": plan["site"]["plot"]}})
            self.assertEqual(ground(85, -50), bare(85, -50))
            # Between the neighbours it has only the slope of the plot, no invented bumps.
            land = plot.land(plan)
            self.assertAlmostEqual(ground(-12, -9), land(-12, -9) if land else 0.0)

    def test_trees_and_grass_keep_clear(self):
        plan = with_(self.plan)
        free, ring = around.free(plan), plot.corners(plan)
        self.assertFalse(free(-12, 6))
        self.assertFalse(free(0, 22.5))
        self.assertFalse(free(-7.5, 6, 1.0))
        self.assertTrue(free(-7.5, 6, 0.2))
        before = plot.woods({**plan, "site": {"plot": plan["site"]["plot"]}})
        trees = plot.woods(plan)
        self.assertLess(len(trees), len(before))
        self.assertGreater(len(trees), 60)
        for x, y, *_ in trees:
            self.assertTrue(free(x, y, 0.4, 0.4))
        self.assertTrue(any(not free(s[0], s[1]) for s in meadow.tall(plot.ground(plan), 1.0, ring)))

    def test_openings_lie_in_their_wall_and_never_overlap(self):
        plan = with_(self.plan)
        for house in around.houses(plan):
            sides, found = plot._sides(house["corners"]), around.openings(house, around.roads(plan))
            self.assertEqual(found, around.openings(house, around.roads(plan)))
            self.assertEqual(sum(o[5] == "door" for o in found), 1)
            for side, u, v, low, top, _ in found:
                self.assertGreater(u, 0.1)
                self.assertLess(v, math.dist(*sides[side]) - 0.1)
                self.assertLess(top, around.tall(house))
                for other in found:
                    if other[:5] != (side, u, v, low, top) and other[0] == side:
                        self.assertTrue(other[2] < u or v < other[1] or other[4] <= low or top <= other[3])
        # The door looks at the road.
        self.assertEqual(around.front(around.houses(plan)[1], around.roads(plan)), 0)

    def test_no_camera_stands_in_a_neighbour_or_behind_one(self):
        plan = with_(self.plan)
        hidden = around.hides(plot.rising(plan))
        self.assertTrue(hidden((-12, 6, 2.0)))
        self.assertFalse(hidden((-12, 6, 30.0)))
        self.assertTrue(hidden((-24, 6, 2.0), (6, 5, 1.5)))
        self.assertFalse(hidden((-24, 6, 30.0), (6, 5, 1.5)))
        self.assertFalse(hidden((5, 15, 2.0), (6, 5, 1.5)))
        self.assertFalse(around.hides(lambda x, y: 0.0)((-12, 6, 2.0)))

    def test_a_film_between_close_neighbours_keeps_its_views(self):
        def box(x, y, w, d):
            return {"corners": [[x, y], [x + w, y], [x + w, y + d], [x, y + d]], "storeys": 3}

        close = [box(-16, -6, 10, 11), box(-15.5, 7, 10, 10), box(19, -6, 10, 10), box(19, 6, 10, 10), box(0, -17, 12, 10), box(0, 26, 12, 9)]
        site = edit.Site(with_(self.plan, close))
        shots = edit.setups(with_(self.plan, close))
        usual = edit.setups(with_(self.plan, (), ()))
        self.assertEqual([s.subject for s in shots if s.outside], [s.subject for s in usual if s.outside])
        for s in shots:
            if s.outside and s.subject != "plan":
                self.assertFalse(site.hidden(s.eye0) or site.hidden(s.eye1), s.title)

    def test_a_plan_without_surroundings_is_untouched(self):
        plan = {**self.plan, "site": {"plot": {"corners": RING}}}
        self.assertFalse(around.given(plan))
        self.assertFalse(hasattr(plot.rising(plan), "roads"))
        self.assertEqual(around.reach(plan), 0.0)
        # The other films show the plot alone.
        self.assertEqual(plot.level(with_(self.plan, heights=SLOPE))["site"], {**(self.plan.get("site") or {}), **plan["site"]})


if __name__ == "__main__":
    unittest.main()
