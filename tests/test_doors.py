import json
import math
import unittest
from pathlib import Path

from planfilm.building import doors, staging

PLAN = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"


def house(width=1.19):
    return {
        "floors": [
            {
                "height": 3.0,
                "walls": [[0, 0, 6, 0, 0.1], [0, 4, 6, 4, 0.1], [0, 0, 0, 4, 0.1], [6, 0, 6, 4, 0.1]],
                "rooms": [{"kind": "living", "rect": [0, 0, 6, 4]}],
                "openings": [{"wall": 0, "kind": "door", "offset": 3, "width": width, "height": 2.18}],
                "items": [],
            }
        ],
        "tour": {"entry": 0, "path": [[3, -2, 1.5], [3, 2, 1.5]]},
    }


class DoorLayout(unittest.TestCase):
    def test_wide_exterior_door_is_double_glazed_and_opens_inwards(self):
        plan = house()
        level = plan["floors"][0]
        d = doors.hang(level, 0, level["openings"][0], plan, ground=True)
        self.assertTrue(d["double"] and d["glazed"] and d["exterior"])
        self.assertEqual(len(d["leaves"]), 2)
        # Wall 0 runs +x, local +y is plan -y (outside); inwards is -1.
        self.assertTrue(all(leaf["swing"] == -1 for leaf in d["leaves"]))

    def test_narrow_interior_door_is_one_solid_leaf(self):
        plan = house(0.7)
        plan["floors"][0]["walls"].append([3, 0, 3, 4, 0.1])
        plan["floors"][0]["openings"] = [{"wall": 4, "kind": "door", "offset": 2, "width": 0.7}]
        level = plan["floors"][0]
        d = doors.hang(level, 4, level["openings"][0], plan, ground=True)
        self.assertEqual(len(d["leaves"]), 1)
        self.assertFalse(d["glazed"])

    def test_leaf_stays_clear_of_the_camera_route(self):
        plan = house(0.9)
        level = plan["floors"][0]
        (leaf,) = doors.hang(level, 0, level["openings"][0], plan, ground=True)["leaves"]
        # Open leaf runs from the hinge across the wall; the route is the line x = 3.
        self.assertGreater(abs(leaf["hinge"] - 3), 0.3)

    def test_passage_and_window_get_no_leaf(self):
        level = house()["floors"][0]
        for kind in ("window", "passage"):
            self.assertIsNone(doors.hang(level, 0, {"kind": kind, "offset": 3, "width": 1}))


class EntryStop(unittest.TestCase):
    """The strips behind the closed front door."""

    WIDTH, TOP, FACE = 0.9, 2.12, -0.0545

    def boxes(self):
        return [
            ((x - w / 2, x + w / 2), (y - d / 2, y + d / 2), (z, z + h))
            for x, y, z, w, d, h in doors.entry_stop(self.WIDTH, self.TOP, self.FACE)
        ]

    def test_the_gap_round_the_leaf_is_covered(self):
        gap = doors.ENTRY_GAP
        hinge, free, head = self.boxes()
        self.assertAlmostEqual(hinge[0][1], gap)
        self.assertLess(hinge[0][0], 0)
        self.assertAlmostEqual(free[0][0], -self.WIDTH - gap)
        self.assertGreater(free[0][1], -self.WIDTH)
        self.assertAlmostEqual(head[2][1], self.TOP + doors.HEAD_GAP)
        self.assertLess(head[2][0], self.TOP)
        for post in (hinge, free):
            self.assertAlmostEqual(post[2][1], self.TOP + doors.HEAD_GAP)
            self.assertLess(post[2][0], 0.012)  # below the leaf's foot
        self.assertAlmostEqual(head[0][0], free[0][1])
        self.assertAlmostEqual(head[0][1], hinge[0][0])

    def test_the_opening_door_never_touches_them(self):
        # Every corner of the leaf, boards included, on its way in from closed to 90 degrees.
        boxes = self.boxes()
        for step in range(91):
            turn = -math.radians(step)
            for x in (0.0, -0.0035, -0.02, -self.WIDTH / 2, -self.WIDTH):
                for y in (self.FACE, 0.0, 0.033):
                    px = x * math.cos(turn) - y * math.sin(turn)
                    py = x * math.sin(turn) + y * math.cos(turn)
                    for (x0, x1), (y0, y1), _ in boxes:
                        self.assertFalse(x0 < px < x1 and y0 < py < y1, (step, x, y))


class StagedTimeline(unittest.TestCase):
    def test_plan_is_gone_before_windows_open_in_the_masonry(self):
        for count in (1, 2, 3):
            t = staging.timeline(count)
            ground = t["levels"][0]
            a, b = t["plan_fade"]
            self.assertLess(a, b)
            self.assertLess(b, ground["bricks"])
            # Wall height at the end of the fade stays below the 0.86 m window sill.
            if count == 1:
                rise = staging.ease(b, ground["start"], ground["bricks"]) * 3.05
                self.assertLess(rise, 1.1)

    def test_joinery_comes_after_the_masonry_and_plaster(self):
        for count in (1, 2, 3):
            t = staging.timeline(count)
            self.assertGreaterEqual(t["joinery"][0], t["plaster"][1])
            self.assertGreater(t["joinery"][0], t["levels"][-1]["bricks"])


if __name__ == "__main__":
    unittest.main()
