"""Room labels are read locally and stay within their detected floor and rooms."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

from planfilm import room_reader as reader


def room(name, rect, kind="other"):
    return {"name": name, "kind": kind, "rect": rect}


class RoomReaderTests(unittest.TestCase):
    def setUp(self):
        self.gray = np.full((600, 500), 255, dtype=np.uint8)
        self.floor = {"source_box": [100, 240, 240, 160], "px_per_m": 40, "rooms": []}
        self.enterContext(patch.object(reader, "_tesseract", return_value=None))

    def read(self, rooms, labels=()):
        self.floor["rooms"] = rooms
        with patch.object(reader, "_scan", return_value=list(labels)):
            return reader.read_rooms(self.gray, self.floor, 1)

    def test_turkish_room_words_allow_plan_codes_and_typical_ocr_errors(self):
        rows = [
            [
                reader._Word("1-06", 8, 8, 20, 10, 90),
                reader._Word("ÇOCUK", 30, 8, 32, 10, 72),
                reader._Word("ODASI", 66, 8, 30, 10, 85),
            ],
            [reader._Word("MUTHAK", 74, 45, 43, 10, 60)],
            [reader._Word("metrekare", 88, 100, 50, 9, 90)],
            [reader._Word("WC", 80, 115, 10, 9, 12)],
        ]
        labels = list(reader._labels(rows, 100, 240, 2))
        self.assertEqual({label.kind for label in labels}, {"bedroom", "kitchen"})
        child = max(
            (label for label in labels if label.kind == "bedroom"), key=lambda row: row.score
        )
        self.assertEqual((child.name, child.x, child.y), ("Çocuk odası", 131.5, 246.5))

    def test_label_updates_are_local_and_do_not_mutate_source(self):
        rooms = [
            room("Oda 1", [0, 0, 2.5, 3]),
            room("Oda 2", [2.5, 0, 2, 3]),
            room("Balkon", [4.5, 0, 1.5, 3], "terrace"),
            room("Atölye", [0, 3, 2, 1]),
        ]
        original = deepcopy(rooms)
        result = self.read(
            rooms,
            [
                reader._Label("living", "Salon", 125, 135, 290),
                reader._Label("bath", "WC", 125, 220, 309),
                reader._Label("kitchen", "Mutfak", 140, 130, 48),
                reader._Label("bath", "Banyo", 140, 300, 295),
                reader._Label("study", "Çalışma odası", 135, 130, 375),
            ],
        )
        self.assertEqual(
            [(r["kind"], r["name"]) for r in result],
            [
                ("living", "Salon"),
                ("bath", "WC"),
                ("terrace", "Balkon"),
                ("other", "Atölye"),
            ],
        )
        self.assertEqual(rooms, original)
        self.assertEqual([r["rect"] for r in rooms], [r["rect"] for r in result])
        self.assertIsNot(rooms[0]["rect"], result[0]["rect"])

    def test_one_component_can_inherit_label_but_ambiguity_blocks_propagation(self):
        rooms = [
            room("Oda 1", [0, 0, 3, 2]),
            room("Oda 1", [0, 2, 2, 1]),
            room("Oda 1", [2, 2, 1, 1]),
        ]
        result = self.read(rooms, [reader._Label("living", "Salon", 120, 130, 275)])
        self.assertEqual([r["name"] for r in result], ["Salon", "Salon", "Salon"])
        result = self.read(
            rooms,
            [
                reader._Label("living", "Salon", 120, 130, 275),
                reader._Label("kitchen", "Mutfak", 122, 139, 336),
                reader._Label("bath", "Banyo", 123, 170, 340),
            ],
        )
        self.assertEqual([r["name"] for r in result], ["Salon", "Oda 1", "Oda 1"])

    def test_corridor_fallback_requires_two_distinct_door_locations(self):
        rooms = [room("Oda 1", [0, 0, 1.2, 3.8]), room("Oda 2", [1.2, 0, 3, 3.8])]
        self.floor["walls"] = [[1.2, 0, 1.2, 3.8, 0.16]]
        first = {"kind": "door", "wall": 0, "offset": 0.6}
        self.floor["openings"] = [first, dict(first)]
        self.assertEqual([r["kind"] for r in self.read(rooms)], ["other", "other"])
        self.floor["openings"].append(dict(first, offset=3.1))
        self.assertEqual([r["kind"] for r in self.read(rooms)], ["hall", "other"])

    def test_short_ocr_confusion_requires_a_numbered_isolated_tag(self):
        code = reader._Word("08", 0, 0, 12, 8, 83)
        text = reader._Word("we", 16, 0, 12, 8, 95)
        tags = list(reader._labels([[code, text], [text], [code, text, text]], 0, 0, 1))
        self.assertEqual([t.name for t in tags], ["WC"])

    def test_tesseract_tsv_quotes_are_ordinary_characters(self):
        source = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            '5\t1\t2\t1\t1\t1\t10\t20\t4\t7\t12.0\t"\n'
            "5\t1\t2\t1\t2\t1\t30\t50\t24\t9\t86.1\tSALON\n"
        )
        lines = reader._tsv_lines(source)
        self.assertEqual([w.text for line in lines for w in line], ['"', "SALON"])
        self.assertEqual(lines[1][0].confidence, 86.1)
