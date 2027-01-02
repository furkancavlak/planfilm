import json
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np

from planfilm import presentation_plan
from planfilm.agents.contract import validate
from planfilm.building import showcase, staging

ROOT = Path(__file__).resolve().parents[1]


class OpeningSwitchTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / "examples" / "avlu.json").read_text(encoding="utf-8-sig"))

    def test_absent_or_classic_is_the_original_opening(self):
        self.assertNotIn("opening", self.plan)
        self.assertFalse(staging.enabled(self.plan))
        self.assertFalse(staging.enabled(dict(self.plan, opening="classic")))
        self.assertEqual(staging.clean(None), "classic")

    def test_staged_is_opt_in(self):
        self.assertTrue(staging.enabled(dict(self.plan, opening="staged")))

    def test_validate_accepts_both_choices_without_changing_the_plan(self):
        for value in ("classic", "staged"):
            with self.subTest(value=value):
                plan = dict(self.plan, opening=value)
                original = deepcopy(plan)
                validate(plan)
                self.assertEqual(plan, original)
        validate(self.plan)

    def test_validate_rejects_unknown_values(self):
        for value in ("Staged", "brick", "", 1, True, None, ["staged"], {"build": "brick"}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Açılış seçimi"):
                validate(dict(self.plan, opening=value))

    def test_contract_documents_the_key(self):
        contract = (ROOT / "docs" / "contract.txt").read_text(encoding="utf-8")
        self.assertIn("opening value", contract)
        self.assertIn("staged", contract)

    def test_blender_script_reads_the_key_and_the_flag(self):
        source = (ROOT / "planfilm" / "blend_tour.py").read_text(encoding="utf-8")
        self.assertIn('"--staged"', source)
        self.assertIn("staging.enabled(plan)", source)


class TimelineTests(unittest.TestCase):
    def test_every_stage_stays_inside_the_build_and_keeps_the_storyboard(self):
        for count in (1, 2, 3):
            with self.subTest(count=count):
                t = staging.timeline(count)
                self.assertEqual(t["plan"], (1, showcase.PLAN_END))
                self.assertEqual(t["roof"], (showcase.FLOORS_END + 1, showcase.ROOF_END - 6))
                for i, level in enumerate(t["levels"]):
                    self.assertEqual(level["start"], showcase.floor_end(i - 1, count) + 1)
                    self.assertEqual(level["end"], showcase.floor_end(i, count))
                    self.assertLess(level["start"], level["bricks"])
                    self.assertLess(level["bricks"], level["end"])
                for name in ("plaster", "paint", "boards", "joinery", "facade", "furniture"):
                    a, b = t[name]
                    self.assertGreater(a, showcase.PLAN_END, name)
                    self.assertLessEqual(b, showcase.ROOF_END, name)
                a, b = t["facade_paint"]
                self.assertGreaterEqual(a, showcase.ROOF_END - 6)
                self.assertLess(b, showcase.GARDEN_END)
                self.assertEqual(showcase.FRAMES, 600)

    def test_stages_follow_the_site_order_and_are_readable(self):
        for count in (1, 2):
            t = staging.timeline(count)
            masonry = t["levels"][-1]["bricks"]
            self.assertGreater(t["plaster"][0], masonry)
            self.assertGreater(t["plaster"][0], t["levels"][0]["bricks"])
            self.assertGreater(t["paint"][0], t["plaster"][0])
            self.assertGreater(t["boards"][0], t["paint"][0])
            self.assertGreater(t["joinery"][0], t["plaster"][1])
            self.assertGreater(t["facade_paint"][0], t["roof"][1])
            # At 24 fps no stage is a flicker.
            for name in ("plaster", "paint", "boards", "joinery", "facade_paint"):
                a, b = t[name]
                self.assertGreaterEqual(b - a, 16, name)
            self.assertGreaterEqual(t["levels"][0]["bricks"] - t["levels"][0]["start"], 20)

    def test_boards_run_rear_to_front_and_ahead_of_the_cover(self):
        window = (129, 153)
        frames = [staging.board_frame(y, window, 0, 8) for y in (0, 2, 4, 6, 8)]
        self.assertEqual(frames, sorted(frames))
        self.assertEqual(frames[0], 129)
        self.assertEqual(staging.board_frame(8, window, 0, 8, cover=150), 142)

    def test_a_moment_between_two_frames_is_found(self):
        for tenth in range(0, 11):
            t = staging.when(tenth / 10, 20, 46)
            self.assertAlmostEqual(staging.ease(t, 20, 46), tenth / 10)
        self.assertEqual([staging.when(v, 20, 46) for v in (-1, 2)], [20, 46])

    def test_invalid_storey_count(self):
        for count in (0, -1, 1.0, None):
            with self.subTest(count=count), self.assertRaises(ValueError):
                staging.timeline(count)


class PresentationPlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / "examples" / "avlu.json").read_text(encoding="utf-8-sig"))
        self.ground = self.plan["floors"][0]

    def test_raster_covers_the_plan_with_walls_floors_and_a_clear_sheet(self):
        entry = self.ground["openings"][self.plan["tour"]["entry"]]
        rgba, (x0, y0, x1, y1) = presentation_plan.render(self.ground, entry, ppm=40)
        h, w, _ = rgba.shape
        self.assertAlmostEqual((x1 - x0) * h, (y1 - y0) * w, delta=max(w, h) / 40 * 2)
        self.assertTrue(np.isfinite(rgba).all())
        self.assertGreaterEqual(rgba.min(), 0)
        self.assertLessEqual(rgba.max(), 1)
        # Premultiplied: no colour above its own alpha.
        self.assertTrue((rgba[..., :3] <= rgba[..., 3:] + 1e-5).all())

        def pixel(x, y):
            return rgba[int((y - y0) * w / (x1 - x0)), int((x - x0) * w / (x1 - x0))]

        self.assertEqual(pixel(x0 + 0.05, y0 + 0.05)[3], 0)  # the paper shows through
        wall = pixel(0.0, 2.0)  # west outer wall centreline, clear of its window
        self.assertGreater(wall[3], 0.99)
        self.assertLess(wall[:3].max(), 0.05)  # solid dark poché
        floor = pixel(3.5, 4.6)  # living room planks
        self.assertGreater(floor[3], 0.99)
        self.assertGreater(floor[0], floor[2])  # warm wood, not grey

    def test_floor_tones_follow_the_look(self):
        from planfilm.materials import looks

        light, _ = presentation_plan.render(self.ground, ppm=30)
        dark, _ = presentation_plan.render(self.ground, tones=looks.FLOORS["walnut"][1], ppm=30)
        self.assertLess(dark[..., :3].mean(), light[..., :3].mean())

    def test_every_named_room_gets_one_label_inside_it(self):
        labels = presentation_plan.labels(self.ground)
        names = {r["name"] for r in self.ground["rooms"]}
        self.assertEqual({label["name"] for label in labels}, names)
        for label in labels:
            rects = [r["rect"] for r in self.ground["rooms"] if r["name"] == label["name"]]
            self.assertTrue(
                any(x <= label["x"] <= x + w and y <= label["y"] <= y + d for x, y, w, d in rects)
            )
            self.assertGreater(label["area"], 0)
            self.assertLessEqual(label["size"], 0.27)

    def test_handles_a_floor_without_walls_or_items(self):
        level = {
            "name": "Kat",
            "height": 3,
            "walls": [],
            "openings": [],
            "items": [],
            "rooms": [{"name": "Oda", "kind": "bedroom", "rect": [0, 0, 4, 3]}],
        }
        rgba, _ = presentation_plan.render(level, ppm=30)
        self.assertGreater(rgba[..., 3].max(), 0.99)

    def test_a_pack_recolours_the_furniture_and_nothing_else(self):
        from planfilm.furniture import packs

        plain, _ = presentation_plan.render(self.ground, ppm=30)
        same, _ = presentation_plan.render(self.ground, ppm=30, furniture={})
        self.assertTrue(np.array_equal(plain, same))
        dark = presentation_plan.pack_tones(packs.load({"pack": "endustriyel"})["palette"])
        self.assertTrue(set(dark) <= set(presentation_plan.FURNITURE))
        self.assertEqual(dark["cushion"], "4c4844")
        moody, _ = presentation_plan.render(self.ground, ppm=30, furniture=dark)
        self.assertLess(moody[..., :3].mean(), plain[..., :3].mean())
        # Rooms without furniture stay the same.
        self.assertTrue(np.array_equal(moody[..., 3], plain[..., 3]))


class DeliveryTests(unittest.TestCase):
    def test_pallets_come_after_the_drawing_and_never_two_on_one_place(self):
        for count in range(1, 13):
            levels = staging.timeline(count)["levels"]
            stacked = staging.deliveries(levels)
            if count < 4:
                self.assertEqual(stacked[0][0], staging.VIEWS[0])
            for (start, end), level in zip(stacked, levels):
                self.assertLess(start, level["bricks"])
                self.assertGreater(end, level["bricks"])
            for (_, end), (start, _) in zip(stacked, stacked[1:]):
                self.assertLessEqual(end, start)

    def test_a_house_of_one_storey_changes_its_pallets_only_where_the_film_cuts(self):
        for a, b in staging.deliveries(staging.timeline(1)["levels"]):
            self.assertIn(a, staging.VIEWS)
            self.assertIn(b, staging.VIEWS)

    def test_the_roof_flies_in_only_once_the_view_has_left_the_plaster(self):
        for count in range(1, 5):
            first, end = staging.roof_flight(staging.timeline(count)["roof"])
            self.assertEqual(first, staging.VIEWS[3])
            self.assertEqual(end, showcase.ROOF_END - 6)
            self.assertGreater(end - first, 30)

    def test_the_drawing_stays_until_the_view_leaves_it(self):
        for count in range(1, 5):
            self.assertGreaterEqual(staging.timeline(count)["plan_fade"][1], staging.VIEWS[0])


class WindowTests(unittest.TestCase):
    def test_windows_are_hung_from_the_rear_within_their_time(self):
        a, b = staging.timeline(1)["joinery"]
        times = [staging.hung(n / 10, a, b) for n in range(11)]
        self.assertEqual(times, sorted(times))
        self.assertEqual((times[0][0], times[-1][1]), (a, b))
        self.assertLess(times[0][0], times[-1][0])

    def test_a_window_ends_in_its_opening_and_goes_in_only_once_it_is_down(self):
        self.assertEqual(staging.hang(1.0), (0.0, 0.0))
        path = [staging.hang(n / 40) for n in range(41)]
        for before, after in zip(path, path[1:]):
            self.assertLessEqual(after[0], before[0])
            self.assertLessEqual(after[1], before[1])
        self.assertTrue(all(high < 0.2 for away, high in path if away < 0.9))


if __name__ == "__main__":
    unittest.main()
