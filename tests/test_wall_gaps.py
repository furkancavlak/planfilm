"""Doors and passages drawn as plain gaps, in walls drawn solid, grey and as two lines."""

import math
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from planfilm.reader import vision
from planfilm.shared.orient import door_center

PPM = 80
WIDTH, DEPTH = 10.0, 8.6
WALLS = [
    ((0, 0), (WIDTH, 0), 0.24),
    ((0, DEPTH), (WIDTH, DEPTH), 0.24),
    ((0, 0), (0, DEPTH), 0.24),
    ((WIDTH, 0), (WIDTH, DEPTH), 0.24),
    ((0, 3.6), (WIDTH, 3.6), 0.12),
    ((0, 5.0), (WIDTH, 5.0), 0.12),
    ((4.2, 0), (4.2, 3.6), 0.12),
    ((5.6, 5.0), (5.6, DEPTH), 0.12),
]
# Middle of the gap, direction of the wall, width and the side the leaf opens to.
WINDOWS = [((2.0, 0), (1, 0), 1.4), ((7.4, 0), (1, 0), 1.8), ((7.8, DEPTH), (1, 0), 1.4)]
DOORS = [
    ((0, 4.3), (0, 1), 0.9, (1, 0)),  # the front door, at the end of the hall
    ((2.6, DEPTH), (1, 0), 1.8, (0, -1)),  # a double door to the garden
    ((0.7, 5.0), (1, 0), 0.8, (0, 1)),  # close to the outer wall
    ((9.3, 5.0), (1, 0), 0.8, (0, 1)),
    ((5.0, 3.6), (1, 0), 0.8, (0, -1)),
]
PASSAGES = [((1.2, 3.6), (1, 0), 1.0)]  # a stub of wall on both sides


def at(x, y):
    return round(70 + x * PPM), round(70 + y * PPM)


def box(img, a, b, thick, shade, grow=0.0):
    (x0, x1), (y0, y1) = sorted((a[0], b[0])), sorted((a[1], b[1]))
    half = thick / 2
    dx, dy = (grow, half) if y0 == y1 else (half, grow)
    cv2.rectangle(img, at(x0 - dx, y0 - dy), at(x1 + dx, y1 + dy), shade, -1)


def ends(middle, along, width):
    (x, y), (u, v), half = middle, along, width / 2
    return (x - u * half, y - v * half), (x + u * half, y + v * half)


def leaf(img, hinge, tip, side):
    radius = math.dist(hinge, tip)
    to = ((tip[0] - hinge[0]) / radius, (tip[1] - hinge[1]) / radius)
    turns = np.linspace(0, math.pi / 2, 40)
    arc = [
        at(*(hinge[k] + radius * (to[k] * math.cos(t) + side[k] * math.sin(t)) for k in (0, 1)))
        for t in turns
    ]
    cv2.polylines(img, [np.array(arc)], False, 60, 1)
    cv2.line(img, at(*hinge), arc[-1], 15, 2)


def drawing(style):
    img = np.full((round(DEPTH * PPM) + 140, round(WIDTH * PPM) + 140), 255, np.uint8)
    for a, b, thick in WALLS:
        box(img, a, b, thick, 150 if style == "grey" else 15, grow=thick / 2)
    for middle, along, width, *_ in WINDOWS + DOORS + PASSAGES:
        a, b = ends(middle, along, width)
        thick = 0.27 if middle[0] in (0, WIDTH) or middle[1] in (0, DEPTH) else 0.15
        box(img, a, b, thick, 255)
    if style == "lines":
        solid = (img < 128).astype(np.uint8)
        img[cv2.erode(solid, np.ones((5, 5), np.uint8)) > 0] = 255
    for middle, along, width in WINDOWS:
        a, b = ends(middle, along, width)
        for off in (-0.11, 0, 0.11):
            cv2.line(img, at(a[0], a[1] + off), at(b[0], b[1] + off), 15, 1)
        for x, y in (a, b):
            cv2.line(img, at(x, y - 0.12), at(x, y + 0.12), 15, 1)
    for middle, along, width, side in DOORS:
        a, b = ends(middle, along, width)
        if width > 1.3:
            leaf(img, a, middle, side)
            leaf(img, b, middle, side)
        else:
            leaf(img, a, b, side)
    return img


class WallGapTests(unittest.TestCase):
    def read(self, img):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plan.png"
            cv2.imwrite(str(path), img)
            (floor,) = vision.analyze(path, WIDTH)["floors"]
        return floor

    def assert_all_found(self, floor):
        self.assertFalse(floor.get("approximate"))
        self.assertEqual(len({room["name"] for room in floor["rooms"]}), 5)
        found = [
            (o["kind"], *door_center(floor["walls"][o["wall"]], o["offset"]), o["width"])
            for o in floor["openings"]
        ]
        drawn = [("window", w[0], w[2]) for w in WINDOWS]
        drawn += [("door", d[0], d[2]) for d in DOORS]
        drawn += [("passage", p[0], p[2]) for p in PASSAGES]
        for kind, middle, width in drawn:
            with self.subTest(kind=kind, middle=middle):
                near = [f for f in found if math.dist(f[1:3], middle) < 0.3]
                self.assertEqual([f[0] for f in near], [kind])
                self.assertAlmostEqual(near[0][3], width, delta=0.3)
        self.assertEqual(len(found), len(drawn))

    def test_solid_walls(self):
        self.assert_all_found(self.read(drawing("solid")))

    def test_gap_against_a_crossing_wall_is_a_passage(self):
        img = drawing("solid")
        middle = (3.64, 3.6)
        box(img, *ends(middle, (1, 0), 1.0), 0.15, 255)
        floor = self.read(img)
        near = [
            o["kind"]
            for o in floor["openings"]
            if math.dist(door_center(floor["walls"][o["wall"]], o["offset"]), middle) < 0.3
        ]
        self.assertEqual(near, ["passage"])

    def test_two_entrances_without_leaves(self):
        img = np.full_like(drawing("solid"), 255)
        for a, b, thick in WALLS:
            box(img, a, b, thick, 15, grow=thick / 2)
        for middle, along in (((7.4, 0), (1, 0)), ((2.6, DEPTH), (1, 0))):
            box(img, *ends(middle, along, 1.0), 0.27, 255)
        kinds = [o["kind"] for o in self.read(img)["openings"]]
        self.assertEqual(kinds, ["door", "door"])

    def test_grey_walls(self):
        self.assert_all_found(self.read(drawing("grey")))

    def test_walls_of_two_lines(self):
        self.assert_all_found(self.read(drawing("lines")))


if __name__ == "__main__":
    unittest.main()
