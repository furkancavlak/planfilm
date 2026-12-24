import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.camera.tour import validate_tour
from planfilm.engine import render_tour


def make_plan():
    return {
        "version": 1,
        "name": "Tur denemesi",
        "floors": [
            {
                "name": "Zemin",
                "height": 3.0,
                "rooms": [{"name": "Oda", "kind": "living", "rect": [0, 0, 8, 6]}],
                "items": [],
                "walls": [[0, 6, 8, 6, 0.2], [0, 3, 8, 3, 0.2]],
                "openings": [
                    {"wall": 0, "kind": "door", "offset": 2, "width": 1, "height": 2.2},
                    {"wall": 1, "kind": "passage", "offset": 2, "width": 1.2},
                ],
            }
        ],
        "tour": {"entry": 0, "path": [[2, 7, 1.5], [2, 6, 1.5], [2, 4, 1.5], [2, 2, 1.5]]},
    }


class TourTests(unittest.TestCase):
    def test_returns_center_and_size_through_reversed_wall_and_inner_passage(self):
        plan = make_plan()
        ground = plan["floors"][0]
        ground["walls"][0] = [8, 6, 0, 6, 0.2]
        ground["openings"][0]["offset"] = 6
        self.assertEqual(validate_tour(plan), (2, 6, 1, 2.2))

    def test_rejects_crossing_a_solid_wall_between_clear_waypoints(self):
        plan = make_plan()
        plan["floors"][0]["openings"].pop()
        with self.assertRaisesRegex(ValueError, "2. duvarla"):
            validate_tour(plan)

    def test_rejects_crossing_window_even_within_vertical_opening(self):
        plan = make_plan()
        plan["floors"][0]["openings"][1].update(kind="window", sill=1, height=1.3)
        with self.assertRaisesRegex(ValueError, "duvarla"):
            validate_tour(plan)

    def test_rejects_crossing_above_an_inner_opening(self):
        plan = make_plan()
        plan["tour"]["path"][-2][2] = 2.7
        plan["tour"]["path"][-1][2] = 2.7
        with self.assertRaisesRegex(ValueError, "duvarla"):
            validate_tour(plan)

    def test_checks_full_thickness_of_a_doorway(self):
        plan = make_plan()
        plan["tour"]["path"][0] = [7, 7, 1.5]
        with self.assertRaisesRegex(ValueError, "duvarla"):
            validate_tour(plan)

    def test_rejects_a_different_entry(self):
        plan = make_plan()
        ground = plan["floors"][0]
        ground["openings"].append({"wall": 0, "kind": "door", "offset": 6, "width": 1})
        plan["tour"]["entry"] = 2
        with self.assertRaisesRegex(ValueError, "seçilen girişten"):
            validate_tour(plan)

    def test_rejects_reversed_route(self):
        plan = make_plan()
        plan["tour"]["path"].reverse()
        with self.assertRaisesRegex(ValueError, "dışından"):
            validate_tour(plan)

    def test_requires_distinct_aim_and_interior_end(self):
        plan = make_plan()
        plan["tour"]["target"] = plan["tour"]["path"][-1]
        with self.assertRaisesRegex(ValueError, "Tur hedefi"):
            validate_tour(plan)
        del plan["tour"]["target"]
        plan["tour"]["path"][-1][1] = -1
        with self.assertRaisesRegex(ValueError, "odada"):
            validate_tour(plan)

    def test_requires_initial_approach(self):
        plan = make_plan()
        plan["tour"]["path"].insert(0, [2, 7, 1.5])
        with self.assertRaisesRegex(ValueError, "İlk rota"):
            validate_tour(plan)

    def test_rejects_invalid_points(self):
        for z in (3, 0, float("nan"), True):
            with self.subTest(z=z):
                plan = make_plan()
                plan["tour"]["path"][1][2] = z
                with self.assertRaisesRegex(ValueError, "kat yüksekliğine"):
                    validate_tour(plan)


class RenderTourTests(unittest.TestCase):
    def test_renders_with_expected_arguments_and_checks_before_installing(self):
        plan = make_plan()
        plan["tour"]["target"] = [2, 1, 1.5]
        for quality, width, height, samples in (("draft", 960, 540, 12), ("final", 1920, 1080, 48)):
            with self.subTest(quality=quality), tempfile.TemporaryDirectory() as td:
                folder = Path(td)

                def run(cmd, **kwargs):
                    self.assertEqual(Path(cmd[cmd.index("--python") + 1]).name, "blend_tour.py")
                    args = cmd[cmd.index("--") + 1 :]
                    self.assertEqual(
                        args[::2], ["--plan", "--out", "--width", "--samples", "--blend"]
                    )
                    self.assertEqual(args[4:8], ["--width", str(width), "--samples", str(samples)])
                    self.assertEqual(json.loads(Path(args[1]).read_text(encoding="utf-8")), plan)
                    Path(args[3]).write_bytes(b"mp4")
                    return SimpleNamespace(returncode=0)

                def check(path, checked_width, *, frames):
                    self.assertEqual((checked_width, frames), (width, 360))
                    self.assertEqual(list(folder.glob("*.mp4")), [])
                    self.assertEqual(path.read_bytes(), b"mp4")
                    return [width, height]

                with (
                    patch("planfilm.engine.subprocess.run", side_effect=run),
                    patch("planfilm.engine.check_motion", side_effect=check),
                ):
                    result = render_tour(plan, folder, quality, blender="fake-blender")
                self.assertEqual(result["size"], [width, height])
                self.assertEqual((folder / result["file"]).read_bytes(), b"mp4")
                self.assertEqual(list(folder.glob("work-*")), [])

    def test_exterior_is_a_separate_five_second_clip(self):
        def simulate(cmd, **kwargs):
            args = cmd[cmd.index("--") + 1 :]
            self.assertIn("--exterior", args)
            output = Path(args[args.index("--out") + 1])
            self.assertTrue(output.name.startswith("kat-1-exterior-"))
            output.write_bytes(b"MP4")
            return SimpleNamespace(returncode=0)

        with (
            tempfile.TemporaryDirectory() as td,
            patch("planfilm.engine.subprocess.run", side_effect=simulate),
            patch("planfilm.engine.check_motion", return_value=[960, 540]) as verify,
        ):
            result = render_tour(make_plan(), td, "draft", blender="fake-blender", exterior=True)
            self.assertEqual(verify.call_args.kwargs, {"frames": 120})
            self.assertEqual((result["frames"], result["fps"]), (120, 24))
            self.assertEqual((Path(td) / result["file"]).read_bytes(), b"MP4")

    def test_invalid_target_is_rejected_before_launching_blender(self):
        plan = make_plan()
        plan["tour"]["target"] = [False, 1, 2]
        with patch("planfilm.engine.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "Tur hedefi"):
                render_tour(plan, "unused", blender="fake-blender")
        run.assert_not_called()

    def test_failed_verification_leaves_no_final_clip(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch("planfilm.engine.subprocess.run", return_value=SimpleNamespace(returncode=0)),
            patch("planfilm.engine.check_motion", side_effect=ValueError("Invalid clip")),
        ):
            folder = Path(td)
            with self.assertRaisesRegex(ValueError, "Invalid clip"):
                render_tour(make_plan(), folder, blender="fake-blender")
            self.assertEqual(list(folder.glob("*.mp4")), [])
            self.assertEqual(list(folder.glob("work-*")), [])
