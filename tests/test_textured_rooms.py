"""Small printed titles on textured plans are read in bounded passes and never override reads."""

import unittest
from unittest.mock import patch

import cv2
import numpy as np

from planfilm.reader import room_reader as reader
from planfilm.reader import textured_rooms as textured
from planfilm.reader.textured_rooms import Word


def finish(size=260, seams=True):
    """A wood-like floor: smooth grain plus dark one-pixel plank seams."""
    y, x = np.mgrid[0:size, 0:size]
    wood = 175 + 8 * np.sin(x / 7.0 + y / 31.0)
    image = np.clip(wood, 0, 255).astype(np.uint8)
    if seams:
        image[30::60, :] = 125
        image[:, 45::80] = 125
    return image


def lettered(text="SALON", org=(140, 125)):
    # Placed between the plank seams (rows 90/150, columns 125/205).
    image = finish()
    cv2.putText(image, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.35, 50, 1, cv2.LINE_AA)
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.35, 1)
    return image, (org[0] + w / 2, org[1] - h / 2)


def blob_ocr(calls, text="SALON"):
    """Fake OCR: one word per horizontally joined ink cluster of the sheet."""

    def ocr(sheet, psm=11):
        calls.append(sheet.shape)
        ink = (sheet < 128).astype(np.uint8)
        joined = cv2.dilate(ink, np.ones((1, 25), np.uint8))
        count, labels = cv2.connectedComponents(joined)
        lines = []
        for k in range(1, count):
            ys, xs = np.nonzero((labels == k) & (ink > 0))
            if len(xs):
                box = xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
                lines.append([Word(text, *map(float, box), 90.0)])
        return lines

    return ocr


def room(name, rect, kind="other"):
    return {"name": name, "kind": kind, "rect": rect}


class TextLineTests(unittest.TestCase):
    def test_small_title_on_wood_maps_back_to_its_source_pixels(self):
        image, (cx, cy) = lettered()
        calls = []
        lines = textured.text_lines(image, 26, blob_ocr(calls))
        self.assertTrue(1 <= len(calls) <= textured.CALLS)
        for shape in calls:
            self.assertLessEqual(max(shape), textured.SHEET_SIDE)
        centres = [(w.x + w.w / 2, w.y + w.h / 2) for line in lines for w in line]
        self.assertTrue(any(abs(x - cx) < 8 and abs(y - cy) < 6 for x, y in centres), centres)
        # The title is a compact row, not a sheet-wide texture band.
        near = [w for line in lines for w in line if abs(w.y + w.h / 2 - cy) < 6]
        self.assertTrue(all(w.w < 80 for w in near))

    def test_plain_finish_and_plank_seams_never_reach_ocr(self):
        calls = []
        self.assertEqual(textured.text_lines(finish(), 26, blob_ocr(calls)), [])
        self.assertEqual(
            textured.text_lines(np.full((200, 200), 180, np.uint8), 26, blob_ocr(calls)), []
        )
        self.assertEqual(calls, [])

    def test_invalid_input_is_ignored(self):
        calls = []
        self.assertEqual(textured.text_lines(None, 26, blob_ocr(calls)), [])
        self.assertEqual(textured.text_lines(finish(), 0, blob_ocr(calls)), [])
        self.assertEqual(textured.text_lines(np.zeros((8, 8), np.uint8), 26, blob_ocr(calls)), [])
        self.assertEqual(calls, [])

    def test_batched_reading_is_bounded(self):
        tiles = [(np.zeros((100, 300), np.uint8), (0, 0, 1.0, 1.0)) for _ in range(600)]
        calls = []
        textured._read(tiles, lambda sheet, psm=11: calls.append(sheet.shape) or [], textured.CALLS)
        self.assertEqual(len(calls), textured.CALLS)
        self.assertTrue(all(max(shape) <= textured.SHEET_SIDE for shape in calls))

    def test_sheet_words_spanning_two_rows_are_dropped(self):
        placed = [(40, 40, 200, 60, (10, 20, 2.0, 1.0)), (280, 40, 200, 60, (90, 20, 2.0, 1.0))]
        words = [[Word("SALON", 60, 50, 80, 30, 90), Word("WC", 220, 50, 100, 30, 95)]]
        (line,) = textured._sheet_words(words, placed)
        (word,) = line
        self.assertEqual((word.text, word.x, word.y, word.w, word.h), ("SALON", 20, 25, 40, 15))

    def test_textured_gate_skips_paper_drawings(self):
        self.assertFalse(textured.applies(np.full((100, 100), 255, np.uint8)))
        self.assertTrue(textured.applies(finish(100)))
        self.assertFalse(textured.applies(None))

    def test_local_titles_need_an_isolated_confident_word(self):
        lines = [
            [Word("SOFA", 10, 10, 20, 6, 88)],
            [Word("SOFA", 10, 40, 20, 6, 88), Word("11.25m²", 34, 40, 24, 6, 70)],
            [Word("SOFA", 10, 70, 20, 6, 40)],
            [Word("SOFA", 10, 90, 20, 6, 90), Word("TV", 40, 90, 10, 6, 90)],
            [Word("SALON", 10, 120, 30, 6, 95)],
        ]
        found = list(textured.local_titles(lines))
        self.assertEqual(
            found, [("hall", "Sofa", 88.0, 20.0, 13.0), ("hall", "Sofa", 88.0, 20.0, 43.0)]
        )


class TurkishTitleTests(unittest.TestCase):
    def test_parent_bedroom_and_entrance_hall_abbreviations(self):
        self.assertEqual(reader._match("eyatakodasi")[:2], ("bedroom", "Ebeveyn yatak odası"))
        self.assertEqual(reader._match("holu")[0], "hall")
        line = [[Word("G.", 0, 0, 8, 6, 80), Word("HOLÜ", 10, 0, 22, 6, 85)]]
        self.assertEqual({t.kind for t in reader._labels(line, 0, 0, 1, strict=True)}, {"hall"})
        title = [
            [
                Word("E.", 0, 0, 8, 6, 80),
                Word("YATAK", 10, 0, 30, 6, 88),
                Word("ODASI", 44, 0, 30, 6, 86),
            ]
        ]
        best = reader._pick(list(reader._labels(title, 0, 0, 1, strict=True)))
        self.assertEqual((best.kind, best.name), ("bedroom", "Ebeveyn yatak odası"))


class ReadRoomsTexturedTests(unittest.TestCase):
    def setUp(self):
        self.gray = np.full((400, 400), 180, np.uint8)
        self.floor = {
            "source_box": [0, 0, 400, 400],
            "px_per_m": 40,
            "rooms": [
                room("Oda 1", [0, 0, 5, 5]),
                room("Oda 2", [5, 0, 5, 5]),
                room("Oda 3", [0, 5, 5, 5]),
                room("Banyo", [5, 5, 5, 5], "bath"),
            ],
        }
        self.enterContext(patch.object(reader, "_tesseract", return_value=("tesseract", "tur+eng")))
        self.enterContext(patch.object(reader, "_windows_languages", return_value=()))
        self.enterContext(patch.object(reader, "_room_crop", return_value=[]))
        self.enterContext(patch.object(reader, "_mosaic_labels", return_value={}))

    def read(self, lines, scans=(), textured_plan=True):
        with (
            patch.object(reader, "_scan", return_value=list(scans)),
            patch.object(textured, "text_lines", return_value=lines) as reading,
        ):
            result = reader.read_rooms(self.gray, self.floor, 0, textured=textured_plan)
        return [(r["kind"], r["name"]) for r in result], reading

    def test_unread_rooms_take_room_local_titles_only(self):
        lines = [
            [Word("SALON", 80, 90, 40, 8, 91)],
            [Word("SOFA", 280, 90, 30, 8, 85)],
            [Word("YATAK", 280, 290, 40, 8, 90)],  # inside an already named room
        ]
        rooms, reading = self.read(lines)
        self.assertEqual(reading.call_count, 1)
        self.assertEqual(
            rooms,
            [("living", "Salon"), ("hall", "Sofa"), ("other", "Oda 3"), ("bath", "Banyo")],
        )

    def test_ordinary_reads_are_never_overridden(self):
        lines = [[Word("SALON", 80, 90, 40, 8, 91)]]
        rooms, _ = self.read(lines, scans=[reader._Label("kitchen", "Mutfak", 120, 100, 94)])
        self.assertEqual(rooms[0], ("kitchen", "Mutfak"))

    def test_contradictory_textured_titles_leave_the_room_for_review(self):
        lines = [[Word("SALON", 60, 90, 40, 8, 91)], [Word("BANYO", 60, 150, 40, 8, 90)]]
        rooms, _ = self.read(lines)
        self.assertEqual(rooms[0], ("other", "Oda 1"))

    def test_untextured_plans_skip_the_pass(self):
        rooms, reading = self.read([[Word("SALON", 80, 90, 40, 8, 91)]], textured_plan=False)
        reading.assert_not_called()
        self.assertEqual(rooms[0], ("other", "Oda 1"))

    def test_paper_drawings_skip_the_pass(self):
        self.gray[:] = 255
        rooms, reading = self.read([[Word("SALON", 80, 90, 40, 8, 91)]])
        reading.assert_not_called()
        self.assertEqual(rooms[0], ("other", "Oda 1"))


if __name__ == "__main__":
    unittest.main()
