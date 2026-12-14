"""Room inference and non-destructive tour diagnostics before a Blender job."""

import json
import unittest
from copy import deepcopy
from runpy import run_path
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.adviser import _apply
from planfilm.agents import ROOT, inspect, read_plan
from planfilm.engine import tour_options
from planfilm.tour import _cabinet_parts, validate_tour
from planfilm.vision import _Line, _rooms


class RoomInferenceTests(unittest.TestCase):
    def test_bridge_only_short_perpendicular_gaps_and_keep_source_unchanged(self):
        for gap, expected in ((50, 3), (55, 3), (56, 2)):
            for transpose in (False, True):
                with self.subTest(gap=gap, transpose=transpose):
                    lines = [
                        _Line(False, 0, 0, 1000, 1),
                        _Line(False, 400, 0, 1000, 1),
                        _Line(True, 0, 0, 400, 1),
                        _Line(True, 1000, 0, 400, 1),
                        _Line(True, 200, gap, 400, 1),
                        _Line(False, 100, 200, 1000, 1),
                    ]
                    bounds = (0, 0, 1000, 400)
                    if transpose:
                        bounds = (0, 0, 400, 1000)
                        for line in lines:
                            line.vertical = not line.vertical
                    original = deepcopy(lines)
                    rooms, approximate = _rooms(lines, bounds)
                    self.assertFalse(approximate)
                    self.assertEqual(len({r[0] for r in rooms}), expected)
                    self.assertEqual(sum((b - a) * (d - c) for _, a, b, c, d in rooms), 400000)
                    self.assertEqual(lines, original)


class TourReviewTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(ROOT / "examples" / "avlu.json")

    def assert_blocked(self, plan, reason):
        original = deepcopy(plan)
        with self.assertRaisesRegex(ValueError, reason) as error:
            tour_options(plan)
        self.assertIn(str(error.exception), inspect(plan)["review"])
        self.assertEqual(plan, original)

    def test_example_passes_and_a_missing_optional_tour_needs_no_review(self):
        self.assertEqual(inspect(self.plan)["review"], [])
        validate_tour(self.plan)
        del self.plan["tour"]
        self.assertEqual(inspect(self.plan)["review"], [])

    def test_inspection_reports_the_same_invalid_entrance_as_rendering(self):
        self.plan["floors"][0]["openings"][4].update(kind="window", sill=0.4)
        self.assert_blocked(self.plan, "Tur girişi")
        self.plan["tour"]["entry"] = 99
        self.assert_blocked(self.plan, "Tur girişi")

    def test_adviser_proposal_blocking_the_entrance_is_flagged_before_rendering(self):
        operation = dict(
            op="item", floor=0, room=3, kind="cabinet", rotation=0, rect=[7.57, 7.22, 0.65, 0.52]
        )
        proposed = _apply(self.plan, json.dumps({"operations": [operation]}))
        self.assert_blocked(proposed, "dolap")
        self.assertEqual(inspect(self.plan)["review"], [])


def cabinet_scene(*, rect=None, rotation=0, room="hall", z=1.56, height=3):
    # Both endpoints of the long interior segment are clear of the cabinet.
    cabinet = dict(kind="cabinet", rect=rect or [1.7, 1.7, 0.6, 0.6], rotation=rotation)
    ground = dict(
        name="Zemin",
        height=height,
        walls=[[0, 4, 4, 4, 0.2]],
        rooms=[dict(kind=room, name="Oda", rect=[0, 0, 4, 4])],
        openings=[dict(kind="passage", wall=0, width=1, offset=2, height=height)],
        items=[cabinet],
    )
    tour = dict(entry=0, path=[[2, 5, z], [2, 3.6, z], [2, 3, z], [2, 1, z]])
    return dict(version=1, name="Test", floors=[ground], tour=tour)


class CabinetTests(unittest.TestCase):
    def test_part_bounds_stay_in_sync_with_the_renderer(self):
        # Record the geometry arguments of the Blender builder without loading Blender.
        modules = {"blend_soft": SimpleNamespace(), "mathutils": SimpleNamespace(Matrix=None)}
        with patch.dict("sys.modules", modules):
            build = run_path(str(ROOT / "planfilm" / "blend_furniture.py"))["build"]
        parts = []

        def record(*args, **kwargs):
            parts.append(args[:6])

        model = SimpleNamespace(box=record, round=record)
        for w, d in ((0.6, 0.6), (0.65, 0.52), (1, 0.45), (0.45, 1), (0.78, 0.5), (1.45, 0.72)):
            for room in ("bedroom", "hall"):
                for height in (1.8, 2.4, 3.05):
                    with self.subTest(w=w, d=d, room=room, height=height):
                        parts.clear()
                        build(model, "cabinet", w, d, height, room)
                        bedside = room == "bedroom" and max(w, d) < 0.78
                        self.assertCountEqual(parts, _cabinet_parts(w, d, height, bedside))

    def test_segment_intersects_between_waypoints(self):
        with self.assertRaisesRegex(ValueError, "Rota parçası 3.*dolap.*eşya 1"):
            validate_tour(cabinet_scene())
        plan = cabinet_scene()
        plan["floors"][0]["items"][0]["kind"] = "rug"
        validate_tour(plan)

    def test_check_height_only_while_inside_the_footprint(self):
        for height, top in ((3, 2.19), (1.8, 1.6)):
            with self.subTest(height=height):
                validate_tour(cabinet_scene(height=height, z=top + 0.01))
                with self.assertRaisesRegex(ValueError, "dolap"):
                    validate_tour(cabinet_scene(height=height, z=top - 0.01))
        plan = cabinet_scene(z=2.8)
        plan["tour"]["path"][-1][2] = 2.1
        validate_tour(plan)
        plan["tour"]["path"][-1][2] = 1.5
        with self.assertRaisesRegex(ValueError, "dolap"):
            validate_tour(plan)

    def test_small_bedroom_cabinet_has_a_low_top_and_a_central_lamp(self):
        validate_tour(cabinet_scene(room="bedroom"))
        validate_tour(cabinet_scene(room="bedroom", rect=[1.85, 1.7, 0.6, 0.6], z=0.8))
        for z in (0.4, 0.8):
            with self.subTest(z=z), self.assertRaisesRegex(ValueError, "dolap"):
                validate_tour(cabinet_scene(room="bedroom", z=z))
        with self.assertRaisesRegex(ValueError, "dolap"):
            validate_tour(cabinet_scene(room="bedroom", rect=[1.7, 1.7, 0.78, 0.6]))

    def test_rotation_preserves_final_plan_bounds_and_moves_the_handle(self):
        for angle in (0, 90, 180, 270):
            with self.subTest(angle=angle):
                validate_tour(cabinet_scene(rect=[2.1, 1.4, 0.4, 1.2], rotation=angle))
        # The door handle reaches 28.5 mm beyond the front face.
        near = [2.012, 1.7, 0.6, 0.6]
        validate_tour(cabinet_scene(rect=near, rotation=270, z=1.6))
        with self.assertRaisesRegex(ValueError, "dolap"):
            validate_tour(cabinet_scene(rect=near, rotation=90, z=1.6))
