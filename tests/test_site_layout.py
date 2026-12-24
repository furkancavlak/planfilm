"""A planted landscape must remain fixed in world space while the camera travels."""

import math
import unittest

from planfilm.landscape.site_layout import bounds, camera_span, garden_camera, planting, rise


class SiteLayoutTests(unittest.TestCase):
    def test_bounds_include_upper_terrace_and_negative_coordinates(self):
        ground = {"rooms": [{"rect": [-4, -7, 14, 16]}]}
        upper = {"rooms": [{"rect": [-6, -5, 20, 12]}]}
        self.assertEqual(bounds([ground, upper]), (-6, -7, 14, 9))

    def test_lawn_is_level_and_forest_gains_elevation(self):
        site = (-2, 3, 12, 14)
        for x in (-2, 0, 7, 10, 12):
            for y in (3, 10, 14, 19, 26):
                self.assertEqual(rise(site, x, y), 0)
        heights = [rise(site, x, -20) for x in range(-10, 18)]
        self.assertGreater(min(heights), 0)
        self.assertGreater(max(heights) - min(heights), 0.5)

    def test_same_site_reuses_all_three_species_in_the_same_places(self):
        site = (-2, -1, 10, 7)
        trees = planting(site)
        self.assertEqual(planting(site), trees)
        self.assertEqual({p[-1] for p in trees}, {0, 1, 2})
        self.assertGreater(len(trees), 60)
        self.assertTrue(any(h < 4 for _, _, h, *_ in trees))
        self.assertTrue(any(h > 10 for _, _, h, *_ in trees))

    def test_planting_follows_translated_building(self):
        initial = (0, 0, 12, 14)
        shifted = (-10, 24, 2, 38)
        a, b = planting(initial), planting(shifted)
        self.assertEqual(len(a), len(b))
        for (x, y, *style), (u, v, *other) in zip(a, b):
            self.assertAlmostEqual(u, x - 10)
            self.assertAlmostEqual(v, y + 24)
            self.assertAlmostEqual(rise(initial, x, y), rise(shifted, u, v))
            self.assertEqual(style, other)

    def test_keep_the_approach_open_on_deep_plots(self):
        for width, depth in ((12, 14), (12, 18), (25, 8), (32, 14)):
            site = (0, 0, width, depth)
            with self.subTest(site=site):
                span = camera_span(site)
                for x, y, _, spread, *_ in planting(site):
                    # Regression: the crane used to pass through a crown near frame 176.
                    if 0 < x < width and y > 0:
                        self.assertGreater(y, depth)
                        self.assertGreater(y - 0.40 * spread, depth / 2 + span * 1.04)
                    self.assertLess(y, depth + 91)
                    self.assertTrue(-77 < x < width + 77)

    def test_forest_clear_of_sideways_exterior_camera(self):
        for w, d in ((12, 8), (13, 15), (22, 11)):
            site = (0, 0, w, d)
            trees = planting(site)
            for i in range(120):
                (x, y, z), _, lens = garden_camera(site, 6.1, i / 119)
                self.assertGreater(lens, 0)
                self.assertGreater(z, 0)
                for a, b, _, spread, *_ in trees:
                    self.assertGreater(math.hypot(a - x, b - y), 0.42 * spread + 0.4)
