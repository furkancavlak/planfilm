"""Synthetic tests for closed inclined facades and joined partitions."""

import math
import unittest

import cv2
import numpy as np

from planfilm.reader import painted_floor


def _mask(points, shape=(420, 420)):
    plan = np.zeros(shape, np.uint8)
    cv2.fillPoly(plan, [np.array(points, np.int32)], 1)
    return plan > 0


class FootprintTraceTest(unittest.TestCase):
    def test_inclined_edge_meets_axis_centrelines(self):
        plan = _mask([(40, 40), (360, 40), (360, 200), (200, 360), (40, 360)])
        lines, slant = painted_floor._outline(plan, 20, 20)
        self.assertEqual(len(slant), 1)
        ax, ay, bx, by, _ = slant[0]
        ends = sorted([(ax, ay), (bx, by)])
        # The axis walls run 10 px inside the contour; the facade ends on them.
        self.assertAlmostEqual(ends[0][1], 350, delta=1.5)
        self.assertAlmostEqual(ends[1][0], 350, delta=1.5)
        self.assertTrue(any(line.vertical and abs(line.axis - 350) <= 1.5 for line in lines))

    def test_consecutive_inclined_edges_share_a_joint(self):
        plan = _mask(
            [(40, 40), (360, 40), (360, 200), (300, 330), (150, 370), (40, 370)], (420, 420)
        )
        _, slant = painted_floor._outline(plan, 20, 20)
        self.assertEqual(len(slant), 2)
        first, second = ([(s[0], s[1]), (s[2], s[3])] for s in slant)
        self.assertLessEqual(min(math.dist(p, q) for p in first for q in second), 1.5)

    def test_orthogonal_outline_is_unchanged(self):
        plan = _mask([(40, 40), (360, 40), (360, 200), (200, 200), (200, 360), (40, 360)])
        lines, slant = painted_floor._outline(plan, 8, 20)
        self.assertEqual(slant, [])
        self.assertEqual(len(lines), 6)

    def test_short_gap_in_partition_is_joined(self):
        ink = np.zeros((240, 240), np.uint8)
        cv2.line(ink, (40, 100), (80, 140), 255, 5)
        # Wider than the Hough bridge, narrower than any doorway.
        cv2.line(ink, (86, 146), (130, 190), 255, 5)
        out = painted_floor.partitions(ink, [[40, 20, 210, 190, 5]], 30, [[0, 0, 240, 0, 240]])
        self.assertEqual(len(out), 1)
        x, y, u, v, _ = out[0]
        self.assertGreater(math.dist((x, y), (u, v)), 108)
        self.assertAlmostEqual(y - x, 60, delta=5)

    def test_doorway_between_partitions_stays_open(self):
        ink = np.zeros((300, 300), np.uint8)
        cv2.line(ink, (40, 100), (90, 150), 255, 5)
        cv2.line(ink, (120, 180), (170, 230), 255, 5)
        out = painted_floor.partitions(ink, [[40, 20, 270, 250, 5]], 30, [[0, 0, 300, 0, 300]])
        self.assertEqual(len(out), 2)

    def test_partition_end_reaches_nearby_wall(self):
        segment = [100.0, 100.0, 150.0, 150.0, 4]
        x, y, u, v, _ = painted_floor._reach(segment, [[157, 0, 157, 300, 6]], 30)
        self.assertAlmostEqual(u, 157, delta=0.01)
        self.assertAlmostEqual(v, 157, delta=0.01)
        self.assertEqual((x, y), (100.0, 100.0))
        far = painted_floor._reach(segment, [[200, 0, 200, 300, 6]], 30)
        self.assertEqual(far[:4], segment[:4])


if __name__ == "__main__":
    unittest.main()
