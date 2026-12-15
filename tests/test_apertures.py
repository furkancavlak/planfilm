"""Recognize supported opening marks while keeping sparse plans editable."""

import unittest
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw

from planfilm.agents import validate
from planfilm.apertures import detect_openings


def drawing():
    image = Image.new("L", (620, 320), 255)
    return image, ImageDraw.Draw(image)


def floor():
    return {
        "name": "Zemin",
        "height": 2.8,
        "walls": [[0, 1, 10.72, 1, 0.22]],
        "rooms": [],
        "openings": [],
        "items": [],
        "source_box": [40, 104, 536, 140],
        "px_per_m": 50,
    }


def marked_drawing():
    image, draw = drawing()
    for start, end in ((40, 109), (153, 249), (312, 379), (427, 576)):
        draw.rectangle((start, 149, end, 159), fill=0)
    draw.line((110, 154, 110, 110), fill=0, width=2)
    draw.arc((66, 110, 154, 198), 270, 360, fill=0, width=2)
    for y in (151, 154, 157):
        draw.line((250, y, 312, y), fill=0)
    return np.asarray(image)


class ApertureTests(unittest.TestCase):
    def test_recognizes_door_glass_and_clear_passage(self):
        level = floor()
        openings = detect_openings(marked_drawing(), level)
        self.assertEqual([item["kind"] for item in openings], ["door", "window", "passage"])
        for item, (offset, width) in zip(openings, ((1.84, 0.88), (4.82, 1.24), (7.26, 0.94))):
            self.assertEqual(item["wall"], 0)
            self.assertAlmostEqual(item["offset"], offset, delta=0.09)
            self.assertAlmostEqual(item["width"], width, delta=0.09)
        self.assertEqual(level["openings"], [])
        level["openings"] = openings
        validate({"version": 1, "name": "Açıklıklar", "floors": [level]})

    def test_rotated_reverse_wall_uses_distance_from_wall_start(self):
        level = floor()
        level["source_box"] = [104, 40, 140, 536]
        level["walls"] = [[1, 10.72, 1, 0, 0.22]]
        openings = detect_openings(255 - marked_drawing().T, level)
        self.assertEqual([item["kind"] for item in openings], ["passage", "window", "door"])
        for item, expected in zip(openings, (3.46, 5.90, 8.88)):
            self.assertAlmostEqual(item["offset"], expected, delta=0.09)

    def test_jpeg_double_leaf_is_one_door(self):
        image, draw = drawing()
        draw.rectangle((40, 149, 149, 159), fill=0)
        draw.rectangle((225, 149, 576, 159), fill=0)
        draw.line((150, 154, 150, 110), fill=0, width=2)
        draw.arc((106, 110, 194, 198), 270, 360, fill=0, width=2)
        draw.line((225, 154, 225, 122), fill=0, width=2)
        draw.arc((193, 122, 257, 186), 180, 270, fill=0, width=2)
        jpeg = BytesIO()
        image.save(jpeg, "JPEG", quality=60)
        jpeg.seek(0)
        with Image.open(jpeg) as raster:
            openings = detect_openings(np.asarray(raster), floor())
        (door,) = openings
        self.assertEqual(door["kind"], "door")
        self.assertAlmostEqual(door["offset"], 2.95, delta=0.09)
        self.assertAlmostEqual(door["width"], 1.50, delta=0.09)

    def test_glazing_stops_at_perpendicular_wall(self):
        image, draw = drawing()
        draw.rectangle((40, 149, 113, 159), fill=0)
        draw.rectangle((510, 149, 576, 159), fill=0)
        for y in (151, 154, 157):
            draw.line((114, y, 509, y), fill=0)
        draw.rectangle((307, 158, 317, 260), fill=0)
        level = floor()
        junction = (312 - level["source_box"][0]) / level["px_per_m"]
        level["walls"].append([junction, 1, junction, 3.12, 0.20])
        windows = [
            item
            for item in detect_openings(np.asarray(image), level)
            if item["wall"] == 0 and item["kind"] == "window"
        ]
        first, second = windows
        self.assertLessEqual(first["offset"] + first["width"] / 2, junction - 0.12)
        self.assertGreaterEqual(second["offset"] - second["width"] / 2, junction + 0.12)

    def test_glazing_requires_an_exterior_or_terrace_boundary(self):
        level = floor()
        for kind in ("bedroom", "stairs", "terrace"):
            with self.subTest(adjacent=kind):
                level["rooms"] = [
                    {"kind": "living", "name": "Salon", "rect": [0, 0, 10.72, 1]},
                    {"kind": kind, "name": "Diğer alan", "rect": [0, 1, 10.72, 2]},
                ]
                windows = [
                    item
                    for item in detect_openings(marked_drawing(), level)
                    if item["kind"] == "window"
                ]
                self.assertEqual(len(windows), 1 if kind == "terrace" else 0)

    def test_narrow_swing_is_not_counted_as_a_single_door(self):
        image, draw = drawing()
        draw.rectangle((40, 149, 149, 159), fill=0)
        draw.rectangle((174, 149, 576, 159), fill=0)
        draw.line((150, 154, 150, 131), fill=0, width=2)
        draw.arc((127, 131, 173, 177), 270, 360, fill=0, width=2)
        openings = detect_openings(np.asarray(image), floor())
        self.assertFalse(any(item["kind"] == "door" for item in openings))

    def test_solid_and_outline_walls_do_not_gain_openings(self):
        for appearance in ("solid", "outlined", "thin", "hatched"):
            with self.subTest(appearance=appearance):
                image, draw = drawing()
                if appearance == "solid":
                    draw.rectangle((40, 149, 576, 159), fill=0)
                elif appearance == "outlined":
                    draw.rectangle((40, 149, 576, 159), outline=0)
                elif appearance == "thin":
                    draw.line((40, 154, 260, 154), fill=0)
                    draw.line((315, 154, 576, 154), fill=0)
                else:
                    draw.rectangle((40, 149, 576, 159), outline=0)
                    for x in range(40, 565, 4):
                        draw.line((x, 159, x + 10, 149), fill=0)
                draw.line((400, 30, 400, 280), fill=0)
                self.assertEqual(detect_openings(np.asarray(image), floor()), [])


if __name__ == "__main__":
    unittest.main()
