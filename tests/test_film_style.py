import copy
import json
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np

from planfilm.agents import contract as agents
from planfilm import film_style, grading, lighting, render_device
from planfilm.furniture import packs
from planfilm.landscape.environments import ENVIRONMENTS
from planfilm.materials import looks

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
        self.assertTrue(film_style.enabled(AVLU))
        self.assertFalse(film_style.enabled(film_style.apply(AVLU, "sade")))
        self.assertEqual(styled["look"]["facade"], "ege")
        agents.validate(styled)

    def test_unknown_or_empty_style_is_refused(self):
        for value in ("villa", None, 3, ["tasev"]):
            with self.assertRaises(ValueError):
                agents.validate({**AVLU, "film": value})

    def test_dress_fills_only_what_is_open(self):
        dressed = film_style.dress(AVLU)
        self.assertEqual((dressed["opening"], dressed["pack"]), ("staged", "iskandinav"))
        self.assertEqual(film_style.dress(dressed), dressed)
        self.assertEqual(film_style.dress({**AVLU, "look": {"facade": "ege"}})["pack"], "akdeniz")
        own = {**AVLU, "opening": "classic", "furnishing": "japandi"}
        self.assertEqual(film_style.dress(own), {**own, "look": {"facade": film_style.FACADE}})
        plain = {**AVLU, "film": "sade"}
        self.assertIs(film_style.dress(plain), plain)
        for pack in film_style.PACKS.values():
            self.assertIn(pack, packs.available())


class Samples(unittest.TestCase):
    def test_only_the_finished_edited_film_uses_fewer_samples(self):
        from planfilm.engine import tour_options

        styled = film_style.apply(AVLU)
        self.assertEqual(tour_options(styled, "final", edit=True), (1920, film_style.SAMPLES))
        self.assertEqual(tour_options(styled, "draft", edit=True), (960, 12))
        self.assertEqual(tour_options(styled, "final", walk=True), (1920, 48))
        self.assertEqual(tour_options({**AVLU, "film": "sade"}, "final", edit=True), (1920, 48))


class Light(unittest.TestCase):
    def test_every_garden_and_time_has_a_complete_light(self):
        self.assertLessEqual(set(lighting.GARDENS), set(ENVIRONMENTS))
        self.assertEqual(set(lighting.TIMES), set(looks.LIGHTS))
        for garden in ENVIRONMENTS:
            for time in looks.LIGHTS:
                plan = {"environment": garden, "look": {"light": time}}
                for inside in (False, True):
                    light = lighting.scene_light(plan, inside)
                    self.assertLessEqual({"elevation", "power", "color", "sky", "tint", "lamps"}, set(light))
                    self.assertGreaterEqual(light["elevation"], 20 if inside else 5)

    def test_gardens_differ_and_night_is_dark_everywhere(self):
        seen = [str(lighting.scene_light({"environment": g}, False)) for g in ENVIRONMENTS]
        self.assertGreaterEqual(len(set(seen)), len(lighting.GARDENS))
        for garden in ENVIRONMENTS:
            night = lighting.scene_light({"environment": garden, "look": {"light": "night"}}, False)
            self.assertLess(night["power"], 1)


class Sun(unittest.TestCase):
    def test_outer_windows_face_out_on_every_side(self):
        found = lighting.outer_windows(
            house([(0, 3, 1.0), (1, 3, 1.1), (2, 3, 1.2), (3, 3, 1.3)]), [[0, 0, 10, 6]]
        )
        self.assertEqual([(w, round(b) % 360) for w, b in found], [(1.0, 0), (1.1, 90), (1.2, 180), (1.3, 270)])

    def test_wall_direction_does_not_matter(self):
        level = house([(0, 3, 1.0)])
        level["walls"][0] = [10, 0, 0, 0, 0.2]
        self.assertEqual(round(lighting.outer_windows(level, [[0, 0, 10, 6]])[0][1]) % 360, 0)

    def test_sun_enters_through_a_window(self):
        for wall, facing in ((0, 0), (1, 90), (2, 180), (3, 270)):
            for yaw in (0, 45, 90, 180, 270):
                bearing = lighting.room_sun(house([(wall, 3, 1.4)]), 0, yaw)
                off = (bearing - facing + 180) % 360 - 180
                self.assertAlmostEqual(abs(off), 28)

    def test_room_without_windows_has_no_sun(self):
        self.assertIsNone(lighting.room_sun(house([]), 0, 0))

    def test_inner_window_is_not_a_sun_window(self):
        level = house([(4, 3, 1.4)])
        level["walls"].append([5, 0, 5, 6, 0.1])
        level["rooms"] = [
            {"name": "A", "kind": "living", "rect": [0, 0, 5, 6]},
            {"name": "B", "kind": "bedroom", "rect": [5, 0, 5, 6]},
        ]
        self.assertIsNone(lighting.room_sun(level, 0, 0))

    def test_the_front_in_an_inner_corner_gets_the_sun(self):
        # A wing comes forward on the right; the camera looks into the corner it makes.
        def level(wing):
            back, deep = [0, 0, 9, 5], 5 + wing
            walls = [[0, 0, 9, 0], [9, 0, 9, deep], [0, 0, 0, 5], [0, 5, 3, 5], [3, 5, 3, deep], [3, deep, 9, deep]]
            rooms = [{"rect": r, "kind": "living"} for r in (back, [3, 5, 6, wing])]
            return {"height": 3, "walls": [[*w, 0.2] for w in walls], "rooms": rooms}

        light = lighting.scene_light({}, False)
        corner = level(4), (-1, 12), 16, 26, light
        self.assertEqual(lighting.sun_side(*corner, -1), 1)
        self.assertEqual(lighting.sun_side(*corner, 1), 1)
        # A side wall beside the front turns the sun to its own side.
        beside = level(4), (-4, 17), 30, 26, light
        for side in (1, -1):
            self.assertEqual(lighting.sun_side(*beside, side), 1)
        # The front of the wing itself is sunny from both sides, so the film's side stays.
        for side in (1, -1):
            self.assertEqual(lighting.sun_side(level(4), (6, 20), 0, 26, light, side), side)
        # No wall in the picture: nothing to light.
        self.assertEqual(lighting.sun_side(level(4), (6, 20), 180, 26, light, -1), -1)


class Meter(unittest.TestCase):
    def settle(self, stops_of_room):
        exposure = 0.0
        for _ in range(3):
            level = min(1.0, 0.55 * 2 ** ((exposure + stops_of_room) / 2.2))
            exposure = lighting.meter([level] * 50, exposure)
        return min(1.0, 0.55 * 2 ** ((exposure + stops_of_room) / 2.2))

    def test_dark_and_bright_rooms_settle_near_the_target(self):
        for stops in (-1.0, 0.0, 1.5):
            self.assertAlmostEqual(self.settle(stops), lighting.METER["target"], delta=0.07)

    def test_exposure_stays_within_limits(self):
        exposure = 0.0
        for _ in range(9):
            exposure = lighting.meter([0.0], exposure)
        self.assertEqual(exposure, lighting.METER["high"])

    def test_burnt_highlights_pull_the_exposure_down(self):
        room = [0.3] * 90 + [0.95] * 10
        self.assertLess(lighting.meter(room, 0.0), 0)
        self.assertLess(lighting.meter(room, 0.0, None), 0)
        # Outside a dark picture stays as it is: only burnt walls are corrected.
        self.assertEqual(lighting.meter([0.3] * 100, 0.0, None), 0)


class Grade(unittest.TestCase):
    def test_grade_keeps_size_and_is_repeatable(self):
        picture = np.random.default_rng(1).integers(0, 255, (90, 160, 3), np.uint8)
        a = grading.grade(picture, "room", 3)
        self.assertEqual(a.shape, picture.shape)
        self.assertTrue(np.array_equal(a, grading.grade(picture, "room", 3)))

    def test_mid_grey_barely_moves(self):
        picture = np.full((90, 160, 3), 128, np.uint8)
        self.assertLess(abs(grading.grade(picture, "room")[30:60, 60:100].mean() - 128), 2)

    def test_grade_adds_no_visible_grain_and_no_bands(self):
        for width in (480, 960, 1920):
            wall = np.full((width * 9 // 16, width, 3), 150, np.uint8)
            middle = (slice(width // 5, width // 3), slice(width * 2 // 5, width * 3 // 5))
            step = grading.grade(wall, "room", 3)[middle].astype(float) - grading.grade(wall, "room", 4)[middle]
            self.assertLess(step.std(), 1.3)  # crawling dots measured 4.7 at draft size
            self.assertGreater(step.std(), 0.4)  # none at all would leave bands in the sky

    def test_folder_is_graded_once(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "setup-01"
            folder.mkdir()
            import cv2

            for n in (1, 2):
                cv2.imencode(".png", np.full((36, 64, 3), 200, np.uint8))[1].tofile(folder / f"{n:04}.png")
            cuts = [types.SimpleNamespace(number=1, subject="room")]
            grading.folders(td, cuts)  # not finished yet: untouched
            raw = (folder / "0001.png").read_bytes()
            (folder / "done.json").write_text('{"number": 1, "frames": 2, "seconds": 1}')
            grading.folders(td, cuts)
            once = (folder / "0001.png").read_bytes()
            self.assertNotEqual(raw, once)
            grading.folders(td, cuts)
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
