"""Bricks, stands and arcs of the staged build: places and times only, no Blender needed."""

import json
import math
import random
import unittest
from pathlib import Path

from planfilm.building import flight

ROOT = Path(__file__).resolve().parents[1]
AVLU = json.loads((ROOT / "examples/avlu.json").read_text(encoding="utf-8"))
WINDOW = dict(wall=0, kind="window", offset=2.0, width=1.6, sill=0.86, height=1.38)
DOOR = dict(wall=0, kind="door", offset=4.6, width=0.9)
ROOM = dict(
    height=3.0,
    walls=[[0, 0, 6, 0, 0.2], [6, 0, 6, 4, 0.2], [6, 4, 0, 4, 0.2], [0, 4, 0, 0, 0.2], [3, 0, 3, 4, 0.1]],
    openings=[WINDOW, DOOR],
)


def spans(pieces, wall):
    """[(from, to, bottom, top)] along one straight wall of ROOM that runs along x."""
    y = -wall[1]
    return [
        (p.x - p.width / 2, p.x + p.width / 2, p.z - p.height / 2, p.z + p.height / 2)
        for p in pieces if abs(p.y - y) < 1e-6 and abs(math.sin(p.angle)) < 1e-6
    ]


class BrickTest(unittest.TestCase):
    def setUp(self):
        self.pieces = flight.bricks(ROOM, 0.2, 0.1)

    def test_a_wall_is_closed_but_for_its_openings(self):
        wall = spans(self.pieces, ROOM["walls"][0])
        area = sum((b - a) * (d - c) for a, b, c, d in wall)
        head = 0.86 + 1.38
        whole = 6.0 * 3.0 - 1.6 * 1.38 - 0.9 * 2.18
        self.assertAlmostEqual(area, whole, delta=0.02 * whole)
        for a, b, c, d in wall:
            for left, right, low, high in ((1.2, 2.8, 0.86, head), (4.15, 5.05, 0.0, 2.18)):
                self.assertFalse(min(b, right) - max(a, left) > 1e-6 and min(d, high) - max(c, low) > 1e-6, (a, b, c, d))
            self.assertLessEqual(d, 3.0 + 1e-6)

    def test_no_two_bricks_of_a_wall_share_a_place(self):
        wall = sorted(spans(self.pieces, ROOM["walls"][0]))
        for n, (a, b, c, d) in enumerate(wall):
            for e, f, g, h in wall[n + 1:]:
                if e >= b - 1e-6:
                    break
                self.assertFalse(min(d, h) - max(c, g) > 1e-6 and min(b, f) - max(a, e) > 1e-6)

    def test_the_courses_take_turns_at_a_corner(self):
        ends = {}
        for p in self.pieces:
            if abs(p.y) < 1e-6 and abs(math.sin(p.angle)) < 1e-6 and not p.lintel:
                ends[p.row] = max(ends.get(p.row, 0), p.x + p.width / 2)
        self.assertEqual({round(v, 3) for v in ends.values()}, {5.9, 6.1})
        self.assertNotAlmostEqual(ends[3], ends[4])

    def test_a_lintel_lies_on_the_wall_over_every_opening(self):
        lintels = [p for p in self.pieces if p.lintel]
        self.assertEqual(len(lintels), 2)
        for p, o in zip(sorted(lintels, key=lambda p: p.x), (WINDOW, DOOR)):
            self.assertGreater(p.width, o["width"] + 0.3)
            self.assertAlmostEqual(p.z - p.height / 2, o.get("sill", 0) + o.get("height", 2.18))
            self.assertAlmostEqual((p.z + p.height / 2) * 10, round((p.z + p.height / 2) * 10))

    def test_a_parapet_stays_low(self):
        low = flight.bricks(dict(ROOM, parapets=[4]), 0.2, 0.1)
        self.assertLessEqual(max(p.z + p.height / 2 for p in low if abs(p.x - 3) < 1e-6 and abs(math.cos(p.angle)) < 1e-6), 0.941)

    def test_the_example_house_is_built_of_whole_walls(self):
        for level in AVLU["floors"]:
            pieces = flight.bricks(level, 0.2, 0.1)
            self.assertGreater(len(pieces), 1000)
            self.assertTrue(all(p.width > 0 and p.height > 0 for p in pieces))


class OrderTest(unittest.TestCase):
    def test_every_brick_rests_in_time_on_the_one_below(self):
        pieces = flight.bricks(ROOM, 0.2, 0.1)
        landed = flight.landings(pieces, (0, -4, 6, 0), 50, 110)
        self.assertTrue(all(50 <= t <= 110 for t in landed))
        columns = {}
        for p, t in zip(pieces, landed):
            columns.setdefault((round(p.angle, 2), round(p.x), round(p.y)), []).append((p.row, t))
        for column in columns.values():
            for row, t in column:
                for other, u in column:
                    if other >= row + 3:
                        self.assertGreater(u, t)

    def test_the_rear_grows_ahead_of_the_front(self):
        box = (0, -4, 6, 0)
        self.assertLess(flight.ahead(3, 0, box), flight.ahead(3, -4, box))
        self.assertAlmostEqual(flight.ahead(0, 0, box), 0)
        self.assertAlmostEqual(flight.ahead(6, -4, box), 1)


class StandTest(unittest.TestCase):
    def test_stands_keep_clear_of_the_house_and_of_the_boundary(self):
        box = (0, -8, 12, 0)
        places = flight.stands(box)
        self.assertGreaterEqual(len(places), 8)
        for x, y, _ in places:
            self.assertTrue(x < -flight.SPARE or x > 12 + flight.SPARE or y < -8 - flight.SPARE or y > flight.SPARE)
        self.assertEqual(flight.stands(box, lambda x, y: False), [])
        self.assertTrue(all(x > 0 for x, _, _ in flight.stands(box, lambda x, y: x > 0)))

    def test_a_piece_comes_from_one_of_the_two_nearest_stands(self):
        places, pick = flight.stands((0, -8, 12, 0)), random.Random(1)
        for _ in range(200):
            x, y = pick.uniform(0, 12), pick.uniform(-8, 0)
            k = flight.source(places, x, y, pick)
            nearer = sum(math.dist(p[:2], (x, y)) < math.dist(places[k][:2], (x, y)) - 1e-9 for p in places)
            self.assertLess(nearer, 2)

    def test_a_flight_clears_the_wall(self):
        for far in (1.5, 4.0, 9.0):
            start, end = (0, 0, -0.3), (far, 0, 2.0)
            up = flight.lift(start, end, 3.0)
            # The highest point of the arc blend_laying draws.
            high = max(
                start[2] + (end[2] - start[2]) * (1 - (1 - e) ** 3 - 3 * (1 - e) ** 2 * e)
                + 3 * (1 - e) ** 2 * e * up + 3 * (1 - e) * e * e * 0.7
                for e in (n / 50 for n in range(51))
            )
            self.assertGreater(high, 2.0)


if __name__ == "__main__":
    unittest.main()
