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


class RoadBends(unittest.TestCase):
    turn = {"line": [[-30, 40], [0, 40], [0, 70]], "width": 6, "pavement": 1.5}

    def test_retraced_segment_does_not_collapse_the_road(self):
        road = {"line": [[-50, 12], [10, 12], [9, 12], [9, 32]], "width": 5, "pavement": 1}
        plan = with_({}, (), [road], corners=[[-6, -6], [6, -6], [6, 6], [-6, 6]])
        around.check(plan)
        built, = around.roads(plan)
        for r in (built, road):
            for a, b in zip(around.edges(r, -2.5), around.edges(r, 2.5)):
                self.assertAlmostEqual(math.dist(a, b), 5)
        self.assertEqual(plan["site"]["around"]["roads"], [road])
        plan["site"]["around"]["roads"][0]["line"].pop(1)
        self.assertEqual(built, around.roads(plan)[0])
        self.assert_forward(built, 3.5)

    def test_an_out_and_back_keeps_the_whole_outward_leg(self):
        line = [[0, 40], [4, 43], [8, 46], [4, 43], [0, 40]]
        road, = around.roads(with_({}, (), [{"line": line}]))
        self.assertEqual(road["line"], around._dense(line[:3]))
        outward, = around.roads(with_({}, (), [{"line": line[:3]}]))
        edge = around.edges(road, 2.5)
        self.assertEqual(edge, around.edges(outward, 2.5))
        for (x, y), p in zip(road["line"], edge):
            self.assertAlmostEqual(math.dist(p, (x - 1.5, y + 2)), 0, places=12)

    def test_three_ends_meet_but_a_crossing_keeps_its_heights(self):
        roads = [{"line": [p, [0, 40]]} for p in ([-30, 40], [30, 40], [0, 70])]
        roads[1]["line"].reverse()
        ground = around.Ground(with_({}, (), roads), lambda x, y: (x + y) / 10)
        ends = [r["high"][i] for r, i in zip(ground.roads, (-1, 0, -1))]
        self.assertEqual(ends, [ends[0]] * 3)
        lifts = around.road_lifts(ground.roads)
        self.assertEqual([row[i] for row, i in zip(lifts, (-1, 0, -1))], [0.0] * 3)
        self.assertEqual(lifts[2][0], 0.008)
        crossing = [{"line": [[-20, 40], [20, 40]]}, {"line": [[0, 30], [0, 50]]}]

        def rise(x, y):
            return abs(x) / 10

        lanes = around.Ground(with_({}, (), crossing), rise).roads
        self.assertEqual(around.road_lifts(lanes), [[0.0] * 41, [0.004] * 21])
        for road, built in zip(crossing, lanes):
            self.assertEqual(built["high"], around.Ground(with_({}, (), [road]), rise).roads[0]["high"])

    def assert_forward(self, road, offset):
        line, edge = road["line"], around.edges(road, offset)
        for a, b, p, q in zip(line, line[1:], edge, edge[1:]):
            self.assertGreater((b[0] - a[0]) * (q[0] - p[0]) + (b[1] - a[1]) * (q[1] - p[1]), 0)
        segments = list(zip(edge, edge[1:]))
        self.assertFalse(any(plot._cross(*a, *b) for i, a in enumerate(segments) for b in segments[i + 2:]))

    def test_a_gentle_bend_turns_over_many_metres(self):
        road = {"line": [[-50, 40], [0, 40], [50, 44]]}
        plan = with_({}, (), [road])
        before = copy.deepcopy(plan)
        line = around.roads(plan)[0]["line"]
        self.assertEqual(plan, before)
        self.assertEqual((line[0], line[-1]), ((-50, 40), (50, 44)))
        directions = [math.atan2(y - v, x - u) for (u, v), (x, y) in zip(line, line[1:])]
        self.assertLess(max(abs(a - b) for a, b in zip(directions, directions[1:])), math.radians(0.25))
        self.assertGreater(around._off(-10, 40, line), 0.05)
        self.assertGreater(around._off(10, 40.8, line), 0.05)
        self.assertLessEqual(max(math.dist(a, b) for a, b in zip(line, line[1:])), 1.000001)

    def test_right_angle_keeps_both_edges_in_order_and_within_budget(self):
        for points in (self.turn["line"], self.turn["line"][::-1]):
            road = around.roads(with_({}, (), [{**self.turn, "line": points}]))[0]
            line = road["line"]
            self.assertGreater(around._off(0, 40, line), 1)
            self.assertLessEqual(max(around._off(*p, points) for p in line), 3)
            self.assertLessEqual(around._off(0, 40, line), 3.000001)
            for offset in (-4.5, -3, 3, 4.5):
                self.assert_forward(road, offset)

    def test_short_legs_leave_the_corner_without_reversing_the_inner_edge(self):
        points = [[-3, 40], [0, 40], [0, 43]]
        road = around.roads(with_({}, (), [{**self.turn, "line": points}]))[0]
        self.assertIn((0, 40), road["line"])
        self.assert_forward(road, 4.5)

    def test_bed_and_planting_follow_the_pavement(self):
        plan = with_({}, (), [self.turn])
        ground = around.Ground(plan, lambda x, y: 0.1 * x)
        free = around.free(plan)
        self.assertEqual(ground.roads[0]["line"], around.roads(plan)[0]["line"])
        # One spot gained by the curve, one left behind.
        self.assertFalse(free(-5, 45))
        self.assertTrue(free(0, 36))
        self.assertAlmostEqual(ground.bed(-5, 45), ground(-5, 45) - 0.06)
        self.assertEqual(ground.bed(0, 36), ground(0, 36))
        self.assertAlmostEqual(ground(-5, 45), ground(0, 40), delta=0.02)

    def test_plot_and_neighbour_force_a_tighter_curve_or_a_corner(self):
        open_line = around.roads(with_({}, (), [self.turn]))[0]["line"]
        for gap in (5, 4.5):
            ring = [list(p) for p in plot.box(-gap - 10, 40 + gap, 10, 10)]
            for house in (False, True):
                plan = with_({}, [{"corners": ring}] if house else [], [self.turn])
                if not house:
                    plan["site"]["plot"]["corners"] = ring
                around.check(plan)
                road = around.roads(plan)[0]
                line = road["line"]
                self.assertLess(around._off(0, 40, line), around._off(0, 40, open_line))
                self.assertGreaterEqual(min(around._off(*p, line) for p in ring), 4.5)
                self.assertTrue(all(plot.room(ring, *p) <= 0 for p in around.edges(road, 4.5)))
                self.assert_forward(road, 4.5)
                if gap == 5:
                    self.assertNotIn((0, 40), line)
                else:
                    self.assertIn((0, 40), line)

    def test_branch_follows_the_passing_road_only_at_the_join(self):
        main = {"line": [[-15.2, 22.6], [31.9, 22.6], [77.9, 18.6]]}
        branch = {"line": [[26.9, 22.6], [25.9, -2], [29.9, -36]], "width": 4}
        straight = {"line": [[26.9, 45], [26.9, 22.7]]}
        plan = with_({}, (), [branch, main, straight])
        plan["site"]["plot"]["corners"] = [[-4.6, -6], [17.4, -5], [17.9, 19.5], [-5.2, 18.6]]
        side, through, other = [r["line"] for r in around.roads(plan)]
        self.assertGreater(math.dist(side[0], branch["line"][0]), 0.1)
        self.assertAlmostEqual(around._off(*side[0], through), 0)
        self.assertEqual(side[-1], (29.9, -36))
        self.assertEqual(other, around._dense(straight["line"]))
        ground = around.Ground(plan, lambda x, y: y / 5)
        self.assertAlmostEqual(ground.roads[0]["high"][0], ground(*side[0]))
        short = {"line": [[26.9, 45], [26.9, 22.6]]}
        through, side = [r["line"] for r in around.roads(with_({}, (), [main, short]))]
        self.assertEqual(side[0], (26.9, 45))
        self.assertAlmostEqual(around._off(*side[-1], through), 0)
        self.assertEqual(side, around._dense([side[0], side[-1]]))

    def test_blocked_join_does_not_stop_an_independent_bend(self):
        main = {"line": [[-15.2, 22.6], [31.9, 22.6], [77.9, 18.6]]}
        short = {"line": [[26.9, 22.6], [26.9, 22.25]]}
        plan = with_({}, (), [main, short, self.turn])
        through, side, other = [r["line"] for r in around.roads(plan)]
        self.assertEqual(side[0], (26.9, 22.6))
        self.assertAlmostEqual(around._off(*side[0], through), 0)
        self.assertNotIn((0, 40), other)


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

    def test_attached_houses_have_openings_only_on_free_walls(self):
        row = [{"corners": [list(p) for p in plot.box(x, 30, 5, 8)]} for x in (10, 15, 20)]
        row[1]["corners"].reverse()
        row[1]["roof"], row[2]["roof"] = "gable", "flat"
        plan = with_(self.plan, row, ())
        around.check(plan)
        for house, covered in zip(around.houses(plan), ({1}, {1, 3}, {3})):
            holes = around.openings(house, [])
            self.assertFalse(any(h[0] in covered for h in holes))
            self.assertEqual(sum(h[5] == "door" for h in holes), 1)
            roof = around.roof(house)
            self.assertTrue(roof.ok, roof.reason)
            self.assertEqual(roof.kind, house["roof"])
            for x, y, _ in roof.vertices:
                self.assertGreaterEqual(plot.room(house["corners"], x, y), -1e-6)

    def test_a_partial_shared_wall_keeps_the_exposed_windows(self):
        row = [{"corners": [list(p) for p in plot.box(x, 30, 5, depth)]} for x, depth in ((10, 8), (15, 4))]
        first, _ = around.houses(with_(self.plan, row, ()))
        windows = [h for h in around.openings(first, []) if h[0] == 1]
        self.assertTrue(windows)
        self.assertTrue(all(h[1] >= 4 for h in windows))
        row[1]["corners"] = [list(p) for p in plot.box(15.1, 30, 5, 8)]
        first, _ = around.houses(with_(self.plan, row, ()))
        alone, = around.houses(with_(self.plan, row[:1], ()))
        self.assertEqual(around.openings(first, []), around.openings(alone, []))
        self.assertEqual(around.roof(first).vertices, around.roof(alone).vertices)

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
