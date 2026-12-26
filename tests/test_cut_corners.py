import math
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from planfilm.reader import cut_corners, vision

PPM = 80
WIDTH = 6.5


def at(x, y):
    return round(60 + x * PPM), round(60 + y * PPM)


def bar(img, a, b, thick, shade, grow=0):
    """A stroke with square ends."""
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    a, b = (a[0] - ux * grow, a[1] - uy * grow), (b[0] + ux * grow, b[1] + uy * grow)
    dx, dy = -uy * thick / 2, ux * thick / 2
    corners = [(a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), (b[0] - dx, b[1] - dy)]
    corners.append((a[0] - dx, a[1] - dy))
    cv2.fillPoly(img, [np.array([at(*corner) for corner in corners])], shade)


def wall(img, a, b, thick):
    bar(img, a, b, thick, 15, grow=thick / 2)


def door(img, hinge, leaf, tip, thick):
    """A gap in the wall from ``hinge`` to ``tip`` with a leaf and its arc."""
    bar(img, hinge, tip, thick + 0.03, 255)
    cv2.line(img, at(*hinge), at(*leaf), 15, 2)
    a, b = (math.degrees(math.atan2(p[1] - hinge[1], p[0] - hinge[0])) for p in (leaf, tip))
    if abs(a - b) > 180:
        a, b = (a + 360, b) if a < b else (a, b + 360)
    radius = round(math.dist(hinge, tip) * PPM)
    cv2.ellipse(img, at(*hinge), (radius, radius), 0, min(a, b), max(a, b), 60, 1)


def window(img, a, b, thick):
    bar(img, a, b, thick + 0.03, 255)
    half = thick / 2 - 0.01
    flat = a[1] == b[1]
    for move in (-half, 0, half):
        dx, dy = (0, move) if flat else (move, 0)
        cv2.line(img, at(a[0] + dx, a[1] + dy), at(b[0] + dx, b[1] + dy), 15, 1)


def house(cut=False):
    """Living room above, bath and hall in the middle, bedroom in a wing below."""
    img = np.full((round(10 * PPM) + 120, round(WIDTH * PPM) + 120), 255, np.uint8)
    outline = ((0, 0), (6.5, 0), (6.5, 10), (2.7, 10), (2.7, 7.1), (0, 7.1), (0, 0))
    for a, b in zip(outline, outline[1:]):
        wall(img, a, b, 0.25)
    wall(img, (0, 4.5), (6.5, 4.5), 0.12)
    wall(img, (2.7, 6), (6.5, 6), 0.12)
    wall(img, (2.75, 4.5), (2.75, 7.1), 0.12)
    door(img, (3, 4.5), (3, 3.55), (3.95, 4.5), 0.12)
    door(img, (6.15, 6), (6.15, 6.85), (5.3, 6), 0.12)
    door(img, (2.75, 4.85), (1.95, 4.85), (2.75, 5.65), 0.12)
    door(img, (6.5, 5.7), (5.55, 5.7), (6.5, 4.75), 0.25)
    window(img, (2.7, 0), (5, 0), 0.25)
    window(img, (3.7, 10), (5.6, 10), 0.25)
    window(img, (0, 5.4), (0, 6), 0.25)
    if cut:
        # The corner is empty ground behind a slanted wall with a pane in it.
        shape = np.array([at(-0.3, -0.3), at(1.6, -0.3), at(1.6, 0.0), at(0, 1.6), at(-0.3, 1.6)])
        cv2.fillPoly(img, [shape], 255)
        wall(img, (1.6, 0), (2.4, 0), 0.25)
        wall(img, (0, 1.6), (0, 2.4), 0.25)
        wall(img, (1.6, 0), (0, 1.6), 0.25)
        bar(img, (1.1, 0.5), (0.5, 1.1), 0.21, 255)
    return img


def read(img):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "plan.png"
        path.write_bytes(cv2.imencode(".png", img)[1].tobytes())
        return vision.analyze(path, WIDTH)


def doors(plan):
    """Where the doors are, in tenths of a metre."""
    floor = plan["floors"][0]
    result = []
    for opening in floor["openings"]:
        if opening["kind"] == "window":
            continue
        x, y, a, b, _ = floor["walls"][opening["wall"]]
        share = opening["offset"] / math.dist((x, y), (a, b))
        result.append((x + (a - x) * share, y + (b - y) * share))
    return sorted(result)


class CutCornerTest(unittest.TestCase):
    expected = [(2.75, 5.25), (3.45, 4.5), (5.7, 6.0), (6.5, 5.2)]

    def assert_doors(self, plan):
        found = doors(plan)
        self.assertEqual(len(found), len(self.expected), found)
        for a, b in zip(found, self.expected):
            self.assertLess(math.dist(a, b), 0.25, found)

    def test_gaps_between_solid_walls_become_doors(self):
        plan = read(house())
        self.assert_doors(plan)
        self.assertNotIn(vision.CUT_CORNER, plan["notes"])

    def test_house_with_a_cut_corner_keeps_its_rooms_and_doors(self):
        plan = read(house(cut=True))
        self.assert_doors(plan)
        self.assertEqual(len({room["name"] for room in plan["floors"][0]["rooms"]}), 4)
        self.assertIn(vision.CUT_CORNER, plan["notes"])

    def test_only_a_cut_corner_is_squared(self):
        self.assertIsNone(cut_corners.square(255 - house(), WIDTH))
        squared = cut_corners.square(255 - house(cut=True), WIDTH)
        x, y = at(0, 0)
        self.assertGreater(squared[y, x], 200)
        middle = at(0.8, 0.8)
        self.assertLess(squared[middle[1], middle[0]], 50)


if __name__ == "__main__":
    unittest.main()
