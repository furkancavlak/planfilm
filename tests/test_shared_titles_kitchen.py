"""Repeated room titles stay separate rooms; kitchen runs stand against a wall."""

import unittest
from copy import deepcopy

from planfilm.agents import rooms
from planfilm.agents.contract import validate
from planfilm.agents.autolayout import _backed, suggest_layout
from planfilm.reader.vision import number_twins


def _row_house():
    """Three walled bedrooms, a kitchen with a wide garden door and open dining.

    Modeled on a long single-storey plan: bedrooms read with one generic title,
    the kitchen shares an unwalled edge with dining and a living room below.
    """
    walls = [
        [0, 0, 17.2, 0, 0.12],
        [0, 4.0, 9.77, 4.0, 0.1],
        [0, 7.2, 17.2, 7.2, 0.12],
        [0, 0, 0, 7.2, 0.12],
        [17.2, 0, 17.2, 7.2, 0.12],
        [3.33, 0, 3.33, 4.0, 0.1],
        [6.55, 0, 6.55, 4.0, 0.1],
        [9.77, 0, 9.77, 4.0, 0.12],
    ]
    openings = [
        {"wall": 0, "kind": "door", "offset": 11.39, "width": 1.67},
        {"wall": 1, "kind": "door", "offset": 2.79, "width": 0.86},
        {"wall": 1, "kind": "door", "offset": 6.01, "width": 0.88},
        {"wall": 1, "kind": "door", "offset": 7.11, "width": 0.84},
        {"wall": 2, "kind": "door", "offset": 8.6, "width": 0.94},
    ]
    cells = [
        ("Yatak odası", "bedroom", [0, 0, 3.33, 4.0]),
        ("Yatak odası", "bedroom", [3.33, 0, 3.22, 4.0]),
        ("Yatak odası", "bedroom", [6.55, 0, 3.22, 4.0]),
        ("Mutfak", "kitchen", [9.77, 0, 3.5, 3.77]),
        ("Yemek odası", "dining", [13.27, 0, 3.93, 3.77]),
        ("Salon", "living", [9.77, 3.77, 7.43, 3.43]),
        ("Hol", "hall", [0, 4.0, 9.77, 1.1]),
        ("Hol", "hall", [6.84, 5.1, 2.93, 2.1]),
        ("Banyo", "bath", [0, 5.1, 6.84, 2.1]),
    ]
    return {
        "version": 1,
        "name": "Sıra ev",
        "floors": [
            {
                "name": "Zemin",
                "height": 3.05,
                "walls": walls,
                "openings": openings,
                "rooms": [dict(name=n, kind=k, rect=r) for n, k, r in cells],
                "items": [],
            }
        ],
    }


class SharedTitleTests(unittest.TestCase):
    def test_walled_rooms_with_one_title_get_their_own_names(self):
        plan = number_twins(_row_house())
        validate(plan)
        names = [room["name"] for room in plan["floors"][0]["rooms"]]
        self.assertEqual(names[:3], ["Yatak odası", "Yatak odası 2", "Yatak odası 3"])
        # Two cells of one hall with no wall between them stay one room.
        self.assertEqual(names[6:8], ["Hol", "Hol"])
        self.assertEqual(names[3:6], ["Mutfak", "Yemek odası", "Salon"])

    def test_existing_numbered_title_is_not_reused(self):
        plan = _row_house()
        plan["floors"][0]["rooms"][4].update(name="Yatak odası 2", kind="bedroom")
        names = [room["name"] for room in number_twins(plan)["floors"][0]["rooms"]]
        self.assertEqual(names[:3], ["Yatak odası", "Yatak odası 3", "Yatak odası 4"])
        self.assertEqual(len(set(names[:5])), 5)

    def test_sliver_behind_a_wall_keeps_the_room_title(self):
        plan = _row_house()
        level = plan["floors"][0]
        # A 0.3 m² remnant beside an inclined wall, walled off from the dining room.
        level["walls"].append([13.77, 0, 13.77, 0.6, 0.1])
        level["rooms"][4]["rect"] = [13.77, 0, 3.43, 3.77]
        level["rooms"].append(dict(name="Yemek odası", kind="dining", rect=[13.27, 0, 0.5, 0.6]))
        names = [room["name"] for room in number_twins(plan)["floors"][0]["rooms"]]
        self.assertEqual(names.count("Yemek odası"), 2)
        self.assertEqual(names[:3], ["Yatak odası", "Yatak odası 2", "Yatak odası 3"])

    def test_unread_cells_and_single_rooms_are_untouched(self):
        plan = _row_house()
        for cell, room in enumerate(plan["floors"][0]["rooms"][:3], 1):
            room.update(name=f"Oda {cell}", kind="other")
        before = deepcopy(plan)
        self.assertEqual(number_twins(plan), before)


class KitchenRunTests(unittest.TestCase):
    def test_wide_double_door_reserves_one_leaf(self):
        level = _row_house()["floors"][0]
        wide, narrow = list(rooms._door_clearances(level))[:2]
        self.assertAlmostEqual(wide[3] / 2, 0.85 + 0.06)
        self.assertAlmostEqual(narrow[3] / 2, 0.86 + 0.05)

    def test_kitchen_run_backs_onto_the_drawn_wall(self):
        plan = suggest_layout(number_twins(_row_house()))
        level = plan["floors"][0]
        x, y, w, d = level["rooms"][3]["rect"]
        run = [
            item
            for item in level["items"]
            if item["kind"] in ("counter", "sink", "cabinet")
            and x <= item["rect"][0] + item["rect"][2] / 2 <= x + w
            and y <= item["rect"][1] + item["rect"][3] / 2 <= y + d
        ]
        self.assertTrue(run)
        self.assertIsNotNone(_backed(level, run))
        # The run stands along the west wall (x = 9.77), not the open edge to dining.
        for item in run:
            self.assertLess(item["rect"][0], x + 0.4)
            self.assertEqual(item["rotation"], 270)

    def test_open_kitchen_beside_dining_has_no_table_of_its_own(self):
        level = suggest_layout(_row_house())["floors"][0]
        x, y, w, d = level["rooms"][3]["rect"]
        inside = [
            item["kind"]
            for item in level["items"]
            if x <= item["rect"][0] + item["rect"][2] / 2 <= x + w
            and y <= item["rect"][1] + item["rect"][3] / 2 <= y + d
        ]
        self.assertNotIn("table", inside)
        self.assertNotIn("chair", inside)

    def test_backed_rejects_a_run_along_an_open_edge(self):
        level = _row_house()["floors"][0]
        open_edge = [{"kind": "counter", "rect": [12.44, 1.0, 0.62, 1.07], "rotation": 90}]
        on_wall = [{"kind": "counter", "rect": [9.98, 1.0, 0.62, 1.07], "rotation": 270}]
        self.assertIsNone(_backed(level, open_edge))
        self.assertAlmostEqual(_backed(level, on_wall), 9.98 - (9.77 + 0.06 + 0.03), places=6)


if __name__ == "__main__":
    unittest.main()
