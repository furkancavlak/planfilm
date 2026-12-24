"""Thin CAD partitions that stop short of the room bounds still separate titled rooms."""

import unittest
from copy import deepcopy
from itertools import combinations
from unittest.mock import patch

import cv2
import numpy as np

from planfilm.reader import cad_rooms
from planfilm.reader import room_reader as reader

MARGIN = 30


def px(value, ppm):
    return round(MARGIN + value * ppm)


def canvas(width, height, ppm):
    return np.full((px(height, ppm) + MARGIN, px(width, ppm) + MARGIN), 255, np.uint8)


def ink(image, ppm, a, b, c, d, t=0.1):
    """Draw a thin double-line wall from (a, b) to (c, d) metres."""
    stroke = max(1, round(ppm / 45))
    for offset in (-t / 2, t / 2):
        if b == d:
            y = px(b + offset, ppm)
            cv2.line(image, (px(a, ppm), y), (px(c, ppm), y), 0, stroke)
        else:
            x = px(a + offset, ppm)
            cv2.line(image, (x, px(b, ppm)), (x, px(d, ppm)), 0, stroke)


def label(kind, name, x, y, ppm, score=115):
    return reader._Label(kind, name, score, MARGIN + x * ppm, MARGIN + y * ppm)


def area(rooms):
    return sum(r["rect"][2] * r["rect"][3] for r in rooms)


def edges(rect):
    x, y, w, h = rect
    return x, y, x + w, y + h


class Strip:
    """A narrow unit: bedroom over a bath, then kitchen and living, one traced room."""

    EXTERIOR = [[0, 0, 5, 0, 0.2], [0, 10, 5, 10, 0.2], [0, 0, 0, 10, 0.2], [5, 0, 5, 10, 0.2]]
    TRACED = [[2.0, 3.5, 5, 3.5, 0.1], [2.6, 5.3, 5, 5.3, 0.1]]

    def __init__(self, ppm=60, partition=(0, 1.1), bath_side=True):
        self.ppm = ppm
        self.image = canvas(5, 10, ppm)
        for a, b, c, d, t in self.EXTERIOR + self.TRACED:
            ink(self.image, ppm, a, b, c, d, t)
        if partition:
            # Untraced short face of the bedroom wall beside its door.
            ink(self.image, ppm, partition[0], 3.5, partition[1], 3.5)
        if bath_side:
            # Untraced bath wall below the bath door.
            ink(self.image, ppm, 2.6, 4.5, 2.6, 5.3)
        self.floor = {
            "source_box": [MARGIN, MARGIN, 5 * ppm, 10 * ppm],
            "px_per_m": ppm,
            "walls": deepcopy(self.EXTERIOR + self.TRACED),
            "openings": [],
            "rooms": [{"name": "Oda 1", "kind": "other", "rect": [0, 0, 5, 10]}],
        }
        self.labels = [
            label("bedroom", "Yatak odası", 2.5, 1.8, ppm),
            label("bath", "Banyo", 3.8, 4.4, ppm),
            label("kitchen", "Mutfak", 2.5, 6.5, ppm),
            label("living", "Salon", 2.5, 8.7, ppm),
        ]

    def read(self, **options):
        source = deepcopy(self.floor)
        with (
            patch.object(reader, "_tesseract", return_value=None),
            patch.object(reader, "_windows_languages", return_value=()),  # no real Windows query
            patch.object(reader, "_scan", return_value=list(self.labels)),
        ):
            result = reader.read_rooms(self.image, self.floor, 0, **options)
        assert self.floor == source
        return result


class CadRoomTests(unittest.TestCase):
    def assert_partition(self, rooms, total):
        self.assertAlmostEqual(area(rooms), total, 4)
        for a, b in combinations(rooms, 2):
            first, second = edges(a["rect"]), edges(b["rect"])
            w = min(first[2], second[2]) - max(first[0], second[0])
            h = min(first[3], second[3]) - max(first[1], second[1])
            self.assertFalse(w > 1e-6 and h > 1e-6, (a, b))

    def rect_of(self, rooms, kind):
        return [[round(v, 3) for v in r["rect"]] for r in rooms if r["kind"] == kind]

    def check_strip(self, ppm):
        plan = Strip(ppm)
        result = plan.read(open_plan=True)
        self.assert_partition(result, 50)
        self.assertEqual(self.rect_of(result, "bedroom"), [[0, 0, 5, 3.5]])
        self.assertEqual(self.rect_of(result, "bath"), [[2.6, 3.5, 2.4, 1.8]])
        self.assertEqual(len(self.rect_of(result, "kitchen")), 1)
        self.assertEqual(len(self.rect_of(result, "living")), 1)
        # The hall beside the bath has no title of its own and stays for review.
        self.assertEqual(
            [(r["name"], r["rect"]) for r in result if r["kind"] == "other"],
            [("Oda 1", [0, 3.5, 2.6, 1.8])],
        )

    def test_partial_partitions_split_bedroom_and_bath_from_living(self):
        self.check_strip(60)

    def test_reduced_copy_keeps_the_split(self):
        self.check_strip(39)  # 65 % of the drawing above

    def test_split_also_runs_without_open_plan_zoning(self):
        result = Strip().read()
        self.assertEqual(self.rect_of(result, "bedroom"), [[0, 0, 5, 3.5]])
        self.assertEqual(self.rect_of(result, "bath"), [[2.6, 3.5, 2.4, 1.8]])
        self.assert_partition(result, 50)

    def test_door_wider_than_a_doorway_is_not_closed(self):
        plan = Strip(partition=(0, 0.4))  # 1.6 m opening beside the traced wall
        result = plan.read(open_plan=True)
        self.assert_partition(result, 50)
        self.assertEqual(self.rect_of(result, "bath"), [[2.6, 3.5, 2.4, 1.8]])
        # No bedroom is made up: the remainder shares bedroom, kitchen and living titles.
        self.assertEqual(self.rect_of(result, "bedroom"), [])
        self.assertTrue(any(r["name"] == "Oda 1" for r in result))

    def test_no_printed_partition_changes_nothing(self):
        plan = Strip(partition=None, bath_side=False)
        result = plan.read(open_plan=True)
        self.assertEqual(result, plan.floor["rooms"])

    def test_paint_and_textured_sheets_are_left_as_read(self):
        plan = Strip()
        with patch.object(reader.textured_rooms, "applies", return_value=False):
            result = plan.read(textured=True)
        self.assertEqual([r["rect"] for r in result], [[0, 0, 5, 10]])

    def test_only_title_in_its_room_is_not_carved_into_a_nook(self):
        plan = Strip()
        plan.labels = [label("bath", "Banyo", 3.8, 4.4, plan.ppm)]
        split = cad_rooms.carve(plan.floor["rooms"], plan.floor, plan.image, 0, 0, plan.labels)
        self.assertTrue(split is None or split.rooms == plan.floor["rooms"])

    def test_untraced_side_without_ink_never_closes_a_cell(self):
        plan = Strip(bath_side=False)
        plan.floor["walls"].append([2.6, 4.5, 2.6, 5.3, 0.1])  # traced stub, no ink above
        evidence = cad_rooms._Evidence(plan.image, plan.floor, 0, 0)
        self.assertTrue(evidence.side("v", 2.6, 4.5, 5.3)[0])
        # A traced end beside a blank passage is not a printed partition.
        self.assertFalse(evidence.side("v", 2.6, 3.7, 5.3)[0])
        # The same span printed but untraced is a wall with a doorway.
        printed = Strip()
        evidence = cad_rooms._Evidence(printed.image, printed.floor, 0, 0)
        self.assertTrue(evidence.side("v", 2.6, 3.5, 5.3)[0])

    def test_weak_or_mixed_titles_do_not_carve(self):
        plan = Strip()
        weak = [
            label("bedroom", "Yatak odası", 2.5, 1.8, plan.ppm, score=95),
            label("bath", "Banyo", 3.8, 4.4, plan.ppm, score=95),
            label("living", "Salon", 2.5, 8.7, plan.ppm),
        ]
        split = cad_rooms.carve(plan.floor["rooms"], plan.floor, plan.image, 0, 0, weak)
        self.assertTrue(split is None or len(split.rooms) == 1)
        mixed = plan.labels + [label("closet", "Dolap", 4.5, 4.9, plan.ppm)]
        split = cad_rooms.carve(plan.floor["rooms"], plan.floor, plan.image, 0, 0, mixed)
        self.assertEqual(
            sorted(r["rect"] for r in split.rooms if r["name"] != "Oda 1"), [[0, 0, 5, 3.5]]
        )


class Hallway:
    """Bedroom, hallway and kitchen; an untitled bath closes off the hall's right end."""

    def __init__(self, ppm=50):
        self.ppm = ppm
        self.image = canvas(6, 6, ppm)
        walls = [
            [0, 0, 6, 0, 0.2],
            [0, 6, 6, 6, 0.2],
            [0, 0, 0, 6, 0.2],
            [6, 0, 6, 6, 0.2],
            [0, 2, 6, 2, 0.1],
            [1.5, 3.2, 3.5, 3.2, 0.1],
            [3.5, 2, 3.5, 3.0, 0.1],
            [3.5, 3.9, 6, 3.9, 0.1],
        ]
        for a, b, c, d, t in walls:
            ink(self.image, ppm, a, b, c, d, t)
        ink(self.image, ppm, 3.5, 3.0, 3.5, 3.9)  # untraced stub below the bath door
        self.floor = {
            "source_box": [MARGIN, MARGIN, 6 * ppm, 6 * ppm],
            "px_per_m": ppm,
            "walls": walls,
            "openings": [
                {"wall": 4, "kind": "door", "offset": 1.0, "width": 0.9},
                {"wall": 5, "kind": "door", "offset": 0.5, "width": 0.9},
                {"wall": 6, "kind": "door", "offset": 0.5, "width": 0.9},
            ],
            "rooms": [
                {"name": "Oda 1", "kind": "other", "rect": [0, 0, 6, 2]},
                {"name": "Oda 2", "kind": "other", "rect": [0, 2, 6, 1.2]},
                {"name": "Oda 3", "kind": "other", "rect": [0, 3.2, 6, 2.8]},
            ],
        }
        self.labels = [
            label("bedroom", "Yatak odası", 3, 1, ppm),
            label("kitchen", "Mutfak", 1.5, 4.8, ppm),
        ]
        self.bath = label("bath", "Banyo", 4.8, 2.9, ppm)


class UntitledCellTests(unittest.TestCase):
    def test_untitled_enclosed_cell_blocks_the_corridor_guess(self):
        plan = Hallway()
        split = cad_rooms.carve(
            plan.floor["rooms"], plan.floor, plan.image, 0, 0, plan.labels
        )
        self.assertEqual(split.rooms, plan.floor["rooms"])
        self.assertEqual(split.flagged, {1, 2})
        with (
            patch.object(reader, "_tesseract", return_value=None),
            patch.object(reader, "_windows_languages", return_value=()),  # no real Windows query
            patch.object(reader, "_scan", return_value=list(plan.labels)),
        ):
            result = reader.read_rooms(plan.image, plan.floor, 0)
        kinds = [(r["name"], r["kind"]) for r in result]
        self.assertIn(("Oda 2", "other"), kinds)
        self.assertNotIn(("Koridor", "hall"), kinds)

    def test_title_read_again_inside_the_cell_recovers_the_bath(self):
        plan = Hallway()
        boxes = []

        def reread(box):
            boxes.append(box)
            return [plan.bath]

        split = cad_rooms.carve(
            plan.floor["rooms"], plan.floor, plan.image, 0, 0, plan.labels, reread
        )
        self.assertEqual(len(boxes), 1)
        self.assertEqual(split.flagged, set())
        rects = {tuple(r["rect"]) for r in split.rooms}
        self.assertIn((3.5, 2, 2.5, 1.9), rects)
        self.assertIn((0, 2, 3.5, 1.2), rects)
        self.assertAlmostEqual(area(split.rooms), 36, 6)

    def test_read_rooms_names_the_bath_and_keeps_the_hall(self):
        plan = Hallway()
        target = (MARGIN + 3.5 * plan.ppm, MARGIN + 2 * plan.ppm)

        def crop(image, box, left, top, ppm):
            if abs(box[0] - target[0]) < 2 and abs(box[1] - target[1]) < 2:
                return [plan.bath]
            return []

        with (
            patch.object(reader, "_tesseract", return_value=("tesseract", "eng")),
            patch.object(reader, "_windows_languages", return_value=()),  # no real Windows query
            patch.object(reader, "_scan", return_value=list(plan.labels)),
            patch.object(reader, "_room_crop", side_effect=crop),
            patch.object(reader, "_mosaic_labels", return_value={}),
        ):
            result = reader.read_rooms(plan.image, plan.floor, 0, open_plan=True)
        named = {(r["kind"], tuple(r["rect"])) for r in result}
        self.assertIn(("bath", (3.5, 2, 2.5, 1.9)), named)
        self.assertIn(("hall", (0, 2, 3.5, 1.2)), named)
        self.assertEqual({r["kind"] for r in result if r["rect"][1] >= 3.2}, {"kitchen"})
        self.assertAlmostEqual(area(result), 36, 6)


class SubtractTests(unittest.TestCase):
    def test_remainder_is_tiled_exactly(self):
        pieces = cad_rooms._subtract((0, 0, 5, 10), [(0, 0, 5, 3.5), (2.6, 3.5, 5, 5.3)])
        self.assertEqual(pieces, [[0, 3.5, 2.6, 1.8], [0, 5.3, 5, 4.7]])
        self.assertEqual(cad_rooms._subtract((0, 0, 2, 2), []), [[0, 0, 2, 2]])


if __name__ == "__main__":
    unittest.main()
