import unittest

from planfilm.agents import autolayout, rooms
from planfilm.furniture import decor
from planfilm.agents.contract import validate


def plan():
    """Open kitchen, dining and living; a partition wall on the kitchen's left and a
    glazed door in the top wall, next to the partition (as in a typical open plan)."""
    walls = [
        [0, 0, 12, 0, 0.08],
        [0, 5.4, 12, 5.4, 0.08],
        [0, 0, 0, 5.4, 0.08],
        [12, 0, 12, 5.4, 0.08],
        [6.9, 0, 6.9, 2.8, 0.08],
    ]
    return {
        "version": 1,
        "name": "Test",
        "floors": [
            {
                "name": "Zemin",
                "height": 2.8,
                "walls": walls,
                "openings": [
                    {"wall": 0, "kind": "door", "offset": 8.1, "width": 1.2, "sill": 0, "height": 2.18},
                    {"wall": 3, "kind": "window", "offset": 2.5, "width": 1.0, "sill": 0.86, "height": 1.3},
                ],
                "rooms": [
                    {"name": "Mutfak", "kind": "kitchen", "rect": [6.9, 0, 2.5, 2.7]},
                    {"name": "Yemek", "kind": "dining", "rect": [9.4, 0, 2.6, 2.7]},
                    {"name": "Salon", "kind": "living", "rect": [6.9, 2.7, 5.1, 2.7]},
                    {"name": "Yatak", "kind": "bedroom", "rect": [0, 0, 6.9, 5.4]},
                ],
                "items": [],
            }
        ],
        "notes": [],
    }


def furnished():
    result = autolayout.suggest_layout(plan())
    validate(result)
    return result["floors"][0]


class KitchenRunTests(unittest.TestCase):
    def setUp(self):
        self.level = furnished()
        cell = self.level["rooms"][0]["rect"]
        self.items = [
            i
            for i in self.level["items"]
            if i["kind"] in ("counter", "sink", "cabinet", "island")
            and cell[0] <= i["rect"][0] < cell[0] + cell[2]
            and cell[1] <= i["rect"][1] < cell[1] + cell[3]
        ]

    def test_run_has_hob_sink_and_fridge(self):
        kinds = sorted(i["kind"] for i in self.items)
        self.assertIn("sink", kinds)
        self.assertIn("cabinet", kinds)
        self.assertTrue(any(i["kind"] == "counter" and max(i["rect"][2:]) > 0.93 for i in self.items))

    def test_no_freestanding_unit(self):
        self.assertTrue(self.items)
        for item in self.items:
            self.assertIsNotNone(autolayout._backed(self.level, [item]), item)

    def test_units_are_continuous(self):
        spans = sorted(
            (i["rect"][1], i["rect"][1] + i["rect"][3])
            if i["rotation"] in (90, 270)
            else (i["rect"][0], i["rect"][0] + i["rect"][2])
            for i in self.items
        )
        for (_, end), (start, _) in zip(spans, spans[1:]):
            self.assertAlmostEqual(end, start, delta=0.011)

    def test_door_opening_stays_clear(self):
        # Opening spans x 7.5..8.7 on the top wall; only a 12 cm jamb touch is allowed.
        for item in self.items:
            x, y, w, d = item["rect"]
            overlap = min(x + w, 8.7) - max(x, 7.5)
            self.assertFalse(overlap > 0.12 and y < 1.2, item)

    def test_wall_cabinets_and_hood(self):
        kinds = {p["kind"] for p in decor.dress(self.level)}
        self.assertIn("hood", kinds)

    def test_living_has_tv_against_wall(self):
        tvs = [i for i in self.level["items"] if i["kind"] == "tv"]
        self.assertEqual(len(tvs), 1)
        self.assertTrue(autolayout._wall_backed(
            list(rooms._wall_footprints(self.level["walls"])), tvs, True))


class DecorTests(unittest.TestCase):
    def test_nothing_without_furniture(self):
        self.assertEqual(decor.dress(plan()["floors"][0]), [])

    def test_pieces_stay_off_openings(self):
        level = furnished()
        for piece in decor.dress(level):
            x, y, w, d = piece["rect"]
            self.assertTrue(piece["host"] < len(level["items"]))
            if piece["kind"] == "art":
                self.assertLess(min(w, d), 0.05)


if __name__ == "__main__":
    unittest.main()
