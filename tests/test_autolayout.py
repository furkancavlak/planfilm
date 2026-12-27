import unittest
from copy import deepcopy

import cv2
import numpy as np

from planfilm.reader import symbols
from planfilm.agents.contract import inspect, stair_warnings, validate
from planfilm.agents.autolayout import suggest_layout
from planfilm.camera.tour import validate_tour
from planfilm.camera.walk import validate_walk


def apartment(*, interior_door=True, entrance=True):
    walls = [
        [0, 0, 4, 0, 0.18],
        [4, 0, 4, 8, 0.18],
        [4, 8, 0, 8, 0.18],
        [0, 8, 0, 0, 0.18],
        [0, 4, 4, 4, 0.18],
    ]
    openings = []
    if entrance:
        openings.append({"kind": "door", "wall": 2, "offset": 2, "width": 1.02})
    if interior_door:
        openings.append({"kind": "door", "wall": 4, "offset": 2.7, "width": 0.95})
    return {
        "version": 1,
        "name": "Daire",
        "floors": [
            {
                "name": "Zemin",
                "height": 2.8,
                "rooms": [
                    {"kind": "other", "name": "Salon", "rect": [0, 0, 4, 4]},
                    {"kind": "hall", "name": "Antre", "rect": [0, 4, 4, 4]},
                ],
                "walls": walls,
                "openings": openings,
                "items": [],
            }
        ],
    }


class AutomaticLayoutTests(unittest.TestCase):
    def test_two_outlined_beds_fit_in_a_compact_bedroom(self):
        field = np.zeros((190, 150), dtype=np.uint8)
        for x in (5, 100):
            cv2.rectangle(field, (x, 12), (x + 43, 110), 255, 1)
        self.assertFalse(symbols._twins(field, 50))
        for x in (5, 100):
            cv2.line(field, (x, 32), (x + 43, 32), 255, 1)
        self.assertTrue(symbols._twins(field, 50))
        plan = apartment(entrance=False, interior_door=False)
        level = plan["floors"][0]
        level["rooms"][0].update(
            kind="bedroom", name="Yatak odası", layout_hint="paired_beds", rect=[0, 0, 3.2, 4]
        )
        items = suggest_layout(plan)["floors"][0]["items"]
        self.assertEqual(sum(i["kind"] == "single" for i in items), 2)

    def test_a_sun_porch_open_to_the_dining_room_is_no_bedroom(self):
        def guess(kind, width):
            """An unnamed daylit room east of a dining room; the opening between them varies."""
            walls = [[0, 0, 7.4, 0], [7.4, 0, 7.4, 4], [7.4, 4, 0, 4], [0, 4, 0, 0], [4, 0, 4, 4]]
            openings = [
                {"kind": "door", "wall": 3, "offset": 2, "width": 1.0},
                {"kind": kind, "wall": 4, "offset": 2, "width": width},
                {"kind": "window", "wall": 0, "offset": 2, "width": 1.4},
                {"kind": "window", "wall": 1, "offset": 2, "width": 2.4},
            ]
            floor = {
                "name": "Zemin",
                "height": 2.8,
                "rooms": [
                    {"kind": "dining", "name": "Yemek odası", "rect": [0, 0, 4, 4]},
                    {"kind": "other", "name": "Oda 2", "rect": [4, 0, 3.4, 4]},
                ],
                "walls": [[*w, 0.18] for w in walls],
                "openings": openings,
                "items": [],
            }
            plan = {"version": 1, "name": "Ev", "floors": [floor]}
            # On the ground floor this room would be the lounge anyway, so ask one floor up.
            plan["floors"].insert(0, deepcopy(floor))
            return suggest_layout(plan)["floors"][1]["rooms"][1]["kind"]

        self.assertEqual(guess("passage", 1.8), "living")
        self.assertEqual(guess("door", 0.9), "bedroom")
        self.assertEqual(guess("passage", 0.8), "bedroom")

    def test_adjacent_bedrooms_with_the_same_printed_name_get_separate_beds(self):
        plan = apartment(entrance=False, interior_door=False)
        for room in plan["floors"][0]["rooms"]:
            room.update(kind="bedroom", name="Yatak odası")
        items = suggest_layout(plan)["floors"][0]["items"]
        beds = [item for item in items if item["kind"] in ("bed", "single")]
        self.assertEqual({item["rect"][1] // 4 for item in beds}, {0, 1})
        plan["floors"][0]["walls"].pop()
        items = suggest_layout(plan)["floors"][0]["items"]
        # One bed for the merged room; a double bed whose side table would be walled in
        # by the wardrobe is replaced by a smaller template, so a single bed counts.
        self.assertEqual(sum(i["kind"] in ("bed", "single") for i in items), 1)

    def test_unmarked_narrow_entrance_is_a_hall_only_in_the_proposal(self):
        plan = apartment()
        room = plan["floors"][0]["rooms"][1]
        room.update(kind="other", name="Oda 2", rect=[1, 4, 2, 4])
        result = suggest_layout(plan)
        self.assertEqual(result["floors"][0]["rooms"][1]["kind"], "hall")
        self.assertEqual(room["kind"], "other")

    def test_infers_a_named_room_and_walks_through_the_inner_door(self):
        plan = apartment()
        baseline = deepcopy(plan)
        proposed = suggest_layout(plan)
        floor = proposed["floors"][0]
        self.assertEqual(floor["rooms"][0]["kind"], "living")
        self.assertIn("sofa", {item["kind"] for item in floor["items"]})
        self.assertEqual(floor["walls"], baseline["floors"][0]["walls"])
        self.assertEqual(floor["openings"], baseline["floors"][0]["openings"])
        self.assertEqual(proposed["tour"]["entry"], 0)
        walk = proposed["tour"]["walk"]
        self.assertEqual([step["room"] for step in walk if "room" in step], [1, 0])
        self.assertLess(walk[-1]["eye"][1], 4)
        validate(proposed)
        validate_tour(proposed)
        validate_walk(proposed)
        self.assertEqual(proposed, suggest_layout(plan))
        self.assertEqual(plan, baseline)

    def test_skips_a_sealed_room_when_planning_the_walk(self):
        proposed = suggest_layout(apartment(interior_door=False))
        validate_walk(proposed)
        walk = proposed["tour"]["walk"]
        self.assertEqual([step["room"] for step in walk if "room" in step], [1])
        self.assertTrue(all(step["eye"][1] > 4 for step in walk))

    def test_visits_main_rooms_on_separate_branches_in_one_walk(self):
        plan = apartment()
        level = plan["floors"][0]
        level["rooms"] = [
            {"kind": "living", "name": "Salon", "rect": [0, 0, 4, 4]},
            {"kind": "kitchen", "name": "Mutfak", "rect": [4, 0, 4, 4]},
            {"kind": "play", "name": "Oyun odası", "rect": [8, 0, 4, 4]},
            {"kind": "hall", "name": "Oda 8", "rect": [0, 4, 12, 4]},
        ]
        level["walls"] = [
            [0, 0, 12, 0, 0.18],
            [12, 0, 12, 8, 0.18],
            [12, 8, 0, 8, 0.18],
            [0, 8, 0, 0, 0.18],
            [0, 4, 12, 4, 0.18],
            [4, 0, 4, 4, 0.18],
            [8, 0, 8, 4, 0.18],
        ]
        level["openings"] = [
            {"kind": "door", "wall": 2, "offset": 6, "width": 1.02},
            *({"kind": "door", "wall": 4, "offset": x, "width": 1.02} for x in (2, 6, 10)),
        ]
        proposed = suggest_layout(plan)
        walk = proposed["tour"]["walk"]
        chapters = [step for step in walk if "room" in step]
        self.assertEqual({step["room"] for step in chapters}, {0, 1, 2, 3})
        self.assertEqual([step["label"] for step in chapters if step["room"] == 3], ["Hol"])
        self.assertEqual(proposed["floors"][0]["rooms"][3]["name"], "Oda 8")
        self.assertLess(sum(step["frames"] for step in walk), 80 * 24)
        validate_tour(proposed)
        validate_walk(proposed)
        self.assertEqual(proposed, suggest_layout(plan))

    def test_preserves_existing_objects_and_a_walk(self):
        original = apartment()
        proposed = suggest_layout(original)
        original["tour"] = deepcopy(proposed["tour"])
        known = {"kind": "chair", "rect": [0.3, 0.3, 0.5, 0.55], "rotation": 90, "custom": "keep"}
        original["floors"][0]["items"].append(known)
        result = suggest_layout(original)
        validate_walk(result)
        self.assertEqual(result["tour"], original["tour"])
        self.assertEqual(result["floors"][0]["rooms"][0]["kind"], "other")
        items = result["floors"][0]["items"]
        self.assertEqual(items[0], known)
        self.assertTrue(all(item["rect"][1] >= 4 for item in items[1:]))
        items[0]["rect"][0] = 8
        self.assertEqual(known["rect"][0], 0.3)

    def test_leaves_unclassified_cells_and_does_not_invent_an_entrance(self):
        plan = apartment(interior_door=False, entrance=False)
        level = plan["floors"][0]
        level["rooms"] = [
            {"name": "Oda 1", "kind": "other", "rect": [0, 0, 4, 4]},
            {"name": "Oda 2", "kind": "other", "rect": [0, 4, 3, 4]},
            {"name": "Oda 3", "kind": "other", "rect": [6, 0, 3, 2]},
        ]
        result = suggest_layout(plan)
        kinds = [room["kind"] for room in result["floors"][0]["rooms"]]
        self.assertEqual(kinds, ["living", "other", "other"])
        self.assertNotIn("tour", result)
        self.assertEqual(result["floors"][0]["openings"], [])

    def test_places_matching_flights_only_in_a_known_stacked_stairwell(self):
        plan = apartment(interior_door=False, entrance=False)
        level = plan["floors"][0]
        level["walls"] = []
        level["rooms"] = [
            {"name": "Merdiven", "kind": "stairs", "rect": [0, 0, 2.4, 4]},
            {"name": "Hol", "kind": "hall", "rect": [0, 4, 2.4, 2]},
        ]
        plan["floors"].append(deepcopy(level))
        result = suggest_layout(plan)
        lower, upper = result["floors"]
        stairs = [item for item in lower["items"] if item["kind"] == "stairs"]
        self.assertEqual(len(stairs), 2)
        self.assertEqual(stairs, [item for item in upper["items"] if item["kind"] == "stairs"])
        self.assertEqual({item["rotation"] for item in stairs}, {0, 180})
        validate(result)
        self.assertEqual(stair_warnings(result), [])

        # What keeps a stair out is said by name, size or entrance; no room is made up.
        def warned(change, furnish=True):
            other = deepcopy(plan)
            change(other["floors"])
            laid = suggest_layout(other) if furnish else other
            self.assertFalse(any(i["kind"] == "stairs" for f in laid["floors"] for i in f["items"]))
            self.assertEqual([len(f["rooms"]) for f in laid["floors"]], [len(f["rooms"]) for f in other["floors"]])
            return inspect(laid)["review"]

        def drop(floors):
            for floor in floors:
                floor["rooms"][0]["kind"] = "hall"

        def shrink(floors):
            for floor in floors:
                floor["rooms"][:] = [dict(floor["rooms"][0], rect=[0, 0, 2.4, 3.1])]

        def part(floors):
            floors[1]["rooms"][0]["rect"] = [6, 0, 2.4, 4]

        def close(floors):
            for floor in floors:
                floor["rooms"][1]["rect"] = [6, 0, 2.4, 2]

        self.assertTrue(any("merdiven odası yok" in n for n in warned(drop)))
        self.assertTrue(any("2,40 x 3,10 m, en az 2,07 x 3,52 m" in n for n in warned(shrink)))
        self.assertTrue(any("üst üste gelmiyor" in n for n in warned(part)))
        self.assertFalse(any("merdiven" in n for n in warned(lambda floors: None, furnish=False)))
        self.assertFalse(any("merdiven" in n for n in warned(close, furnish=False)))
        plan["floors"].pop()
        self.assertNotIn(
            "stairs", {item["kind"] for item in suggest_layout(plan)["floors"][0]["items"]}
        )


if __name__ == "__main__":
    unittest.main()
