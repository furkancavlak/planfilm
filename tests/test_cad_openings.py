import unittest

import cv2
import numpy as np

from planfilm.reader.cad_openings import close_returns, detect
from planfilm.reader.structure import Line

PPM = 50
ORIGIN = (40, 100)


def level():
    return {
        "walls": [[0, 0, 10, 0, 0.16]],
        "px_per_m": PPM,
        "source_box": [ORIGIN[0], ORIGIN[1], 0, 0],
        "height": 2.7,
    }


def wall_drawing(door=None, window=None, leaf=True, tag=None, dark_glass=False):
    image = np.full((300, 620), 255, np.uint8)
    x0, axis = ORIGIN
    top, bottom = axis - 4, axis + 4
    cuts = [span for span in (door, window) if span]
    edges = [x0] + [x0 + v * PPM for span in sorted(cuts) for v in span] + [x0 + 10 * PPM]
    for left, right in zip(edges[::2], edges[1::2]):
        cv2.line(image, (int(left), top), (int(right), top), 0, 2)
        cv2.line(image, (int(left), bottom), (int(right), bottom), 0, 2)
    for span in cuts:
        for v in span:
            cv2.line(image, (int(x0 + v * PPM), top), (int(x0 + v * PPM), bottom), 0, 2)
    if door:
        a, b = (int(x0 + v * PPM) for v in door)
        radius = b - a
        if leaf:
            cv2.line(image, (a, bottom), (a, bottom + radius), 0, 1)
        cv2.ellipse(image, (a, bottom), (radius, radius), 0, 0, 90, 0, 1)
    if window:
        a, b = (int(x0 + v * PPM) for v in window)
        rows = (top + 2, axis, bottom - 2) if dark_glass else (top, axis, bottom)
        for row in rows:
            cv2.line(image, (a, row), (b, row), 0, 2 if dark_glass else 1)
    if tag:
        a, b = (int(x0 + v * PPM) for v in tag)
        cv2.ellipse(image, ((a + b) // 2, bottom + 30), ((b - a) // 2, 14), 0, 0, 360, 0, 1)
    return image


class CadOpeningsTest(unittest.TestCase):
    def test_short_return_needs_door_evidence_and_does_not_edit_source(self):
        image = wall_drawing(door=(2, 2.9))
        sides = [Line(True, 134, 30, 160, 8), Line(True, 191, 100, 265, 8)]
        self.assertEqual(close_returns(wall_drawing(), sides, PPM), sides)
        result = close_returns(image, sides, PPM)
        self.assertEqual(len(result), 3)
        self.assertFalse(result[2].vertical)
        self.assertEqual(sides[1].start, 100)
        self.assertEqual(result[2].axis, 100)

    def test_rotating_and_reversing_a_wall_preserves_the_opening_centres(self):
        drawing = wall_drawing(door=(2, 2.9), window=(6, 7.2))
        floor = level()
        floor.update(walls=[[0, 10, 0, 0, 0.16]], source_box=[100, 40, 0, 0])
        detected = detect(drawing.T, floor)
        self.assertEqual([item["kind"] for item in detected], ["window", "door"])
        self.assertAlmostEqual(detected[0]["offset"], 3.4, delta=0.1)
        self.assertAlmostEqual(detected[1]["offset"], 7.55, delta=0.1)

    def test_plain_wall_has_no_openings(self):
        self.assertEqual(detect(wall_drawing(), level()), [])

    def test_door_with_swing_and_glazed_window(self):
        openings = detect(wall_drawing(door=(2.0, 2.9), window=(6.0, 7.2)), level())
        kinds = [(item["kind"], round(item["offset"], 1)) for item in openings]
        self.assertIn("door", [kind for kind, _ in kinds])
        self.assertIn("window", [kind for kind, _ in kinds])
        for item in openings:
            self.assertEqual(set(item), {"wall", "kind", "offset", "width", "sill", "height"})

    def test_arc_without_leaf_is_not_a_door(self):
        kinds = [
            item["kind"] for item in detect(wall_drawing(door=(2.0, 2.9), leaf=False), level())
        ]
        self.assertNotIn("door", kinds)

    def test_tag_ellipse_beside_gap_is_not_a_door(self):
        image = np.minimum(wall_drawing(door=(2.0, 2.9), leaf=False), wall_drawing(tag=(2.0, 2.9)))
        self.assertEqual([i for i in detect(image, level()) if i["kind"] == "door"], [])

    def test_dark_glass_inside_jambs_is_a_window(self):
        openings = detect(wall_drawing(window=(6.0, 7.2), dark_glass=True), level())
        self.assertEqual([item["kind"] for item in openings], ["window"])
        self.assertAlmostEqual(openings[0]["offset"], 6.6, delta=0.1)

    def test_missing_scale_returns_empty(self):
        self.assertEqual(detect(wall_drawing(), {"walls": []}), [])


if __name__ == "__main__":
    unittest.main()
