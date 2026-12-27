"""An upper storey stands on the walls below it, also when the page shows it beside them."""

import copy
import unittest

from planfilm.reader import overhead


def storey(x0, y0, x1, y1, *inner):
    walls = [[x0, y0, x1, y0, 0.2], [x1, y0, x1, y1, 0.2], [x1, y1, x0, y1, 0.2], [x0, y1, x0, y0, 0.2]]
    return dict(
        walls=walls + [list(wall) for wall in inner],
        rooms=[dict(name="Oda", kind="other", rect=[x0, y0, x1 - x0, y1 - y0])],
        px_per_m=50.0,
        source_box=[100.0, 700.0, 50.0 * x1, 50.0 * y1],
    )


# A house of 10 m with a sun room of 2.4 m at each end, all on the ground floor.
GROUND = storey(0, 0, 14.8, 7, [2.4, 0, 2.4, 7, 0.2], [12.4, 0, 12.4, 7, 0.2])


class OverheadTests(unittest.TestCase):
    def test_an_upper_storey_drawn_beside_its_walls_moves_over_them(self):
        ground, upper = copy.deepcopy(GROUND), storey(1.5, 0.1, 11.6, 7.1)
        overhead.settle([ground, upper])
        self.assertEqual(ground, GROUND)
        xs = [v for wall in upper["walls"] for v in (wall[0], wall[2])]
        self.assertAlmostEqual(min(xs), 2.35, places=2)
        self.assertAlmostEqual(max(xs), 12.45, places=2)
        self.assertAlmostEqual(upper["rooms"][0]["rect"][0], 2.35, places=2)
        # Across, 10 cm are no fault. Every point still lies on the same spot of the drawing.
        self.assertAlmostEqual(upper["rooms"][0]["rect"][1], 0.1)
        self.assertAlmostEqual(upper["source_box"][0] + 50 * 2.35, 100 + 50 * 1.5, places=1)
        self.assertAlmostEqual(sum(upper["source_box"][::2]), 100 + 50 * 11.6, places=1)

    def test_a_ground_floor_drawn_lower_than_the_upper_one_keeps_the_plan_at_zero(self):
        ground, upper = storey(0, 0.7, 8.5, 8), storey(0, 0, 7.3, 7.3)
        overhead.settle([ground, upper])
        for floor in (ground, upper):
            self.assertAlmostEqual(min(wall[1] for wall in floor["walls"]), 0.0, places=6)
        self.assertAlmostEqual(ground["source_box"][1], 700 + 50 * 0.7, places=3)
        self.assertAlmostEqual(upper["source_box"][1], 700.0, places=3)

    def test_a_storey_that_stands_well_or_fits_nowhere_stays(self):
        for upper in (
            storey(2.5, 0, 12.3, 7),  # over the walls already
            storey(1.0, 0, 7.5, 7),  # one wall could be met, the other not
            storey(5.0, 0, 15.0, 7),  # too far away
        ):
            floors = [copy.deepcopy(GROUND), copy.deepcopy(upper)]
            overhead.settle(floors)
            self.assertEqual(floors, [GROUND, upper])


if __name__ == "__main__":
    unittest.main()
