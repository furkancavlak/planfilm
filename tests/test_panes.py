"""An outer wall that was traced as two pieces is joined again across its window."""

import unittest

import cv2
import numpy as np

from planfilm.reader import cad_openings

PPM, LEFT, TOP = 60, 40, 40


def drawing(lines=3):
    """A room of 6 x 4 m; the lower wall has a pane of two metres, the right one a pane of one."""
    gray = np.full((330, 450), 250, np.uint8)

    def fill(x0, y0, x1, y1, tone=20):
        gray[round(TOP + y0 * PPM) : round(TOP + y1 * PPM) + 1, round(LEFT + x0 * PPM) : round(LEFT + x1 * PPM) + 1] = tone

    fill(-0.12, -0.12, 6.12, 4.12)
    fill(0.12, 0.12, 5.88, 3.88, 250)
    fill(2, 3.88, 4, 4.12, 250)
    fill(5.88, 1.5, 6.12, 2.5, 250)
    for at in np.linspace(-0.11, 0.11, lines) if lines else ():
        row, column = round(TOP + (4 + at) * PPM), round(LEFT + (6 + at) * PPM)
        gray[row, LEFT + 2 * PPM : LEFT + 4 * PPM] = 90
        gray[TOP + round(1.5 * PPM) : TOP + round(2.5 * PPM), column] = 90
    return cv2.GaussianBlur(gray, (3, 3), 0.5)


def floor():
    """The pieces out of order, so that the later one is taken away on one wall, the earlier on the other."""
    return {
        "height": 2.7,
        "px_per_m": PPM,
        "source_box": [LEFT, TOP, 6 * PPM, 4 * PPM],
        "rooms": [{"name": "Oda 1", "kind": "other", "rect": [0, 0, 6, 4]}],
        "walls": [
            [6, 2.5, 6, 4, 0.24],
            [0, 0, 6, 0, 0.24],
            [0, 4, 2, 4, 0.24],
            [0, 0, 0, 4, 0.24],
            [6, 0, 6, 1.5, 0.24],
            [4, 4, 6, 4, 0.24],
        ],
        "openings": [
            {"wall": 1, "kind": "door", "offset": 3, "width": 0.9, "sill": 0, "height": 2.1},
            {"wall": 5, "kind": "door", "offset": 1, "width": 0.8, "sill": 0, "height": 2.1},
        ],
    }


class PaneTests(unittest.TestCase):
    def test_wall_pieces_are_joined_across_the_glass(self):
        level = floor()
        cad_openings.panes(drawing(), level)
        self.assertEqual(len(level["walls"]), 4)
        found = {
            (tuple(level["walls"][o["wall"]][:4]), o["kind"]): (o["offset"], o["width"])
            for o in level["openings"]
        }
        self.assertEqual(
            found,
            {
                ((0, 0, 6, 0), "door"): (3, 0.9),
                ((0, 4, 6, 4), "door"): (5, 0.8),
                ((0, 4, 6, 4), "window"): (3, 2),
                ((6, 0, 6, 4), "window"): (2, 1),
            },
        )

    def test_a_blank_gap_or_a_single_line_is_no_window(self):
        for lines in (0, 1):
            level = floor()
            cad_openings.panes(drawing(lines), level)
            self.assertEqual(level, floor())

    def test_a_gap_between_two_rooms_is_no_window(self):
        level = floor()
        level["rooms"] = [{"name": "a", "rect": [0, 0, 6, 4]}, {"name": "b", "rect": [0, 4, 6, 3]}, {"name": "c", "rect": [6, 0, 3, 4]}]
        before = [list(wall) for wall in level["walls"]]
        cad_openings.panes(drawing(), level)
        self.assertEqual(level["walls"], before)

    def test_a_doorway_with_a_threshold_is_no_window(self):
        for leaves in (True, False):  # some drawings show the arc alone
            level, gray = floor(), drawing(2)
            for x, y, reach, turn in ((2, 3.88, 2, -90), (5.88, 1.5, 1, 90)):
                corner = round(LEFT + x * PPM), round(TOP + y * PPM)
                leaf = (corner[0], corner[1] - reach * PPM) if x == 2 else (corner[0] - reach * PPM, corner[1])
                if leaves:
                    cv2.line(gray, corner, leaf, 40, 3)
                cv2.ellipse(gray, corner, (reach * PPM, reach * PPM), 0, *sorted((turn, 0 if x == 2 else 180)), 80, 2)
            cad_openings.panes(gray, level)
            self.assertEqual(level, floor())

    def test_a_terrace_is_open_air(self):
        level = floor()
        level["rooms"].append({"name": "Teras", "kind": "terrace", "rect": [0, 4, 6, 3]})
        cad_openings.panes(drawing(), level)
        self.assertEqual(sum(o["kind"] == "window" for o in level["openings"]), 2)
        level = floor()
        level["rooms"][0]["kind"] = "terrace"  # lines between the walls of a terrace are its railing
        cad_openings.panes(drawing(), level)
        self.assertEqual(len(level["walls"]), 6)


if __name__ == "__main__":
    unittest.main()
