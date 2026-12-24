import unittest

import cv2
import numpy as np

from planfilm.reader import entry_evidence
from planfilm.shared import orient

PPM, ORIGIN = 50.0, 50


def px(metres):
    return int(round(ORIGIN + metres * PPM))


def house():
    """8 m square, 0.2 m walls; the bottom wall runs right to left (reversed)."""
    ink = np.zeros((560, 560), np.uint8)
    cv2.rectangle(ink, (px(0) - 5, px(0) - 5), (px(8) + 5, px(8) + 5), 255, -1)
    cv2.rectangle(ink, (px(0) + 5, px(0) + 5), (px(8) - 5, px(8) - 5), 0, -1)
    floor = {
        "height": 2.8,
        "walls": [[0, 0, 8, 0, 0.2], [8, 0, 8, 8, 0.2], [8, 8, 0, 8, 0.2], [0, 8, 0, 0, 0.2]],
        "rooms": [{"name": "Hall", "kind": "other", "rect": [0, 0, 8, 8]}],
        "openings": [],
        "px_per_m": PPM,
        "source_box": [ORIGIN, ORIGIN, px(8), px(8)],
    }
    return ink, floor


def gap(ink, a, b, y=8):
    ink[px(y) - 5 : px(y) + 6, px(a) : px(b)] = 0


def swing(ink, hinge_x, radius, start, y=8, leaf=True):
    centre = (px(hinge_x), px(y) - 5)
    r = int(round(radius * PPM))
    cv2.ellipse(ink, centre, (r, r), 0, start, start + 90, 255, 2)
    if leaf:
        cv2.line(ink, centre, (centre[0], centre[1] - r), 255, 2)


def scaled(ink, floor, factor):
    small = cv2.resize(ink, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    floor = dict(floor, px_per_m=floor["px_per_m"] * factor)
    floor["source_box"] = [v * factor for v in floor["source_box"]]
    return small, floor


def single():
    ink, floor = house()
    gap(ink, 2.55, 3.45)
    swing(ink, 2.55, 0.9, 270)
    return ink, floor


class EntryEvidenceTest(unittest.TestCase):
    def test_single_swing_on_reversed_wall(self):
        for factor in (1.0, 0.65):
            ink, floor = scaled(*single(), factor)
            doors = entry_evidence.detect(ink, floor)
            assert doors, "swing door not found"
            door = doors[0]
            assert door["wall"] == 2 and door["kind"] == "door"
            self.assertAlmostEqual(door["offset"], 5.0, delta=0.12)  # x = 3 m on an 8 -> 0 wall
            self.assertAlmostEqual(door["width"], 0.9, delta=0.15)
            assert orient.outward(floor, door) == 0

    def test_double_leaf(self):
        for factor in (1.0, 0.65):
            ink, floor = house()
            gap(ink, 3.2, 4.8)
            swing(ink, 3.2, 0.8, 270)
            swing(ink, 4.8, 0.8, 180)
            doors = entry_evidence.detect(*scaled(ink, floor, factor))
            assert doors and doors[0]["wall"] == 2
            self.assertAlmostEqual(8 - doors[0]["offset"], 4.0, delta=0.12)
            self.assertAlmostEqual(doors[0]["width"], 1.6, delta=0.2)

    def test_triangle_marker_beside_thickness_dip(self):
        ink, floor = house()
        gap(ink, 4.6, 5.4)
        for row in (px(8) - 3, px(8) + 3):
            ink[row, px(4.6) : px(5.4)] = 255
        tip = (px(5), px(8) + 14)
        pts = np.array([tip, (tip[0] - 8, tip[1] + 12), (tip[0] + 8, tip[1] + 12)], np.int32)
        cv2.fillPoly(ink, [pts], 255)
        doors = entry_evidence.detect(ink, floor)
        assert doors and doors[0]["wall"] == 2
        self.assertAlmostEqual(8 - doors[0]["offset"], 5.0, delta=0.12)

    def test_no_door_from_missing_wall_or_glazing_alone(self):
        ink, floor = house()
        gap(ink, 2.0, 3.0)
        gap(ink, 5.0, 6.2, y=0)
        for row in (px(0) - 3, px(0) + 3):
            ink[row, px(5.0) : px(6.2)] = 255
        assert entry_evidence.detect(ink, floor) == []

    def test_interior_swing_is_not_an_entrance(self):
        ink, floor = house()
        ink[px(0) : px(8), px(4) - 5 : px(4) + 6] = 255
        ink[px(3.0) : px(3.9), px(4) - 5 : px(4) + 6] = 0
        cv2.ellipse(ink, (px(4) + 5, px(3.0)), (45, 45), 0, 0, 90, 255, 2)
        floor["walls"].append([4, 0, 4, 8, 0.2])
        floor["rooms"] = [
            {"name": "A", "kind": "other", "rect": [0, 0, 4, 8]},
            {"name": "B", "kind": "other", "rect": [4, 0, 4, 8]},
        ]
        assert entry_evidence.detect(ink, floor) == []

    def test_bad_input_is_empty(self):
        assert entry_evidence.detect(np.zeros((10, 10), np.uint8), {"walls": []}) == []
