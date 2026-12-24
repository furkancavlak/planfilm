"""Synthetic sheets keep private plans out of the regression suite."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

from planfilm.studio.access import suggest_access, with_access
from planfilm.agents.contract import validate
from planfilm.agents.autolayout import suggest_layout
from planfilm.studio.daylight import suggest_windows, with_windows
from planfilm.reader.structure import Line, _stairwell, balconies
from planfilm.reader.symbols import _table, _twins, cues
from planfilm.reader.vision import _compact, _working_scale, analyze


class SecondaryGeometryTests(unittest.TestCase):
    def test_dense_sheet_retry_preserves_original_scale_and_rejects_changed_footprint(self):
        ink = np.zeros((300, 600), np.uint8)
        sheet = ([((30, 30, 570, 270), [None] * 11)], [{1: True}], 30)
        enlarged = ([((41, 41, 779, 369), [None] * 11)], [{1: True}], 41)
        with patch("planfilm.reader.vision._sheet", side_effect=[sheet, enlarged]):
            _, scale, result = _working_scale(ink, 1, 18)
        self.assertAlmostEqual(result[-1] / scale, 30)
        for bad in ((enlarged[0], [{}], 41), ([], [], 41), sheet):
            with patch("planfilm.reader.vision._sheet", side_effect=[sheet, bad]):
                image, scale, result = _working_scale(ink, 1, 18)
            self.assertIs(image, ink)
            self.assertEqual((scale, result), (1, sheet))

    def test_rail_and_transverse_decking_but_not_dimension_strings(self):
        ink = np.zeros((850, 740), np.uint8)
        panels = []
        rails = []
        for y in [50, 450]:
            panels.append(((80, y, 580, y + 300), [Line(True, 580, y, y + 300, 10)]))
            rails.extend([Line(True, 640, y + 30, y + 270, 1), Line(True, 678, y, y + 300, 1)])
            ink[y + 30 : y + 270, 640] = 255
            ink[y : y + 300, 678] = 255
        ink[80:321:6, 580:641] = 255
        ink[50:351:60, 641:679] = 255
        result = balconies(ink, panels, rails)
        for floor in result:
            self.assertEqual(floor[-1][0].axis, 640)
        # An aligned storey with no outside line must not inherit a deck.
        self.assertEqual(balconies(ink, panels, rails[:2])[1], {})
        ink[80:321, 580:640] = 0
        self.assertEqual(balconies(ink, panels, rails), [{}, {}])

    def test_full_trace_counts_rail_in_width(self):
        image = np.full((450, 740), 255, np.uint8)
        cv2.rectangle(image, (80, 70), (580, 370), 0, 9)
        cv2.line(image, (640, 90), (640, 346), 0, 1)
        for y in range(90, 347, 8):
            cv2.line(image, (580, y), (640, y), 0, 1)
        with (
            TemporaryDirectory() as folder,
            patch("planfilm.reader.vision.read_rooms", side_effect=lambda gray, f, i: f["rooms"]),
        ):
            path = Path(folder) / "plan.png"
            Image.fromarray(image).save(path)
            floor = analyze(path, 14)["floors"][0]
            self.assertAlmostEqual(floor["px_per_m"], 40, delta=0.12)
            self.assertEqual(len(floor["parapets"]), 3)
            self.assertEqual(sum(r["kind"] == "terrace" for r in floor["rooms"]), 1)
            self.assertFalse(any(o["wall"] in floor["parapets"] for o in floor["openings"]))

    def test_stair_treads_require_periodicity_not_just_density(self):
        ink = np.zeros((400, 400), np.uint8)
        for y in range(90, 226, 12):
            ink[y : y + 6, 130:219] = 255
        self.assertIsNotNone(_stairwell(ink, (0, 0, 400, 400), 40))
        ink[90:230, 130:219] = 220
        self.assertIsNone(_stairwell(ink, (0, 0, 400, 400), 40))

    def test_retiling_preserves_area_and_never_fills_a_notch(self):
        parts = [[1, 10, 50, 0, 20], [1, 10, 70, 20, 40], [1, 10, 50, 40, 60]]
        self.assertEqual(_compact(parts), [[1, 10, 50, 0, 60], [1, 50, 70, 20, 40]])
        split = [[2, 0, 20, 0, 40], [2, 30, 40, 0, 40]]
        self.assertEqual(_compact(split), split)


class LayoutCueTests(unittest.TestCase):
    def test_table_needs_seating_and_room_context(self):
        ink = np.zeros((210, 250), np.uint8)
        cv2.rectangle(ink, (55, 50), (147, 92), 235, 2)
        self.assertFalse(_table(ink, 40))
        for y in (36, 98):
            for x in (67, 109):
                cv2.rectangle(ink, (x, y), (x + 21, y + 8), 235, 2)
        room = {"rect": [0, 0, 6, 5], "kind": "living"}
        floor = {"px_per_m": 40, "source_box": [0, 0, 240, 200], "rooms": [room]}
        self.assertEqual(cues(ink, floor), {0: "dining_table"})
        room["kind"] = "hall"
        self.assertFalse(cues(ink, floor))

    def test_matched_hatching_selects_paired_beds_only_when_they_fit(self):
        ink = np.zeros((210, 250), np.uint8)
        for x in [55, 105]:
            cv2.rectangle(ink, (x, 50), (x + 39, 129), 255, 1)
            for y in range(52, 129, 6):
                cv2.line(ink, (x + 1, y), (x + 37, min(129, y + 26)), 255, 2)
            self.assertEqual(_twins(ink, 40), x == 105)
        room = {
            "rect": [0, 0, 5, 5],
            "kind": "bedroom",
            "name": "Çocuk odası",
            "layout_hint": "paired_beds",
        }
        floor = {
            "name": "Zemin",
            "height": 3,
            "rooms": [room],
            "walls": [],
            "openings": [],
            "items": [],
        }
        plan = {"version": 1, "name": "Ev", "floors": [floor]}

        def beds():
            return sum(i["kind"] == "single" for i in suggest_layout(plan)["floors"][0]["items"])

        self.assertEqual(beds(), 2)
        room["rect"] = [0, 0, 3, 4]
        self.assertLess(beds(), 2)
        self.assertEqual(floor["items"], [])


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.level = dict(
            name="Kat",
            height=3.0,
            walls=[[4, 0, 4, 2, 0.2], [4, 4, 4, 2, 0.2]],
            rooms=[
                dict(kind="bedroom", name="Yatak odası", rect=[0, 0, 4, 4]),
                dict(kind="closet", name="Giyinme", rect=[4, 0, 3, 4]),
            ],
            openings=[],
            items=[],
        )
        self.plan = dict(name="Ev", version=1, floors=[self.level])

    def test_closet_uses_unobstructed_wall_and_preserves_opening_indices(self):
        self.level["items"] = [dict(kind="cabinet", rect=[4.25, 0, 0.5, 1.8])]
        choices = suggest_access(self.plan, [[]])
        floor = with_access(self.plan, choices)["floors"][0]
        self.assertEqual(self.level["openings"], [])
        (door,) = floor["openings"]
        self.assertEqual((door["wall"], door["kind"]), (1, "passage"))
        self.assertEqual(suggest_access({"floors": [floor]}, [[]]), [[]])
        self.level["parapets"] = [1]
        self.assertEqual(suggest_access(self.plan, [[]]), [[]])

    def test_terraces_require_glazing_clearance_and_depth(self):
        terrace = self.level["rooms"][1]
        terrace["kind"] = "terrace"
        self.assertEqual(suggest_access(self.plan, [[]]), [[]])
        self.level["openings"] = [dict(kind="window", wall=0, offset=1, width=1.8)]
        self.assertTrue(suggest_access(self.plan, [[]])[0])
        terrace["rect"][2] = 1.4
        self.assertEqual(suggest_access(self.plan, [[]]), [[]])
        terrace["rect"][2] = 3
        self.level["items"] = [dict(kind="sofa", rect=[3, 0, 0.75, 2])]
        self.assertEqual(suggest_access(self.plan, [[]]), [[]])


class ConceptWindowTests(unittest.TestCase):
    def test_optional_windows_respect_room_edges_existing_openings_and_storage(self):
        level = {
            "name": "Zemin",
            "height": 3,
            "rooms": [
                {"name": "Salon", "kind": "living", "rect": [0, 0, 5, 4]},
                {"name": "Ofis", "kind": "study", "rect": [5, 0, 4, 4]},
            ],
            "walls": [[9, 0, 0, 0, 0.2], [5, 0, 5, 4, 0.2], [0, 4, 9, 4, 0.2], [0, 0, 0, 4, 0.2]],
            "parapets": [3],
            "openings": [{"kind": "door", "wall": 2, "offset": 2, "width": 1}],
            "items": [{"kind": "cabinet", "rect": [5, 0, 3.9, 0.6]}],
        }
        plan = {"version": 1, "name": "Ev", "floors": [level]}
        windows = suggest_windows(plan)
        self.assertEqual([(w["wall"], w["offset"]) for w in windows[0]], [(0, 6.5), (2, 7)])
        full = with_windows(plan, windows)
        validate(full)
        self.assertEqual(len(level["openings"]), 1)
        self.assertEqual(full["floors"][0]["openings"][0], level["openings"][0])
        self.assertEqual(suggest_windows(full), [[]])
        self.assertTrue(all(o["origin"] == "concept" for o in windows[0]))
