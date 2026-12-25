"""Camera and Blender site geometry must agree on the pool's outer edges."""

import json
import unittest
from pathlib import Path

from planfilm.camera.tour import validate_tour
from planfilm.landscape.explore_site import forecourt, pool_bounds, wants_pool


class ExploreSiteTests(unittest.TestCase):
    def test_avlu_pool_includes_coping_but_not_the_planting_margin(self):
        source = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
        plan = json.loads(source.read_text(encoding="utf-8-sig"))
        self.assertIsNone(pool_bounds(plan["floors"], validate_tour(plan)))
        edges = pool_bounds(plan["floors"], validate_tour(plan), True)
        for actual, expected in zip(edges, (1.925, 8.86, 6.425, 12.08), strict=True):
            self.assertAlmostEqual(actual, expected)

    def test_offset_door_uses_terrace_center_and_ground_floor_limits(self):
        levels = [
            {
                "rooms": [
                    {"kind": "living", "rect": [-2, -1, 20, 7]},
                    {"kind": "terrace", "rect": [8, 6, 3, 2]},
                ]
            },
            {"rooms": [{"kind": "terrace", "rect": [-10, 0, 28, 14]}]},
        ]
        entry = (9, 6, 1.2, 2.2)
        site = forecourt(levels, entry, True)
        self.assertAlmostEqual(site.path_x, 9.5)
        self.assertAlmostEqual(site.step_start, 8)
        self.assertAlmostEqual(site.path_width, 3.18)
        left, rear, right, front = pool_bounds(levels, entry, True)
        self.assertAlmostEqual(right - left, 6.65)
        self.assertAlmostEqual(front - rear, 3.22)
        self.assertAlmostEqual(right, 7.30)
        self.assertAlmostEqual(rear, 8.86)

    def test_no_pool_when_clearance_is_at_or_below_two_and_a_half_metres(self):
        levels = [{"rooms": [{"kind": "living", "rect": [0, 0, 10, 8]}]}]
        for x in (2, 5.95):
            self.assertIsNone(pool_bounds(levels, (x, 8, 1, 2), True))
        self.assertIsNotNone(pool_bounds(levels, (5.951, 8, 1, 2), True))
        self.assertIsNone(pool_bounds(levels, None, True))
        self.assertIsNone(pool_bounds([], (8, 8, 1, 2), True))
        self.assertIsNone(pool_bounds([{"rooms": []}], (8, 8, 1, 2), True))

    def test_no_pool_by_default_even_with_room(self):
        levels = [{"rooms": [{"kind": "living", "rect": [0, 0, 20, 8]}]}]
        self.assertIsNone(forecourt(levels, (12, 8, 1, 2)).pool)
        self.assertIsNone(pool_bounds(levels, (12, 8, 1, 2)))
        self.assertIsNotNone(forecourt(levels, (12, 8, 1, 2), True).pool)

    def test_only_an_explicit_site_pool_true_asks_for_a_pool(self):
        for plan, wanted in (
            ({}, False),
            ({"site": {}}, False),
            ({"site": {"pool": False}}, False),
            ({"site": {"pool": "true"}}, False),
            ({"site": {"pool": True}}, True),
            (None, False),
        ):
            self.assertIs(wants_pool(plan), wanted)
