"""Room labels are read locally and stay within their detected floor and rooms."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

from planfilm.reader import room_reader as reader


def room(name, rect, kind="other"):
    return {"name": name, "kind": kind, "rect": rect}


def hatched(marks=True):
    """A 90 px room at 30 px/m with gray tile hatching and two dark glyph strokes."""
    crop = np.full((90, 90), 255, np.uint8)
    crop[6::12, :] = 110
    crop[:, 6::12] = 110
    if marks:
        crop[25:35, 34:36] = 0
        crop[25:35, 46:48] = 0
    return crop


class RoomReaderTests(unittest.TestCase):
    def setUp(self):
        self.gray = np.full((600, 500), 255, dtype=np.uint8)
        self.floor = {"source_box": [100, 240, 240, 160], "px_per_m": 40, "rooms": []}
        self.enterContext(patch.object(reader, "_tesseract", return_value=None))
        self.enterContext(patch.object(reader, "_windows_languages", return_value=()))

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

    def test_hand_lettered_room_words(self):
        for read in ("BED QOOM", "BED 200M", "Bed R00M", "BED Q00N"):
            words = [reader._Word(w, 40 * i, 8, 30, 10, 80) for i, w in enumerate(read.split())]
            (label, *_) = reader._labels([words], 0, 0, 1)
            self.assertEqual(label.name, "Yatak odası", read)
        for read in ("LIVMQ QOOM", "LIVLNQ QOOJI", "LIVINQ ROOIZI"):
            words = [reader._Word(w, 60 * i, 8, 50, 10, 80) for i, w in enumerate(read.split())]
            (label, *_) = reader._labels([words], 0, 0, 1)
            self.assertEqual(label.name, "Salon", read)
        for read, name in (
            ("K ıTCt-l", "Mutfak"),
            ("K ıTChlZN", "Mutfak"),
            ("CL03Z7", "Dolap"),
            (".P02chl", "Teras"),
            ("T22ACZ", "Teras"),
        ):
            words = [reader._Word(w, 20 * i, 8, 18, 10, 80) for i, w in enumerate(read.split())]
            self.assertIn(name, {hit.name for hit in reader._labels([words], 0, 0, 1)}, read)
        self.assertIn("roof", reader._tokens("ROOF"))
        self.assertEqual(reader._tokens("200 M"), reader._tokens("200 m"))
        self.assertNotIn("room", reader._tokens("200 m2"))

    def test_a_closet_does_not_name_the_large_room_around_it(self):
        closet = reader._Label("closet", "Dolap", 300, 125, 260)
        (large,) = self.read([room("Oda 1", [0, 0, 3, 4])], [closet])
        self.assertEqual(large["kind"], "other")
        (small,) = self.read([room("Oda 1", [0, 0, 2, 1.5])], [closet])
        self.assertEqual((small["kind"], small["name"]), ("closet", "Dolap"))

    def test_a_closet_does_not_name_the_room_it_opens_onto(self):
        # Both pieces are one region: nothing closes the front of the closet.
        closet = reader._Label("closet", "Dolap", 300, 115, 260)
        small, large = self.read(
            [room("Oda 1", [0, 0, 1, 1]), room("Oda 1", [1, 0, 4, 3])], [closet]
        )
        self.assertEqual((small["kind"], small["name"]), ("closet", "Dolap"))
        self.assertEqual((large["kind"], large["name"]), ("other", "Oda 1"))

    def kitchen(self, rooms):
        self.floor["rooms"] = deepcopy(rooms)
        reader.name_kitchen(self.gray, self.floor)
        return self.floor["rooms"]

    def test_the_place_of_the_cooker_names_the_kitchen(self):
        rooms = [room("Oda 1", [0, 0, 3, 4]), room("Oda 2", [3, 0, 3, 4])]
        titles = iter(["DRESSER", "DRESSER", "1RANGE", "1RANGE"])

        def lines(image, psm=11):
            return [[reader._Word(next(titles, ""), 5, 5, 40, 10, 60)]]

        with patch.object(reader, "_ocr_lines", lines):
            first, second = self.kitchen(rooms)
        self.assertEqual(first["name"], "Oda 1")
        self.assertEqual((second["kind"], second["name"]), ("kitchen", "Mutfak"))
        # A store is no stove, and a cooker in two rooms names neither.
        for title in ("STORE", "RANGE"):
            word = [[reader._Word(title, 5, 5, 40, 10, 60)]]
            with patch.object(reader, "_ocr_lines", lambda *a, word=word: word):
                self.assertEqual({r["name"] for r in self.kitchen(rooms)}, {"Oda 1", "Oda 2"})

    def test_windows_reader_looks_again_only_for_unread_rooms(self):
        rooms = [room("Oda 1", [0, 0, 3, 4]), room("Oda 2", [3, 0, 3, 4])]
        self.floor["rooms"] = rooms
        first = [reader._Label("living", "Salon", 125, 160, 300)]
        again = [
            reader._Label("kitchen", "Mutfak", 125, 160, 300),
            reader._Label("bedroom", "Yatak odası", 125, 280, 300),
        ]
        zooms = []

        def scan(image, left, top, psm=11, zoom=None):
            zooms.append(zoom)
            return list(again if zoom else first)

        with patch.object(reader, "_scan", side_effect=scan):
            result = reader.read_rooms(self.gray, self.floor, 1)
        self.assertEqual([r["name"] for r in result], ["Salon", "Yatak odası"])
        self.assertEqual([z for z in zooms if z], [3 * reader._SIZES[0]])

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

    def test_a_hall_does_not_take_the_name_of_the_stairs_beside_it(self):
        # One open space of two pieces with the title of the stairs only.
        rooms = [room("Oda 1", [0, 0, 1.8, 2]), room("Oda 1", [0, 2, 6, 1.9])]
        self.floor["walls"] = [[0, 3.9, 6, 3.9, 0.16]]
        door = {"kind": "door", "wall": 0, "offset": 1}
        self.floor["openings"] = [door]
        title = [reader._Label("stairs", "Merdiven", 120, 130, 270)]
        self.assertEqual([r["kind"] for r in self.read(rooms, title)], ["stairs", "stairs"])
        self.floor["openings"].append(dict(door, offset=4))
        self.assertEqual([r["kind"] for r in self.read(rooms, title)], ["stairs", "hall"])
        # The same for a living room, but only when the piece is as narrow as a corridor.
        title = [reader._Label("living", "Salon", 120, 130, 270)]
        self.assertEqual([r["kind"] for r in self.read(rooms, title)], ["living", "living"])
        rooms[1]["rect"] = [0, 2.6, 6, 1.3]
        self.assertEqual([r["kind"] for r in self.read(rooms, title)], ["living", "hall"])

    def test_short_ocr_confusion_requires_a_numbered_isolated_tag(self):
        code = reader._Word("08", 0, 0, 12, 8, 83)
        text = reader._Word("we", 16, 0, 12, 8, 95)
        tags = list(reader._labels([[code, text], [text], [code, text, text]], 0, 0, 1))
        self.assertEqual([t.name for t in tags], ["WC"])

    def test_three_open_zones_preserve_area_without_inventing_walls(self):
        labels = [
            reader._Label(kind, name, 115, x, y)
            for kind, name, x, y in (
                ("living", "Salon", 230, 361),
                ("dining", "Yemek odası", 285, 269),
                ("kitchen", "Mutfak", 148, 269),
            )
        ]
        rect = [0, 0, 6, 6]
        parts = reader._open_zones(room("Oda 1", rect), labels, 40, 100, 200)
        self.assertEqual({item["kind"] for item in parts}, {"living", "kitchen", "dining"})
        self.assertAlmostEqual(sum(r["rect"][2] * r["rect"][3] for r in parts), 36)
        for label in labels:
            x, y = (label.x - 100) / 40, (label.y - 200) / 40
            found = [
                p["kind"]
                for p in parts
                for a, b, w, h in [p["rect"]]
                if a < x < a + w and b < y < b + h
            ]
            self.assertEqual(found, [label.kind])
        self.assertFalse(
            reader._open_zones(
                room("Oda 1", rect),
                labels + [reader._Label("bath", "Banyo", 120, 208, 311)],
                40,
                100,
                200,
            )
        )

    def test_short_english_labels_and_split_lettering(self):
        self.assertEqual(reader._match("living")[0], "living")
        self.assertEqual(reader._match("mudroom")[0], "hall")
        self.assertEqual(reader._match("dinirig")[0], "dining")

    def test_tesseract_tsv_quotes_are_ordinary_characters(self):
        source = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            '5\t1\t2\t1\t1\t1\t10\t20\t4\t7\t12.0\t"\n'
            "5\t1\t2\t1\t2\t1\t30\t50\t24\t9\t86.1\tSALON\n"
        )
        lines = reader._tsv_lines(source)
        self.assertEqual([w.text for line in lines for w in line], ['"', "SALON"])
        self.assertEqual(lines[1][0].confidence, 86.1)

    def test_zero_read_as_o_is_repaired_only_inside_words(self):
        self.assertEqual(reader._tokens("H0L"), ["hol"])
        self.assertEqual(reader._tokens("BANY0"), ["banyo"])
        self.assertEqual(reader._tokens("1-06"), [])
        self.assertEqual(reader._tokens("20m2"), ["m"])
        tags = list(reader._labels([[reader._Word("H0L", 0, 0, 30, 10, 90)]], 0, 0, 1))
        self.assertEqual([t.name for t in tags], ["Hol"])

    def test_long_bath_title_wins_over_its_own_last_word(self):
        generic = reader._Label("bath", "Banyo", 118, 121, 122)
        detail = reader._Label("bath", "Ebeveyn banyosu", 116, 98, 122)
        self.assertEqual(reader._pick([generic, detail]), detail)
        self.assertIsNone(reader._pick([generic, reader._Label("hall", "Hol", 119, 98, 122)]))
        both = [
            reader._Label("dining", "Yemek odası", 116, 0, 0),
            reader._Label("living", "Salon", 115, 0, 40),
        ]
        self.assertEqual(reader._pick(both).name, "Salon")

    def test_strict_short_tags_need_whole_confident_words(self):
        glued = [[reader._Word("WC-ii", 0, 0, 40, 10, 90)]]
        self.assertEqual([t.name for t in reader._labels(glued, 0, 0, 1)], ["WC"])
        self.assertEqual(list(reader._labels(glued, 0, 0, 1, strict=True)), [])
        weak = [[reader._Word("WC", 0, 0, 20, 10, 55)]]
        self.assertEqual(list(reader._labels(weak, 0, 0, 1, strict=True)), [])
        sure = [[reader._Word("W.C.", 0, 0, 24, 10, 88)]]
        self.assertEqual([t.name for t in reader._labels(sure, 0, 0, 1, strict=True)], ["WC"])

    def test_clean_tile_normalizes_scale_and_removes_hatching(self):
        scale = reader._TILE_PPM / 30
        self.assertIsNone(reader._clean_tile(hatched(False), scale, 30))
        self.assertIsNone(reader._clean_tile(np.full((90, 90), 250, np.uint8), scale, 30))
        tile = reader._clean_tile(hatched(), scale, 30)
        self.assertEqual(tile.shape, (420, 420))
        # Both glyph strokes survive, including where a hatch line crossed them.
        self.assertGreater(np.mean(tile[120:160, 160:166] == 0), 0.9)
        self.assertGreater(np.mean(tile[120:160, 216:222] == 0), 0.9)
        self.assertEqual(tile[142, 163], 0)
        # The hatch line itself is gone away from the strokes.
        self.assertEqual(tile[142, 280], 255)
        self.assertLess(np.mean(tile == 0), 0.02)

    def test_sheet_words_stay_in_their_own_tile(self):
        placed = [(0, 10, 20, 2.0, 64, 64, 200, 100), (1, 50, 60, 4.0, 328, 64, 200, 100)]
        lines = [
            [
                reader._Word("BANYO", 80, 90, 60, 20, 88),
                reader._Word("WC", 250, 90, 100, 20, 95),  # spans the gutter
            ],
            [reader._Word("WC", 400, 100, 30, 20, 50)],  # too weak for a tile read
            [reader._Word("HOL", 340, 70, 40, 20, 91)],
        ]
        found = reader._sheet_labels(lines, placed, 0, 0)
        self.assertEqual(
            {room: [(t.name, t.x, t.y) for t in tags] for room, tags in found.items()},
            {0: [("Banyo", 33, 38)], 1: [("Hol", 58, 64)]},
        )

    def test_mosaic_reads_text_rooms_in_one_call_and_skips_blank_rooms(self):
        image = np.full((90, 240), 255, np.uint8)
        image[:, :90] = hatched()
        image[:, 120:210] = hatched(False)
        boxes = {0: (0, 0, 90, 90), 1: (120, 0, 210, 90)}
        sheets = []

        def fake_ocr(sheet, psm=11):
            sheets.append(sheet.copy())
            ys, xs = np.nonzero(sheet < 128)
            if not len(xs):
                return []
            box = xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
            return [[reader._Word("WC", *map(float, box), 92)]]

        with patch.object(reader, "_ocr_lines", side_effect=fake_ocr):
            found = reader._mosaic_labels(image, boxes, 0, 0, 30)
        self.assertEqual(len(sheets), 1)
        self.assertEqual(set(found), {0})
        (tag,) = found[0]
        self.assertEqual(tag.name, "WC")
        self.assertAlmostEqual(tag.x, 41, delta=2)
        self.assertAlmostEqual(tag.y, 30, delta=2)

        blank = np.full((90, 240), 255, np.uint8)
        blank[:, :90] = hatched(False)
        blank[:, 120:210] = hatched(False)
        sheets.clear()
        with patch.object(reader, "_ocr_lines", side_effect=fake_ocr):
            self.assertEqual(dict(reader._mosaic_labels(blank, boxes, 0, 0, 30)), {})
        self.assertEqual(sheets, [])

    def test_mosaic_ocr_calls_and_sheet_size_are_bounded(self):
        image = np.full((200, 200), 255, np.uint8)
        boxes = {i: (0, 0, 100, 100) for i in range(12)}
        tile = np.zeros((900, 900), np.uint8)
        with (
            patch.object(reader, "_clean_tile", return_value=tile),
            patch.object(reader, "_ocr_lines", return_value=[]) as ocr,
        ):
            reader._mosaic_labels(image, boxes, 0, 0, 30)
        self.assertEqual(ocr.call_count, reader._SHEET_CALLS)
        for call in ocr.call_args_list:
            self.assertLessEqual(max(call.args[0].shape), reader._SHEET_SIDE)

    def test_mosaic_hits_are_room_local_after_per_room_fallback(self):
        rooms = [
            room("Oda 1", [0, 0, 2, 2]),
            room("Oda 2", [2, 0, 2, 2]),
            room("Oda 3", [3, 1, 1, 2]),  # overlaps the lower right of Oda 2
        ]
        hits = {
            0: [reader._Label("bath", "WC", 120, 140, 280)],
            1: [reader._Label("living", "Salon", 130, 240, 300)],
        }
        with (
            patch.object(reader, "_tesseract", return_value=("tesseract", "eng")),
            patch.object(reader, "_windows_languages", return_value=()),  # no real Windows query
            patch.object(reader, "_mosaic_labels", return_value=hits) as mosaic,
            patch.object(reader, "_room_crop", return_value=[]) as crop,
        ):
            result = self.read(rooms)
        self.assertEqual(set(mosaic.call_args.args[1]), {0, 1, 2})
        self.assertEqual(
            [(r["kind"], r["name"]) for r in result],
            [("bath", "WC"), ("other", "Oda 2"), ("other", "Oda 3")],
        )
        self.assertEqual(crop.call_count, 3)
