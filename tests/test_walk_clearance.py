"""Check the finished camera trajectory, not just the directed points."""

import copy
import unittest

from tests.test_walk import walking_plan

from planfilm.camera.walk import validate_walk
from planfilm.engine import tour_options


class ClearanceTests(unittest.TestCase):
    def setUp(self):
        self.plan = walking_plan()
        self.route = self.plan["tour"]["walk"]
        self.level = self.plan["floors"][0]

    def test_crossing_hall_through_open_passage(self):
        self.route[1]["eye"] = [7.9, 6.76, 1.5]
        validate_walk(self.plan)
        # The same XY coordinates are not sufficient if we clip the lintel.
        self.route.insert(1, dict(self.route[1], eye=[7, 6.76, 2.35]))
        with self.assertRaisesRegex(ValueError, "duvarla"):
            validate_walk(self.plan)

    def test_window_is_solid_even_between_frames(self):
        self.route[1].update(eye=[3.2, 7.16, 1.5], frames=4)
        self.route.append(dict(self.route[1], eye=[3.2, 16.0, 1.5]))
        with self.assertRaisesRegex(ValueError, "duvarla"):
            tour_options(self.plan, walk=True)
        # The unrelated showcase is still available.
        self.assertEqual(tour_options(self.plan, presentation=True), (960, 12))

    def test_slabs_require_a_stair_void_across_the_whole_transition(self):
        upper = copy.deepcopy(self.level)
        upper["name"] = "Üst"
        self.plan["floors"].append(upper)
        self.route[1]["eye"] = [6.34, 6.76, self.level["height"] + 1.5]
        with self.assertRaisesRegex(ValueError, "döşeme"):
            validate_walk(self.plan)
        upper["rooms"].append(dict(name="Basamak", kind="stairs", rect=[5.55, 5.7, 1.3, 1.5]))
        validate_walk(self.plan)

    def test_roof_and_ground_are_solid(self):
        for z, error in [(self.level["height"] + 1, "çatı"), (-1, "zemin")]:
            with self.subTest(z=z):
                self.route[1]["eye"] = [6.4, 5.8, z]
                with self.assertRaisesRegex(ValueError, error):
                    validate_walk(self.plan)

    def test_checks_furniture_between_clear_endpoints(self):
        for kind, message in [("cabinet", "dolap"), ("shower", "eşya"), ("plant", "eşya")]:
            with self.subTest(kind=kind):
                self.level["items"] = [dict(kind=kind, rect=[6.1, 6.05, 0.5, 0.38])]
                with self.assertRaisesRegex(ValueError, message):
                    validate_walk(self.plan)

    def test_low_parapet_can_be_crossed_above_the_rail(self):
        self.level["parapets"] = [len(self.level["walls"])]
        self.level["walls"].append([5.9, 6.2, 6.7, 6.2, 0.12])
        self.route[1]["eye"] = [6.34, 5.7, 1.5]
        validate_walk(self.plan)
        self.route.insert(1, dict(self.route[1], eye=[6.34, 6.2, 0.97]))
        with self.assertRaisesRegex(ValueError, "duvarla"):
            validate_walk(self.plan)
