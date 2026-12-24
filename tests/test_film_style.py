import copy
import json
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np

from planfilm import agents, film_grade, film_style, render_device

ROOT = Path(__file__).resolve().parents[1]
AVLU = json.loads((ROOT / "examples/avlu.json").read_text(encoding="utf-8"))


def house(windows):
    """A 10 x 6 m one-room box; ``windows`` are (wall, offset, width)."""
    return {
        "height": 3.0,
        "walls": [[0, 0, 10, 0, 0.2], [10, 0, 10, 6, 0.2], [10, 6, 0, 6, 0.2], [0, 6, 0, 0, 0.2]],
        "openings": [
            dict(wall=w, kind="window", offset=o, width=n, sill=0.9, height=1.2) for w, o, n in windows
        ],
        "rooms": [{"name": "Salon", "kind": "living", "rect": [0, 0, 10, 6]}],
        "items": [],
    }


class Style(unittest.TestCase):
    def test_apply_leaves_the_plan_alone_and_validates(self):
        before = copy.deepcopy(AVLU)
        styled = film_style.apply(AVLU)
        self.assertEqual(AVLU, before)
        self.assertTrue(film_style.enabled(styled))
        self.assertFalse(film_style.enabled(AVLU))
        self.assertEqual(styled["look"]["facade"], "ege")
        agents.validate(styled)

    def test_unknown_or_empty_style_is_refused(self):
        for value in ("villa", None, 3, ["tasev"]):
            with self.assertRaises(ValueError):
                agents.validate({**AVLU, "film": value})

    def test_only_straight_one_storey_houses_fit(self):
        self.assertIsNone(film_style.suitable(AVLU))
        self.assertIn("tek katlı", film_style.suitable({**AVLU, "floors": AVLU["floors"] * 2}))
        crooked = copy.deepcopy(AVLU)
        crooked["floors"][0]["walls"][0][3] += 1.0
        self.assertIn("eğik", film_style.suitable(crooked))
        self.assertIsNotNone(film_style.suitable({"floors": [{"walls": []}]}))


class Samples(unittest.TestCase):
    def test_only_the_styled_edited_film_uses_fewer_samples(self):
        from planfilm.engine import tour_options

        styled = film_style.apply(AVLU)
        self.assertEqual(tour_options(styled, "final", edit=True), (1920, film_style.SAMPLES))
        self.assertEqual(tour_options(styled, "draft", edit=True), (960, 12))
        self.assertEqual(tour_options(styled, "final", walk=True), (1920, 48))
        self.assertEqual(tour_options(AVLU, "final", edit=True), (1920, 48))


class Sun(unittest.TestCase):
    def test_outer_windows_face_out_on_every_side(self):
        found = film_style.outer_windows(
            house([(0, 3, 1.0), (1, 3, 1.1), (2, 3, 1.2), (3, 3, 1.3)]), [[0, 0, 10, 6]]
        )
        self.assertEqual([(w, round(b) % 360) for w, b in found], [(1.0, 0), (1.1, 90), (1.2, 180), (1.3, 270)])

    def test_wall_direction_does_not_matter(self):
        level = house([(0, 3, 1.0)])
        level["walls"][0] = [10, 0, 0, 0, 0.2]
        self.assertEqual(round(film_style.outer_windows(level, [[0, 0, 10, 6]])[0][1]) % 360, 0)

    def test_sun_enters_through_a_window(self):
        for wall, facing in ((0, 0), (1, 90), (2, 180), (3, 270)):
            for yaw in (0, 45, 90, 180, 270):
                bearing = film_style.room_sun(house([(wall, 3, 1.4)]), 0, yaw)
                off = (bearing - facing + 180) % 360 - 180
                self.assertAlmostEqual(abs(off), 28)

    def test_room_without_windows_has_no_sun(self):
        self.assertIsNone(film_style.room_sun(house([]), 0, 0))

    def test_inner_window_is_not_a_sun_window(self):
        level = house([(4, 3, 1.4)])
        level["walls"].append([5, 0, 5, 6, 0.1])
        level["rooms"] = [
            {"name": "A", "kind": "living", "rect": [0, 0, 5, 6]},
            {"name": "B", "kind": "bedroom", "rect": [5, 0, 5, 6]},
        ]
        self.assertIsNone(film_style.room_sun(level, 0, 0))


class Meter(unittest.TestCase):
    def settle(self, stops_of_room):
        exposure = 0.0
        for _ in range(3):
            level = min(1.0, 0.55 * 2 ** ((exposure + stops_of_room) / 2.2))
            exposure, _ = film_style.meter([level] * 50, exposure)
        return min(1.0, 0.55 * 2 ** ((exposure + stops_of_room) / 2.2))

    def test_dark_and_bright_rooms_settle_near_the_target(self):
        for stops in (-1.0, 0.0, 1.5):
            self.assertAlmostEqual(self.settle(stops), film_style.METER["target"], delta=0.07)

    def test_exposure_stays_within_limits(self):
        exposure = 0.0
        for _ in range(9):
            exposure, _ = film_style.meter([0.0], exposure)
        self.assertEqual(exposure, film_style.METER["high"])


class Grade(unittest.TestCase):
    def test_grade_keeps_size_and_is_repeatable(self):
        picture = np.random.default_rng(1).integers(0, 255, (90, 160, 3), np.uint8)
        a = film_grade.grade(picture, "room", 3)
        self.assertEqual(a.shape, picture.shape)
        self.assertTrue(np.array_equal(a, film_grade.grade(picture, "room", 3)))

    def test_mid_grey_barely_moves(self):
        picture = np.full((90, 160, 3), 128, np.uint8)
        self.assertLess(abs(film_grade.grade(picture, "room")[30:60, 60:100].mean() - 128), 2)

    def test_folder_is_graded_once(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "setup-01"
            folder.mkdir()
            import cv2

            for n in (1, 2):
                cv2.imencode(".png", np.full((36, 64, 3), 200, np.uint8))[1].tofile(folder / f"{n:04}.png")
            cuts = [types.SimpleNamespace(number=1, subject="room")]
            film_grade.folders(td, cuts)  # not finished yet: untouched
            raw = (folder / "0001.png").read_bytes()
            (folder / "done.json").write_text('{"number": 1, "frames": 2, "seconds": 1}')
            film_grade.folders(td, cuts)
            once = (folder / "0001.png").read_bytes()
            self.assertNotEqual(raw, once)
            film_grade.folders(td, cuts)
            self.assertEqual(once, (folder / "0001.png").read_bytes())
            self.assertEqual(list(folder.glob("*.graded")), [])


class Denoise(unittest.TestCase):
    def choose(self, cycles, environ):
        lines = []
        gpu = types.SimpleNamespace(type="CUDA", use=False)
        prefs = types.SimpleNamespace(refresh_devices=lambda: None, devices=[gpu])
        scene = types.SimpleNamespace(cycles=cycles)
        render_device.choose(
            prefs, scene, platform="win32", environ={"PLANFILM_DEVICE": "CUDA", **environ},
            log=lambda *a: lines.append(" ".join(a)),
        )
        return scene.cycles, lines

    def test_picture_is_cleaned_on_the_card(self):
        cycles, _ = self.choose(types.SimpleNamespace(denoising_use_gpu=False), {})
        self.assertTrue(cycles.denoising_use_gpu)

    def test_cpu_can_be_forced(self):
        cycles, _ = self.choose(types.SimpleNamespace(denoising_use_gpu=True), {"PLANFILM_DENOISE": "cpu"})
        self.assertFalse(cycles.denoising_use_gpu)

    def test_missing_setting_is_reported_not_skipped(self):
        _, lines = self.choose(types.SimpleNamespace(), {})
        self.assertTrue(any("denoising stays on the CPU" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
