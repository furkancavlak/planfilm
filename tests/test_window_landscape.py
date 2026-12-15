"""Check standalone garden selection without loading Blender or a texture pack."""

import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import MagicMock, patch

from planfilm import environments, site_layout


def scene_module(name):
    path = Path(__file__).resolve().parents[1] / "planfilm" / f"{name}.py"
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WindowLandscapeTests(unittest.TestCase):
    def setUp(self):
        modules = {
            name: MagicMock()
            for name in (
                "bpy",
                "mathutils",
                "blend_furniture",
                "blend_lighting",
                "blend_materials",
                "blend_stairs",
                "blend_estate",
                "blend_woodland",
            )
        }
        modules.update(environments=environments, site_layout=site_layout)
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        self.enterContext(patch.dict(sys.modules, modules))
        self.studio = scene_module("blender_scene")
        self.landscape = scene_module("blend_landscape")
        sys.modules["blend_landscape"] = self.landscape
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
