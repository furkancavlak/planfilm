"""The sun reaches the room through real openings and lands in the film frame."""

import json
import math
import time
import unittest
from pathlib import Path

from planfilm.building import doors
from planfilm.camera import cinematography
from planfilm.lighting import room_sun, sun_path


def room():
    return {
        "height": 3,
        "walls": [[0, 0, 8, 0, 0.2], [8, 0, 8, 6, 0.2], [8, 6, 0, 6, 0.2], [0, 6, 0, 0, 0.2]],
        "rooms": [dict(name="Salon", kind="living", rect=[0, 0, 8, 6])],
        "openings": [dict(kind="window", wall=0, offset=2, width=1.6)],
    }


def patch(level, bearing, elevation, index=0):
    a = math.radians(bearing)
    ray = -math.sin(a), math.cos(a), math.tan(math.radians(elevation))
    walls = sun_path._walls(level)
    boxes = sun_path._boxes(level)
    return [
        point for window in cinematography.windows(level) if window["room"] == index
        for point in sun_path._patch(window, walls, level["height"], ray, boxes)
    ]


def avlu():
    path = Path(__file__).resolve().parents[1] / "examples/avlu.json"
    return json.loads(path.read_text(encoding="utf-8"))["floors"][0]


def stone_house():
    """Avlu with the dining table between the camera and the seating group."""
    level = avlu()
    level["items"] = [
        dict(kind="table", rect=[2.125, 4.3, 0.95, 2.2], tall=0.75, rotation=90),
        dict(kind="sofa", rect=[4.7793, 4.3338, 1.892, 0.7362], tall=0.793),
        dict(kind="coffee", rect=[5.25, 5.47, 0.95, 0.95], tall=0.36),
        dict(kind="chair", rect=[4.05, 5.705, 0.82, 0.78], tall=0.8, rotation=270, yaw=254),
        dict(kind="plant", rect=[3.76, 4.33, 0.517, 0.541], tall=1.55),
        dict(kind="tv", rect=[4.8253, 7.458, 1.8, 0.42], tall=0.52, rotation=180),
    ]
    for x, turn, angles in [(1.705, 270, [273, 268, 274]), (2.945, 90, [87, 94, 88])]:
        for y, yaw in zip([4.4733, 5.14, 5.8067], angles):
            chair = dict(kind="chair", rect=[x, y, 0.55, 0.52], tall=0.8, rotation=turn, yaw=yaw)
            level["items"].append(chair)
    return level


class Furniture(unittest.TestCase):
    def test_sun_stops_on_first_side_or_top(self):
        level = room()
        level["items"] = [
            dict(kind="cabinet", rect=[1, 3, 2, 1]),
            dict(kind="table", rect=[1, 1.5, 2, 2], tall=0.75),
        ]
        hits = patch(level, 0, 27)
        self.assertTrue(any(abs(y - 1.5) < 1e-6 and 0 < z < 0.75 for x, y, z, area in hits))
        self.assertTrue(any(y > 1.5 and abs(z - 0.75) < 1e-6 for x, y, z, area in hits))
        self.assertTrue(all(y < 3 and z > 0 for x, y, z, area in hits))

    def test_rect_includes_quarter_turn_but_not_extra_yaw(self):
        chair = dict(kind="chair", rect=[2, 1, 1, 3], rotation=90)
        boxes = sun_path._boxes({"items": [chair]})
        ray = (0, 2.5, 0.5), (1, 0, 0), 5
        self.assertAlmostEqual(sun_path._box_hit(boxes, *ray), 2)
        chair["yaw"] = 135
        tilted = sun_path._boxes({"items": [chair]})
        self.assertAlmostEqual(sun_path._box_hit(tilted, *ray), 2.5 - math.sqrt(0.5))

    def test_pendant_shades_at_its_height_and_table_accents_are_skipped(self):
        rect = [1, 1, 1, 1]
        boxes = sun_path._boxes({"items": [
            dict(kind="rug", rect=rect),
            dict(kind="accent", rect=rect, tall=0.25, z=0.75, on=0),
            dict(kind="accent", rect=rect, tall=0.42, z=1.66, mount="ceiling"),
            dict(kind="accent", rect=rect, tall=0.05),
        ]})
        self.assertEqual(len(boxes), 1)
        self.assertEqual(sun_path._box_hit(boxes, (0, 1.5, 0.9), (1, 0, 0), 4), 4)
        self.assertEqual(sun_path._box_hit(boxes, (0, 1.5, 1.8), (1, 0, 0), 4), 1)

    def test_camera_sees_near_face_but_not_far_face_or_floor_behind_it(self):
        boxes = sun_path._boxes({"items": [dict(kind="table", rect=[2, 2, 2, 1], tall=1)]})
        rects = [[0, 0, 6, 6]]
        args = [], rects, (3, 5, 1.5), 0, 20, 0, 0
        view = sun_path._view(*args, boxes)
        self.assertTrue(view(3, 3, 0.75))
        self.assertTrue(view(3, 2.5, 1))
        self.assertFalse(view(3, 2, 0.5))
        self.assertFalse(view(3, 1, 0))
        self.assertLess(sun_path._floor(rects, view), sun_path._floor(rects, sun_path._view(*args)))
        for height in (0.9, 1.4):
            perched = sun_path._view([], rects, (3, 2.5, height), 0, 20, -30, 0, boxes)
            self.assertTrue(perched(3, 0.5, 0))

    def test_stone_house_sun_reaches_visible_sofa_beyond_the_table(self):
        level = stone_house()
        eye, yaw, lens = (2.3568, 7.1662, 1.42), 28, 19
        shift = math.tan(math.radians(-6.50575)) * lens / 36
        rects = [level["rooms"][1]["rect"]]
        view = sun_path._view(sun_path._walls(level), rects, eye, yaw, lens, 0, shift, sun_path._boxes(level))

        def sofa(direction):
            return sum(
                area for x, y, z, area in patch(level, *direction, index=1)
                if 4.779 <= x <= 6.672 and 4.333 <= y <= 5.071 and 0 < z <= 0.794 and view(x, y, z)
            )

        self.assertEqual(sofa((279, 30)), 0)
        direction = sun_path.room_light(level, 1, eye, yaw, lens, 27, shift=shift)
        self.assertGreater(sofa(direction), 0.25)


class SunPath(unittest.TestCase):
    def test_patch_in_the_picture_where_the_fixed_slant_misses(self):
        level = room()
        eye = (6, 5.5, 1.5)

        def visible_floor(direction):
            # A level 24 mm lens looking straight up the sheet.
            return sum(
                area for x, y, z, area in patch(level, *direction)
                if abs(z) < 0.001 and abs(x - 6) * 24 < (5.5 - y) * 18 and 1.5 * 24 < (5.5 - y) * 18 * 9 / 16
            )

        old = room_sun(level, 0, 0), 27
        self.assertEqual(visible_floor(old), 0)
        self.assertGreater(visible_floor(sun_path.room_light(level, 0, eye, 0, 24, 27)), 0.3)

    def test_behind_or_below_the_camera_keeps_both_old_angles(self):
        level = room()
        for eye in ((2, 0.4, 1.5), (2, 1.5, 1.5)):
            self.assertEqual(sun_path.room_light(level, 0, eye, 0, 24, 27), (room_sun(level, 0, 0), 27))

    def test_tilt_and_vertical_shift_bring_the_floor_into_view(self):
        rects = [[0, 0, 8, 6]]
        args = [], rects, (4, 5, 1.5), 0, 24
        point = (4, 2, 0)
        self.assertFalse(sun_path._view(*args, 0, 0)(*point))
        self.assertTrue(sun_path._view(*args, -15, 0)(*point))
        self.assertTrue(sun_path._view(*args, 0, -0.1)(*point))

    def test_bright_foreground_is_worth_less_than_middle_distance(self):
        weight = sun_path._view([], [[0, 0, 8, 6]], (4, 5, 1.5), 0, 18, -35, 0)
        self.assertGreater(weight(4, 4, 0), 0)
        self.assertLess(weight(4, 4, 0), weight(4, 2, 0))

    def test_wall_stops_light_and_hides_its_lit_face_until_a_passage_opens(self):
        level = room()
        level["walls"].append([0, 0.8, 8, 0.8, 0.2])
        hits = patch(level, 0, 27)
        self.assertTrue(hits)
        self.assertTrue(all(0.79 < y <= 0.8 and 0 < z <= 1.5 for x, y, z, area in hits))
        eye = (6, 5.5, 1.5)
        old = room_sun(level, 0, 0), 27
        self.assertEqual(sun_path.room_light(level, 0, eye, 0, 24, 27), old)
        level["openings"].append(dict(wall=4, kind="passage", offset=4, width=5))
        self.assertNotEqual(sun_path.room_light(level, 0, eye, 0, 24, 27), old)

    def test_wing_shades_only_the_part_below_its_roof_line(self):
        level = room()
        full = patch(level, 0, 27)
        level["walls"].append([0, -2.5, 8, -2.5, 0.2])
        partial = patch(level, 0, 27)
        self.assertLess(len(partial), len(full))
        self.assertTrue(partial)
        self.assertTrue(all((y + 2.5) * math.tan(math.radians(27)) >= 3 for x, y, z, area in partial))
        level["openings"][0].update(sill=0.2, height=1.0)
        self.assertFalse(patch(level, 0, 27))

    def test_l_shaped_room_shares_windows_but_excludes_the_missing_corner(self):
        level = room()
        level["rooms"][0]["rect"] = [0, 0, 8, 2]
        level["rooms"].append(dict(name="Salon", kind="living", rect=[0, 2, 4, 4]))
        level["walls"][1:3] = [[8, 0, 8, 2, 0.2], [4, 6, 0, 6, 0.2]]
        level["walls"].extend([[8, 2, 4, 2, 0.2], [4, 2, 4, 6, 0.2]])
        eye = (2, 5.5, 1.5)
        direction = sun_path.room_light(level, 1, eye, 0, 24, 27)
        self.assertNotEqual(direction, (room_sun(level, 1, 0), 27))
        self.assertEqual(direction, sun_path.room_light(level, 0, eye, 0, 24, 27))
        rects = [r["rect"] for r in level["rooms"]]
        view = sun_path._view([], rects, eye, 45, 20, 0, 0)
        self.assertTrue(view(5, 1, 0))
        self.assertFalse(view(5, 3, 0))

    def test_no_outside_window(self):
        level = room()
        level["openings"].clear()
        self.assertIsNone(sun_path.room_light(level, 0, (4, 4, 1.5), 0, 24, 27))

    def test_wide_outside_doors_have_glass_and_the_front_door_has_not(self):
        level = room()
        level["openings"] = [dict(kind="door", wall=0, offset=2, width=w) for w in (1.6, 0.7, 0.9)] + level["openings"]
        self.assertEqual(doors.glass({"floors": [level]}), [[0, 2]])
        self.assertEqual(doors.glass({"floors": [level, level], "tour": {"entry": 0}}), [[2], [0, 2]])

    def test_sun_comes_through_a_glazed_garden_door_only(self):
        level = room()
        window = level["openings"][0]
        level["openings"] = [dict(kind="door", wall=0, offset=2, width=1.6)]
        view = (level, 0, (4, 4, 1.5), 0, 24, 27)
        self.assertIsNone(sun_path.room_light(*view))
        level["glass"] = [0]
        self.assertIsNotNone(sun_path.room_light(*view))
        (door,) = cinematography.windows(level, doors=True)
        self.assertEqual((door["sill"], door["head"]), (0, 2.18))
        self.assertEqual(cinematography.windows(level), [])
        # The windows come first, so a door never takes their share of the soft daylight.
        level["openings"].append({**window, "offset": 5})
        self.assertEqual([w["sill"] for w in cinematography.windows(level, doors=True)], [0.86, 0])

    def test_daylight_leaves_most_of_the_living_room_floor_in_shade(self):
        level = avlu()
        eye, yaw, lens = (3.966, 7.029, 1.42), -44, 19
        shift = math.tan(math.radians(-7.08)) * lens / 36
        rects = [level["rooms"][1]["rect"]]
        walls = sun_path._walls(level)
        weight = sun_path._view(walls, rects, eye, yaw, lens, 0, shift, sun_path._boxes(level))
        floor = sun_path._floor(rects, weight)
        direction = sun_path.room_light(level, 1, eye, yaw, lens, 28, shift=shift)
        lit = sum(area for x, y, z, area in patch(level, *direction, index=1) if z == 0 and weight(x, y, z))
        self.assertTrue(0.04 <= lit / floor <= 0.16)

    def test_avlu_rooms_are_fast_repeatable_and_follow_the_time_of_day(self):
        level = avlu()
        for index, eye, yaw, lens, pitch, elevation in (
            (1, (3.966, 7.029, 1.42), -44, 19, -7.08, 20),
            (2, (8.015, 4.055, 1.42), 58, 21, -9.3, 34),
        ):
            shift = math.tan(math.radians(pitch)) * lens / 36
            args = level, index, eye, yaw, lens, elevation
            start = time.perf_counter()
            result = sun_path.room_light(*args, shift=shift)
            self.assertLess(time.perf_counter() - start, 1)
            self.assertEqual(result, sun_path.room_light(*args, shift=shift))
            self.assertTrue(20 <= result[1] <= 34)
            self.assertLessEqual(abs(result[1] - elevation), 3)
