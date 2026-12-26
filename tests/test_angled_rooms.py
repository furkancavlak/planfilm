"""Confident titles on stepped oblique floors get a usable, wall-free zone."""

import math
import unittest
from copy import deepcopy
from itertools import combinations
from unittest.mock import patch

import cv2
import numpy as np

from planfilm.reader import angled_rooms as angled
from planfilm.reader import room_reader as reader

PPM = 40
SIZE = 480


def room(name, rect, kind="other"):
    return {"name": name, "kind": kind, "rect": [round(v, 6) for v in rect]}


def drawing(angle=30, side=280, partition=False):
    """A square room turned by ``angle`` with 6 px walls, tiled by 0.25 m strips."""
    image = np.full((SIZE, SIZE), 255, np.uint8)
    c = SIZE / 2
    t = math.radians(angle)
    corners = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        dx, dy = sx * side / 2, sy * side / 2
        x = c + dx * math.cos(t) - dy * math.sin(t)
        y = c + dx * math.sin(t) + dy * math.cos(t)
        corners.append((x, y))
    poly = np.round(corners).astype(np.int32)
    cv2.polylines(image, [poly], True, 0, 6)
    if partition:
        cv2.line(image, (240, 30), (240, 450), 0, 6)
    inside = np.zeros_like(image)
    cv2.fillPoly(inside, [poly], 255)
    rows = np.flatnonzero(inside.any(1))
    rooms = []
    for top in range(rows[0], rows[-1] + 1, 10):
        bottom = min(top + 10, rows[-1] + 1)
        xs = np.flatnonzero(inside[(top + bottom) // 2])
        if not len(xs):
            continue
        name = "Oda 1" if (top + bottom) / 2 < c else "Oda 2"
        rect = [xs[0] / PPM, top / PPM, (xs[-1] + 1 - xs[0]) / PPM, (bottom - top) / PPM]
        rooms.append(room(name, rect))
    return image, rooms


def floor_for(rooms):
    return {"source_box": [0, 0, SIZE, SIZE], "px_per_m": PPM, "rooms": rooms, "walls": []}


def corners(rect):
    a, b, w, h = rect
    return a, b, a + w, b + h


def bedroom_label(x=240, y=232, name="Yatak odası"):
    return reader._Label("bedroom", name, 121, x, y)


class AngledRoomTests(unittest.TestCase):
    def assert_same_union(self, before, after):
        rects_before = [r["rect"] for r in before]
        rects_after = [r["rect"] for r in after]
        for rect in rects_after:
            self.assertTrue(angled.covered(corners(rect), rects_before), rect)
        for rect in rects_before:
            self.assertTrue(angled.covered(corners(rect), rects_after), rect)
        for a, b in combinations(rects_after, 2):
            self.assertLess(angled._overlap_area(corners(a), b), 1e-9)
        self.assertAlmostEqual(
            sum(w * h for *_, w, h in rects_before), sum(w * h for *_, w, h in rects_after), 6
        )
        self.assertTrue(all(min(r[2:]) >= 0.001 for r in rects_after))

    def labeled(self, rooms, name="Yatak odası"):
        # The title fell into one strip and read_rooms spread it over that room's strips.
        return [
            dict(r, kind="bedroom", name=name) if r["name"] == "Oda 1" else dict(r) for r in rooms
        ]

    def test_bedroom_on_turned_floor_gets_wall_free_bed_zone_and_keeps_union(self):
        image, strips = drawing()
        rooms = self.labeled(strips)
        source = deepcopy(rooms)
        result = angled.refit(rooms, floor_for(strips), image, 0, 0, [bedroom_label()])
        self.assertEqual(rooms, source)
        self.assert_same_union(rooms, result)
        zones = [r for r in result if r["kind"] == "bedroom" and min(r["rect"][2:]) >= 2.9]
        self.assertEqual(len(zones), 1)
        a, b, w, h = zones[0]["rect"]
        self.assertGreaterEqual(max(w, h), 3.9)
        self.assertTrue(a < 6 < a + w and b < 5.8 < b + h)
        crop = image[
            math.ceil(b * PPM) : int((b + h) * PPM), math.ceil(a * PPM) : int((a + w) * PPM)
        ]
        self.assertFalse((crop < 120).any())
        self.assertLessEqual(len(result), 300)
        # Unread neighbours keep their own names; nothing is renamed outside the zone.
        self.assertEqual({r["name"] for r in result}, {r["name"] for r in rooms})

    def test_drawn_partition_bounds_the_zone(self):
        image, strips = drawing(partition=True)
        rooms = self.labeled(strips)
        result = angled.refit(rooms, floor_for(strips), image, 0, 0, [bedroom_label(300, 240)])
        self.assert_same_union(rooms, result)
        added = [r for r in result if r["kind"] == "bedroom" and min(r["rect"][2:]) >= 1.65]
        self.assertEqual(len(added), 1)
        a, _, w, h = added[0]["rect"]
        self.assertGreaterEqual(max(w, h), 2.76)
        self.assertGreaterEqual(a, 243 / PPM - 1e-6)

    def test_other_rooms_entries_and_garage_are_never_taken(self):
        image, strips = drawing()
        rooms = self.labeled(strips)
        below = [i for i, r in enumerate(rooms) if 7.0 < r["rect"][1] < 7.6]
        self.assertTrue(below)
        for i in below:
            rooms[i] = dict(rooms[i], name="Garaj", kind="other")
        result = angled.refit(rooms, floor_for(strips), image, 0, 0, [bedroom_label()])
        self.assert_same_union(rooms, result)
        garage = [r for r in rooms if r["name"] == "Garaj"]
        self.assertEqual([r for r in result if r["name"] == "Garaj"], garage)
        for zone in result:
            if zone["kind"] == "bedroom":
                for other in garage:
                    self.assertLess(
                        angled._overlap_area(corners(zone["rect"]), other["rect"]), 1e-9
                    )

    def test_title_inside_a_room_read_as_something_else_changes_nothing(self):
        image, strips = drawing()
        rooms = [dict(r, kind="bath", name="Banyo") if r["name"] == "Oda 1" else r for r in strips]
        self.assertEqual(
            angled.refit(rooms, floor_for(strips), image, 0, 0, [bedroom_label()]), rooms
        )

    def test_orthogonal_or_unstepped_floors_are_untouched(self):
        image, strips = drawing(angle=0)
        rooms = self.labeled(strips)
        self.assertIs(angled.refit(rooms, floor_for(strips), image, 0, 0, [bedroom_label()]), rooms)
        image, strips = drawing()
        rooms = self.labeled(strips)
        whole = [room("Oda 1", [3, 3, 6, 6])]
        self.assertIs(angled.refit(rooms, floor_for(whole), image, 0, 0, [bedroom_label()]), rooms)

    def test_weak_or_ambiguous_titles_are_ignored(self):
        image, strips = drawing()
        rooms = self.labeled(strips)
        weak = reader._Label("bedroom", "Yatak odası", 90, 240, 232)
        self.assertIs(angled.refit(rooms, floor_for(strips), image, 0, 0, [weak]), rooms)
        clash = [bedroom_label(), reader._Label("bath", "Banyo", 118, 250, 240)]
        self.assertIs(angled.refit(rooms, floor_for(strips), image, 0, 0, clash), rooms)

    def test_largest_rect_contains_seed_and_avoids_blocked_pixels(self):
        free = np.ones((200, 200), bool)
        free[:, 120:124] = False
        rank, (x0, y0, x1, y1) = angled.largest_rect(free, (60, 100), 40, "bedroom")
        self.assertEqual(rank, 2)
        self.assertTrue(x0 <= 60 < x1 and y0 <= 100 < y1)
        self.assertFalse((~free[y0:y1, x0:x1]).any())
        self.assertIsNone(angled.largest_rect(free, (121, 10), 40, "bedroom"))

    def test_carve_keeps_area_and_names(self):
        rooms = [
            room("Oda 1", [0, 0, 4, 2]),
            room("Oda 1", [0, 2, 4, 2]),
            room("Antre", [4, 0, 1, 4], "hall"),
        ]
        result = angled.carve(rooms, (1, 1, 3, 3.5), {0, 1}, "Yatak odası", "bedroom")
        self.assert_same_union(rooms, result)
        self.assertEqual(result[-1], rooms[-1])
        self.assertEqual(sum(r["name"] == "Yatak odası" for r in result), 1)


class StackedTitleTests(unittest.TestCase):
    def test_two_line_owners_suite_is_a_bedroom_not_an_ensuite(self):
        self.assertIsNone(reader._match("suite"))
        self.assertEqual(reader._match("ensuite")[:2], ("bath", "Ebeveyn banyosu"))
        lines = [
            [reader._Word("Vaulted", 10, 0, 60, 12, 90)],
            [reader._Word("Owners'", 8, 16, 66, 13, 88)],
            [reader._Word("Suite", 20, 33, 42, 13, 91)],
        ]
        self.assertEqual(list(reader._labels(lines, 0, 0, 1)), [])
        (tag,) = reader._stacked(lines, 0, 0, 1)
        self.assertEqual((tag.kind, tag.name), ("bedroom", "Ebeveyn yatak odası"))
        self.assertGreaterEqual(tag.score, angled._SCORE)
        one_line = [
            [reader._Word("Owner's", 0, 0, 60, 12, 90), reader._Word("Suite", 66, 0, 40, 12, 90)]
        ]
        self.assertEqual(
            {t.name for t in reader._labels(one_line, 0, 0, 1)}, {"Ebeveyn yatak odası"}
        )
        en_suite = [
            [reader._Word("En", 0, 0, 20, 12, 90), reader._Word("Suite", 26, 0, 40, 12, 90)]
        ]
        self.assertEqual({t.kind for t in reader._labels(en_suite, 0, 0, 1)}, {"bath"})

    def test_stacking_needs_centred_close_lines_and_never_repeats_room_words(self):
        far = [
            [reader._Word("Owners'", 8, 0, 66, 13, 88)],
            [reader._Word("Suite", 300, 60, 42, 13, 91)],
        ]
        self.assertEqual(list(reader._stacked(far, 0, 0, 1)), [])
        living = [
            [reader._Word("Living", 0, 0, 50, 12, 90)],
            [reader._Word("Room", 4, 16, 40, 12, 90)],
        ]
        self.assertEqual(list(reader._stacked(living, 0, 0, 1)), [])


class ReadRoomsIntegrationTests(unittest.TestCase):
    def test_read_rooms_gives_the_title_a_bed_zone_without_ocr_engine(self):
        image, strips = drawing()
        floor = floor_for(strips)
        source = deepcopy(floor)
        with (
            patch.object(reader, "_tesseract", return_value=None),
            patch.object(reader, "_windows_languages", return_value=()),  # no real Windows query
            patch.object(reader, "_scan", return_value=[bedroom_label()]),
        ):
            result = reader.read_rooms(image, floor, 0, open_plan=True)
        self.assertEqual(floor, source)
        self.assertTrue(any(r["kind"] == "bedroom" and min(r["rect"][2:]) >= 2.9 for r in result))
        AngledRoomTests.assert_same_union(self, strips, result)


if __name__ == "__main__":
    unittest.main()
