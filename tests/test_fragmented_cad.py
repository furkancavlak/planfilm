"""Synthetic fragmented double-line CAD outlines: interrupted and stepped envelopes."""

import unittest
from unittest.mock import patch

import cv2
import numpy as np

from planfilm.reader import vision
from planfilm.reader.double_lines import trace, trace_outline
from planfilm.reader.structure import Line
from planfilm.reader.vision import _rescue, _rooms

WIDTH_M = 16.0  # 800 px at 50 px per metre


def _double(img, vertical, axis, start, end, gap=6):
    for off in (-gap // 2, gap // 2):
        if vertical:
            cv2.line(img, (axis + off, start), (axis + off, end), 255, 1)
        else:
            cv2.line(img, (start, axis + off), (end, axis + off), 255, 1)


def _draw(shape, walls):
    img = np.zeros(shape, np.uint8)
    for wall in walls:
        _double(img, *wall)
    return img


def _rectangle(entrance=True):
    """A 16 x 7 m box whose left facade may stop at a 1.2 m entrance."""
    left = [(True, 150, 197, 340), (True, 150, 400, 553)] if entrance else [(True, 150, 197, 553)]
    walls = left + [
        (False, 200, 147, 953),
        (False, 550, 147, 953),
        (True, 950, 197, 553),
        (True, 400, 200, 550),
        (True, 650, 200, 400),
        (False, 400, 650, 950),
    ]
    return _draw((700, 1100), walls), (150, 200, 950, 550)


def _ell():
    """An L with entrances in both recess walls and a door gap in a partition."""
    walls = [
        (False, 100, 147, 953),
        (True, 950, 97, 803),
        (False, 800, 447, 953),
        (True, 450, 447, 600),
        (True, 450, 680, 803),
        (False, 450, 147, 200),
        (False, 450, 270, 453),
        (True, 150, 97, 453),
        (True, 350, 100, 450),
        (True, 700, 100, 300),
        (True, 700, 360, 800),
        (False, 500, 700, 950),
    ]
    return _draw((900, 1100), walls), (150, 100, 950, 800)


def _close(got, expected, tol=3):
    return all(abs(a - b) <= tol for a, b in zip(got, expected))


def _analyze(img):
    with (
        patch.object(vision, "_load", return_value=(img, 1)),
        patch.object(vision, "_working_scale", side_effect=vision._NoPanel("yok")),
        patch.object(vision, "read_rooms", side_effect=lambda _, f, *args, **kw: f["rooms"]),
    ):
        return vision.analyze("unused", WIDTH_M)


class FragmentedOutlineTest(unittest.TestCase):
    def test_closed_rectangle_is_unchanged(self):
        img, bounds = _rectangle(entrance=False)
        plain = trace(img, WIDTH_M)
        self.assertIsNotNone(plain)
        self.assertTrue(_close(plain[0], bounds))
        self.assertEqual(trace_outline(img, WIDTH_M)[:2], plain)

    def test_interrupted_facade_is_chained(self):
        img, bounds = _rectangle()
        self.assertIsNone(trace(img, WIDTH_M))
        got, lines, gaps = trace_outline(img, WIDTH_M)
        self.assertTrue(_close(got, bounds))
        pieces, approximate = _rooms(lines, got)
        self.assertFalse(approximate)
        self.assertGreaterEqual(len({p[0] for p in pieces}), 3)
        # The entrance stays an opening candidate on the left facade.
        self.assertTrue(
            any(v and abs(a - 150) <= 3 and s <= 345 and e >= 395 for v, a, s, e in gaps)
        )

    def test_stepped_outline_keeps_its_recess(self):
        img, bounds = _ell()
        self.assertIsNone(trace(img, WIDTH_M))
        got, lines, gaps = trace_outline(img, WIDTH_M)
        self.assertTrue(_close(got, bounds))
        # The recess is not straightened: no wall closes the bounding box there.
        self.assertFalse(
            any(line.vertical and abs(line.axis - 150) <= 3 and line.end > 470 for line in lines)
        )
        self.assertFalse(
            any(
                not line.vertical and abs(line.axis - 800) <= 3 and line.start < 430
                for line in lines
            )
        )
        self.assertTrue(any(line.vertical and abs(line.axis - 450) <= 3 for line in lines))
        pieces, approximate = _rooms(lines, got)
        self.assertFalse(approximate)
        self.assertGreaterEqual(len({p[0] for p in pieces}), 3)
        self.assertGreaterEqual(len(gaps), 2)

    def test_entrances_become_doors_only_where_blank(self):
        for build, count in ((_rectangle, 1), (_ell, 2)):
            with self.subTest(plan=build.__name__):
                img, _ = build()
                floor = _analyze(img)["floors"][0]
                doors = [o for o in floor["openings"] if o["kind"] == "door"]
                self.assertGreaterEqual(len(doors), count)
                for door in doors:
                    self.assertTrue(0.6 <= door["width"] <= 2.6)
                    self.assertEqual(door["sill"], 0)
                    wall = floor["walls"][door["wall"]]
                    length = np.hypot(wall[2] - wall[0], wall[3] - wall[1])
                    self.assertTrue(0 < door["offset"] < length)
                self.assertGreaterEqual(len(floor["rooms"]), 3)
                self.assertEqual(len(floor["source_box"]), 4)

    def test_disjoint_fragments_are_not_merged(self):
        img, _ = _ell()
        inside = [
            ((150, 100, 450, 450), [Line(False, 100, 150, 450, 3), Line(True, 350, 100, 450, 3)]),
            ((450, 100, 950, 800), [Line(False, 500, 700, 950, 3), Line(True, 950, 100, 800, 3)]),
        ]
        self.assertIsNotNone(_rescue(img, WIDTH_M, inside, [[], []], 50, 1))
        outside = inside[:1] + [
            ((980, 600, 1090, 890), [Line(False, 650, 990, 1090, 3), Line(True, 1050, 600, 890, 3)])
        ]
        self.assertIsNone(_rescue(img, WIDTH_M, outside, [[], []], 50, 1))

    def test_blank_sheet_and_single_hairlines_stay_unread(self):
        self.assertIsNone(trace_outline(np.zeros((600, 800), np.uint8), WIDTH_M))
        single = np.zeros((900, 1100), np.uint8)
        cv2.rectangle(single, (150, 100), (950, 800), 255, 1)
        cv2.line(single, (500, 100), (500, 800), 255, 1)
        self.assertIsNone(trace_outline(single, WIDTH_M))


if __name__ == "__main__":
    unittest.main()
