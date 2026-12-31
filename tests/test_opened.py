"""The shot that takes the roof and the upper storeys off the house: times and lids only."""

import unittest

from planfilm.building import opened


class HeightTest(unittest.TestCase):
    def test_the_house_is_whole_at_both_ends_and_fully_open_in_between(self):
        for storeys in range(1, opened.MOST + 1):
            last = opened.frames(storeys) - 1
            self.assertEqual(opened.heights(0, storeys), [0.0] * storeys)
            self.assertEqual(opened.heights(last, storeys), [0.0] * storeys)
            self.assertTrue(any(min(opened.heights(i, storeys)) == opened.AWAY for i in range(last)))

    def test_no_lid_passes_through_the_one_above_it(self):
        for storeys in range(2, opened.MOST + 1):
            for i in range(opened.frames(storeys)):
                high = opened.heights(i, storeys)
                self.assertTrue(all(a <= b + 1e-9 for a, b in zip(high, high[1:])), (storeys, i, high))

    def test_every_storey_is_seen_alone_for_a_second(self):
        for storeys in range(1, opened.MOST + 1):
            for k in range(storeys):
                seen = sum(all(h == 0 for h in high[:k]) and all(h == opened.AWAY for h in high[k:])
                           for high in (opened.heights(i, storeys) for i in range(opened.frames(storeys))))
                self.assertGreaterEqual(seen, 24)

    def test_a_tall_house_stays_closed(self):
        self.assertEqual(opened.frames(opened.MOST + 1), 0)
        self.assertEqual(opened.frames(0), 0)


class LidTest(unittest.TestCase):
    TOPS = [3.0, 6.0]

    def test_things_go_with_what_they_stand_on(self):
        for bottom, top, wanted in ((0, 3.0, 0), (0, 2.1, 0), (2.82, 3.0, 1), (3.0, 3.9, 1), (3.0, 6.0, 1), (5.9, 6.3, 2), (6.0, 7.5, 2)):
            self.assertEqual(opened.lid(bottom, top, self.TOPS), wanted, (bottom, top))

    def test_a_lamp_leaves_with_its_ceiling_and_a_wall_over_a_door_does_not(self):
        self.assertEqual(opened.lid(1.9, 2.97, self.TOPS, hanging=True), 1)
        self.assertEqual(opened.lid(2.18, 3.0, self.TOPS, wall=True, hanging=True), 0)
        self.assertEqual(opened.lid(2.98, 3.0, self.TOPS, wall=True), 0)
        self.assertEqual(opened.lid(5.2, 6.0, self.TOPS, wall=True), 1)
        self.assertEqual(opened.lid(0.0, 2.9, self.TOPS, hanging=True), 0)


if __name__ == "__main__":
    unittest.main()
