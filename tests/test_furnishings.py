"""The studio catalogue and renderer agree on default and custom finishes."""

import json
import unittest

from planfilm.furniture.furnishings import FURNISHINGS, palette_overrides


class FurnishingTests(unittest.TestCase):
    def test_public_catalogue_has_ten_distinct_styles(self):
        self.assertEqual(next(iter(FURNISHINGS)), "avlu")
        self.assertEqual(len(FURNISHINGS), 10)
        self.assertEqual(json.loads(json.dumps(FURNISHINGS)), FURNISHINGS)
        for key, option in FURNISHINGS.items():
            with self.subTest(style=key):
                self.assertRegex(key, r"^[a-z]+(?:-[a-z]+)*$")
                self.assertEqual(set(option), {"name", "description", "colors"})
                self.assertTrue(option["name"].strip())
                self.assertTrue(option["description"].strip())
                self.assertEqual(len(set(option["colors"])), 3)
                for color in option["colors"]:
                    self.assertRegex(color, r"^#[0-9a-f]{6}$")
        self.assertEqual(len({option["name"] for option in FURNISHINGS.values()}), 10)
        self.assertEqual(len({tuple(option["colors"]) for option in FURNISHINGS.values()}), 10)

    def test_custom_swatches_are_renderer_colors(self):
        materials = {"linen", "ash", "walnut", "velvet", "marble", "rust", "seat", "blanket", "rug"}
        for key, option in FURNISHINGS.items():
            if key == "avlu":
                continue
            with self.subTest(style=key):
                finishes = palette_overrides(key)
                swatches = [f"#{color}" for color in list(finishes.values())[:3]]
                self.assertEqual(option["colors"], swatches)
                self.assertEqual(finishes.keys() - materials, set())
                self.assertIn("linen", finishes)
                for color in finishes.values():
                    self.assertRegex(color, r"^[0-9a-f]{6}$")

    def test_default_and_unknown_styles_keep_original_finishes(self):
        self.assertEqual(palette_overrides("avlu"), {})
        self.assertEqual(palette_overrides("unknown"), {})

    def test_overrides_are_safe_to_modify_for_a_single_render(self):
        finishes = palette_overrides("japandi")
        original = finishes["linen"]
        finishes["linen"] = "111111"
        self.assertEqual(palette_overrides("japandi")["linen"], original)
