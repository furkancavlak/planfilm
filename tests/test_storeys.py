"""Two storeys on one sheet, drawn with solid walls and gaps for doors."""

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from planfilm.reader import cad_openings, vision
from tests import test_wall_gaps as house

UPPER_DOORS = [d for d in house.DOORS if d[0][0] != 0 and d[0][1] != house.DEPTH]


def upper():
    """The same walls with windows in place of the two doors that lead outside."""
    doors, windows = house.DOORS, house.WINDOWS
    try:
        house.DOORS = UPPER_DOORS
        house.WINDOWS = [*windows, ((2.6, house.DEPTH), (1, 0), 1.4)]
        return house.drawing("solid")
    finally:
        house.DOORS, house.WINDOWS = doors, windows


class StoreyTests(unittest.TestCase):
    def read(self, img, width=house.WIDTH):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plan.png"
            cv2.imwrite(str(path), img)
            return vision.analyze(path, width)

    def assert_house(self, plan):
        self.assertEqual([f["name"] for f in plan["floors"]], ["Zemin", "1. Kat"])
        ground, above = plan["floors"]
        self.assertTrue(cad_openings.entered(ground))
        self.assertFalse(cad_openings.entered(above))
        for floor, doors, windows in ((ground, 5, 3), (above, len(UPPER_DOORS), 4)):
            self.assertFalse(floor.get("approximate"))
            self.assertEqual(len({room["name"] for room in floor["rooms"]}), 5)
            kinds = [o["kind"] for o in floor["openings"]]
            self.assertEqual(kinds.count("door"), doors)
            self.assertEqual(kinds.count("window"), windows)
            self.assertEqual(kinds.count("passage"), 1)
            x, y = np.min([wall[:2] for wall in floor["walls"]], axis=0)
            self.assertAlmostEqual(x, 0, delta=0.1)
            self.assertAlmostEqual(y, 0, delta=0.1)

    def test_upper_storey_drawn_above(self):
        self.assert_house(self.read(np.vstack([upper(), house.drawing("solid")])))

    def test_storeys_side_by_side(self):
        self.assert_house(self.read(np.hstack([house.drawing("solid"), upper()])))

    def test_halls_running_up_the_sheet(self):
        sheet = np.hstack([upper().T, house.drawing("solid").T])
        plan = self.read(sheet, house.DEPTH)
        self.assert_house(plan)
        for floor in plan["floors"]:
            self.assertAlmostEqual(max(w[2] for w in floor["walls"]), house.DEPTH, delta=0.1)
            self.assertAlmostEqual(max(w[3] for w in floor["walls"]), house.WIDTH, delta=0.2)

    def test_balcony_door_is_no_front_door(self):
        floor = {
            "walls": [[0, 0, 4, 0, 0.2], [4, 0, 4, 3, 0.2], [4, 3, 0, 3, 0.2], [0, 3, 0, 0, 0.2]],
            "rooms": [{"name": "Hol", "kind": "hall", "rect": [0, 0, 4, 3]}],
            "openings": [{"wall": 0, "kind": "door", "offset": 2, "width": 0.9}],
        }
        self.assertTrue(vision._front_door(floor))
        floor["rooms"][0].update(name="Yatak odası", kind="bedroom")
        self.assertFalse(vision._front_door(floor))


if __name__ == "__main__":
    unittest.main()
