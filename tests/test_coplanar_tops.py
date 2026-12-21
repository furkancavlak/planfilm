"""Overlapping parts must not end in one plane: Cycles renders such shared faces black."""

import json
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


class CoplanarTopTests(unittest.TestCase):
    def setUp(self):
        names = ("bpy", "mathutils", "blend_soft", "blend_lighting", "blend_materials")
        self.enterContext(patch.object(sys, "path", [str(ROOT / "planfilm"), *sys.path]))
        self.enterContext(patch.dict(sys.modules, {name: MagicMock() for name in names}))
        self.parts = []

    def module(self, name):
        spec = spec_from_file_location(name, ROOT / "planfilm" / f"{name}.py")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def box(self, x, y, z, w, d, h, mat, *rest):
        self.parts.append((mat, z, z + h))

    def test_sink_top_is_just_above_the_counter_or_island_it_stands_in(self):
        build = self.module("blend_furniture").build
        model = SimpleNamespace(box=self.box, round=lambda *args, **kwargs: None)
        tops = {}
        for kind, w, d in (("counter", 0.9, 0.62), ("island", 2.2, 0.9), ("sink", 0.9, 0.57)):
            self.parts.clear()
            build(model, kind, w, d, 3, "kitchen")
            tops[kind] = max(top for mat, _, top in self.parts if mat == "marble")
        for kind in ("counter", "island"):
            self.assertGreaterEqual(tops["sink"] - tops[kind], 0.0009)
            self.assertLess(tops["sink"] - tops[kind], 0.005)

    def test_wall_under_a_window_ends_inside_the_marble_sill(self):
        walls = self.module("blender_scene").Model.walls
        level = json.loads((ROOT / "examples" / "avlu.json").read_text("utf-8"))["floors"][0]
        opening = next(o for o in level["openings"] if o["kind"] == "window")
        for sill in (0.0005, 0.02, 0.86, 1.1):
            for view in ("top", "iso", "interior"):
                with self.subTest(sill=sill, view=view):
                    self.parts.clear()
                    model = SimpleNamespace(
                        collection=lambda name: None, box=self.box, look={}, plan={}
                    )
                    window = dict(opening, sill=sill, height=1)
                    walls(model, dict(level, openings=[window]), view)
                    ((_, bottom, top),) = [part for part in self.parts if part[0] == "marble"]
                    self.assertAlmostEqual(top, sill)
                    ends = [
                        end for mat, start, end in self.parts
                        if mat == "wall" and start == 0 and end <= sill + 0.0001
                    ]
                    self.assertEqual(len(ends), 1)
                    self.assertGreater(ends[0], max(0, bottom))
                    self.assertLess(ends[0], top)


if __name__ == "__main__":
    unittest.main()
