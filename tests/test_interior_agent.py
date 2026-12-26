import math
import unittest
from copy import deepcopy

from planfilm.agents import rooms
from planfilm.agents.contract import validate
from planfilm.agents.autolayout import suggest_layout
from planfilm.camera.tour import validate_tour
from planfilm.camera.walk import validate_walk
from planfilm.agents.interior_agent import proposals

FACING = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}


def villa():
    """A single-storey villa with an open living room, and an untraced upper outline."""
    walls = [
        [0, 0, 12, 0, 0.2],
        [12, 0, 12, 9, 0.2],
        [12, 9, 0, 9, 0.2],
        [0, 9, 0, 0, 0.2],
        [0, 6, 8, 6, 0.2],
        [8, 0, 8, 9, 0.2],
        [8, 4, 12, 4, 0.2],
        [3, 6, 3, 9, 0.2],
    ]
    openings = [
        {"kind": "door", "wall": 2, "offset": 6.5, "width": 1.0},
        {"kind": "door", "wall": 4, "offset": 5.5, "width": 1.2},
        {"kind": "door", "wall": 7, "offset": 1.5, "width": 0.8},
        {"kind": "door", "wall": 5, "offset": 2, "width": 0.9},
        {"kind": "door", "wall": 5, "offset": 7.5, "width": 0.9},
        {"kind": "window", "wall": 0, "offset": 2, "width": 1.6},
        {"kind": "window", "wall": 0, "offset": 5.5, "width": 2.0},
        {"kind": "window", "wall": 0, "offset": 10, "width": 1.2},
        {"kind": "window", "wall": 3, "offset": 6, "width": 1.5},
        {"kind": "window", "wall": 1, "offset": 6.5, "width": 1.4},
    ]
    upper = [[0, 0, 6, 0, 0.2], [6, 0, 6, 5, 0.2], [6, 5, 0, 5, 0.2], [0, 5, 0, 0, 0.2]]
    return {
        "version": 1,
        "name": "Villa",
        "floors": [
            {
                "name": "Zemin",
                "height": 2.8,
                "rooms": [
                    {"kind": "living", "name": "Salon", "rect": [0, 0, 8, 6]},
                    {"kind": "kitchen", "name": "Mutfak", "rect": [8, 0, 4, 4]},
                    {"kind": "bedroom", "name": "Yatak odası", "rect": [8, 4, 4, 5]},
                    {"kind": "bath", "name": "Banyo", "rect": [0, 6, 3, 3]},
                    {"kind": "hall", "name": "Antre", "rect": [3, 6, 5, 3]},
                ],
                "walls": walls,
                "openings": openings,
                "items": [],
            },
            {
                "name": "Üst kat",
                "height": 2.8,
                "approximate": True,
                "rooms": [{"kind": "bedroom", "name": "Çatı odası", "rect": [0, 0, 6, 5]}],
                "walls": upper,
                "openings": [],
                "items": [],
            },
        ],
    }


def inside(rect, outer):
    x, y, w, d = rect
    a, b, c, e = outer
    return x >= a - 1e-6 and y >= b - 1e-6 and x + w <= a + c + 1e-6 and y + d <= b + e + 1e-6


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def center(rect):
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def aims(item, other):
    fx, fy = FACING[item["rotation"]]
    (ax, ay), (bx, by) = center(item["rect"]), center(other["rect"])
    length = math.hypot(bx - ax, by - ay)
    return (fx * (bx - ax) + fy * (by - ay)) / length


def items_in(level, rect):
    return [item for item in level["items"] if inside(item["rect"], rect)]


class InteriorAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bare = villa()
        cls.baseline = suggest_layout(cls.bare)
        cls.bare_copy = deepcopy(cls.bare)
        cls.baseline_copy = deepcopy(cls.baseline)
        cls.result = proposals(cls.bare, cls.baseline)

    def test_returns_up_to_two_distinct_pending_alternatives(self):
        self.assertTrue(1 <= len(self.result) <= 2)
        plans = [[floor["items"] for floor in p["plan"]["floors"]] for p in self.result]
        self.assertEqual(len(plans), len({repr(p) for p in plans}))
        for proposal in self.result:
            self.assertEqual(proposal["status"], "pending")
            self.assertEqual(proposal["approvals"], {"critic": None, "user": None})
            self.assertTrue(proposal["title"] and proposal["summary"])
            self.assertTrue(all(isinstance(note, str) for note in proposal["review"]))

    def test_sources_are_not_modified_and_results_are_deterministic(self):
        self.assertEqual(self.bare, self.bare_copy)
        self.assertEqual(self.baseline, self.baseline_copy)
        self.assertEqual(proposals(self.bare, self.baseline), self.result)

    def test_architecture_and_room_semantics_are_unchanged(self):
        for proposal in self.result:
            plan = proposal["plan"]
            validate(plan)
            self.assertEqual(len(plan["floors"]), len(self.baseline["floors"]))
            for got, base in zip(plan["floors"], self.baseline["floors"]):
                for key in ("walls", "openings", "rooms", "name", "height"):
                    self.assertEqual(got[key], base[key])

    def test_uncertain_floor_is_left_as_traced(self):
        for proposal in self.result:
            self.assertEqual(proposal["plan"]["floors"][1], self.baseline["floors"][1])
            self.assertTrue(any("Kat sınırı" in note for note in proposal["review"]))

    def test_walk_keeps_the_original_entrance_and_validates(self):
        base_tour = self.baseline.get("tour")
        for proposal in self.result:
            plan = proposal["plan"]
            if base_tour is None:
                self.assertNotIn("tour", plan)
                continue
            self.assertEqual(plan["tour"]["entry"], base_tour["entry"])
            validate_tour(plan)
            if "walk" in base_tour:
                self.assertIn("walk", plan["tour"])
                validate_walk(plan)

    def test_furniture_keeps_doors_clear_and_does_not_collide(self):
        for proposal in self.result:
            level = proposal["plan"]["floors"][0]
            solid = [item for item in level["items"] if item["kind"] != "rug"]
            doors = list(rooms._door_clearances(level))
            for i, item in enumerate(solid):
                self.assertFalse(any(overlap(item["rect"], door) for door in doors), item)
                self.assertTrue(
                    any(inside(item["rect"], room["rect"]) for room in level["rooms"]), item
                )
                for other in solid[i + 1 :]:
                    self.assertFalse(overlap(item["rect"], other["rect"]), (item, other))

    def test_living_room_has_an_art_directed_conversation_group(self):
        dining = []
        for proposal in self.result:
            level = proposal["plan"]["floors"][0]
            living = items_in(level, level["rooms"][0]["rect"])
            sofas = [item for item in living if item["kind"] == "sofa"]
            tvs = [item for item in living if item["kind"] == "tv"]
            self.assertTrue(any(aims(s, t) > 0.9 and aims(t, s) > 0.9 for s in sofas for t in tvs))
            lounges = [i for i in living if i["kind"] == "chair" and max(i["rect"][2:]) > 0.74]
            self.assertGreaterEqual(len(lounges), 2)
            kinds = {item["kind"] for item in living}
            self.assertTrue({"coffee", "rug", "plant"} <= kinds)
            tables = [item for item in living if item["kind"] == "table"]
            seats = [i for i in living if i["kind"] == "chair" and max(i["rect"][2:]) <= 0.74]
            dining.append(bool(tables) and len(seats) >= 4)
        self.assertTrue(any(dining))

    def test_bedroom_and_hall_are_furnished_without_overfilling(self):
        for proposal in self.result:
            level = proposal["plan"]["floors"][0]
            bedroom = items_in(level, level["rooms"][2]["rect"])
            kinds = [item["kind"] for item in bedroom]
            self.assertTrue({"bed", "single"} & set(kinds))
            self.assertFalse({"counter", "sink", "island"} & set(kinds))
            hall_rect = level["rooms"][4]["rect"]
            hall = items_in(level, hall_rect)
            solid = sum(i["rect"][2] * i["rect"][3] for i in hall if i["kind"] != "rug")
            self.assertLessEqual(solid / (hall_rect[2] * hall_rect[3]), 0.25)

    def test_room_reports_compare_with_the_baseline(self):
        for proposal in self.result:
            self.assertTrue(proposal["rooms"])
            for report in proposal["rooms"]:
                self.assertIn(report["source"], ("agent", "baseline"))
                self.assertTrue(report["note"].startswith(report["name"]))
                if report["source"] == "agent" and report["baselineScore"] is not None:
                    self.assertGreaterEqual(report["score"], report["baselineScore"])

    def test_changed_architecture_is_rejected(self):
        baseline = deepcopy(self.baseline)
        baseline["floors"][0]["walls"][4][4] = 0.3
        self.assertEqual(proposals(self.bare, baseline), [])
        baseline = deepcopy(self.baseline)
        baseline["floors"][0]["rooms"][0]["name"] = "Mutfak 2"
        self.assertEqual(proposals(self.bare, baseline), [])


class ProtectedRoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bare = villa()
        ground = bare["floors"][0]
        ground["oblique"] = True
        # A short slanted partition inside the bedroom and a hand-placed hall rug.
        ground["walls"].append([9.4, 8.0, 10.2, 8.7, 0.1])
        ground["items"].append({"kind": "rug", "rotation": 0, "rect": [3.3, 8.1, 0.9, 0.6]})
        cls.bare = bare
        cls.baseline = suggest_layout(bare)
        cls.result = proposals(bare, cls.baseline)

    def test_manual_items_and_slanted_rooms_keep_the_baseline(self):
        base = self.baseline["floors"][0]
        self.assertTrue(self.result)
        for proposal in self.result:
            level = proposal["plan"]["floors"][0]
            for index in (2, 4):
                rect = level["rooms"][index]["rect"]
                self.assertEqual(
                    sorted(map(repr, items_in(level, rect))),
                    sorted(map(repr, items_in(base, rect))),
                )
            self.assertIn(self.bare["floors"][0]["items"][0], level["items"])
            review = " ".join(proposal["review"])
            self.assertIn("eğik duvar", review)
            self.assertIn("elle eklenmiş", review)


if __name__ == "__main__":
    unittest.main()
