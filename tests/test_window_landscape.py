"""Check standalone garden selection without loading Blender or a texture pack."""

import unittest
from unittest.mock import MagicMock

import scene_stubs


class WindowLandscapeTests(unittest.TestCase):
    def setUp(self):
        scene_stubs.isolate(
            self,
            "blend_furniture",
            "lighting.blend",
            "materials.blend",
            "building.blend",
            "landscape.blend_estate",
            "landscape.blend_woodland",
        )
        self.studio = scene_stubs.load("blender_scene")
        self.landscape = scene_stubs.load("landscape.blend_landscape")
        self.landscape.surround = MagicMock()
        self.levels = [{"height": 3.1}, {"height": 3.5}, {"height": 2.9}]
        self.model = MagicMock()

    def test_no_garden_in_legacy_interiors_or_orthographic_views(self):
        self.assertFalse(self.studio.window_landscape(self.model, {}, "interior", 0))
        for view in ("top", "iso"):
            self.assertFalse(
                self.studio.window_landscape(self.model, {"environment": "vaha"}, view, 0)
            )
        self.landscape.surround.assert_not_called()

    def test_explicit_selection_is_static_and_sits_at_ground_level(self):
        for key, floor, offset in (("avlu", 0, 0), ("vaha", 2, -6.6)):
            with self.subTest(key=key):
                plan = dict(environment=key, floors=self.levels)
                self.assertTrue(self.studio.window_landscape(self.model, plan, "interior", floor))
                self.landscape.surround.assert_called_with(self.model, self.levels, reveal=None)
                root = self.landscape.surround.return_value
                self.assertAlmostEqual(root.location.z, offset)
                root.keyframe_insert.assert_not_called()
