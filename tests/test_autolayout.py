import unittest
from copy import deepcopy

from planfilm.agents import validate
from planfilm.autolayout import suggest_layout
from planfilm.tour import validate_tour
from planfilm.walk import validate_walk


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
        plan["floors"].pop()
        self.assertNotIn(
            "stairs", {item["kind"] for item in suggest_layout(plan)["floors"][0]["items"]}
        )


if __name__ == "__main__":
    unittest.main()
