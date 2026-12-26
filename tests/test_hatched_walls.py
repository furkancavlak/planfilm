"""Walls drawn as two outlines with hatching between them."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from planfilm.reader import hatched_walls
from planfilm.reader.vision import analyze

PPM = 120
WIDTH = 11.0
# x, y, width and height in metres. The hall stands in the notch of an L-shaped house.
WALLS = [
    (5, 0, 6, 0.24),
    (10.76, 0, 0.24, 9),
    (0, 8.76, 11, 0.24),
    (0, 4.6, 0.24, 4.4),
    (0, 4.6, 5.24, 0.24),
    (5, 0, 0.24, 4.84),
    (2.4, 2.2, 0.24, 2.64),
    (2.4, 2.2, 2.84, 0.24),
    (5, 4.6, 6, 0.24),
    (3.4, 4.6, 0.14, 4.4),
    (7.6, 4.6, 0.14, 4.4),
]
# x, y, length, whether it runs down the sheet
DOORS = [(3.4, 2.2, 0.9, False), (2.42, 4.6, 0.85, False), (5, 3.3, 0.9, True)]
DOORS += [(4, 4.6, 0.85, False), (8.6, 4.6, 0.9, False)]
WINDOWS = [(7, 0, 1.8, False), (10.76, 1.2, 1.8, True), (10.76, 5.8, 1.5, True)]
WINDOWS += [(1, 8.76, 1.6, False), (5, 8.76, 1.4, False), (8.6, 8.76, 1.4, False)]


def draw(grey=None, slope=1, step=0.09):
    """An L-shaped house with five rooms, five doors and six windows."""
    margin = 100
    size = (round(WIDTH * PPM) + 2 * margin, 9 * PPM + 2 * margin)

    def box(x, y, w, h):
        return tuple(round(margin + v * PPM) for v in (x, y, x + w, y + h))

    mask = Image.new("L", size, 0)
    body = ImageDraw.Draw(mask)
    for wall in WALLS:
        body.rectangle(box(*wall), fill=255)
    for x, y, length, down in DOORS + WINDOWS:
        body.rectangle(box(x, y, 0.24, length) if down else box(x, y, length, 0.24), fill=0)
    solid = np.asarray(mask) > 0
    hatch = Image.new("L", size, grey or 255)
    strokes = ImageDraw.Draw(hatch)
    for at in range(-size[1] * 2, size[0] + size[1] * 2, round(step * PPM)):
        strokes.line((at, 0, at + slope * size[1], size[1]), fill=40, width=1)
    inner = np.asarray(mask.resize(size)) > 0
    core = inner.copy()
    for axis in (0, 1):
        for shift in (-3, 3):
            core &= np.roll(inner, shift, axis)
    sheet = np.full(solid.shape, 255, np.uint8)
    sheet[core] = np.asarray(hatch)[core]
    sheet[solid & ~core] = 30
    image = Image.fromarray(sheet)
    pen = ImageDraw.Draw(image)
    for x, y, length, down in WINDOWS:
        for part in (0, 0.33, 0.66, 1):
            d = part * 0.24
            line = (x + d, y, 0, length) if down else (x, y + d, length, 0)
            pen.line(box(*line), fill=30, width=2)
    for x, y, length, down in DOORS:
        r = length * PPM
        px, py = margin + x * PPM, margin + y * PPM
        if down:
            hinge = px + 0.24 * PPM, py + r
            pen.line((*hinge, hinge[0] + r, hinge[1]), fill=30, width=5)
            pen.arc((hinge[0] - r, hinge[1] - r, hinge[0] + r, hinge[1] + r), 270, 360, 30, 2)
        else:
            hinge = px, py + 0.24 * PPM
            pen.line((*hinge, hinge[0], hinge[1] + r), fill=30, width=5)
            pen.arc((hinge[0] - r, hinge[1] - r, hinge[0] + r, hinge[1] + r), 0, 90, 30, 2)
    return image


class HatchedWallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "plan.png"

    def read(self, image):
        image.save(self.path)
        plan = analyze(self.path, WIDTH)
        self.assertEqual(len(plan["floors"]), 1)
        return plan["floors"][0]

    def check(self, floor):
        self.assertFalse(floor.get("approximate"))
        self.assertEqual(len({room["name"] for room in floor["rooms"]}), 5)
        area = sum(w * h for _, _, w, h in (room["rect"] for room in floor["rooms"]))
        self.assertAlmostEqual(area, 76, delta=5)
        kinds = Counter(opening["kind"] for opening in floor["openings"])
        self.assertEqual((kinds["door"], kinds["window"]), (5, 6))

    def test_a_hatched_house_keeps_its_hall_doors_and_windows(self):
        self.check(self.read(draw()))

    def test_the_slope_and_a_grey_fill_do_not_matter(self):
        self.check(self.read(draw(slope=-1)))
        self.check(self.read(draw(grey=205, slope=1.7)))

    def test_a_small_copy_reads_the_same(self):
        image = draw(grey=205)
        small = image.resize([round(side * 0.5) for side in image.size], Image.LANCZOS)
        self.check(self.read(small))

    def test_solid_walls_and_boarded_floors_are_left_alone(self):
        plain = np.zeros((900, 1300), np.uint8)
        plain[100:800, 100:1200] = 255
        plain[124:776, 124:1176] = 0
        self.assertIsNone(hatched_walls.solid(plain, WIDTH))
        boards = plain.copy()
        for y in range(136, 776, 12):
            boards[y, 124:1176] = 255
        painted = hatched_walls.solid(boards, WIDTH)
        if painted:
            image, factor, _ = painted
            middle = image[round(450 * factor), round(300 * factor) : round(1000 * factor)]
            self.assertLess((middle > 200).mean(), 0.5)


if __name__ == "__main__":
    unittest.main()
