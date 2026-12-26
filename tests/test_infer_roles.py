"""Room roles guessed for unlabelled cells follow general architectural evidence."""

import unittest
from copy import deepcopy

from planfilm.agents import autolayout


def infer(level, floor=0):
    level = deepcopy(level)
    autolayout._infer(level, floor, list(autolayout._room_groups(level)))
    return [room["kind"] for room in level["rooms"]], level


def merged_wing():
    """An unlabelled wing cut by an interior wall plus a thin corridor fragment,
    beside a slightly smaller single regular room with windows and a wide opening."""
    return {
        "name": "Zemin",
        "height": 3.0,
        "rooms": [
            {"name": "Oda 1", "kind": "other", "rect": [0, 0, 4.8, 5]},
            {"name": "Oda 1", "kind": "other", "rect": [1.8, 5, 3, 1.4]},
            {"name": "Oda 2", "kind": "other", "rect": [0, 6.4, 4.8, 5.4]},
            {"name": "Antre", "kind": "hall", "rect": [4.8, 0, 3, 11.8]},
        ],
        "walls": [
            [0, 0, 7.8, 0, 0.2],
            [0, 0, 0, 5, 0.2],
            [0, 3, 3.4, 3, 0.12],
            [4.8, 0, 4.8, 11.8, 0.12],
            [0, 5, 1.8, 5, 0.12],
            [1.8, 5, 1.8, 6.4, 0.12],
            [0, 6.4, 4.8, 6.4, 0.2],
            [0, 6.4, 0, 11.8, 0.2],
            [0, 11.8, 7.8, 11.8, 0.2],
            [7.8, 0, 7.8, 11.8, 0.2],
        ],
        "openings": [
            {"kind": "window", "wall": 0, "offset": 2.4, "width": 0.9},
            {"kind": "window", "wall": 7, "offset": 1.5, "width": 1.2},
            {"kind": "window", "wall": 7, "offset": 3.8, "width": 1.2},
            {"kind": "window", "wall": 8, "offset": 2.4, "width": 1.5},
            {"kind": "passage", "wall": 3, "offset": 9, "width": 1.4},
            {"kind": "passage", "wall": 3, "offset": 5.7, "width": 1.0},
            {"kind": "door", "wall": 9, "offset": 2, "width": 1.0},
        ],
        "items": [],
    }


def flat():
    """Lounge, kitchen, a windowless hub between them, a daylit bedroom and a
    service room with only a narrow strip window."""
    return {
        "name": "Zemin",
        "height": 3.0,
        "rooms": [
            {"name": "Salon", "kind": "other", "rect": [0, 3, 5, 5.9]},
            {"name": "Mutfak", "kind": "other", "rect": [5, 0, 4.6, 3]},
            {"name": "Oda 3", "kind": "other", "rect": [5, 3, 4.6, 2.3]},
            {"name": "Oda 4", "kind": "other", "rect": [5, 5.3, 4.6, 3.6]},
            {"name": "Oda 5", "kind": "other", "rect": [0, 0, 3, 3]},
        ],
        "walls": [
            [0, 0, 9.6, 0, 0.2],
            [9.6, 0, 9.6, 8.9, 0.2],
            [0, 8.9, 9.6, 8.9, 0.2],
            [0, 0, 0, 8.9, 0.2],
            [5, 0, 5, 8.9, 0.12],
            [0, 3, 5, 3, 0.12],
            [3, 0, 3, 3, 0.12],
            [5, 3, 9.6, 3, 0.12],
            [5, 5.3, 9.6, 5.3, 0.12],
        ],
        "openings": [
            {"kind": "window", "wall": 3, "offset": 5, "width": 1.5},
            {"kind": "window", "wall": 2, "offset": 2.5, "width": 1.5},
            {"kind": "window", "wall": 1, "offset": 7, "width": 1.2},
            {"kind": "window", "wall": 0, "offset": 7, "width": 1.0},
            {"kind": "window", "wall": 0, "offset": 1.5, "width": 0.6},
            {"kind": "passage", "wall": 4, "offset": 4.1, "width": 1.4},
            {"kind": "passage", "wall": 7, "offset": 2.3, "width": 1.2},
            {"kind": "door", "wall": 8, "offset": 2.3, "width": 0.9},
            {"kind": "door", "wall": 5, "offset": 1.5, "width": 0.8},
            {"kind": "door", "wall": 1, "offset": 3.8, "width": 0.9},
        ],
        "items": [],
    }


class LivingRoomTests(unittest.TestCase):
    def test_regular_daylit_room_beats_a_larger_total_of_cut_up_fragments(self):
        level = merged_wing()
        # The summed wing is larger, which used to make it the lounge.
        wing = sum(r["rect"][2] * r["rect"][3] for r in level["rooms"][:2])
        self.assertGreater(wing, level["rooms"][2]["rect"][2] * level["rooms"][2]["rect"][3])
        kinds, _ = infer(level)
        self.assertEqual(kinds[2], "living")
        self.assertNotIn("living", kinds[:2])
        # The wing has a door, a real window and no open thoroughfare: a bedroom.
        self.assertEqual(kinds[:2], ["bedroom", "bedroom"])
        self.assertEqual(kinds[3], "hall")

    def test_largest_regular_room_still_wins_without_other_cues(self):
        level = {
            "name": "Zemin",
            "height": 3.0,
            "rooms": [
                {"name": "Oda 1", "kind": "other", "rect": [0, 0, 6, 4.5]},
                {"name": "Oda 2", "kind": "other", "rect": [0, 4.5, 6, 3.5]},
                {"name": "Hol", "kind": "other", "rect": [6, 0, 2, 8]},
            ],
            "walls": [
                [0, 0, 8, 0, 0.2],
                [0, 0, 0, 8, 0.2],
                [0, 8, 8, 8, 0.2],
                [8, 0, 8, 8, 0.2],
                [6, 0, 6, 8, 0.12],
                [0, 4.5, 6, 4.5, 0.12],
            ],
            "openings": [
                {"kind": "door", "wall": 4, "offset": 2, "width": 0.9},
                {"kind": "door", "wall": 4, "offset": 6, "width": 0.9},
            ],
            "items": [],
        }
        kinds, _ = infer(level)
        self.assertEqual(kinds, ["living", "bedroom", "hall"])

    def test_upper_floor_gets_no_living_room(self):
        kinds, _ = infer(merged_wing(), floor=1)
        self.assertNotIn("living", kinds)

    def test_explicit_names_are_kept(self):
        level = merged_wing()
        level["rooms"][0]["name"] = level["rooms"][1]["name"] = "Salon"
        kinds, result = infer(level)
        self.assertEqual(kinds[:2], ["living", "living"])
        self.assertNotEqual(kinds[2], "living")
        self.assertEqual([r["name"] for r in result["rooms"]], [r["name"] for r in level["rooms"]])


class BedroomTests(unittest.TestCase):
    def test_hub_and_strip_window_room_are_left_for_review(self):
        kinds, _ = infer(flat())
        self.assertEqual(kinds, ["living", "kitchen", "other", "bedroom", "other"])

    def test_open_hub_is_not_a_bedroom_even_with_a_window(self):
        level = flat()
        level["openings"].append({"kind": "window", "wall": 1, "offset": 4.8, "width": 0.8})
        kinds, _ = infer(level)
        self.assertEqual(kinds[2], "other")
        self.assertEqual(kinds[3], "bedroom")

    def test_high_window_does_not_make_a_bedroom(self):
        level = flat()
        strip = level["openings"][4]
        strip.update(width=1.2, sill=1.6)
        kinds, _ = infer(level)
        self.assertEqual(kinds[4], "other")
        strip.update(sill=0.9)
        kinds, _ = infer(level)
        self.assertEqual(kinds[4], "bedroom")

    def test_drawings_without_glazing_keep_size_based_bedrooms(self):
        level = flat()
        level["openings"] = [o for o in level["openings"] if o["kind"] != "window"]
        kinds, _ = infer(level)
        self.assertEqual(kinds[3:], ["bedroom", "bedroom"])
        # Circulation is never a bedroom.
        self.assertEqual(kinds[2], "other")

    def test_labelled_bedroom_is_protected(self):
        level = flat()
        level["rooms"][4]["name"] = "Ebeveyn yatak odası"
        kinds, _ = infer(level)
        self.assertEqual(kinds[4], "bedroom")

    def test_inference_is_deterministic_and_works_on_a_copy(self):
        level = flat()
        before = deepcopy(level)
        self.assertEqual(infer(level), infer(level))
        self.assertEqual(level, before)


if __name__ == "__main__":
    unittest.main()
