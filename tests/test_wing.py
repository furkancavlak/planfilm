"""Open-wing recovery from raster evidence, at full and 65% resolution.

Synthetic drawings only: a closed main block with a south wing whose two side
walls were traced but whose short window-wall stubs were not, beside an open
balcony outlined by a hairline railing edge.
"""

import unittest

import cv2
import numpy as np

from planfilm.reader import vision, wing
from planfilm.reader.structure import Line

WALL, GLAZING, EDGE, FILL, DECK = 166, 110, 120, 45, 20


def _sheet(p, *, stubs=True, glazing=True, door=False, edge=True, side=None):
    """Return ink, traced lines and bounds for a plan drawn at ``p`` px/m."""

    def px(m):
        return int(round((m + 0.5) * p))

    ink = np.zeros((px(8.0), px(9.0)), np.uint8)

    def box(x0, y0, x1, y1, value):
        ink[px(y0) : max(px(y1), px(y0) + 1), px(x0) : max(px(x1), px(x0) + 1)] = value

    def hline(y, x0, x1, value):
        ink[px(y) : px(y) + 2, px(x0) : px(x1)] = value

    box(0, 0, 8, 4, FILL)
    box(4.5, 4, 8, 7.3, FILL)
    box(0.8, 4, 4.5, 7.48, DECK)
    for x0, y0, x1, y1 in (
        (-0.1, -0.1, 8.1, 0.1),
        (-0.1, 3.9, 8.1, 4.1),
        (-0.1, -0.1, 0.1, 4.1),
        (7.9, -0.1, 8.1, 7.5),
        (4.4, 3.9, 4.6, 7.5),
    ):
        box(x0, y0, x1, y1, WALL)
    if side is not None:
        box(4.4, 7.3, 8.1, 7.5, WALL)
    if stubs:
        box(4.4, 7.3, 5.3, 7.5, WALL)
        box(7.2, 7.3, 8.1, 7.5, WALL)
    if glazing:
        for y in (7.3, 7.48):
            hline(y, 5.3, 7.2, GLAZING)
        if door:
            box(5.8, 7.29, 6.7, 7.51, 0)
    ink[px(4) : px(7.5), px(0.8) : px(0.8) + 2] = EDGE
    if edge:
        hline(7.48, 0.8, 4.5, EDGE)

    t = round(0.2 * p)
    lines = [
        Line(False, px(0), px(0), px(8), t),
        Line(False, px(4), px(0), px(8), t),
        Line(True, px(0), px(0), px(4), t),
        Line(True, px(8), px(0), px(4), t),
        Line(True, px(4.5), px(4), px(7.5), t),
        Line(True, px(8), px(4), px(7.5), t),
        Line(True, px(0.8), px(4), px(7.5), max(1, round(0.05 * p))),
    ]
    if side is not None:
        lines.append(Line(False, px(7.4), px(4.5), px(8), t))
    bounds = (px(0), px(0), px(8), px(7.5))
    return ink, lines, bounds


def _shrink(ink, lines, bounds, factor):
    small = cv2.resize(ink, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    scaled = [
        Line(s.vertical, round(s.axis * factor), round(s.start * factor), round(s.end * factor),
             max(1, round(s.thickness * factor)))
        for s in lines
    ]
    return small, scaled, tuple(round(v * factor) for v in bounds)


def _variants(**kwargs):
    ink, lines, bounds = _sheet(100, **kwargs)
    yield "full", ink, lines, bounds, 100.0
    yield ("65%", *_shrink(ink, lines, bounds, 0.65), 65.0)


def _close(ink, lines, bounds, ppm):
    pieces, fallback = vision._rooms(lines, bounds)
    assert not fallback
    assert vision._incomplete_outline(lines, pieces, ppm)
    zones = {}
    result = vision._close_wings(ink, bounds, lines, [], zones, pieces, ppm)
    return (*result, zones)


class WingTest(unittest.TestCase):
    def test_window_wall_and_balcony_recovered(self):
        for label, ink, lines, bounds, ppm in _variants():
            with self.subTest(label):
                new, virtual, pieces, closed, zones = _close(ink, lines, bounds, ppm)
                walls = [c for c in closed if c.wall]
                decks = [c for c in closed if not c.wall]
                self.assertEqual(len(walls), 1)
                self.assertEqual(len(decks), 1)
                wall = walls[0].line
                self.assertFalse(wall.vertical)
                self.assertLessEqual(abs(wall.axis / ppm - 7.9), 0.06)
                self.assertIn(wall, new)
                self.assertEqual(len(new), len(lines) + 1)
                # The balcony is a separate terrace bounded by a divider, not a wall.
                self.assertNotIn(decks[0].line, new)
                self.assertIn(decks[0].line, virtual)
                self.assertEqual(list(zones.values()), [("Balkon", "terrace")])
                self.assertFalse(vision._incomplete_outline(new, pieces, ppm))
                self.assertGreaterEqual(len({piece[0] for piece in pieces}), 3)

    def test_doorway_between_stubs_is_kept(self):
        for label, ink, lines, bounds, ppm in _variants(door=True):
            with self.subTest(label):
                _, _, _, closed, _ = _close(ink, lines, bounds, ppm)
                self.assertEqual(sum(c.wall for c in closed), 1)

    def test_no_ink_keeps_wing_open_and_floor_approximate(self):
        for label, ink, lines, bounds, ppm in _variants(stubs=False, glazing=False, edge=False):
            with self.subTest(label):
                new, virtual, pieces, closed, zones = _close(ink, lines, bounds, ppm)
                self.assertEqual(closed, [])
                self.assertEqual(new, lines)
                self.assertEqual(zones, {})
                self.assertTrue(vision._incomplete_outline(new, pieces, ppm))

    def test_wide_unglazed_break_is_not_a_wall(self):
        for label, ink, lines, bounds, ppm in _variants(glazing=False, edge=False):
            with self.subTest(label):
                _, _, pieces, closed, _ = _close(ink, lines, bounds, ppm)
                self.assertEqual(closed, [])

    def test_glazing_without_corner_stubs_is_not_a_wall(self):
        for label, ink, lines, bounds, ppm in _variants(stubs=False):
            with self.subTest(label):
                _, _, pieces, closed, _ = _close(ink, lines, bounds, ppm)
                self.assertFalse(any(c.wall for c in closed))

    def test_missing_balcony_edge_stays_open(self):
        for label, ink, lines, bounds, ppm in _variants(edge=False):
            with self.subTest(label):
                new, _, pieces, closed, zones = _close(ink, lines, bounds, ppm)
                self.assertEqual([c.wall for c in closed], [True])
                self.assertEqual(zones, {})
                # The railing still lies outside every room; nothing invented for it.
                rail = next(s for s in new if s.vertical and s.thickness < 0.1 * ppm)
                self.assertGreater(wing.uncovered(rail, pieces, ppm), 2.5 * ppm)

    def test_traced_side_needs_no_closure(self):
        ink, lines, bounds = _sheet(100, side=True, edge=False)
        pieces, _ = vision._rooms(lines, bounds)
        found = wing.candidates(ink, lines, pieces, 100.0)
        self.assertFalse(any(c.wall for c in found))


def _toilet_floor(p, *, ratio=1.45, name="Oda 1", kind="other", size=(2.0, 2.5)):
    w, h = size
    ink = np.zeros((round((h + 1) * p), round((w + 1) * p)), np.uint8)
    x0 = y0 = round(0.5 * p)
    minor = 0.15 * p
    centre = (x0 + round(0.36 * p), y0 + round(1.2 * p))
    cv2.ellipse(ink, centre, (round(minor * ratio), round(minor)), 0, 0, 360, 150, 2)
    floor = {
        "px_per_m": float(p),
        "source_box": [x0, y0, w * p, h * p],
        "rooms": [{"name": name, "kind": kind, "rect": [0.0, 0.0, w, h]}],
    }
    return 255 - ink, floor


class ToiletCueTest(unittest.TestCase):
    def test_bowl_against_wall_names_small_room(self):
        for p in (100, 65):
            with self.subTest(p):
                gray, floor = _toilet_floor(p)
                self.assertEqual(wing.toilet_rooms(gray, floor), [0])

    def test_round_mark_is_not_a_toilet(self):
        gray, floor = _toilet_floor(100, ratio=1.0)
        self.assertEqual(wing.toilet_rooms(gray, floor), [])

    def test_named_or_large_rooms_untouched(self):
        gray, floor = _toilet_floor(100, name="Mutfak", kind="kitchen")
        self.assertEqual(wing.toilet_rooms(gray, floor), [])
        gray, floor = _toilet_floor(100, size=(4.0, 3.5))
        self.assertEqual(wing.toilet_rooms(gray, floor), [])


if __name__ == "__main__":
    unittest.main()
