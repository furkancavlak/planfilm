"""Synthetic tests for compact_rooms.refine. No user plans are required.

A 7.6 x 6.2 m studio is drawn with dark walls and light fixture glyphs. The
bathroom gap leaves bath, hall and living as one unnamed region, as an
unlabeled (numbers-only) monochrome sale plan traces.
"""

import copy
import json
import unittest
from itertools import combinations
from pathlib import Path

import cv2
import numpy as np

from planfilm.reader import compact_rooms
from planfilm.reader.compact_rooms import refine

MARGIN = 0.5
WIDTH, DEPTH = 7.6, 6.2


def _rooms():
    return [
        {"name": "Oda 1", "kind": "other", "rect": [0.0, 0.0, 7.6, 2.2]},
        {"name": "Oda 1", "kind": "other", "rect": [0.4, 2.2, 7.2, 0.6]},
        {"name": "Oda 1", "kind": "other", "rect": [0.0, 2.8, 7.6, 3.4]},
        {"name": "Oda 2", "kind": "other", "rect": [0.0, 2.2, 0.4, 0.6]},
    ]


def _plan(
    ppm=100.0,
    *,
    tub=True,
    wc=True,
    basin=True,
    arc=False,
    burners=4,
    counter=True,
    sink=True,
    gap_end=2.2,
    bath_burners=False,
):
    image = np.full(
        (round((DEPTH + 2 * MARGIN) * ppm), round((WIDTH + 2 * MARGIN) * ppm)), 255, np.uint8
    )

    def p(x, y):
        return round((MARGIN + x) * ppm), round((MARGIN + y) * ppm)

    def size(m):
        return max(1, round(m * ppm))

    pen = max(1, round(ppm / 60))
    light = 150
    walls = [
        [0.0, 0.0, WIDTH, 0.0, 0.4],
        [0.0, 0.0, 0.0, DEPTH, 0.4],
        [WIDTH, 0.0, WIDTH, DEPTH, 0.4],
        [0.0, DEPTH, WIDTH, DEPTH, 0.4],
        [3.2, 0.0, 3.2, 3.0, 0.16],
        [0.0, 2.95, gap_end, 2.95, 0.16],
    ]
    for a, b, c, d, t in walls:
        cv2.rectangle(
            image, p(min(a, c) - t / 2, min(b, d) - t / 2), p(max(a, c) + t / 2, max(b, d) + t / 2), 80, -1
        )
    cv2.rectangle(image, p(1.45, DEPTH - 0.21), p(2.35, DEPTH + 0.21), 255, -1)  # entry
    if tub:
        cv2.rectangle(image, p(0.35, 0.35), p(1.05, 1.85), light, pen)
    if wc:
        cv2.ellipse(image, p(2.4, 0.6), (size(0.24), size(0.18)), 0, 0, 360, light, pen)
        cv2.rectangle(image, p(2.7, 0.36), p(2.98, 0.84), light, pen)
    if basin:
        cv2.circle(image, p(1.6, 2.45), size(0.2), light, pen)
    if arc:
        hinge, radius = p(3.1, 2.95), size(0.8)
        for start in range(180, 270, 10):
            cv2.ellipse(image, hinge, (radius, radius), 0, start, start + 6, light, pen)
        cv2.line(image, hinge, p(3.1, 2.15), 110, pen)
    if bath_burners:
        for x, y in ((2.0, 1.4), (2.24, 1.4), (2.0, 1.64)):
            cv2.circle(image, p(x, y), size(0.08), light, pen)
    if counter:
        cv2.line(image, p(3.28, 0.8), p(7.4, 0.8), light, pen)
    for x, y in ((4.6, 0.38), (4.84, 0.38), (4.6, 0.62), (4.84, 0.62))[:burners]:
        cv2.circle(image, p(x, y), size(0.08), light, pen)
    if sink:
        cv2.ellipse(image, p(6.5, 0.5), (size(0.3), size(0.17)), 0, 0, 360, light, pen)
    # Living furniture that must not read as fixtures.
    cv2.rectangle(image, p(4.0, 3.2), p(6.2, 5.2), light, pen)
    cv2.circle(image, p(5.1, 4.2), size(0.4), light, pen)
    cv2.rectangle(image, p(6.5, 3.0), p(7.3, 5.1), light, pen)
    floor = {
        "name": "Zemin",
        "height": 3.05,
        "walls": walls,
        "rooms": _rooms(),
        "openings": [
            {"wall": 0, "kind": "window", "offset": 5.5, "width": 1.0, "sill": 0.86, "height": 1.38},
            {"wall": 3, "kind": "passage", "offset": 1.9, "width": 0.9, "sill": 0, "height": 2.18},
        ],
        "items": [],
        "px_per_m": ppm,
        "source_box": [MARGIN * ppm, MARGIN * ppm, WIDTH * ppm, DEPTH * ppm],
    }
    return image, floor


def _area(rect):
    return rect[2] * rect[3]


def _overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _named(rooms, name):
    return [room for room in rooms if room["name"] == name]


class CompactRoomsTest(unittest.TestCase):
    def assertPartition(self, before, after):
        self.assertAlmostEqual(
            sum(_area(r["rect"]) for r in before), sum(_area(r["rect"]) for r in after), places=3
        )
        for a, b in combinations(after, 2):
            self.assertLess(_overlap(a["rect"], b["rect"]), 1e-6)

    def assertSplit(self, ppm):
        image, floor = _plan(ppm)
        original = copy.deepcopy(floor["rooms"])
        rooms = refine(image, floor, floor["rooms"])
        self.assertEqual(floor["rooms"], original, "input must not be modified")
        self.assertPartition(original, rooms)
        bath = _named(rooms, "Banyo")
        self.assertTrue(bath)
        self.assertTrue(all(r["kind"] == "bath" for r in bath))
        for room in bath:
            x, y, w, h = room["rect"]
            self.assertTrue(x >= -1e-6 and y >= -1e-6 and x + w <= 3.2 + 1e-6 and y + h <= 2.95 + 1e-6)
        self.assertAlmostEqual(sum(_area(r["rect"]) for r in bath), 3.2 * 2.95 - 0.24, places=3)
        kitchen = _named(rooms, "Mutfak")
        self.assertEqual(len(kitchen), 1)
        self.assertEqual(kitchen[0]["kind"], "kitchen")
        x, y, w, h = kitchen[0]["rect"]
        self.assertAlmostEqual(x, 3.2, places=3)
        self.assertAlmostEqual(x + w, 7.6, places=3)
        self.assertAlmostEqual(y, 0.0, places=3)
        self.assertTrue(1.5 <= h <= 2.0, h)
        # The niche keeps its identity and the rest stays an unnamed shared room.
        self.assertEqual(_named(rooms, "Oda 2"), [original[3]])
        rest = _named(rooms, "Oda 1")
        self.assertGreater(sum(_area(r["rect"]) for r in rest), 25)
        self.assertTrue(all(r["kind"] == "other" for r in rest))
        self.assertTrue(all(set(r) == {"name", "kind", "rect"} for r in rooms))

    def test_bath_and_open_kitchen_from_glyphs(self):
        self.assertSplit(100.0)

    def test_larger_upload_resolution(self):
        self.assertSplit(165.0)

    def test_door_swing_supports_weaker_fixture_set(self):
        image, floor = _plan(tub=False, arc=True, burners=0, counter=False, sink=False)
        rooms = refine(image, floor, floor["rooms"])
        self.assertTrue(_named(rooms, "Banyo"))
        self.assertFalse(_named(rooms, "Mutfak"))

    def test_weak_fixtures_without_swing_change_nothing(self):
        image, floor = _plan(tub=False, burners=0, counter=False, sink=False)
        rooms = floor["rooms"]
        self.assertIs(refine(image, floor, rooms), rooms)

    def test_no_glyphs_change_nothing(self):
        image, floor = _plan(tub=False, wc=False, basin=False, burners=0, counter=False, sink=False)
        rooms = floor["rooms"]
        self.assertIs(refine(image, floor, rooms), rooms)

    def test_hob_inside_enclosure_is_not_a_bathroom(self):
        image, floor = _plan(bath_burners=True, burners=0, counter=False, sink=False)
        rooms = floor["rooms"]
        self.assertIs(refine(image, floor, rooms), rooms)

    def test_wide_gap_is_not_a_door(self):
        image, floor = _plan(gap_end=1.4)
        rooms = refine(image, floor, floor["rooms"])
        self.assertFalse(_named(rooms, "Banyo"))
        self.assertTrue(_named(rooms, "Mutfak"))

    def test_kitchen_needs_counter_line(self):
        image, floor = _plan(counter=False)
        rooms = refine(image, floor, floor["rooms"])
        self.assertTrue(_named(rooms, "Banyo"))
        self.assertFalse(_named(rooms, "Mutfak"))

    def test_two_burners_are_not_a_kitchen(self):
        image, floor = _plan(burners=2)
        rooms = refine(image, floor, floor["rooms"])
        self.assertFalse(_named(rooms, "Mutfak"))

    def test_identified_rooms_are_untouched(self):
        image, floor = _plan()
        rooms = copy.deepcopy(floor["rooms"])
        rooms[0].update(kind="living", name="Salon")
        self.assertIs(refine(image, floor, rooms), rooms)

    def test_uncertain_or_low_resolution_floors_are_untouched(self):
        image, floor = _plan()
        rooms = floor["rooms"]
        self.assertIs(refine(image, dict(floor, approximate=True), rooms), rooms)
        self.assertIs(refine(image, dict(floor, oblique=True), rooms), rooms)
        self.assertIs(refine(image, dict(floor, px_per_m=30.0), rooms), rooms)
        self.assertIs(refine(None, floor, rooms), rooms)

    def test_inverted_ink_is_read(self):
        image, floor = _plan()
        rooms = refine(255 - image, floor, floor["rooms"])
        self.assertTrue(_named(rooms, "Banyo"))
        self.assertTrue(_named(rooms, "Mutfak"))

    def test_large_floor_is_untouched(self):
        image, floor = _plan()
        rooms = copy.deepcopy(floor["rooms"])
        rooms[2]["rect"] = [0.0, 2.8, 7.6, 30.0]
        self.assertIs(refine(image, floor, rooms), rooms)

    def test_constants_are_public_module_level(self):
        self.assertEqual(compact_rooms.BATH, ("Banyo", "bath"))
        self.assertEqual(compact_rooms.KITCHEN, ("Mutfak", "kitchen"))


_SOURCE = Path(__file__).resolve().parent.parent / "reference" / "01-source.jpg"
_READ = _SOURCE.with_name("01-read.json")


@unittest.skipUnless(_SOURCE.exists() and _READ.exists(), "reference drawing not present")
class ReferenceStudioTest(unittest.TestCase):
    """Optional check on the local read-only evidence, at native source scale."""

    def test_studio_bath_and_kitchen(self):
        data = np.fromfile(str(_SOURCE), np.uint8)
        gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
        floor = json.loads(_READ.read_text(encoding="utf-8"))["barePlan"]["floors"][0]
        rooms = refine(gray, floor, floor["rooms"])
        bath = _named(rooms, "Banyo")
        kitchen = _named(rooms, "Mutfak")
        self.assertTrue(bath)
        self.assertTrue(all(r["rect"][0] + r["rect"][2] <= 3.3 and r["rect"][1] < 3.0 for r in bath))
        self.assertEqual(len(kitchen), 1)
        x, y, w, h = kitchen[0]["rect"]
        self.assertTrue(x >= 3.0 and y <= 0.1 and w >= 3.0 and h <= 2.2, kitchen[0]["rect"])
        self.assertEqual(_named(rooms, "Oda 2"), _named(floor["rooms"], "Oda 2"))


if __name__ == "__main__":
    unittest.main()
