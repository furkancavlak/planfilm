import copy
import json
import math
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import scene_stubs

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
        for value in ("saray", None, 3, ["tasev"]):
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
    def test_the_room_sun_is_gentler_than_the_facade_sun(self):
        day = lighting.scene_light({}, True)
        self.assertEqual((day["power"], day["elevation"], day["color"]), (2.6, 27, (1.0, 0.9, 0.76)))
        desert = {"environment": "vaha"}
        self.assertEqual(lighting.scene_light(desert, True)["power"], 2.6)
        self.assertEqual(lighting.scene_light(desert, False)["power"], 10.5)

    def test_the_eye_gets_used_to_the_house_on_the_way_in(self):
        steps = [lighting.indoors(d / 20) for d in range(-60, 61)]
        self.assertEqual((steps[0], steps[-1]), (0.0, 1.0))
        self.assertEqual(steps, sorted(steps))
        self.assertLess(max(b - a for a, b in zip(steps, steps[1:])), 0.05)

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
        expected = [(1.0, 0), (1.1, 90), (1.2, 180), (1.3, 270)]
        self.assertEqual([(w, round(b) % 360) for w, b in found], expected)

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
            walls = [
                [0, 0, 9, 0], [9, 0, 9, deep], [0, 0, 0, 5],
                [0, 5, 3, 5], [3, 5, 3, deep], [3, deep, 9, deep],
            ]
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


class RoomBalance(unittest.TestCase):
    day = lighting.scene_light({}, True)

    def test_an_open_room_needs_only_exposure(self):
        share, stops = lighting.room_balance([0.15] * 100, [0.6] * 100, self.day)
        self.assertEqual(share, 0)
        self.assertAlmostEqual(0.15 * self.day["exposure"] * 2 ** stops, 0.722)
        self.assertEqual(lighting.room_balance([10], [1], self.day), (0, lighting.METER["low"]))

    def test_more_shade_needs_more_window_light_at_the_same_limit(self):
        needed = 0.722 / (1.35 * 2 ** 2.8)
        for fraction in (0.04, 0.12):
            base = needed - 0.5 * fraction
            share, stops = lighting.room_balance([base] * 100, [0.5] * 100, self.day)
            self.assertAlmostEqual(share, fraction)
            self.assertEqual(stops, 2.8)
        self.assertEqual(lighting.room_balance([0], [0], self.day), (1, 2.8))

    def test_the_brightest_pixels_change_as_the_panels_come_up(self):
        base = [0.02] * 70 + [0.06] * 20 + [0.11] * 10
        fill = [0.4] * 70 + [0.01] * 20 + [0] * 10
        share, stops = lighting.room_balance(base, fill, self.day)
        self.assertAlmostEqual((0.02 + share * 0.4) * 1.35 * 2 ** stops, 0.722)

    def test_a_sun_patch_cannot_leave_the_rest_in_the_dark(self):
        base = [0.01] * 80 + [30] * 20
        share, stops = lighting.room_balance(base, [0.5] * 100, self.day)
        self.assertGreater(share, 0)
        self.assertAlmostEqual((0.01 + share * 0.5) * 1.35 * 2 ** stops, 0.722 / 2)

    def test_a_garden_behind_glass_cannot_leave_the_room_in_the_dark(self):
        base = [0.06] * 60 + [0.2] * 40
        share, stops = lighting.room_balance(base, [0.5] * 60 + [0] * 40, self.day)
        gain = 1.35 * 2 ** stops
        self.assertAlmostEqual(0.2 * gain, 0.722)  # the garden is not burnt for it
        self.assertAlmostEqual((0.06 + share * 0.5) * gain, 0.722 / 2)

    def test_a_windowless_room_keeps_its_ceiling_light(self):
        share, stops = lighting.room_balance([0.09] * 100, None, self.day)
        self.assertEqual(share, 1)
        self.assertAlmostEqual(0.09 * 1.35 * 2 ** stops, 0.722)

    def test_evening_preserves_the_lamps_and_its_own_target(self):
        for time, target in (("dusk", 0.337), ("night", 0.204)):
            light = lighting.scene_light({"look": {"light": time}}, True)
            share, stops = lighting.room_balance([0.1] * 100, None, light)
            self.assertEqual(share, 1)
            self.assertAlmostEqual(0.1 * light["exposure"] * 2 ** stops, target)


class RoomSetup(unittest.TestCase):
    def setUp(self):
        scene_stubs.isolate(self)
        self.blend = scene_stubs.load("lighting.blend_film")
        self.blend.sky = Mock()
        self.blend.sun = Mock()
        obj = types.SimpleNamespace
        self.image = obj(file_format="PNG", color_mode="RGB", color_depth="8")
        self.scene = obj(
            render=obj(image_settings=self.image, resolution_percentage=100, resolution_x=1920,
                       filepath="frame.png"),
            cycles=obj(film_exposure=1.35, use_denoising=False),
            view_settings=obj(exposure=0.3, use_white_balance=False),
            camera=obj(
                location=obj(x=1.0, y=-1.0, z=1.5), rotation_euler=obj(x=math.pi / 2, z=0.0),
                data=obj(lens=24.0, shift_y=0.0),
            ),
            objects={},
        )
        sizes = {"Window sky": 1.5, "Softbox": 2.1, "Softbox.001": 0.115, "Softbox.002": 0.19}
        for name, size in sizes.items():
            self.scene.objects[name] = obj(data=obj(size=size, animation_data_clear=Mock()))
        self.film = obj(
            plan={"floors": [house([(0, 3, 1.5)])]}, side=1, number=None, lit=None, night=None, panels={}, added=set(),
            lamps=dict.fromkeys(sizes, 10.0), show=Mock(),
        )
        self.window = self.scene.objects["Window sky"].data
        self.ceiling = self.scene.objects["Softbox"].data

    def test_windowless_and_evening_rooms_keep_large_panels(self):
        for time, window in (("day", False), ("night", True), ("dusk", True)):
            light = lighting.scene_light({"look": {"light": time}}, True)
            self.assertEqual(self.blend._lamps(self.scene, self.film, light, True, window), [])
            self.assertEqual(self.ceiling.energy, 10 * light["lamps"])
            self.assertEqual(self.window.energy, 10 * light["lamps"] if window else 0)

    def add_panels(self):
        """Set up a room twice, then the outside, in a house of two floors."""
        obj = types.SimpleNamespace
        group = obj(objects=[])

        def window_sky(model, level, density):
            data = obj(size=1.4, energy=20.0, animation_data_clear=Mock())
            lamp = obj(name=f"Window sky.{len(group.objects)}", data=data, location=obj(z=1.5))
            model.group.objects.append(lamp)
            self.scene.objects[lamp.name] = lamp

        rooms = obj(LIGHT_PRESETS={"day": obj(sky_color=(1, 1, 0.97), window_gain=1.5)},
                    SKY_FILL={"skyline": 9.0}, window_sky=window_sky)
        self.scene.collection = Mock()
        self.film.plan["floors"] *= 2
        self.film.added = None
        with patch.object(self.blend.bpy.data.collections, "new", return_value=group), \
                patch.object(lighting, "blend_rooms", rooms, create=True):
            for _ in range(2):
                panels = self.blend._lamps(
                    self.scene, self.film, lighting.scene_light({}, True), True, True)
            self.assertEqual(len(panels), 2)
            self.blend._lamps(self.scene, self.film, lighting.scene_light({}, False), False, False)
        self.assertEqual([o.data.energy for o in group.objects], [0] * len(group.objects))
        return group.objects

    def test_a_house_without_window_panels_gets_them_on_every_floor(self):
        del self.film.lamps["Window sky"]
        added = self.add_panels()
        self.assertEqual([o.location.z for o in added], [1.5, 4.5])
        self.assertEqual(self.film.lamps[added[0].name], 30)

    def test_only_the_floor_without_window_panels_gets_them(self):
        self.scene.objects["Window sky"].location = types.SimpleNamespace(z=1.5)
        added = self.add_panels()
        self.assertEqual([o.location.z for o in added], [4.5])
        self.assertGreater(self.window.energy, 0)

    def test_meter_once_then_apply_cycles_exposure_after_each_camera_change(self):
        obj = types.SimpleNamespace
        scene = self.scene
        keys = [1, 2]
        curve = obj(data_path="cycles.film_exposure", keyframe_points=keys)
        scene.animation_data = obj(action=obj(fcurves=[curve]))
        setup = obj(number=1, subject="room", floor=0, room=0, outside=False, frames=24)
        self.film.show.side_effect = lambda s, setup, i: setattr(s.cycles, "film_exposure", 0.1)
        shots = []

        def picture(write_still):
            self.assertFalse(keys)
            self.assertTrue(scene.cycles.use_denoising)
            self.assertEqual(scene.view_settings.exposure, 0)
            shots.append((self.image.file_format, scene.cycles.film_exposure, self.window.energy))

        self.blend.bpy.ops.render.render.side_effect = picture
        self.blend.bpy.data.images.load.side_effect = [
            obj(pixels=[v, v, v, 1]) for v in (0.02, 0.52, 0.94)
        ]
        for i in (0, 1):
            self.blend.place(scene, self.film, setup, i)
            self.assertAlmostEqual(scene.cycles.film_exposure, 1.35 * 2 ** (2.8 - 0.4))
            self.assertEqual(scene.view_settings.exposure, 0)
        self.assertEqual(self.film.show.call_count, 3)
        self.assertEqual(scene.view_settings.look, "AgX - High Contrast")
        self.assertEqual(scene.view_settings.white_balance_temperature, 4800)
        self.assertEqual(scene.view_settings.white_balance_tint, 8)
        self.assertEqual(len(shots), 3)
        self.assertEqual(shots[:2], [("OPEN_EXR", 1, 0), ("OPEN_EXR", 1, 16)])
        self.assertEqual(shots[2], ("PNG", 1.35 * 2 ** 2.8, self.window.energy))
        self.assertAlmostEqual(self.window.energy, 16 * (0.722 / (1.35 * 2 ** 2.8) - 0.02) / 0.5)
        self.assertEqual(self.ceiling.energy, 0)
        for name in ("Softbox.001", "Softbox.002"):
            self.assertEqual(scene.objects[name].data.energy, 16)
        outside = lighting.scene_light({}, False)
        self.blend._lamps(scene, self.film, outside, False, True)
        self.assertEqual((self.window.energy, self.ceiling.energy), (6, 6))

    def test_outside_still_uses_two_png_checks_at_the_preset_film_exposure(self):
        scene = self.scene
        light = lighting.scene_light({}, False)
        scene.cycles.film_exposure = light["exposure"]
        shots = []

        def picture(write_still):
            shots.append((self.image.file_format, scene.cycles.film_exposure, scene.view_settings.exposure))

        self.blend.bpy.ops.render.render.side_effect = picture
        self.blend.bpy.data.images.load.side_effect = [
            types.SimpleNamespace(pixels=[v, v, v, 1]) for v in (0.94, 0.6)
        ]
        _, stops = self.blend._meter(scene, light, False, [])
        self.assertEqual(len(shots), 2)
        self.assertEqual(shots[0], ("PNG", 0.95, 0))
        self.assertEqual(shots[1][:2], ("PNG", 0.95))
        self.assertAlmostEqual(shots[1][2], -0.6)
        self.assertAlmostEqual(stops, -0.6)

    def test_failure_at_any_picture_restores_settings_and_window_power(self):
        scene = self.scene
        light = lighting.scene_light({}, True)
        panels = self.blend._lamps(scene, self.film, light, True, True)
        self.blend.bpy.data.images.load.return_value.pixels = [0.02] * 4
        for index in range(3):
            self.blend.bpy.ops.render.render.side_effect = [None] * index + [RuntimeError()]
            with self.assertRaises(RuntimeError):
                self.blend._meter(scene, light, True, panels)
            self.assertEqual((scene.render.resolution_percentage, scene.render.filepath), (100, "frame.png"))
            self.assertEqual((self.image.file_format, self.image.color_depth), ("PNG", "8"))
            self.assertEqual((scene.cycles.film_exposure, scene.view_settings.exposure), (1.35, 0.3))
            self.assertFalse(scene.cycles.use_denoising)
            self.assertEqual(self.window.energy, 16)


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
            step = (grading.grade(wall, "room", 3)[middle].astype(float)
                    - grading.grade(wall, "room", 4)[middle])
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
