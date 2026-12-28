"""Duplicate drawing crops should only start Windows OCR once per analysis."""

import subprocess
import unittest
from unittest.mock import patch

import numpy as np

from planfilm.reader import room_reader as reader
from planfilm.reader import vision

WORDS = b'[{"words":[{"text":"Kitchen","x":1,"y":2,"w":6,"h":4}]}]'


def reply(stdout):
    return subprocess.CompletedProcess([], 0, stdout=stdout)


class WindowsReads(unittest.TestCase):
    def setUp(self):
        self.image = np.full((16, 32), 255, dtype=np.uint8)
        self.enterContext(patch.object(reader, "_WINDOWS", True))
        self.enterContext(patch.object(reader.shutil, "which", return_value="powershell.exe"))
        self.choose = self.enterContext(
            patch.object(reader, "_choose_reader", return_value=("windows", True, None))
        )
        self.run = self.enterContext(
            patch.object(reader.subprocess, "run", return_value=reply(WORDS))
        )

    def test_analyze_shares_the_words_but_not_the_sheet_coordinates(self):
        def trace(path, width):
            (first,) = reader._scan(self.image, 0, 0, zoom=1)
            (second,) = reader._scan(self.image.copy(), 12, 40, zoom=1)
            self.assertEqual((second.x - first.x, second.y - first.y), (12, 40))
            room = dict(kind=first.kind, name=first.name, rect=[0, 0, 3, 3])
            return {"floors": [{"rooms": [room]}]}

        with patch.object(vision, "_analyze", trace):
            self.assertEqual(vision.analyze("sample"), vision.analyze("sample"))
        self.assertEqual(self.run.call_count, 2)

    def test_different_pixels_and_mutable_results(self):
        self.run.side_effect = [reply(WORDS), reply(b"[]")]
        with reader.reuse_windows_ocr():
            lines = reader._ocr_lines(self.image)
            lines[0].clear()
            self.assertEqual(reader._ocr_lines(self.image)[0][0].text, "Kitchen")
            self.image[0, 0] = 0
            self.assertEqual(reader._ocr_lines(self.image), [])
            self.assertEqual(reader._ocr_lines(self.image), [])
        self.assertEqual(self.run.call_count, 2)

    def test_failed_analysis_leaves_no_saved_result(self):
        def fail(path, width):
            reader._ocr_lines(self.image)
            raise ValueError("bad drawing")

        with (
            patch.object(vision, "_analyze", fail),
            self.assertRaisesRegex(ValueError, "bad drawing"),
        ):
            vision.analyze("sample")
        self.run.return_value = reply(b"[]")
        self.assertEqual(reader._ocr_lines(self.image), [])
        self.assertEqual(self.run.call_count, 2)

    def test_timeout_and_unreadable_responses_are_retried(self):
        self.run.side_effect = [
            subprocess.TimeoutExpired("powershell", 8),
            reply(b""),
            reply(b"["),
            reply(b"[{}]"),
            reply(WORDS),
        ]
        with reader.reuse_windows_ocr():
            for _ in range(4):
                self.assertEqual(reader._ocr_lines(self.image), [])
            self.assertEqual(reader._ocr_lines(self.image)[0][0].text, "Kitchen")
            self.assertEqual(reader._ocr_lines(self.image)[0][0].text, "Kitchen")
        self.assertEqual(self.run.call_count, 5)

    def test_empty_windows_read_still_tries_each_tesseract_mode(self):
        self.choose.return_value = ("windows", True, ("tesseract", "eng"))
        tsv = (
            b"level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            b"5\t1\t1\t1\t1\t2\t6\t4\t90\tKitchen\n"
        )
        self.run.side_effect = [reply(b"[]"), reply(tsv), reply(tsv.replace(b"Kitchen", b"Bath"))]
        with reader.reuse_windows_ocr():
            self.assertEqual(reader._ocr_lines(self.image, 11)[0][0].text, "Kitchen")
            self.assertEqual(reader._ocr_lines(self.image, 6)[0][0].text, "Bath")
        self.assertEqual(
            [c.args[0][0] for c in self.run.call_args_list],
            ["powershell.exe", "tesseract", "tesseract"],
        )
