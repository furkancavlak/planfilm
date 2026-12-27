"""Plans whose walls are filled or drawn as two lines, read from made-up houses."""

import math
import unittest
from unittest import mock

import cv2
import numpy as np

from planfilm.reader import room_reader, thick, vision
from tests.houses import house

PPM = 80
MARGIN = 70


def _point(x, y):
    return round(MARGIN + x * PPM), round(MARGIN + y * PPM)


def _draw(floor, style):
    """The ink of one storey: walls, panes, door leaves with their swing."""
    walls = [([*wall] + [0.15])[:5] for wall in floor["walls"]]
    size = [max(max(w[k], w[k + 2]) for w in walls) for k in (1, 0)]
    solid = np.zeros([round(v * PPM) + 2 * MARGIN for v in size], np.uint8)

    def along(wall, value):
        x, y, u, v = wall[:4]
        length = math.dist((x, y), (u, v))
        return x + (u - x) * value / length, y + (v - y) * value / length

    def block(wall, start, end, grow, value):
        thick_ = wall[4] / 2 + (0 if value else 0.02)
        flat = wall[1] == wall[3]
        (x, y), (u, v) = along(wall, start - grow), along(wall, end + grow)
        dx, dy = (0, thick_) if flat else (thick_, 0)
        cv2.rectangle(solid, _point(x - dx, y - dy), _point(u + dx, v + dy), value, -1)

    for wall in walls:
        block(wall, 0, math.dist(wall[:2], wall[2:4]), wall[4] / 2, 255)
    spans = []
    for opening in floor["openings"]:
        wall, half = walls[opening["wall"]], opening["width"] / 2
        spans.append((opening, wall, opening["offset"] - half, opening["offset"] + half))
        block(wall, *spans[-1][2:], 0, 0)
    if style == "hollow":
        ink = cv2.subtract(solid, cv2.erode(solid, np.ones((5, 5), np.uint8)))
    else:
        ink = np.where(solid > 0, 240 if style == "black" else 105, 0).astype(np.uint8)
    for opening, wall, start, end in spans:
        (x, y), (u, v) = along(wall, start), along(wall, end)
        flat = wall[1] == wall[3]
        side = np.array((0, 1) if flat else (1, 0))
        if opening["kind"] == "window":
            for step in (-wall[4] / 2 + 0.01, 0, wall[4] / 2 - 0.01):
                dx, dy = side * step
                cv2.line(ink, _point(x + dx, y + dy), _point(u + dx, v + dy), 240, 1)
            for a, b in ((x, y), (u, v)):
                dx, dy = side * wall[4] / 2
                cv2.line(ink, _point(a - dx, b - dy), _point(a + dx, b + dy), 240, 1)
        elif opening["kind"] == "door":
            middle = np.array(((x + u) / 2, (y + v) / 2))
            if not any(
                room["rect"][0] < a < room["rect"][0] + room["rect"][2]
                and room["rect"][1] < b < room["rect"][1] + room["rect"][3]
                for room in floor["rooms"]
                for a, b in [middle + side * 0.6]
            ):
                side = -side
            double = opening["width"] > 1.3
            reach = opening["width"] / (2 if double else 1)
            way = np.array((u - x, v - y)) / opening["width"]
            for hinge, turn in (((x, y), way), ((u, v), -way))[: 2 if double else 1]:
                hinge = np.array(hinge)
                cv2.line(ink, _point(*hinge), _point(*(hinge + side * reach)), 240, 2)
                arc = [
                    _point(*(hinge + reach * (turn * math.cos(k) + side * math.sin(k))))
                    for k in np.linspace(0, math.pi / 2, 40)
                ]
                cv2.polylines(ink, [np.array(arc)], False, 195, 1)
    left, top, right, bottom = map(int, vision._drawn(ink))
    return ink[top:bottom, left:right], size[1] + walls[0][4]


def _places(floor):
    """Whether a window, and where: every opening of a storey measured from its corner."""
    x0 = min(min(wall[0], wall[2]) for wall in floor["walls"])
    y0 = min(min(wall[1], wall[3]) for wall in floor["walls"])
    found = []
    for opening in floor["openings"]:
        x, y, u, v = floor["walls"][opening["wall"]][:4]
        part = opening["offset"] / math.dist((x, y), (u, v))
        spot = x + (u - x) * part - x0, y + (v - y) * part - y0
        found.append((opening["kind"] == "window", *spot))
    return found


def _wrong(truth, read):
    """The number of openings that were missed or made up."""
    left, missed = _places(read), 0
    for window, x, y in _places(truth):
        near = [p for p in left if p[0] == window and math.dist(p[1:], (x, y)) < 0.45]
        if near:
            left.remove(near[0])
        else:
            missed += 1
    return missed + len(left)


class ThickTest(unittest.TestCase):
    def setUp(self):
        # Only walls and openings are measured here; no name is written in these drawings.
        patch = mock.patch.object(room_reader, "_scan", lambda *a, **k: [])
        patch.start()
        self.addCleanup(patch.stop)

    def _read(self, seed, style):
        truth = house(seed)["floors"][0]
        ink, width = _draw(truth, style)
        plan = thick.read(ink, 1.0, width, style == "hollow")
        self.assertIsNotNone(plan, (seed, style))
        self.assertEqual(len(plan["floors"]), 1)
        return truth, plan["floors"][0]

    def test_every_room_door_and_window_is_found(self):
        for style in ("black", "grey", "hollow"):
            for seed in range(6):
                with self.subTest(style=style, seed=seed):
                    truth, read = self._read(seed, style)
                    self.assertEqual(_wrong(truth, read), 0)
                    names = {room["name"] for room in read["rooms"]}
                    self.assertEqual(len(names), len(truth["rooms"]))
                    self.assertFalse(read.get("approximate"))

    def test_the_whole_reader_uses_it(self):
        truth = house(3)["floors"][0]
        ink, width = _draw(truth, "black")
        plan = vision._trace_sheet(
            ink, 1.0, width, lambda: cv2.cvtColor(255 - ink, cv2.COLOR_GRAY2RGB)
        )
        self.assertEqual(_wrong(truth, plan["floors"][0]), 0)

    def _gap(self, paper, lines, swing):
        """A gap of 0.75 m in a wall 26 pixels thick on grey paper, with lines along it."""
        ink = np.full((500, 200), paper, np.uint8)
        ink[:190, 87:113] = ink[310:, 87:113] = 190
        for x in lines:
            ink[190:310, x : x + 2] = 150
        solid = (ink > 180).astype(np.uint8)
        sheet = thick._Sheet(ink, solid, solid, 160.0, 135.0, 15.0)
        line = thick.Line(True, 100, 0, 500, 26)
        found = []
        for strict in (False, True):
            seen = None if strict else swing
            with mock.patch.object(thick.cad_openings, "_swing", return_value=seen):
                found.append(thick._between(sheet, line, 190, 310, strict=strict))
        return found

    def test_the_grey_of_old_paper_is_no_line(self):
        # With the paper counted as drawn, letters beside a window look like the swing of a door.
        faint = (1.85, True, 1, False)
        self.assertEqual(self._gap(75, (88, 99, 110), faint), ["door", "window"])
        self.assertEqual(self._gap(75, (), None), ["sill", "blank"])
        self.assertEqual(self._gap(0, (88, 99, 110), None), ["window", "window"])

    def test_a_step_beside_the_wall_is_no_pane(self):
        self.assertEqual(self._gap(0, (81, 117), None)[1], "blank")

    def test_every_way_out_is_a_door_where_no_leaf_is_drawn(self):
        bar = lambda line, *gaps: thick._Bar(thick.Line(*line, 10), list(gaps))  # noqa: E731
        bars = [
            bar((False, 0, 0, 800), ("blank", 100, 190)),
            bar((False, 600, 0, 800), ("blank", 300, 390), ("blank", 500, 640)),
            bar((True, 0, 0, 600), ("leaf", 200, 300)),
            bar((True, 800, 0, 600)),
        ]
        walls = [[*b.line.coords(), 10] for b in bars]
        floor = dict(
            walls=[[v / 100 for v in wall] for wall in walls],
            rooms=[dict(name="Oda 1", kind="other", rect=[0, 0, 8, 6])],
        )
        kinds = lambda: [o["kind"] for o in thick._openings(floor, bars, 100)[0]]  # noqa: E731
        self.assertEqual(kinds(), ["door", "door", "passage", "window"])
        bars[3].gaps.append(("door", 200, 290))
        self.assertEqual(kinds(), ["passage", "passage", "passage", "window", "door"])

    def test_letters_across_a_room_are_no_door(self):
        ink = np.zeros((6 * PPM, 8 * PPM), np.uint8)
        for x, y, u, v in ((0, 0, 8, 0), (0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6)):
            cv2.line(ink, _at(x, y), _at(u, v), 240, 24)
        # Two wall stubs face each other over the whole room, with a title between them.
        for y in (0, 5):
            cv2.line(ink, (4 * PPM, y * PPM), (4 * PPM, (y + 1) * PPM), 240, 12)
        cv2.putText(ink, "LIVING ROOM", (2 * PPM, 3 * PPM), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 240, 3)
        plan = thick.read(ink, 1.0, 8.0)
        self.assertEqual({room["name"] for room in plan["floors"][0]["rooms"]}, {"Oda 1"})

    def test_a_wall_of_windows_and_piers_closes_its_room(self):
        ink = np.zeros((6 * PPM + 20, 9 * PPM + 20), np.uint8)

        def wall(x, y, u, v):
            cv2.rectangle(ink, _at(x, y), _at(u, v), 240, -1)

        wall(0, 0, 6, 0.24)
        wall(0, 5.76, 6, 6)
        wall(0, 0, 0.24, 6)
        wall(5.76, 0, 6, 1.5)
        wall(5.76, 2.7, 6, 6)
        # The porch: square piers with panes between them.
        for x, y in ((7.26, 0), (8.76, 0), (8.76, 1.9), (8.76, 3.8), (8.76, 5.76), (7.26, 5.76)):
            wall(x, y, x + 0.24, y + 0.24)
        for y in (0.02, 0.22, 5.78, 5.98):
            cv2.line(ink, _at(6, y), _at(8.9, y), 200, 1)
        for x in (8.78, 8.98):
            cv2.line(ink, _at(x, 0.1), _at(x, 5.9), 200, 1)
        plan = thick.read(ink, 1.0, 9.0)
        floor = plan["floors"][0]
        self.assertEqual(len({room["name"] for room in floor["rooms"]}), 2)
        self.assertGreaterEqual(sum(o["kind"] == "window" for o in floor["openings"]), 5)

    def _three(self, *top):
        """Three rooms side by side. The outer wall of the middle one is drawn as given."""
        ink = np.zeros((6 * PPM + 20, 14 * PPM + 20), np.uint8)
        for x, y, u, v in (
            (0, 0, 4.5, 0.24),
            (9.5, 0, 14, 0.24),
            (0, 5.76, 14, 6),
            (0, 0, 0.24, 6),
            (4.3, 0, 4.54, 6),
            (9.5, 0, 9.74, 6),
            (13.76, 0, 14, 6),
            *top,
        ):
            cv2.rectangle(ink, _at(x, y), _at(u, v), 240, -1)
        return ink

    def test_a_wall_of_a_sheet_that_lay_askew_still_closes_its_room(self):
        # The piece between two windows lies 7 cm lower than the wall on either side.
        ink = self._three((6.1, 0.07, 7.9, 0.31))
        for y in (0.03, 0.12, 0.21):
            for x, u in ((4.5, 6.1), (7.9, 9.5)):
                cv2.line(ink, _at(x, y), _at(u, y + 0.05), 200, 1)
        plan = thick.read(ink, 1.0, 14.0)
        self.assertEqual(len({room["name"] for room in plan["floors"][0]["rooms"]}), 3)
        self.assertFalse(any(vision.LOST in note for note in plan["notes"]))

    def test_a_large_room_that_could_not_be_closed_is_reported(self):
        plan = thick.read(self._three(), 1.0, 14.0)
        self.assertEqual(len({room["name"] for room in plan["floors"][0]["rooms"]}), 2)
        self.assertIn(f"Zemin · {vision.LOST}", plan["notes"])

    def test_a_court_without_walls_of_its_own_is_no_lost_room(self):
        rooms = [(i, *r) for i, r in enumerate(((0, 9, 0, 3), (0, 3, 3, 9), (6, 9, 3, 9)))]
        self.assertAlmostEqual(thick._hole(rooms, 1), 18, delta=0.5)
        self.assertEqual(thick._hole(rooms[:1], 1), 0)
        self.assertEqual(thick._hole([], 1), 0)

    def test_treads_between_two_walls_in_line_are_no_window(self):
        ink = np.zeros((6 * PPM + 20, 9 * PPM + 20), np.uint8)
        for x, y, u, v in (
            (0, 0, 9, 0.24),
            (0, 5.76, 9, 6),
            (0, 0, 0.24, 6),
            (8.76, 0, 9, 6),
            (3.3, 0, 3.54, 6),
            (5.5, 0, 5.74, 6),
            (0, 2.9, 3.4, 3.14),
            (5.6, 2.9, 9, 3.14),
        ):
            cv2.rectangle(ink, _at(x, y), _at(u, v), 240, -1)
        for y in (2.92, 3.02, 3.12):
            cv2.line(ink, _at(3.5, y), _at(5.5, y), 200, 1)
        floor = thick.read(ink, 1.0, 9.0)["floors"][0]
        self.assertEqual(len({room["name"] for room in floor["rooms"]}), 5)

    def test_a_drawing_without_filled_walls_is_left_to_the_other_reader(self):
        ink = np.zeros((400, 600), np.uint8)
        cv2.rectangle(ink, (20, 20), (580, 380), 240, 1)
        self.assertIsNone(thick.read(ink, 1.0, 9.0))


def _at(x, y):
    return round(x * PPM), round(y * PPM)


class NamesTest(unittest.TestCase):
    def _floor(self, *rooms):
        return {
            "px_per_m": 100,
            "source_box": [0, 0, 500, 300],
            "rooms": [dict(name=n, kind=k, rect=list(r)) for n, k, r in rooms],
        }

    def test_even_lines_in_a_small_room_are_a_stair(self):
        floor = self._floor(("Oda 1", "other", (0, 0, 5, 1.2)))
        ink = np.zeros((300, 500), np.uint8)
        for x in range(60, 460, 27):
            cv2.line(ink, (x, 0), (x, 120), 200, 1)
        self.assertTrue(thick._treads(ink, floor, floor["rooms"][0]))
        # Tiles have lines both ways.
        for y in range(15, 300, 27):
            cv2.line(ink, (0, y), (500, y), 200, 1)
        tiles = self._floor(("Oda 1", "other", (0, 0, 5, 3)))
        for x in range(60, 460, 27):
            cv2.line(ink, (x, 0), (x, 300), 200, 1)
        self.assertFalse(thick._treads(ink, tiles, tiles["rooms"][0]))

    def test_the_one_large_dining_room_is_the_living_room(self):
        rooms = self._floor(
            ("Yemek odası", "dining", (0, 0, 6, 4)), ("Oda 2", "other", (6, 0, 2, 2))
        )["rooms"]
        thick._living(rooms)
        self.assertEqual(rooms[0]["name"], "Salon")
        beside = self._floor(
            ("Yemek odası", "dining", (0, 0, 6, 4)), ("Oda 2", "other", (6, 0, 4, 4))
        )["rooms"]
        thick._living(beside)
        self.assertEqual(beside[0]["name"], "Yemek odası")

    def test_hand_lettered_titles(self):
        for text, name in (
            ("LIVIN6 RM", "Salon"),
            ("DIfllNG RM", "Yemek odası"),
            ("5UN PORCH", "Kış bahçesi"),
            ("BLD RM", "Yatak odası"),
        ):
            with self.subTest(text=text):
                words = text.split()
                line = [
                    room_reader._Word(word, 100 * i, 0, 90, 20, 60) for i, word in enumerate(words)
                ]
                found = room_reader._labels([line], 0, 0, 1)
                self.assertIn(name, {label.name for label in found})


if __name__ == "__main__":
    unittest.main()
