"""Mountains and the sea far beyond the plot. All of them are invented. Never rendered."""

import copy
import json
import math
import unittest
from pathlib import Path

from planfilm.agents import contract
from planfilm.camera import edit
from planfilm.landscape import around, horizon, meadow, plot
from planfilm.shared import lang, orient

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
RING = [[-5.2, -6.4], [16.3, -4.9], [17.6, 16.2], [-4.1, 18.3]]
MOUNTAIN = {"kind": "mountain", "from": 320, "to": 40, "distance": 1500, "height": 480}
SEA = {"kind": "sea", "from": 120, "to": 220, "distance": 600, "drop": 50}


def with_(plan, *views, **more):
    return {**plan, "site": {**(plan.get("site") or {}), "plot": {"corners": copy.deepcopy(RING), **more}, "around": {"view": copy.deepcopy(list(views))}}}


def at(far, bearing, distance):
    a = math.radians(bearing)
    return far.x + distance * math.sin(a), far.y - distance * math.cos(a)


class Horizon(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def refused(self, *views):
        with self.assertRaises(ValueError) as caught:
            contract.validate(with_(self.plan, *views))
        # English Studio has a text of its own for every reason.
        self.assertNotRegex(lang.translate(str(caught.exception), "en"), "[çğışöüİ]")
        return str(caught.exception)

    def test_what_is_accepted_and_what_is_refused_with_its_reason(self):
        contract.validate(with_(self.plan, MOUNTAIN, SEA))
        contract.validate(with_(self.plan, {**SEA, "from": 90, "to": 90}))
        self.assertIn("1. manzaranın bilgileri", self.refused({**MOUNTAIN, "name": "x"}))
        self.assertIn("1. manzaranın bilgileri", self.refused({**MOUNTAIN, "kind": "volcano"}))
        self.assertIn("2. manzaranın yönü", self.refused(MOUNTAIN, {**SEA, "from": -5}))
        self.assertIn("yönü", self.refused({**SEA, "from": 90, "to": 92}))
        self.assertIn("uzaklığı 250", self.refused({**MOUNTAIN, "distance": 90}))
        self.assertIn("yüksekliği", self.refused({**MOUNTAIN, "distance": 300, "height": 900}))
        self.assertIn("alçaklığı", self.refused({**SEA, "drop": 0}))
        self.assertIn("değerleri sayı", self.refused({**SEA, "drop": "50"}))
        self.assertIn("aynı alçaklıkta", self.refused(SEA, {**SEA, "from": 250, "to": 300, "drop": 20}))
        self.assertIn("en çok 8", self.refused(*[SEA] * 9))
        with self.assertRaisesRegex(ValueError, "arsanın sınırı gerekir"):
            contract.validate({**self.plan, "site": {"around": {"view": [SEA]}}})

    def test_the_mountain_stands_where_the_plan_says(self):
        far = horizon.Far(with_(self.plan, MOUNTAIN))
        crests = [max(far(*at(far, b, d)) for d in range(900, 2600, 50)) for b in range(330, 391, 4)]
        self.assertGreater(max(crests), 0.75 * MOUNTAIN["height"])
        self.assertLess(max(crests), 1.25 * MOUNTAIN["height"])
        self.assertGreater(min(crests), 0.3 * MOUNTAIN["height"])
        self.assertEqual(max(far(*at(far, b, 1500)) for b in range(80, 280, 10)), 0)
        # The neighbourhood stays as it is.
        self.assertEqual(max(far(*at(far, b, 500)) for b in range(0, 360, 10)), 0)

    def test_the_sea_begins_where_the_plan_says_and_has_a_coast_on_both_sides(self):
        plan = with_(self.plan, SEA)
        far = horizon.Far(plan)
        for bearing in range(130, 215, 5):
            wet = [d for d in range(100, 3000, 10) if far(*at(far, bearing, d)) < -SEA["drop"]]
            self.assertAlmostEqual(wet[0], SEA["distance"], delta=0.2 * SEA["distance"])
            self.assertEqual(len(wet), len(range(wet[0], 3000, 10)))
        for bearing in (60, 280, 350):
            self.assertEqual(far(*at(far, bearing, 3000)), 0)
        (level, begin, end, near), = horizon.sea(plan)
        self.assertEqual(level, -50)
        # Wherever the ground lies below the water there is water.
        for bearing in range(0, 360, 2):
            for distance in range(100, 6000, 100):
                if far(*at(far, bearing, distance)) < level:
                    self.assertTrue(begin <= bearing <= end and distance >= near, (bearing, distance))

    def test_no_two_water_surfaces_cover_the_same_spot(self):
        def angles(*seas):
            return [(begin, end) for _, begin, end, _ in horizon.sea(with_(self.plan, *({**SEA, "from": a, "to": b} for a, b in seas)))]

        self.assertEqual(angles((90, 90)), [(66, 426)])
        self.assertEqual(angles((10, 350)), [(346, 706)])
        self.assertEqual(angles((100, 140), (120, 220)), [(76, 244)])
        self.assertEqual(angles((100, 140), (300, 340)), [(76, 164), (276, 364)])
        self.assertEqual(angles((20, 60), (320, 350)), [(296, 444)])
        self.assertEqual(angles((30, 60), (100, 200), (190, 40)), [(6, 366)])

    def test_the_plot_keeps_its_heights_and_the_land_is_smooth(self):
        plan = with_(self.plan, {**MOUNTAIN, "distance": 600, "height": 300}, {**SEA, "distance": 120, "drop": 60}, heights=[1.2, 1.4, -1.7, -1.5])
        near, ground = plot.rising({**plan, "site": {"plot": plan["site"]["plot"]}}), plot.rising(plan)
        for x, y in ((0, 0), (10, 8), (-4, 15), (14, -3)):
            self.assertAlmostEqual(ground(x, y), near(x, y))
        for bearing in range(0, 360, 5):
            far = horizon.Far(plan)
            line = [ground(*at(far, bearing, d)) for d in range(20, 900)]
            self.assertLess(max(abs(a - b) for a, b in zip(line, line[1:])), 2.5)

    def test_trees_stand_on_the_open_land_and_not_in_the_water(self):
        plan = with_(self.plan, MOUNTAIN, {**SEA, "distance": 250})
        plan["site"]["around"]["houses"] = [{"corners": [[90, 0], [110, 0], [110, 20], [90, 20]]}]
        ground, free = plot.rising(plan), around.free(plan)
        wild = horizon.trees(plan, ground)
        self.assertEqual(wild, horizon.trees(plan, ground))
        self.assertGreater(len(wild), 150)
        for x, y, *_ in wild:
            self.assertGreater(ground(x, y), -SEA["drop"])
            self.assertLess(plot.room(plot.corners(plan), x, y), -40)
            self.assertTrue(free(x, y, 1, 1))
        self.assertEqual(horizon.trees({**plan, "site": {"plot": plan["site"]["plot"]}}, ground), [])

    def test_bushes_grow_on_the_open_land_clear_of_the_plot_roads_houses_and_water(self):
        plan = with_(self.plan, MOUNTAIN, {**SEA, "distance": 250})
        plan["site"]["around"].update(houses=[{"corners": [[90, 0], [110, 0], [110, 20], [90, 20]]}], roads=[{"line": [[-60, 30], [80, 34]], "width": 6}])
        ground, free, ring = plot.rising(plan), around.free(plan), plot.corners(plan)
        bushes = horizon.scrub(plan, ground, 3)
        self.assertEqual(bushes, horizon.scrub(plan, ground, 3))
        self.assertGreater(len(bushes), 800)
        for x, y, _, scale, pick in bushes:
            self.assertGreater(ground(x, y), -SEA["drop"])
            self.assertLess(plot.room(ring, x, y), -14)
            self.assertTrue(free(x, y, 2, 1.5))
            self.assertTrue(0.05 < scale < 0.35 and pick in range(3))
        # In thickets: most have a neighbour much closer than bushes strewn evenly would.
        some = bushes[:400]
        near = sorted(min(math.dist(a[:2], b[:2]) for b in bushes if b is not a) for a in some)
        self.assertLess(near[len(near) // 2], 0.3 * math.sqrt(math.pi * horizon.SCRUB[1] ** 2 / len(bushes)))

    def test_the_meadow_thins_out_into_the_open_land(self):
        site, ring = (0, 0, 12, 8), [(-12, -14), (24, -14), (24, 22), (-12, 22)]
        tufts = meadow.loose(site, ring)
        self.assertEqual(tufts, meadow.loose(site, ring))
        far = [math.hypot(x - 6, y - 4) for x, y, *_ in tufts]
        area = lambda a, b: sum(a < r <= b for r in far) / (b * b - a * a)
        self.assertGreater(area(50, 70), 2 * area(90, 110))
        self.assertLessEqual(max(far), 12 + meadow.LOOSE)
        self.assertTrue(all(plot.room(ring, x, y) < 0 for x, y, *_ in tufts))
        self.assertLess(len(meadow.loose(site, ring, 0.3)), 0.4 * len(tufts))

    def test_the_view_turns_with_the_house(self):
        plan = with_(self.plan, MOUNTAIN, SEA)
        for quarter in range(4):
            frame = orient.Frame.of(plan, quarter)
            turned = frame.plan(plan)
            for before, after in zip(horizon.views(plan), horizon.views(turned)):
                self.assertAlmostEqual(horizon.width(before), horizon.width(after))
                a, b = horizon.middle(plan), horizon.middle(turned)
                edge = math.radians(before["from"])
                x, y = frame.point((a[0] + math.sin(edge), a[1] - math.cos(edge)))
                self.assertAlmostEqual(math.remainder(math.degrees(math.atan2(x - b[0], b[1] - y)) - after["from"], 360), 0, places=4)

    def test_the_film_keeps_its_views_and_other_films_show_the_plot_alone(self):
        plan = with_(self.plan, MOUNTAIN, SEA)
        self.assertTrue(around.given(plan))
        usual = edit.setups({**plan, "site": {"plot": plan["site"]["plot"]}})
        self.assertEqual([s.subject for s in edit.setups(plan)], [s.subject for s in usual])
        self.assertNotIn("around", plot.level(plan)["site"])
        self.assertEqual(horizon.views(self.plan), [])


if __name__ == "__main__":
    unittest.main()
