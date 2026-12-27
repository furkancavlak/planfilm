"""A narrow stair is found where the drawing shows one, and a person could climb it."""

import unittest
from copy import deepcopy

import numpy as np

from planfilm.agents import stairs
from planfilm.agents.autolayout import suggest_layout
from planfilm.agents.contract import inspect, stair_warnings, validate
from planfilm.reader import thick
from tests import scene_stubs

W, D, T = 7.0, 9.0, 0.2


def storey(name, rooms, walls=(), openings=()):
    """A storey of 7 x 9 m; ``walls`` stand inside the four outer ones."""
    outer = [[0, 0, W, 0, T], [0, D, W, D, T], [0, 0, 0, D, T], [W, 0, W, D, T]]
    return {
        "name": name, "height": 3.0, "walls": outer + [list(w) for w in walls],
        "rooms": [{"name": n, "kind": k, "rect": list(r)} for n, k, r in rooms],
        "openings": [dict(zip(("wall", "kind", "offset", "width"), o)) for o in openings],
        "items": [],
    }


def house(upper_rooms, treads=None):
    """A living room and a hall below; bedrooms beside the same hall above."""
    wall = [(2.4, 0, 2.4, D, 0.1)]
    plan = {
        "version": 1, "name": "Dar merdiven", "notes": [],
        "floors": [
            storey(
                "Zemin", [("Hol", "hall", (0, 0, 2.4, D)), ("Salon", "living", (2.4, 0, 4.6, D))],
                wall, [(1, "door", 1.5, 0.95), (4, "door", 7.5, 0.9), (3, "window", 4, 1.6)],
            ),
            storey(
                "1. Kat", upper_rooms, [*wall, (2.4, 4.5, W, 4.5, 0.1)],
                [(4, "door", 1, 0.85), (4, "door", 7.5, 0.85),
                 (3, "window", 2, 1.4), (3, "window", 7, 1.4)],
            ),
        ],
    }
    if treads:
        plan["floors"][0]["treads"] = treads
    return plan


BEDROOMS = [("Yatak odası", "bedroom", (2.4, 0, 4.6, 4.5)),
            ("Yatak odası 2", "bedroom", (2.4, 4.5, 4.6, 4.5))]
SHAFT = [("Merdiven", "stairs", (0, 2.5, 1.05, 3.4)), ("Hol", "hall", (1.05, 2.5, 1.35, 3.4)),
         ("Hol", "hall", (0, 0, 2.4, 2.5)), ("Hol", "hall", (0, 5.9, 2.4, 3.1))]


def flights(level):
    return [i for i in level["items"] if i["kind"] == "stairs"]


def area(level):
    return sum(r["rect"][2] * r["rect"][3] for r in level["rooms"])


class NarrowStairs(unittest.TestCase):
    def test_one_flight_stands_in_a_shaft_that_only_one_storey_closes_off(self):
        plan = house(SHAFT + BEDROOMS)
        self.assertEqual(stair_warnings(plan), [])
        laid = suggest_layout(plan)
        validate(laid)
        lower, upper = laid["floors"]
        self.assertEqual(flights(lower), flights(upper))
        (item,) = flights(lower)
        self.assertNotIn("climb", item)
        x, y, w, d = item["rect"]
        self.assertGreaterEqual(w, stairs.WIDTHS[-1])
        steps = 16  # 3 m at no more than 19.5 cm each
        self.assertIn(round(d / steps, 3), stairs.GOINGS)
        # The opening above leaves headroom over every step below the floor.
        holes = [r["rect"] for r in upper["rooms"] if r["kind"] == "stairs"]
        rise = lower["height"] / steps
        for n in range(1, steps + 1):
            if n * rise > lower["height"] - stairs.SLAB - stairs.HEADROOM + 1e-6:
                front = y + d - n * d / steps if item["rotation"] == 0 else y + (n - 1) * d / steps
                self.assertTrue(stairs._within((x, front, w, d / steps), holes), n)
        # Nothing of the floor is lost, and no furniture stands on the steps.
        for before, after in zip(plan["floors"], laid["floors"]):
            self.assertAlmostEqual(area(before), area(after), places=4)
        for level in laid["floors"]:
            for other in level["items"]:
                if other["kind"] not in ("stairs", "rug"):
                    self.assertFalse(stairs._overlap(other["rect"], item["rect"]), other)
        self.assertFalse(any("erdiven" in line for line in inspect(laid)["review"]))

    def test_drawn_treads_in_a_hall_give_two_flights_round_the_corner(self):
        # A hall of 3.4 x 4 m: too short for a straight flight with floor at both ends.
        rooms = [("Hol", "hall", (0, 0, 3.4, 4)), ("Salon", "living", (3.4, 0, 3.6, D)),
                 ("Mutfak", "kitchen", (0, 4, 3.4, 5))]
        above = [("Hol", "hall", (0, 0, 3.4, 4)), ("Yatak odası", "bedroom", (3.4, 0, 3.6, D)),
                 ("Yatak odası 2", "bedroom", (0, 4, 3.4, 5))]
        walls = [(3.4, 0, 3.4, D, 0.1), (0, 4, 3.4, 4, 0.1)]
        doors = [(0, "door", 2.7, 0.9), (4, "door", 3.2, 0.9), (5, "door", 2.6, 0.8)]
        plan = {"version": 1, "name": "Köşe", "notes": [], "floors": [
            storey("Zemin", rooms, walls, doors), storey("1. Kat", above, walls, doors[1:]),
        ]}
        self.assertIsNone(stairs.find(*plan["floors"]))
        plan["floors"][0]["treads"] = [[0.1, 0.9, 0.85, 1.4], [0.95, 0.1, 0.8, 0.85]]
        laid = suggest_layout(plan)
        validate(laid)
        found = flights(laid["floors"][0])
        self.assertEqual(len(found), 2)
        first, second = found
        self.assertEqual((first["climb"][0], second["climb"][1]), (0, 1))
        self.assertEqual(first["climb"][1], second["climb"][0])
        self.assertEqual((first["rotation"] - second["rotation"]) % 180, 90)
        # The upper flight starts at the landing that the lower one leads to.
        scene_stubs.isolate(self)
        blend_stairs = scene_stubs.load("building.blend_stairs")
        x, y, w, d = blend_stairs.corner(first, found)
        self.assertTrue(stairs._overlap((x - 0.01, y - 0.01, w + 0.02, d + 0.02), second["rect"]))
        self.assertFalse(stairs._overlap((x, y, w, d), second["rect"], 1e-3))
        self.assertIsNone(blend_stairs.corner(second, found))
        holes = blend_stairs.openings(laid["floors"][1])
        self.assertEqual(
            holes, [r["rect"] for r in laid["floors"][1]["rooms"] if r["kind"] == "stairs"]
        )

    def test_no_sign_or_no_room_leaves_the_plan_as_it_was(self):
        hall = [("Hol", "hall", (0, 0, 2.4, D))]
        plan = house(hall + BEDROOMS)
        self.assertFalse(flights(suggest_layout(plan)["floors"][0]))
        (warning,) = stair_warnings(plan)
        self.assertIn("merdiven odası yok (Zemin, 1. Kat).", warning)
        # A stair drawn where a bedroom stands above has nowhere to arrive.
        plan["floors"][0]["treads"] = [[5.8, 6.0, 0.9, 1.4]]
        levels = deepcopy(plan["floors"])
        self.assertFalse(stairs.lay(*levels))
        self.assertEqual(levels, plan["floors"])

    def test_the_way_in_from_the_front_door_stays_free(self):
        plan = house(SHAFT + BEDROOMS)
        self.assertTrue(stairs.find(*plan["floors"]))
        self.assertIsNone(stairs.find(*plan["floors"], [(0, 0, 2.4, D)]))

    def test_a_flight_that_ends_before_it_starts_is_refused(self):
        plan = house(SHAFT + BEDROOMS)
        plan["floors"][0]["items"] = [
            {"kind": "stairs", "rect": [0.2, 2.5, 0.9, 3], "rotation": 0, "climb": [0.6, 0.4]}
        ]
        with self.assertRaises(ValueError):
            validate(plan)


class DrawnTreads(unittest.TestCase):
    def test_even_treads_are_a_stair_and_shelves_are_not(self):
        ppm = 60
        ink = np.zeros((8 * ppm, 8 * ppm), np.uint8)
        floor = {"px_per_m": ppm, "source_box": [0, 0, 8 * ppm, 8 * ppm]}
        for n in range(7):  # 25 cm apart, 1 m wide
            ink[60 + 15 * n : 62 + 15 * n, 120:180] = 255
        for n in range(3):
            ink[300 + 15 * n : 302 + 15 * n, 120:180] = 255
        for n in range(6):  # floor boards run through the whole room
            ink[200 + 15 * n : 202 + 15 * n, 220:440] = 255
        (found,) = thick._flights(ink, floor)
        for value, true in zip(found, (2, 1, 1, 1.5)):
            self.assertAlmostEqual(value, true, delta=0.06)
        (turned,) = thick._flights(ink.T, floor)
        for value, true in zip(turned, (1, 2, 1.5, 1)):
            self.assertAlmostEqual(value, true, delta=0.06)
        # A strip without height, or a scale too small for treads, shows nothing.
        self.assertEqual(thick._flights(ink, {"px_per_m": 40, "source_box": [0, 5, 400, 0]}), [])
        self.assertEqual(thick._flights(ink, {"px_per_m": 0.2, "source_box": [0, 0, 60, 60]}), [])


if __name__ == "__main__":
    unittest.main()
