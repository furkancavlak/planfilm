"""Floor boards drawn as lines, in made-up plans."""

import unittest

import cv2
import numpy as np

from planfilm.reader import boards

PPM = 60


def _plan(solid=False, floor=True):
    """Two rooms, 9 x 5 m, with hollow or solid walls, a window and a name."""
    ink = np.zeros((7 * PPM, 11 * PPM), np.uint8)
    walls = np.zeros_like(ink)
    for x0, y0, x1, y1 in ((1, 1, 10, 1), (1, 6, 10, 6), (1, 1, 1, 6), (10, 1, 10, 6), (6, 1, 6, 6)):
        start, end = (round((v - 0.1) * PPM) for v in (x0, y0)), (round((v + 0.1) * PPM) for v in (x1, y1))
        cv2.rectangle(walls, tuple(start), tuple(end), 240, -1)
    if not solid:
        walls[cv2.erode(walls, np.ones((5, 5), np.uint8)) > 0] = 0
    if floor:
        for y in np.arange(1.2, 5.85, 0.14):
            cv2.line(ink, (round(1.1 * PPM), round(y * PPM)), (round(5.9 * PPM), round(y * PPM)), 150, 1)
        for x in np.arange(6.2, 9.85, 0.14):
            cv2.line(ink, (round(x * PPM), round(1.1 * PPM)), (round(x * PPM), round(5.9 * PPM)), 150, 1)
    name = np.zeros_like(ink)
    cv2.putText(name, "HALL", (2 * PPM, 3 * PPM), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 240, 2)
    return np.maximum(np.maximum(ink, walls), name), walls, name


class BoardsTest(unittest.TestCase):
    def test_boards_go_and_walls_and_names_stay(self):
        ink, walls, name = _plan()
        bare = boards.sand(ink, 9.2)
        self.assertIsNotNone(bare)
        for kept, share in ((walls, 0.99), (name, 0.9)):
            self.assertGreater((bare[kept > 200] > 200).mean(), share)
        inside = np.zeros_like(ink, bool)
        inside[round(3.4 * PPM) : round(5.5 * PPM), round(1.5 * PPM) : round(5.5 * PPM)] = True
        inside[round(1.5 * PPM) : round(5.5 * PPM), round(6.5 * PPM) : round(9.5 * PPM)] = True
        self.assertEqual(int((bare[inside] > 60).sum()), 0)

    def test_a_drawing_without_boards_or_with_solid_walls_is_left_alone(self):
        self.assertIsNone(boards.sand(_plan(floor=False)[0], 9.2))
        self.assertIsNone(boards.sand(_plan(solid=True)[0], 9.2))
        self.assertIsNone(boards.sand(np.zeros((300, 300), np.uint8), 9.2))

    def test_the_treads_of_a_stair_are_no_boards(self):
        ink = _plan(floor=False)[0]
        for y in np.arange(1.3, 5.8, 0.28):
            cv2.line(ink, (round(9 * PPM), round(y * PPM)), (round(9.9 * PPM), round(y * PPM)), 200, 1)
        self.assertIsNone(boards.sand(ink, 9.2))


if __name__ == "__main__":
    unittest.main()
