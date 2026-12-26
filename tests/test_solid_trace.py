import unittest

import cv2
import numpy as np

from planfilm.reader import solid_trace, vision

PPM = 60


def _wall(ink, x0, y0, x1, y1, t=0.25, value=240):
    r = t / 2

    def p(v):
        return int(round(v * PPM))

    cv2.rectangle(
        ink,
        (p(min(x0, x1) - r), p(min(y0, y1) - r)),
        (p(max(x0, x1) + r), p(max(y0, y1) + r)),
        value,
        -1,
    )


def _plan():
    """Textured 10 x 7 m plan with windows, doors, a porch recess and furniture."""
    rng = np.random.default_rng(3)
    ink = np.zeros((9 * PPM, 12 * PPM), np.uint8)
    ink[PPM : 8 * PPM, PPM : 11 * PPM] = rng.integers(30, 90, (7 * PPM, 10 * PPM))
    ink[int(7.4 * PPM) : 8 * PPM, int(4.5 * PPM) : int(7.5 * PPM)] = 0
    for x0, y0, x1, y1 in [
        (1, 1, 2, 1),
        (4, 1, 11, 1),  # top wall, 2 m window
        (1, 1, 1, 2.5),
        (1, 5.5, 1, 8),  # left wall, 3 m window
        (11, 1, 11, 8),
        (1, 8, 4.5, 8),
        (7.5, 8, 11, 8),  # bottom wall around the recess
        (4.5, 7.4, 4.5, 8),
        (7.5, 7.4, 7.5, 8),
        (4.5, 7.4, 5.4, 7.4),
        (6.4, 7.4, 7.5, 7.4),  # entrance door
        (7, 1, 7, 2.5),
        (7, 3.4, 7, 7.4),  # partition with a door
        (7, 4, 8.5, 4),
        (9.4, 4, 11, 4),
    ]:
        _wall(ink, x0, y0, x1, y1)
    for off in (-0.06, 0.06):  # window glazing hairlines
        y = int(round((1 + off) * PPM))
        cv2.line(ink, (2 * PPM, y), (4 * PPM, y), 200, 1)
        x = int(round((1 + off) * PPM))
        cv2.line(ink, (x, int(2.5 * PPM)), (x, int(5.5 * PPM)), 200, 1)
    cv2.ellipse(ink, (int(5.4 * PPM), int(7.4 * PPM)), (PPM, PPM), 0, 270, 360, 220, 1)
    cv2.rectangle(ink, (2 * PPM, 5 * PPM), (int(3.2 * PPM), int(5.5 * PPM)), 200, -1)
    cv2.putText(
        ink, "LIVING ROOM", (int(2 * PPM), int(3 * PPM)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 230, 1
    )
    return ink


def _closed(bounds, lines, ppm):
    pieces, approximate = vision._rooms(lines, bounds)
    assert not approximate
    assert not vision._incomplete_outline(lines, pieces, ppm)
    return len({p[0] for p in pieces})


def _covers(lines, vertical, axis, position, ppm, tol=0.15):
    return any(
        line.vertical == vertical
        and abs(line.axis - axis) <= tol * ppm
        and line.start <= position <= line.end
        for line in lines
    )


class SolidTraceTest(unittest.TestCase):
    def test_synthetic_plan_closes_and_keeps_recess(self):
        for factor in (1.0, 0.65):
            ink = _plan()
            if factor != 1.0:
                ink = cv2.resize(ink, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
            ppm = PPM * factor
            result = list(solid_trace.trace(ink, 10.25))
            assert result
            bounds, lines = result[0]
            assert _closed(bounds, lines, ppm) >= 3
            x0, y0, x1, y1 = (v / ppm for v in bounds)
            assert max(abs(x0 - 1), abs(y0 - 1), abs(x1 - 11), abs(y1 - 8)) <= 0.2
            # Windows and doors become continuous walls.
            assert _covers(lines, False, ppm, 3 * ppm, ppm)
            assert _covers(lines, True, ppm, 4 * ppm, ppm)
            assert _covers(lines, False, 7.4 * ppm, 5.9 * ppm, ppm)
            assert _covers(lines, True, 7 * ppm, 3 * ppm, ppm)
            # The porch recess mouth stays open and furniture is dropped.
            assert not _covers(lines, False, 8 * ppm, 6 * ppm, ppm)
            assert not any(
                not line.vertical
                and abs(line.axis - 5.25 * ppm) < 0.3 * ppm
                and line.start < 3 * ppm < line.end
                for line in lines
            )
            assert all(isinstance(line.axis, int) and line.end > line.start for line in lines)

    def test_a_clipped_corner_is_drawn_square(self):
        for flip, recess in [*(((x, y), False) for x in (1, -1) for y in (1, -1)), ((1, 1), True)]:
            ink = np.zeros((9 * PPM, 12 * PPM), np.uint8)
            for x0, y0, x1, y1 in [
                (1.4, 1, 11, 1),
                (1.4, 1, 1.4, 1.6),  # the step
                *([(1, 1.6, 1.4, 1.6)] if recess else []),
                (1, 1.6, 1, 8),
                (11, 1, 11, 8),
                (1, 8, 11, 8),
                (6, 1, 6, 8),
            ]:
                _wall(ink, x0, y0, x1, y1)
            ink = np.ascontiguousarray(ink[:: flip[1], :: flip[0]])
            bounds, lines = next(solid_trace.trace(ink, 10))
            uprights = [line for line in lines if line.vertical]
            self.assertEqual(len(uprights), 4 if recess else 3, flip)
            self.assertEqual(_closed(bounds, lines, PPM), 2)

    def test_a_short_wall_at_a_plain_corner_stays(self):
        lines = [
            solid_trace.Line(False, 60, 71, 657, 20),
            solid_trace.Line(True, 60, 71, 1194, 20),
            solid_trace.Line(True, 668, 71, 865, 20),
            solid_trace.Line(True, 668, 977, 1194, 20),
            solid_trace.Line(False, 1204, 71, 479, 20),
            solid_trace.Line(False, 1204, 591, 657, 20),
        ]
        kept = solid_trace._square_corners(list(lines), 54.5, 6.5)
        self.assertEqual(len(kept), len(lines))

    def test_a_window_from_the_house_corner_to_a_bay_is_a_wall(self):
        for drawn in (True, False):
            ink = np.zeros((9 * PPM, 12 * PPM), np.uint8)
            for x0, y0, x1, y1 in [
                (2, 1, 11, 1),
                (1.4, 2.2, 2, 2.2),  # the bay
                (1.4, 2.2, 1.4, 5),
                (1.4, 5, 2, 5),
                (2, 5, 2, 8),
                (11, 1, 11, 8),
                (2, 8, 11, 8),
                (6, 1, 6, 8),
            ]:
                _wall(ink, x0, y0, x1, y1)
            if drawn:
                for off in (-0.06, 0.06):
                    x = round((2 + off) * PPM)
                    cv2.line(ink, (x, PPM), (x, round(2.2 * PPM)), 200, 1)
            _, lines = next(solid_trace.trace(ink, 9.6))
            self.assertEqual(_covers(lines, True, 2 * PPM, 1.6 * PPM, PPM), drawn)

    def test_rejects_blank_and_tiny(self):
        assert list(solid_trace.trace(np.zeros((300, 300), np.uint8), 8)) == []
        assert list(solid_trace.trace(np.zeros((8, 8), np.uint8), 8)) == []

    def test_runlen(self):
        m = np.array([[0, 1, 1, 0, 1], [1, 1, 1, 1, 0]], np.uint8)
        assert solid_trace._runlen(m).tolist() == [[0, 2, 2, 0, 1], [4, 4, 4, 4, 0]]
