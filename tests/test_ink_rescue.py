import unittest

import cv2
import numpy as np

from planfilm.reader import ink_rescue
from planfilm.reader.structure import Line

T = 16  # wall thickness in pixels; 10 m over 800 px gives 80 px/m


def _walls(gray, walls, fill=0, outline=False):
    for x0, y0, x1, y1 in walls:
        a, b = (x0 - T // 2, y0 - T // 2), (x1 + T // 2 - 1, y1 + T // 2 - 1)
        cv2.rectangle(gray, a, b, fill, -1)
        if outline:
            cv2.rectangle(gray, a, b, 0, 2)


def _textured(walls, outline=False, fill=0):
    """Full-bleed floor and lawn texture: no wall contrasts with bare paper."""
    rng = np.random.default_rng(7)
    gray = rng.integers(105, 176, (700, 1000)).astype(np.uint8)
    for y in range(110, 600, 23):
        cv2.line(gray, (100, y), (900, y), 110, 1)
    _walls(gray, walls, fill, outline)
    return 255 - gray


FACADE = [
    (100, 100, 900, 100),
    (100, 100, 100, 600),
    (900, 100, 900, 600),
    (400, 100, 400, 600),
    (100, 600, 190 - T // 2, 600),
    (310 + T // 2, 600, 900, 600),
]

L_SHAPE = [
    (100, 100, 600, 100),
    (600, 100, 600, 300),
    (600, 300, 900, 300),
    (900, 300, 900, 600),
    (100, 600, 900, 600),
    (100, 100, 100, 600),
    (400, 100, 400, 600),
]


def _covered(pieces, x, y):
    return any(a <= x <= b and c <= y <= d for _, a, b, c, d in pieces)


class RescueTest(unittest.TestCase):
    def test_textured_facade_gap_gives_one_floor_and_opening(self):
        from planfilm.reader import vision

        result = ink_rescue.rescue(_textured(FACADE), 10.0)
        self.assertIsNotNone(result)
        candidate, panels, _, ppm = result
        self.assertEqual(len(panels), 1)
        self.assertAlmostEqual(ppm, 80, delta=4)
        bounds, lines = panels[0]
        found = ink_rescue.bridges(candidate, lines, ppm)
        self.assertEqual(len(found), 1)
        gap = found[0]
        self.assertFalse(gap.vertical)
        self.assertAlmostEqual(gap.axis, 600, delta=3)
        self.assertAlmostEqual(gap.length / ppm, 1.5, delta=0.2)
        pieces, approximate = vision._rooms(lines + found, bounds)
        self.assertFalse(approximate)
        self.assertTrue(_covered(pieces, 250, 350))
        self.assertTrue(_covered(pieces, 650, 350))

    def test_l_shaped_double_line_plan_leaves_notch_outside(self):
        from planfilm.reader import vision

        result = ink_rescue.rescue(_textured(L_SHAPE, outline=True, fill=60), 10.0)
        self.assertIsNotNone(result)
        candidate, panels, _, ppm = result
        self.assertEqual(len(panels), 1)
        bounds, lines = panels[0]
        found = ink_rescue.bridges(candidate, lines, ppm)
        self.assertEqual(found, [])
        pieces, approximate = vision._rooms(lines + found, bounds)
        self.assertFalse(approximate)
        self.assertFalse(_covered(pieces, 750, 200))
        self.assertTrue(_covered(pieces, 250, 350))
        self.assertTrue(_covered(pieces, 650, 450))

    def test_clean_closed_plan_is_kept(self):
        gray = np.full((700, 1000), 255, np.uint8)
        _walls(gray, FACADE[:4] + [(100, 600, 900, 600)])
        self.assertIsNone(ink_rescue.rescue(255 - gray, 10.0))

    def test_guards(self):
        self.assertIsNone(ink_rescue.rescue(np.zeros((700, 1000), np.uint8), 10.0))
        self.assertIsNone(ink_rescue.rescue(np.zeros((40, 40), np.uint8), 10.0))
        self.assertIsNone(ink_rescue.rescue(np.zeros((700, 1000), np.float32), 10.0))
        self.assertIsNone(ink_rescue.rescue(np.zeros((700, 1000), np.uint8), 0.5))


class BridgeTest(unittest.TestCase):
    LINES = [
        Line(False, 600, 100, 190, T),
        Line(False, 600, 310, 900, T),
        Line(True, 100, 100, 600, T),
        Line(True, 400, 100, 600, T),
        Line(True, 900, 100, 600, T),
    ]

    def _ink(self, lines):
        ink = np.zeros((700, 1000), np.uint8)
        for line in lines:
            a, b, c, d = line.coords()
            h = line.thickness // 2
            cv2.rectangle(ink, (a - h, b - h), (c + h - 1, d + h - 1), 255, -1)
        return ink

    def test_clean_gap_is_bridged(self):
        found = ink_rescue.bridges(self._ink(self.LINES), self.LINES, 80)
        spans = [(g.vertical, g.axis, g.start, g.end) for g in found]
        self.assertEqual(spans, [(False, 600, 190, 310)])

    def test_inked_gap_is_not_bridged(self):
        ink = self._ink(self.LINES)
        ink[592:608, 190:310] = 255
        self.assertEqual(ink_rescue.bridges(ink, self.LINES, 80), [])

    def test_wide_gap_and_crossing_wall_are_not_bridged(self):
        ink = self._ink(self.LINES)
        self.assertEqual(ink_rescue.bridges(ink, self.LINES, 30), [])
        crossing = self.LINES + [Line(True, 250, 400, 600, T)]
        self.assertEqual(ink_rescue.bridges(self._ink(crossing), crossing, 80), [])

    def test_unanchored_stub_is_not_bridged(self):
        lines = [Line(False, 300, 100, 190, T), Line(False, 300, 310, 600, T)]
        self.assertEqual(ink_rescue.bridges(self._ink(lines), lines, 80), [])


class FrameTest(unittest.TestCase):
    def test_sheet_border_without_joins_is_a_frame(self):
        lines = [
            Line(False, 2, 2, 990, 2),
            Line(True, 2, 2, 690, 2),
            Line(False, 300, 300, 420, 24),
            Line(True, 300, 300, 590, 24),
        ]
        self.assertTrue(ink_rescue.framed((2, 2, 990, 690), lines, 12))

    def test_plan_walls_are_not_a_frame(self):
        room = [line for line in BridgeTest.LINES if line.vertical] + [
            Line(False, 100, 100, 900, T),
            Line(False, 600, 100, 900, T),
        ]
        self.assertFalse(ink_rescue.framed((100, 100, 900, 600), room, 12))
        outline = [line for line in room if line.axis != 400 or not line.vertical]
        self.assertFalse(ink_rescue.framed((100, 100, 900, 600), outline, 12))


if __name__ == "__main__":
    unittest.main()
