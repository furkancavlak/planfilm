import unittest

import cv2
import numpy as np

from planfilm.reader.painted_floor import trace


def _covered(pieces, x, y):
    return any(x0 <= x < x1 and y0 <= y < y1 for _, x0, x1, y0, y1 in pieces)


def _check_tiling(pieces, shape):
    paint = np.zeros(shape[:2], np.int32)
    for label, x0, x1, y0, y1 in pieces:
        assert isinstance(label, int) and x0 < x1 and y0 < y1
        paint[y0:y1, x0:x1] += 1
    assert paint.max() == 1


def _synthetic():
    rgb = np.full((300, 400, 3), 255, np.uint8)
    cv2.rectangle(rgb, (40, 40), (200, 200), (250, 242, 185), -1)
    cv2.rectangle(rgb, (80, 200), (150, 245), (170, 210, 240), -1)
    cv2.rectangle(rgb, (80, 200), (150, 245), (40, 40, 40), 1)
    for box in ((40, 40, 200, 200), (200, 60, 300, 200)):
        cv2.rectangle(rgb, box[:2], box[2:], (0, 0, 0), 6)
    cv2.line(rgb, (120, 40), (120, 110), (0, 0, 0), 6)
    cv2.line(rgb, (120, 125), (120, 200), (0, 0, 0), 6)
    rgb[197:204, 100:118] = 255  # front door
    return rgb


class PaintedFloorTest(unittest.TestCase):
    def test_synthetic_garage_and_porch(self):
        bounds, lines, pieces, oblique = trace(_synthetic(), 12.0)
        _check_tiling(pieces, (300, 400))
        assert oblique is False
        assert (
            _covered(pieces, 250, 130) and _covered(pieces, 80, 120) and _covered(pieces, 160, 120)
        )
        assert not _covered(pieces, 115, 225)
        assert any(
            not line.vertical and abs(line.axis - 200) <= 4 and line.start <= 95 and line.end >= 125
            for line in lines
        )
        assert len({p[0] for p in pieces}) >= 3

    def test_insufficient_evidence(self):
        assert trace(np.full((200, 200, 3), 255, np.uint8), 10.0) is None
        drawing = np.full((300, 300, 3), 255, np.uint8)
        cv2.rectangle(drawing, (40, 40), (260, 260), (0, 0, 0), 5)
        assert trace(drawing, 10.0) is None
        assert trace(np.zeros((10, 10), np.uint8), 10.0) is None
        swatch = np.full((300, 300, 3), 255, np.uint8)
        swatch[50:250, 50:250] = (250, 240, 180)
        assert trace(swatch, 10.0) is None
