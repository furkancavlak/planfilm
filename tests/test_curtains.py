"""Which windows share a pair of curtains."""

import unittest

from planfilm.lighting.settings import curtain_rows

ROOM = dict(name="Salon", kind="living", rect=[0, 0, 6, 4])


def level(windows, rooms=(ROOM,), wall=(0, 4, 12, 4, 0.2)):
    openings = [dict(wall=0, kind="window", offset=x, width=w) for x, w in windows]
    return dict(walls=[list(wall)], rooms=list(rooms), openings=openings)


class CurtainRows(unittest.TestCase):
    def test_a_window_alone_keeps_its_pair(self):
        self.assertEqual(curtain_rows(level([(1, 1.2), (4, 1.6)]), 0), {0: (1, 1.2), 1: (4, 1.6)})

    def test_close_windows_are_one_row(self):
        rows = curtain_rows(level([(4.5, 0.6), (1, 0.6), (1.8, 0.6), (2.6, 0.6)]), 0)
        self.assertEqual(set(rows), {0, 1})
        self.assertAlmostEqual(rows[1][0], 1.8)
        self.assertAlmostEqual(rows[1][1], 2.2)

    def test_a_row_ends_at_the_next_room(self):
        windows = [(5.5, 0.8), (6.8, 0.8), (7.8, 0.8)]
        for name, kind, count in (
            ("Yatak odası", "bedroom", 2),
            ("Banyo", "bath", 1),
            ("Salon", "living", 1),
        ):
            other = dict(name=name, kind=kind, rect=[6, 0, 6, 4])
            near = level(windows, (ROOM, other))
            with self.subTest(name=name):
                self.assertEqual(len(curtain_rows(near, 0)), count)

    def test_direction_of_the_wall_and_doors_do_not_matter(self):
        turned = level([(7, 0.6), (7.8, 0.6)], wall=(12, 4, 0, 4, 0.2))
        turned["openings"].insert(0, dict(wall=0, kind="door", offset=9.5, width=1))
        rows = curtain_rows(turned, 0)
        self.assertEqual(list(rows), [1])
        self.assertAlmostEqual(rows[1][1], 1.4)


if __name__ == "__main__":
    unittest.main()
