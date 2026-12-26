"""Place complete room groups without changing the source plan or its route."""

import unittest
from copy import deepcopy

from planfilm.agents.contract import validate
from planfilm.camera.walk import validate_walk
from planfilm.agents.rooms import ROOM_GROUPS, furnish_room


def empty_plan(width=3, depth=4, *, door=False):
    level = {
        "name": "Zemin",
        "height": 2.8,
        "rooms": [{"kind": "other", "name": "Oda 1", "rect": [0, 0, width, depth]}],
        "walls": [
            [0, 0, width, 0, 0.18],
            [width, 0, width, depth, 0.18],
            [width, depth, 0, depth, 0.18],
            [0, depth, 0, 0, 0.18],
        ],
        "openings": [{"kind": "door", "wall": 2, "offset": width / 2, "width": 0.9}]
        if door
        else [],
        "items": [],
    }
    return {"version": 1, "name": "Yüklenen plan", "floors": [level]}


class RoomGroupTests(unittest.TestCase):
    def test_groups_fit_empty_import_with_a_door(self):
        self.assertEqual(len(ROOM_GROUPS), 10)
        plan = empty_plan(door=True)
        baseline = deepcopy(plan)
        for group, details in ROOM_GROUPS.items():
            with self.subTest(group=group):
                self.assertTrue(details["name"])
                self.assertTrue(details["description"])
                result = furnish_room(plan, 0, 0, group)
                validate(result)
                level = result["floors"][0]
                self.assertGreaterEqual(len(level["items"]), 3)
                for item in level["items"]:
                    x, y, w, d = item["rect"]
                    self.assertGreaterEqual(x, 0.09)
                    self.assertGreaterEqual(y, 0.09)
                    self.assertLessEqual(x + w, 2.91)
                    self.assertLessEqual(y + d, 3.91)
                    if item["kind"] != "rug" and x < 2.07 and x + w > 0.93:
                        self.assertLessEqual(y + d, 3.01 + 1e-8)
                self.assertEqual(level["rooms"], baseline["floors"][0]["rooms"])
                self.assertEqual(level["walls"], baseline["floors"][0]["walls"])
                self.assertEqual(level["openings"], baseline["floors"][0]["openings"])
                self.assertEqual(result, furnish_room(plan, 0, 0, group))
        self.assertEqual(plan, baseline)

    def test_rotates_a_group_for_a_narrow_room_and_leaves_other_floors_alone(self):
        plan = empty_plan(4, 3)
        plan["floors"].insert(0, deepcopy(plan["floors"][0]))
        ground, upper = plan["floors"]
        ground["items"].append({"kind": "chair", "rect": [1, 1, 0.5, 0.5]})
        upper["name"] = "Üst"
        result = furnish_room(plan, 1, 0, "yatak-odasi")
        self.assertEqual(result["floors"][0], ground)
        bed = next(item for item in result["floors"][1]["items"] if item["kind"] == "bed")
        self.assertIn(bed["rotation"], (90, 270))
        self.assertEqual(bed["rect"][2:], [2.03, 1.62])
        self.assertEqual(upper["items"], [])

    def test_rejects_invalid_indices_and_group(self):
        plan = empty_plan()
        for floor, room, group, error in (
            (-1, 0, "salon", "Kat"),
            (True, 0, "salon", "Kat"),
            (0, 1, "salon", "Oda"),
            (0, 0, "yok", "Mobilya grubu"),
            (0, 0, [], "Mobilya grubu"),
        ):
            with self.subTest(floor=floor, room=room, group=group):
                with self.assertRaisesRegex(ValueError, error):
                    furnish_room(plan, floor, room, group)

    def test_rejects_too_small_occupied_and_obstructed_rooms(self):
        with self.assertRaisesRegex(ValueError, "küçük"):
            furnish_room(empty_plan(1, 2), 0, 0, "salon")
        plan = empty_plan()
        level = plan["floors"][0]
        # A neighbouring item still counts if it crosses into the selected room.
        level["items"] = [{"kind": "cabinet", "rect": [-0.3, 2, 0.4, 0.35]}]
        with self.assertRaisesRegex(ValueError, "eşya var"):
            furnish_room(plan, 0, 0, "salon")
        level["items"] = []
        level["walls"].extend([0, y / 2, 3, y / 2, 0.18] for y in range(1, 8))
        with self.assertRaisesRegex(ValueError, "duvarları"):
            furnish_room(plan, 0, 0, "salon")
        self.assertEqual(level["items"], [])

    def test_rejects_a_group_that_blocks_the_walk_and_preserves_the_walk_when_it_fits(self):
        plan = empty_plan(door=True)
        path = [[1.5, 6, 1.5], [1.5, 4.16, 1.5], [1.5, 3.84, 1.5], [1.5, 3.35, 1.5]]
        plan["tour"] = {
            "entry": 0,
            "path": path,
            "walk": [
                {"eye": path[-1].copy(), "frames": 8, "yaw": 0, "pitch": -5, "label": "Giriş"},
                {"eye": [1.5, 0.28, 1.5], "frames": 40, "yaw": 0, "pitch": -5},
            ],
        }
        baseline = deepcopy(plan)
        validate_walk(plan)
        with self.assertRaisesRegex(ValueError, "kamera rotasını kapatıyor"):
            furnish_room(plan, 0, 0, "salon")
        result = furnish_room(plan, 0, 0, "antre")
        validate_walk(result)
        self.assertEqual(result["tour"], baseline["tour"])
        self.assertEqual(plan, baseline)


if __name__ == "__main__":
    unittest.main()
