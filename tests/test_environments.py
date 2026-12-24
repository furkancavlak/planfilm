"""Contract and geometry checks for all ten landscapes. No Blender dependency."""

import math
import unittest
from types import SimpleNamespace

from planfilm.landscape import explore_site, site_layout
from planfilm.landscape.environments import (
    ENVIRONMENTS,
    GARDENS,
    borders,
    environment,
    paving,
    tones,
    woodland,
)


class EnvironmentTests(unittest.TestCase):
    def test_catalog_and_default(self):
        self.assertEqual(len(ENVIRONMENTS), 10)
        self.assertEqual(next(iter(ENVIRONMENTS)), "avlu")
        self.assertEqual(environment(SimpleNamespace()), "avlu")
        self.assertEqual(environment(SimpleNamespace(environment="unknown")), "avlu")
        self.assertEqual(len({item["name"] for item in ENVIRONMENTS.values()}), 10)
        for key, item in ENVIRONMENTS.items():
            with self.subTest(key=key):
                self.assertEqual(environment(SimpleNamespace(environment=key)), key)
                self.assertEqual(set(item), {"name", "description", "colors"})
                self.assertTrue(item["description"])
                self.assertEqual(len(item["colors"]), 3)
                for color in item["colors"]:
                    self.assertRegex(color, r"^#[0-9a-f]{6}$")
                    lo, hi = tones(color)
                    for a, b in zip(lo, hi):
                        self.assertTrue(0 <= a < b <= 1)

    def test_default_garden_matches_original_paving_and_forest(self):
        trees = site_layout.planting((0, 0, 12, 8))
        self.assertEqual(woodland("avlu", trees), trees)
        start, end = 8.78, 17.5
        n = math.ceil((end - start) / 0.975)
        d = (end - start) / n
        original = [(8, start + (i + 0.5) * d, 1.83 - 0.03, d - 0.065) for i in range(n)]
        self.assertEqual(list(paving("avlu", 8, 1.83, start, end)), original)

    def test_landscapes_change_geometry_without_moving_roots_into_the_camera_path(self):
        site = (-2, -3, 10, 6)
        original = site_layout.planting(site)
        locations = {(x, y): width for x, y, _, width, *_ in original}
        layouts = set()
        for key in ENVIRONMENTS:
            trees = woodland(key, original)
            self.assertEqual(trees, woodland(key, original))
            self.assertEqual({p[-1] for p in trees}, {0, 1, 2})
            self.assertTrue(set(GARDENS[key].trees) <= {"broadleaf", "palm", "cypress", "spruce"})
            layouts.add(tuple(trees))
            for x, y, height, width, *_ in trees:
                self.assertTrue(0 < width <= locations[x, y])
                self.assertGreater(height, 0)
        self.assertEqual(len(layouts), 10)

    def test_slabs_and_new_borders_respect_the_forecourt(self):
        for width, door in ((5, 1.2), (12, 7.95), (24, 14.1)):
            rooms = [{"kind": "living", "rect": [0, 0, width, 8]}]
            site = explore_site.forecourt([{"rooms": rooms}], (door, 8, 1.3, 0), True)
            for key in ENVIRONMENTS:
                with self.subTest(key=key, width=width):
                    for x, y, w, d in paving(key, door, site.path_width, 8.78, 17.5):
                        self.assertTrue(w > 0 and d > 0)
                        self.assertLess(abs(x - door) + w / 2, site.path_width / 2)
                        self.assertGreater(y - d / 2, 8.78)
                        self.assertLess(y + d / 2, 17.5)
                    for x, y in borders(key, site):
                        self.assertGreater(abs(x - door), site.path_width / 2 + 0.8)
                        self.assertGreater(y, 8.8)
                        self.assertLess(y, 16.7)
                        if site.pool and x < door:
                            self.assertGreater(y - 0.78, site.pool.center_y + site.pool.depth / 2)
