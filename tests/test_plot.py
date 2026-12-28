"""The plot: its outline, its wall and a garden that stays inside. Never rendered."""

import copy
import json
import math
import random
import unittest
from pathlib import Path

from test_yard import RECORDS, kinds, street

from planfilm.agents import brief, contract
from planfilm.building import laying
from planfilm.camera import edit
from planfilm.landscape import explore_site, meadow, plot, site_layout, yard
from planfilm.shared import orient

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
# An invented, crooked plot round the sample house.
RING = [[-5.2, -6.4], [16.3, -4.9], [17.6, 16.2], [-4.1, 18.3]]


def on(plan, corners, **more):
    return {**plan, "site": {**(plan.get("site") or {}), "plot": {"corners": corners, **more}}}


def around(plan, side, rear, front, skew=0.0):
    """A plot with this much ground beside, behind and before the house."""
    x0, y0, x1, y1 = site_layout.bounds(plan["floors"][:1])
    return [[x0 - side, y0 - rear - skew], [x1 + side + skew, y0 - rear], [x1 + side, y1 + front + skew], [x0 - side - skew, y1 + front]]


class Outline(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def refused(self, corners, **more):
        with self.assertRaises(ValueError) as caught:
            contract.validate(on(self.plan, corners, **more))
        return str(caught.exception)

    def test_a_sound_plot_is_accepted_in_both_directions(self):
        for ring in (RING, RING[::-1]):
            contract.validate(on(self.plan, ring))
            contract.validate(on(self.plan, ring, wall=0))
            self.assertEqual(plot.outside(on(self.plan, ring)), [])

    def test_a_plot_that_is_none_is_refused_with_its_reason(self):
        self.assertIn("köşesi olmalı", self.refused([[0, 0], [5, 5]]))
        self.assertIn("köşesi olmalı", self.refused([[0, 0], [5, "5"], [3, 3]]))
        self.assertIn("köşesi olmalı", self.refused([[0, 0], [5, float("nan")], [3, 3]]))
        self.assertIn("kesiyor", self.refused([RING[0], RING[2], RING[1], RING[3]]))
        self.assertIn("değiyor", self.refused([[0, 0], [10, 0], [10, 10], [5, 0], [0, 10]]))
        self.assertIn("en az 0,5 m", self.refused([*RING, [-4.1, 18.1]]))
        self.assertIn("sivri", self.refused([[0, 0], [60, 0], [60, 6]]))
        self.assertIn("m² olmalı", self.refused([[0, 0], [4, 0], [4, 4], [0, 4]]))
        self.assertIn("yüksek olmalı", self.refused(RING, wall=9))
        with self.assertRaises(ValueError):
            contract.validate({**self.plan, "site": {"plot": {"corners": RING, "address": "x"}}})

    def test_the_review_names_the_side_the_house_crosses(self):
        ring = copy.deepcopy(RING)
        ring[1][0] = ring[2][0] = 11.5
        plan = on(self.plan, ring)
        self.assertEqual(plot.outside(plan), [(2, 0.5)])
        self.assertIn("Ev arsanın 2. kenarını 0,50 m aşıyor.", contract.inspect(plan)["review"])
        dented = [*RING[:2], [17, 6], [10, 7], [17, 8], *RING[2:]]
        self.assertTrue(plot.outside(on(self.plan, dented)))

    def test_a_slot_right_through_the_house_is_noticed(self):
        slot = [*RING[:2], [17, 4], [-1, 4], [-1, 4.6], [17, 4.6], *RING[2:]]
        self.assertTrue(plot.outside(on(self.plan, slot)))

    def test_room_and_holds(self):
        square = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertAlmostEqual(plot.room(square, 3, 5), 3)
        self.assertAlmostEqual(plot.room(square, -3, 5), -3)
        self.assertTrue(plot.holds(square, plot.box(1, 1, 8, 8), 1.0))
        self.assertFalse(plot.holds(square, plot.box(1, 1, 8.1, 8), 1.0))
        dented = [(0, 0), (10, 0), (10, 10), (5, 3), (0, 10)]
        self.assertFalse(plot.holds(dented, plot.box(1, 2, 8, 2)))

    def test_the_plot_turns_with_the_house(self):
        for quarter in range(4):
            plan = on(self.plan, RING)
            frame = orient.Frame.of(plan, quarter)
            turned = frame.plan(plan)
            self.assertAlmostEqual(abs(plot.area(plot.corners(turned))), abs(plot.area(plot.corners(plan))))
            self.assertEqual(plot.outside(turned), [])
            back = frame.inverse().plan(turned)
            for a, b in zip(plot.corners(back), plot.corners(plan)):
                self.assertLess(math.dist(a, b), 1e-9)

    def test_studio_choices_keep_the_plot(self):
        plan = on(self.plan, RING, wall=1.0)
        for options in ({}, {"pool": False}, {"garden": False}, {"film": "tasev"}):
            made = brief.prepare(plan, "film", {"kind": "edit", **options})
            self.assertEqual(made["plan"]["site"]["plot"], plan["site"]["plot"])


class Wall(unittest.TestCase):
    def setUp(self):
        self.plan = on(json.loads(EXAMPLE.read_text(encoding="utf-8")), RING)

    def test_no_plot_no_wall(self):
        self.assertIsNone(plot.wall({**self.plan, "site": {}}))
        self.assertIsNone(plot.wall(on(self.plan, RING, wall=0)))

    def test_the_gate_is_where_the_walk_leaves(self):
        for ring in (RING, RING[::-1]):
            plan = on(self.plan, ring)
            garden = yard.lay(plan, RECORDS)
            spec = plot.wall({**plan, "yard": garden})
            x, y, w, d = garden["path"]
            side, u, v = spec["gate"]
            a, b = ring[side], ring[(side + 1) % 4]
            long = math.dist(a, b)
            xs = sorted(a[0] + (b[0] - a[0]) * t / long for t in (u, v))
            self.assertLess(xs[0], x)
            self.assertGreater(xs[1], x + w)
            # The walk ends as soon as it has passed the outline.
            self.assertLess(plot.room([tuple(p) for p in ring], x + w / 2, y + d), 0.01)
            self.assertGreater(plot.room([tuple(p) for p in ring], x + w / 2, y + d), -0.3)

    def test_wall_pieces_close_the_plot_except_at_the_gate(self):
        for ring in (RING, RING[::-1]):
            spec = plot.wall(on(self.plan, ring))
            pieces = plot.stretches(spec["ring"], spec["cuts"])
            self.assertEqual(len(pieces), 5)
            built = sum(abs(plot.area(list(q))) for q in pieces)
            whole = abs(plot.area(spec["ring"])) - abs(plot.area(plot.inset(spec["ring"], plot.THICK)))
            _, u, v = spec["gate"]
            self.assertAlmostEqual(built, whole - (v - u) * plot.THICK, places=6)
            for quad in pieces:
                for x, y in quad:
                    self.assertGreater(plot.room(spec["ring"], x, y), -1e-6)

    def test_both_faces_of_the_wall_are_open_at_the_gate(self):
        for ring in (RING, RING[::-1]):
            spec = plot.wall(on(self.plan, ring))
            faces = laying.faces(spec["ring"], [plot.inset(spec["ring"], plot.THICK)], plot.openings(spec["ring"], spec["cuts"]))
            self.assertEqual(len(faces), 8)
            self.assertEqual(sum(len(f.openings) for f in faces), 2)

    def test_a_corner_before_the_door_leaves_the_walk_open(self):
        garden = yard.lay(self.plan, RECORDS)
        x, _, w, _ = garden["path"]
        ring = [[-5, -6], [17, -6], [17, 14], [x + w / 2 + 0.2, 17], [-5, 14]]
        plan = on(self.plan, ring)
        plan["yard"] = yard.lay(plan, RECORDS)
        spec = plot.wall(plan)
        self.assertIsNone(spec["gate"])
        self.assertEqual({c[0] for c in spec["cuts"]}, {2, 3})
        for quad in plot.stretches(spec["ring"], spec["cuts"]):
            for px, _ in quad:
                self.assertFalse(x < px < x + w)

    def test_a_house_on_the_line_is_its_own_wall(self):
        ring = [[0, -6], [16, -6], [16, 16], [0, 16]]
        spec = plot.wall(on(self.plan, ring))
        cut = [c for c in spec["cuts"] if c[0] == 3]
        self.assertEqual(len(cut), 1)
        self.assertAlmostEqual(cut[0][2] - cut[0][1], 8.7, delta=0.4)


class Garden(unittest.TestCase):
    def test_without_a_plot_nothing_changes(self):
        for seed in range(12):
            plan = street(seed)
            self.assertEqual(plot.ground(plan), site_layout.bounds(plan["floors"]))
            self.assertEqual(plot.woods(plan), site_layout.planting(site_layout.bounds(plan["floors"])))
        site = (0, 0, 12, 8)
        self.assertEqual(meadow.tall(site), meadow.tall(site, 1.0, None))

    def test_a_roomy_plot_keeps_the_whole_garden(self):
        for seed in range(25):
            with self.subTest(seed=seed):
                plan = street(seed)
                free = yard.lay(plan, RECORDS)
                plan = on(plan, around(plan, 9, 9, 14, 0.6))
                garden = yard.lay(plan, RECORDS)
                self.assertEqual(yard.faults(plan, garden), [])
                self.assertEqual(garden["pool"], free["pool"])
                self.assertEqual(len(garden["items"]), len(free["items"]))

    def test_nothing_stands_on_the_wall_of_a_tight_plot(self):
        pools = 0
        for seed in range(25):
            for side, front in ((1.5, 3), (2.5, 7.5), (3, 9), (4, 11)):
                with self.subTest(seed=seed, side=side, front=front):
                    plan = street(seed)
                    plan = on(plan, around(plan, side, 3, front, 0.8))
                    garden = yard.lay(plan, RECORDS)
                    if garden is None:
                        continue
                    self.assertEqual(yard.faults(plan, garden), [])
                    if front == 3:
                        self.assertIsNone(garden["pool"])
                        self.assertNotIn("garden_float", kinds(garden))
                    pools += bool(garden["pool"])
        self.assertGreater(pools, 25)

    def test_a_fault_is_reported_when_the_garden_leaves_the_plot(self):
        plan = street(3)
        garden = yard.lay(plan, RECORDS)
        tight = on(plan, around(plan, 1.5, 3, 5))
        self.assertIn("plot", {kind for kind, _ in yard.faults(tight, garden)})

    def test_bushes_trees_and_grass_know_the_wall(self):
        for seed in range(8):
            plan = street(seed)
            plan = on(plan, around(plan, 2.6, 4, 11, 0.7))
            ring = plot.corners(plan)
            for x, y, radius, _ in yard.hedge(plan["floors"][0], random.Random(1), ring):
                self.assertGreater(plot.room(ring, x, y), plot.THICK + 0.6 * radius)
            trees = plot.woods(plan)
            self.assertGreater(len(trees), 60)
            self.assertTrue(all(plot.room(ring, t[0], t[1]) < -0.3 for t in trees))
            site = plot.ground(plan)
            self.assertTrue(all(plot.room(ring, *p[:2]) < 0 for p in meadow.tall(site, 0.3, ring)))
            grass = meadow.lawn(site, ring=ring)
            self.assertTrue(all(plot.room(ring, *p[:2]) > plot.THICK for p in grass))
            for x, y in [*ring, *((p[0], p[1]) for p in grass[::50])]:
                self.assertEqual(site_layout.rise(site, x, y), 0)

    def test_the_plain_pool_needs_room_too(self):
        found = 0
        for seed in range(12):
            plan = {**street(seed), "site": {"pool": True}}
            if not explore_site.pool_bounds(plan["floors"], (*yard.entrance(plan), 0), True):
                continue
            found += 1
            self.assertTrue(explore_site.wants_pool(on(plan, around(plan, 9, 9, 14))))
            self.assertFalse(explore_site.wants_pool(on(plan, around(plan, 2, 3, 3))))
        self.assertGreater(found, 3)

    def test_no_film_camera_hides_behind_the_wall(self):
        sample = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        sample["film"] = "tasev"
        for side, front, wall in ((2, 4, 1.2), (3, 8, 1.2), (4, 10, 2.2), (2, 4, 2.6)):
            with self.subTest(front=front):
                plan = on(sample, around(sample, side, 3, front, 0.6), wall=wall)
                plan["yard"] = yard.lay(plan, RECORDS)
                site, cuts = edit.Site(plan), edit.setups(plan)
                self.assertEqual(edit.problems(plan, cuts), [])
                for s in cuts:
                    if s.outside and s.subject != "plan":
                        for i in range(0, s.frames, 6):
                            self.assertTrue(site.wall_clear(edit.pose(s, i).eye), s.title)
        self.assertFalse(site.wall_clear((site.site[0], site.site[3] + 15, 0.6)))
        self.assertTrue(site.wall_clear((site.site[0], site.site[3] + 15, 3)))

    def test_cameras_know_the_level_ground(self):
        plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        site = edit.Site(on(plan, RING))
        self.assertEqual(site.site, site_layout.bounds(plan["floors"]))
        self.assertLess(site.ground[0], site.site[0])


if __name__ == "__main__":
    unittest.main()
