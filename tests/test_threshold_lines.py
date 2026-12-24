import copy
import unittest

import numpy as np

from planfilm.reader.threshold_lines import clean_thresholds

PPM = 100.0
ORIGIN = 10.0

TOP = [0.0, 0.0, 5.0, 0.0, 0.2]
LEFT = [0.0, 0.0, 0.0, 4.0, 0.2]
RIGHT = [5.0, 0.0, 5.0, 4.0, 0.2]
BOTTOM = [0.0, 4.0, 5.0, 4.0, 0.15]
SILL_LINE = [1.2, 3.75, 3.6, 3.75, 0.02]
WINDOW = {"wall": 0, "kind": "window", "offset": 1.5, "width": 0.8, "sill": 0.86, "height": 1.38}
PASSAGE = {"wall": 3, "kind": "passage", "offset": 2.5, "width": 1.0, "sill": 0, "height": 2.18}


def _px(value):
    return int(round(ORIGIN + value * PPM))


def _render(walls, gaps=(), fills=()):
    """Draw walls as solid bands, then clear (wall, lo, hi) doorway gaps."""
    gray = np.full((430, 530), 255, np.uint8)
    for x1, y1, x2, y2, thickness in walls:
        if y1 == y2:
            gray[
                _px(y1 - thickness / 2) : _px(y1 + thickness / 2),
                _px(min(x1, x2)) : _px(max(x1, x2)),
            ] = 0
        else:
            gray[
                _px(min(y1, y2)) : _px(max(y1, y2)),
                _px(x1 - thickness / 2) : _px(x1 + thickness / 2),
            ] = 0
    for index, lo, hi in gaps:
        _, y, _, _, thickness = walls[index]
        gray[_px(y - thickness / 2) : _px(y + thickness / 2), _px(lo) : _px(hi)] = 255
    for x0, y0, x1, y1 in fills:
        gray[_px(y0) : _px(y1), _px(x0) : _px(x1)] = 40
    return gray


def _floor(walls, openings):
    return {
        "walls": copy.deepcopy(walls),
        "openings": copy.deepcopy(openings),
        "px_per_m": PPM,
        "source_box": [ORIGIN, ORIGIN, 500.0, 400.0],
    }


class CleanThresholdsTest(unittest.TestCase):
    def setUp(self):
        self.walls = [TOP, LEFT, RIGHT, BOTTOM, SILL_LINE]
        self.openings = [WINDOW, PASSAGE]

    def assertUnchanged(self, floor, gray):
        before = copy.deepcopy(floor)
        self.assertEqual(clean_thresholds(floor, gray), 0)
        self.assertEqual(floor, before)

    def test_cuts_hairline_across_passage_and_keeps_side_portions(self):
        floor = _floor(self.walls, self.openings)
        gray = _render(self.walls, gaps=[(3, 2.0, 3.0)])
        self.assertEqual(clean_thresholds(floor, gray), 1)
        self.assertEqual(floor["walls"][:4], [TOP, LEFT, RIGHT, BOTTOM])
        self.assertEqual(floor["walls"][4], [1.2, 3.75, 2.0, 3.75, 0.02])
        self.assertEqual(floor["walls"][5], [3.0, 3.75, 3.6, 3.75, 0.02])
        self.assertEqual(len(floor["walls"]), 6)
        self.assertEqual(floor["openings"], self.openings)

    def test_follows_reversed_host_and_line_direction(self):
        host = [5.0, 4.0, 0.0, 4.0, 0.15]
        line = [3.6, 3.75, 1.2, 3.75, 0.02]
        walls = [TOP, LEFT, RIGHT, host, line]
        door = dict(PASSAGE, kind="door", offset=2.2)  # spans x 2.3 to 3.3
        floor = _floor(walls, [WINDOW, door])
        gray = _render(walls, gaps=[(3, 2.3, 3.3)])
        self.assertEqual(clean_thresholds(floor, gray), 1)
        self.assertEqual(floor["walls"][4], [2.3, 3.75, 1.2, 3.75, 0.02])
        self.assertEqual(floor["walls"][5], [3.6, 3.75, 3.3, 3.75, 0.02])

    def test_removes_covered_hairline_and_remaps_opening_walls(self):
        line = [2.1, 3.75, 2.9, 3.75, 0.02]
        walls = [TOP, line, LEFT, RIGHT, BOTTOM]
        passage = dict(PASSAGE, wall=4)
        floor = _floor(walls, [WINDOW, passage])
        gray = _render(walls, gaps=[(4, 2.0, 3.0)])
        self.assertEqual(clean_thresholds(floor, gray), 1)
        self.assertEqual(floor["walls"], [TOP, LEFT, RIGHT, BOTTOM])
        self.assertEqual(floor["openings"], [WINDOW, dict(PASSAGE, wall=3)])

    def test_keeps_line_in_front_of_window(self):
        window = dict(PASSAGE, kind="window", sill=0.86)
        floor = _floor(self.walls, [WINDOW, window])
        self.assertUnchanged(floor, _render(self.walls, gaps=[(3, 2.0, 3.0)]))

    def test_keeps_raised_passage(self):
        raised = dict(PASSAGE, sill=0.4)
        floor = _floor(self.walls, [WINDOW, raised])
        self.assertUnchanged(floor, _render(self.walls, gaps=[(3, 2.0, 3.0)]))

    def test_keeps_thick_parallel_wall(self):
        walls = self.walls[:4] + [[1.2, 3.75, 3.6, 3.75, 0.12]]
        floor = _floor(walls, self.openings)
        self.assertUnchanged(floor, _render(walls, gaps=[(3, 2.0, 3.0)]))

    def test_keeps_line_beyond_walk_clearance(self):
        walls = self.walls[:4] + [[1.2, 3.3, 3.6, 3.3, 0.02]]
        floor = _floor(walls, self.openings)
        self.assertUnchanged(floor, _render(walls, gaps=[(3, 2.0, 3.0)]))

    def test_keeps_line_barely_touching_opening(self):
        walls = self.walls[:4] + [[2.8, 3.75, 4.5, 3.75, 0.02]]
        floor = _floor(walls, self.openings)
        self.assertUnchanged(floor, _render(walls, gaps=[(3, 2.0, 3.0)]))

    def test_requires_drawn_stroke(self):
        floor = _floor(self.walls, self.openings)
        self.assertUnchanged(floor, _render(self.walls[:4], gaps=[(3, 2.0, 3.0)]))

    def test_requires_open_doorway_in_drawing(self):
        floor = _floor(self.walls, self.openings)
        self.assertUnchanged(floor, _render(self.walls))

    def test_requires_clear_band_between_line_and_doorway(self):
        floor = _floor(self.walls, self.openings)
        gray = _render(self.walls, gaps=[(3, 2.0, 3.0)], fills=[(2.0, 3.8, 3.0, 3.9)])
        self.assertUnchanged(floor, gray)

    def test_keeps_line_that_hosts_an_opening(self):
        door = {"wall": 4, "kind": "door", "offset": 0.4, "width": 0.3, "sill": 0, "height": 2.1}
        floor = _floor(self.walls, self.openings + [door])
        self.assertUnchanged(floor, _render(self.walls, gaps=[(3, 2.0, 3.0)]))

    def test_skips_unresolvable_opening_reference(self):
        floor = _floor(self.walls, self.openings + [dict(PASSAGE, wall=99)])
        self.assertUnchanged(floor, _render(self.walls, gaps=[(3, 2.0, 3.0)]))

    def test_skips_missing_scale_or_image(self):
        floor = _floor(self.walls, self.openings)
        del floor["px_per_m"]
        self.assertUnchanged(floor, _render(self.walls, gaps=[(3, 2.0, 3.0)]))
        self.assertUnchanged(_floor(self.walls, self.openings), None)

    def test_skips_image_outside_plan(self):
        floor = _floor(self.walls, self.openings)
        self.assertUnchanged(floor, np.full((50, 50), 255, np.uint8))


if __name__ == "__main__":
    unittest.main()
