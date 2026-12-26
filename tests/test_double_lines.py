import unittest
from unittest.mock import patch

import cv2
import numpy as np

from planfilm.reader import vision
from planfilm.reader.double_lines import trace
from planfilm.reader.structure import Line
from planfilm.reader.vision import _rooms

PPM = 50  # synthetic pixels per metre
WIDTH_M = 16.0


def _double(img, vertical, axis, start, end, gap=6):
    for off in (-gap // 2, gap // 2):
        if vertical:
            cv2.line(img, (axis + off, start), (axis + off, end), 255, 1)
        else:
            cv2.line(img, (start, axis + off), (end, axis + off), 255, 1)


def _plan(border=False, furniture=True, dashed=True):
    img = np.zeros((700, 1100), np.uint8)
    x0, y0 = 150, 200
    x1, y1 = x0 + int(WIDTH_M * PPM), y0 + 350
    for v, a, s, e in (
        (False, y0, x0, x1),
        (False, y1, x0, x1),
        (True, x0, y0, y1),
        (True, x1, y0, y1),
    ):
        _double(img, v, a, s - 3, e + 3)
    # Interior partition with a door gap and a perpendicular room divider.
    _double(img, False, 400, x0, 450)
    _double(img, False, 400, 495, 600)
    _double(img, True, 400, y0, 400)
    _double(img, True, 600, y0, y1)
    if furniture:
        # A floating double-line table and a short counter must be ignored.
        _double(img, True, 750, 260, 340)
        _double(img, True, 800, 260, 340)
        _double(img, False, 300, 650, 680)
    if dashed:
        for x in range(610, x1, 30):
            cv2.line(img, (x, 470), (x + 15, 470), 255, 1)
    # Single-line deck and dimension line outside.
    cv2.rectangle(img, (300, y1 + 3), (420, y1 + 110), 255, 1)
    cv2.line(img, (x0, y0 - 60), (x1, y0 - 60), 255, 1)
    if border:
        cv2.rectangle(img, (20, 20), (1080, 680), 255, 1)
        cv2.rectangle(img, (26, 26), (1074, 674), 255, 1)
    return img, (x0, y0, x1, y1)


def _check(result, bounds, tol=3):
    assert result is not None
    got, lines = result
    assert all(abs(a - b) <= tol for a, b in zip(got, bounds))
    assert all(isinstance(line, Line) for line in lines)
    return got, lines


def _envelope_case(border):
    img, bounds = _plan(border=border)
    got, lines = _check(trace(img, WIDTH_M), bounds)
    horizontal = [line for line in lines if not line.vertical and abs(line.axis - 400) <= 2]
    assert (
        len(horizontal) == 1 and horizontal[0].start <= bounds[0] + 3 and horizontal[0].end >= 598
    )
    assert any(line.vertical and abs(line.axis - 600) <= 2 for line in lines)
    assert any(line.vertical and abs(line.axis - 400) <= 2 for line in lines)
    # Furniture, counters, dashed and single lines are not walls.
    assert not any(line.vertical and abs(line.axis - 750) <= 4 for line in lines)
    assert not any(not line.vertical and abs(line.axis - 300) <= 4 for line in lines)
    assert not any(not line.vertical and abs(line.axis - 470) <= 4 for line in lines)
    pieces, fallback = _rooms(lines, got)
    assert not fallback and len({p[0] for p in pieces}) >= 3


class DoubleLineTest(unittest.TestCase):
    def test_whole_sheet_and_crop_have_the_same_model(self):
        sheet, _ = _plan()
        floors = []
        for image in (sheet, sheet[150:620, 100:1050]):
            with (
                patch.object(vision, "_load", return_value=(image, 1)),
                patch.object(
                    vision, "read_rooms", side_effect=lambda _, f, *args, **kw: f["rooms"]
                ),
            ):
                plan = vision.analyze("unused", WIDTH_M)
            self.assertEqual(len(plan["floors"]), 1)
            floor = plan["floors"][0]
            self.assertEqual(len(floor["rooms"]), 4)
            self.assertEqual(len(floor["walls"]), 7)
            floor.pop("source_box")
            floors.append(floor)
        self.assertEqual(*floors)

    def _hall(self, partitions):
        """Outline with a hall between x = 500 and 560 and more walls: (vertical, axis, a, b)."""
        img = np.zeros((700, 1100), np.uint8)
        x0, y0, x1, y1 = 150, 200, 950, 550
        for vertical, axis, start, end in (
            (False, y0, x0 - 3, x1 + 3),
            (False, y1, x0 - 3, x1 + 3),
            (True, x0, y0 - 3, y1 + 3),
            (True, x1, y0 - 3, y1 + 3),
            (True, 560, y0, y1),
            *partitions,
        ):
            _double(img, vertical, axis, start, end)
        return _check(trace(img, WIDTH_M), (x0, y0, x1, y1))[1]

    def test_partition_beside_a_doorway_stops_at_the_hall(self):
        # The doorway of the lower room begins right under the partition.
        lines = self._hall([(True, 500, 200, 386), (True, 500, 456, 550), (False, 400, 150, 500)])
        ends = [w.end for w in lines if not w.vertical and abs(w.axis - 400) <= 3]
        self.assertEqual(len(ends), 1)
        self.assertAlmostEqual(ends[0], 500, delta=4)

    def test_long_wall_between_two_doorways_is_kept(self):
        # It passes a crossing wall by a stub and ends at a wide passage.
        lines = self._hall([(True, 300, 200, 400), (False, 400, 270, 384)])
        self.assertTrue([w for w in lines if not w.vertical and abs(w.axis - 400) <= 3])

    def test_large_sheet_keeps_the_same_geometry(self):
        img, bounds = _plan()
        big = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
        _, lines = _check(trace(big, WIDTH_M), tuple(3 * v for v in bounds), tol=5)
        self.assertEqual(len(lines), len(trace(img, WIDTH_M)[1]))

    def test_closed_solid_walls_and_multiple_levels_keep_the_first_pass(self):
        ink = np.zeros((450, 700), np.uint8)
        cv2.rectangle(ink, (80, 70), (620, 390), 255, 12)
        cv2.rectangle(ink, (66, 56), (634, 404), 255, 1)
        cv2.line(ink, (380, 70), (380, 390), 255, 12)
        for layers in (1, 2):
            with (
                patch.object(vision, "_load", return_value=(np.vstack([ink] * layers), 1)),
                patch.object(vision.double_lines, "trace") as other,
                patch.object(
                    vision, "read_rooms", side_effect=lambda _, f, *args, **kw: f["rooms"]
                ),
            ):
                result = vision.analyze("unused", 12)
            other.assert_not_called()
            self.assertEqual(len(result["floors"]), layers)
            self.assertTrue(all(len(f["rooms"]) == 2 for f in result["floors"]))

    def test_traces_envelope_partitions_and_fills_doors(self):
        for border in (False, True):
            with self.subTest(border=border):
                _envelope_case(border)

    def test_padded(self):
        _padded()

    def test_eighty_percent(self):
        _eighty()

    def test_conservative(self):
        _conservative()


def _padded():
    img, bounds = _plan()
    base = trace(img, WIDTH_M)
    padded = cv2.copyMakeBorder(img, 80, 40, 120, 30, cv2.BORDER_CONSTANT, value=0)
    got, lines = _check(
        trace(padded, WIDTH_M), (bounds[0] + 120, bounds[1] + 80, bounds[2] + 120, bounds[3] + 80)
    )
    assert len(lines) == len(base[1])
    crop = img[150:620, 100:1050]
    _check(
        trace(crop, WIDTH_M), (bounds[0] - 100, bounds[1] - 150, bounds[2] - 100, bounds[3] - 150)
    )
    big = cv2.resize(img, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_NEAREST)
    got, lines = _check(trace(big, WIDTH_M), tuple(round(v * 1.5) for v in bounds), tol=5)
    assert len(lines) == len(base[1])


def _eighty():
    img, bounds = _plan()
    small = cv2.resize(img, None, fx=0.8, fy=0.8, interpolation=cv2.INTER_AREA)
    small = np.where(small > 40, 255, 0).astype(np.uint8)
    got, lines = _check(trace(small, WIDTH_M), tuple(round(v * 0.8) for v in bounds), tol=4)
    assert any(not line.vertical and abs(line.axis - 320) <= 3 for line in lines)


def _conservative():
    assert trace(np.zeros((400, 600), np.uint8), WIDTH_M) is None
    assert trace(np.zeros((400, 600), np.float32), WIDTH_M) is None
    assert trace(np.zeros((40, 60), np.uint8), WIDTH_M) is None
    img, _ = _plan()
    assert trace(img, "wide") is None
    assert trace(img, 0) is None
    # A solid poché plan belongs to the legacy tracer.
    solid = np.zeros((500, 800), np.uint8)
    cv2.rectangle(solid, (100, 100), (700, 400), 255, 14)
    cv2.line(solid, (400, 100), (400, 400), 255, 10)
    assert trace(solid, 12) is None
    # Single hairline plans have no wall pairs.
    single = np.zeros((500, 800), np.uint8)
    cv2.rectangle(single, (100, 100), (700, 400), 255, 1)
    cv2.line(single, (400, 100), (400, 400), 255, 1)
    assert trace(single, 12) is None


if __name__ == "__main__":
    unittest.main()
