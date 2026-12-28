"""Floor connectivity as furniture is added, moved and removed."""

import random
import unittest

from planfilm.furniture.placement import EASY, WALK, Floor


def reference(cells):
    """Flood the remaining coordinates directly, without a precomputed graph."""
    parts = set()
    while cells:
        queue = [cells.pop()]
        for x, y in queue:
            for step in (-1, 1):
                for cell in ((x + step, y), (x, y + step)):
                    if cell in cells:
                        cells.remove(cell)
                        queue.append(cell)
        parts.add(frozenset(queue))
    return parts


def hall():
    return {
        "rooms": [{"kind": "hall", "rect": [0, 0, 4, 2]}],
        "walls": [[0, 0, 0, 2, 0.2], [4, 0, 4, 2, 0.2]],
        "openings": [dict(kind="door", wall=i, offset=1, width=0.9) for i in (0, 1)],
    }


class FloorPathsTests(unittest.TestCase):
    def test_components_match_four_way_flood(self):
        rng = random.Random(137)
        levels = [hall()]
        for rects in (
            [[0, 0, 1, 1]],
            [[-1, 0, 0.5, 2], [-1, 0, 2, 0.5]],
            [[0, 0, 1, 1], [4, 3, 1, 1]],
        ):
            levels.append({"rooms": [{"kind": "other", "rect": r} for r in rects], "walls": []})
        for level in levels:
            for walk in (WALK, EASY):
                floor = Floor(level, {}, walk)
                free, _, _ = floor._cells()
                masks = [set(), {(-1, 0), (1000, 1000)}, free, {(x, y) for x, y in free if (x + y) % 2}]
                for chance in (0.1, 0.35, 0.7, 0.95):
                    masks.append({cell for cell in sorted(free) if rng.random() < chance})
                for i, taken in enumerate(masks):
                    with self.subTest(rooms=level["rooms"], walk=walk, mask=i):
                        expected = reference(free - taken)
                        list(floor.ways(taken))
                        groups = {}
                        for cell, label in floor.parts.items():
                            groups.setdefault(label, set()).add(cell)
                        self.assertEqual(set(map(frozenset, groups.values())), expected)

    def test_blocking_and_reopening_the_hall(self):
        floor = Floor(hall(), {})
        left = {"kind": "desk", "rect": [0.8, 0.4, 0.4, 0.3]}
        right = {"kind": "desk", "rect": [2.8, 0.4, 0.4, 0.3]}
        free, _, _ = floor._cells()
        taken = {cell for cell in free if cell[0] == 20}
        self.assertEqual(list(floor.ways(taken)), [("way", None, "kapılar arasında yol kapalı")])
        self.assertTrue(floor.reached(left))
        self.assertTrue(floor.reached(right))
        taken.update(cell for cell in free if cell[0] < 7)
        self.assertEqual(list(floor.ways(taken)), [("way", 0, "kapıdan geçilmiyor")])
        self.assertFalse(floor.reached(left))
        self.assertTrue(floor.reached(right))
        taken.update(free)
        self.assertEqual(list(floor.ways(taken)), [("way", 0, "kapıdan geçilmiyor")] * 2)
        self.assertFalse(floor.reached(right))
        taken.clear()
        self.assertEqual(list(floor.ways(taken)), [])
        self.assertTrue(floor.reached(left))
        self.assertTrue(floor.reached(right))
