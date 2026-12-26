"""Synthetic tests. No user plans or third-party imagery required."""

import unittest
from unittest.mock import patch

import cv2
import numpy as np
from tests.test_solid_trace import _plan

from planfilm.agents import contract as agents, route
from planfilm.reader import painted_floor, recovery, vision
from planfilm.camera import tour
from planfilm.shared import orient
from planfilm.reader.structure import Line


class RecoveryTest(unittest.TestCase):
    def test_recessed_entry_and_source_scale(self):
        ink = _plan()
        triangle = np.array([[352, 465], [338, 480], [366, 480]], np.int32)
        cv2.fillPoly(ink, [triangle], 255)
        with patch.object(
            vision, "read_rooms", side_effect=lambda image, level, *a, **k: level["rooms"]
        ):
            plan = recovery.recover(
                ink, cv2.cvtColor(255 - ink, cv2.COLOR_GRAY2RGB), 0.5, 10.25, diagonal=False
            )
        agents.validate(plan)
        floor = plan["floors"][0]
        self.assertEqual(floor["source_box"], [120, 120, 1200, 840])
        self.assertAlmostEqual(floor["px_per_m"], 1200 / 10.25, places=4)
        doors = [o for o in floor["openings"] if orient.outward(floor, o) is not None]
        self.assertEqual(len(doors), 1)
        door = doors[0]
        x, y = orient.door_center(floor["walls"][door["wall"]], door["offset"])
        self.assertAlmostEqual(y, 6.56, places=2)
        self.assertAlmostEqual(x, 5.0, delta=0.25)

    def test_continuous_wall_is_not_an_opening(self):
        ink = np.zeros((300, 300), np.uint8)
        ink[145:156, 40:260] = 230
        lines = [Line(False, 150, 40, 260, 10)]
        floor = recovery._level(
            (40, 40, 260, 260), lines, [[1, 40, 260, 40, 150], [2, 40, 260, 150, 260]], 50.0
        )
        self.assertEqual(list(recovery._breaks(ink, floor, lines)), [])
        ink[145:156, 120:170] = 55
        (passage,) = recovery._breaks(ink, floor, lines)
        self.assertEqual(passage["kind"], "passage")
        self.assertAlmostEqual(passage["width"], 1)
        self.assertAlmostEqual(passage["offset"], 2.1)

    def test_tiling_preserves_area_and_room_labels(self):
        pieces = [[1, 4, 10, 0, 3], [1, 2, 12, 3, 5], [2, 12, 18, 3, 5], [1, 3, 11, 5, 7]]

        def paint(tiles):
            data = np.zeros((7, 18), np.uint8)
            for label, x0, x1, y0, y1 in tiles:
                self.assertFalse(data[y0:y1, x0:x1].any())
                data[y0:y1, x0:x1] = label
            return data

        result = painted_floor._retile(pieces)
        np.testing.assert_array_equal(paint(pieces), paint(result))
        self.assertIn([1, 4, 10, 0, 7], result)

    def test_inclined_wall_stays_solid_to_the_camera(self):
        floor = dict(
            name="Ground", walls=[[0, 0, 5, 5, 0.15]], rooms=[], height=3, items=[], openings=[]
        )
        plan = dict(version=1, name="Sample", floors=[floor])
        with self.assertRaises(ValueError):
            agents.validate(plan)
        floor["oblique"] = True
        window = dict(wall=0, offset=3.5, width=1, kind="window")
        floor["openings"] = [window]
        agents.validate(plan)
        with self.assertRaises(ValueError):
            tour._check_walls(floor, [(2, 3, 1.4), (3, 2, 1.4)])
        with self.assertRaises(ValueError):
            route._add_doors(floor, [dict(wall=0, offset=1)])
        window["kind"] = "door"
        self.assertIsNone(orient.outward(floor, window))
        with self.assertRaises(ValueError):
            agents.validate(plan)
        floor.update(openings=[], parapets=[0])
        with self.assertRaises(ValueError):
            agents.validate(plan)

    def test_a_clean_gap_beats_a_door_found_on_a_window(self):
        ink = np.zeros((400, 500), np.uint8)
        for x0, y0, x1, y1 in ((50, 50, 450, 58), (50, 50, 58, 350), (442, 50, 450, 350)):
            ink[y0:y1, x0:x1] = 240
        ink[342:351, 50:450] = 240
        ink[342:351, 150:195] = 0  # a clean gap
        ink[342:351, 300:350] = 0  # a window
        ink[[343, 346, 349], 300:350] = 100
        floor = dict(
            walls=[[0, 5.93, 8, 5.93, 0.18]],
            rooms=[dict(name="Oda 1", kind="other", rect=[0, 0, 8, 5.93])],
            source_box=[50, 50, 400, 300],
            px_per_m=50,
            height=3,
        )
        found = dict(wall=0, kind="door", offset=5.5, width=0.9)
        (door,) = recovery._blank_door(ink, floor, [found])
        self.assertEqual(door["kind"], "door")
        self.assertAlmostEqual(door["offset"], 2.45, delta=0.05)
        # A door drawn in a clean gap stays, and so does one without another gap.
        drawn = dict(found, offset=2.45)
        self.assertEqual(recovery._blank_door(ink, floor, [drawn]), [drawn])
        self.assertEqual(recovery._blank_door(ink, floor, [found, drawn]), [drawn, found])
        ink[342:351, 150:195] = 240
        self.assertEqual(recovery._blank_door(ink, floor, [found]), [found])

    def test_a_door_past_the_end_of_its_wall_does_not_fit(self):
        floor = dict(walls=[[0, 0, 0, 7.4, 0.2]])
        door = dict(wall=0, kind="door", offset=7.1, width=0.6)
        self.assertTrue(recovery._fits(floor, door))
        self.assertFalse(recovery._fits(floor, dict(door, offset=7.2)))
        self.assertFalse(recovery._fits(floor, dict(door, offset=0.2)))

    def test_a_bedroom_in_one_area_with_a_hall_has_run_together(self):
        areas = [
            dict(name="Oda 1", rect=[0, 0, 4, 3]),
            dict(name="Oda 1", rect=[0, 3, 8, 1]),
            dict(name="Oda 2", rect=[4, 0, 4, 3]),
        ]
        rooms = [
            dict(kind="bedroom", name="Yatak odası", rect=[0, 0, 4, 3]),
            dict(kind="hall", name="Hol", rect=[0, 3, 8, 1]),
            dict(kind="kitchen", name="Mutfak", rect=[4, 0, 4, 3]),
        ]
        self.assertTrue(recovery._run_together(areas, rooms))
        areas[1]["name"] = "Oda 3"
        self.assertFalse(recovery._run_together(areas, rooms))
        # A kitchen open to a living room is meant to be.
        areas[1]["name"], rooms[1]["kind"] = "Oda 2", "living"
        self.assertFalse(recovery._run_together(areas, rooms))

    def test_a_jamb_beyond_a_corner_shows_the_doorway(self):
        ink = np.zeros((300, 300), np.uint8)
        ink[20:116, 97:104] = 240  # an upright wall and its jamb beyond the corner
        ink[97:104, 20:104] = 240
        ink[157:164, 60:280] = 240
        lines = [
            Line(True, 100, 20, 100, 7),
            Line(False, 100, 20, 100, 7),
            Line(False, 160, 60, 280, 7),
        ]
        self.assertFalse(any(gap.vertical for gap in vision._doorways(lines, 50)))
        shut = [gap for gap in vision._doorways(recovery._with_jambs(ink, lines, 50), 50)]
        (gap,) = [gap for gap in shut if gap.vertical]
        self.assertEqual((gap.axis, gap.start, gap.end), (100, 115, 160))

    def test_matching_entries_require_a_party_wall(self):
        floor = dict(
            walls=[[2, 4, 2, 6, 0.16], [18, 4, 18, 6, 0.16]],
            rooms=[dict(kind="other", rect=[2, 0, 8, 9]), dict(kind="other", rect=[10, 0, 8, 9])],
            source_box=[0, 0, 1000, 450],
            px_per_m=50,
        )
        doors = [dict(wall=j, kind="door", offset=1, width=0.9) for j in (0, 1)]
        self.assertEqual(recovery._entries(floor, doors), doors[:1])
        floor["walls"].append([10, 0, 10, 9, 0.2])
        self.assertEqual(recovery._entries(floor, doors), doors)
        doors[1]["offset"] = 1.55
        self.assertEqual(recovery._entries(floor, doors), doors[:1])

    def test_oblique_glass_needs_evidence_between_jambs(self):
        ink = np.zeros((240, 240), np.uint8)
        cv2.line(ink, (30, 30), (210, 210), 255, 7)
        edge = [30, 30, 210, 210, 7]
        self.assertFalse(list(recovery._slant_windows(ink, edge, 45, 1)))
        cv2.line(ink, (90, 90), (148, 148), 145, 8)
        windows = list(recovery._slant_windows(ink, edge, 45, 1))
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0]["kind"], "window")
        self.assertAlmostEqual(windows[0]["offset"], 2.8, delta=0.15)

    def test_interior_partitions_exclude_the_exterior(self):
        ink = np.zeros((240, 240), np.uint8)
        cv2.line(ink, (40, 20), (210, 190), 255, 5)
        cv2.line(ink, (40, 100), (130, 190), 255, 5)
        out = painted_floor.partitions(ink, [[40, 20, 210, 190, 5]], 30, [[0, 0, 240, 0, 240]])
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(out[0][1] - out[0][0], 60, delta=5)
