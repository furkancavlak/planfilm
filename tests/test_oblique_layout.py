import json
import math
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from planfilm.agents import autolayout, oblique_layout, rooms
from planfilm.agents.contract import validate
from planfilm.agents.autolayout import suggest_layout
from planfilm.camera.tour import validate_tour
from planfilm.camera.walk import validate_walk

REFERENCE = Path(__file__).resolve().parents[1] / "reference" / "10-current-upload.json"
THICK = 0.15
BEDROOM = [2.6, 2.6, 4.8, 4.8]
UNKNOWN = [1.2, 4.0, 1.3, 2.0]


def diamond(*, items=(), hall=True, approximate=False):
    """A bedroom wing turned 45 degrees: every inclined wall's box covers the room."""
    cells = [{"kind": "bedroom", "name": "Yatak odası", "rect": list(BEDROOM)}]
    if hall:
        cells.append({"kind": "hall", "name": "Hol", "rect": [4.0, 7.4, 2.0, 1.0]})
    cells.append({"kind": "other", "name": "Oda 3", "rect": list(UNKNOWN)})
    level = {
        "name": "Zemin",
        "height": 2.8,
        "oblique": True,
        "walls": [
            [0, 5, 5, 0, THICK],
            [5, 0, 10, 5, THICK],
            [10, 5, 5, 10, THICK],
            [5, 10, 0, 5, THICK],
        ],
        "rooms": cells,
        "openings": [{"kind": "window", "wall": 0, "offset": 3.5, "width": 1.2}],
        "items": [deepcopy(item) for item in items],
    }
    if approximate:
        level["approximate"] = True
    return {"version": 1, "name": "Eğik kanat", "floors": [level]}


def centre(rect):
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def contains(rect, point):
    x, y, w, d = rect
    return x <= point[0] <= x + w and y <= point[1] <= y + d


def corners(rect):
    x, y, w, d = rect
    return [(x, y), (x + w, y), (x, y + d), (x + w, y + d)]


def gap(a, b):
    dx = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), 0)
    dy = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]), 0)
    return math.hypot(dx, dy)


class WallGeometryTests(unittest.TestCase):
    def test_finite_inclined_wall_instead_of_its_box(self):
        wall = [0, 0, 4, 4, 0.2]
        clear = [3.0, 0.2, 0.6, 0.6]
        box = next(rooms._wall_footprints([wall]))
        # The box of the wall covers this rectangle, the wall itself does not.
        self.assertTrue(autolayout._overlap(clear, box))
        self.assertFalse(oblique_layout.crosses_wall(clear, wall))
        self.assertTrue(oblique_layout.crosses_wall([1.8, 1.8, 0.4, 0.4], wall))
        near = [2.3, 1.0, 0.5, 0.5]  # 0.566 m from the axis, 0.466 m from the face
        self.assertFalse(oblique_layout.crosses_wall(near, wall, 0.4))
        self.assertTrue(oblique_layout.crosses_wall(near, wall, 0.5))
        # Past the end of the segment there is no wall.
        self.assertFalse(oblique_layout.crosses_wall([4.5, 4.5, 0.5, 0.5], wall, 0.2))


class ObliqueBedroomTests(unittest.TestCase):
    def test_bed_fits_between_true_inclined_walls(self):
        plan = diamond()
        level = deepcopy(plan["floors"][0])
        templates = autolayout._templates("bedroom", "Yatak odası")
        self.assertEqual(autolayout._place(level, level["rooms"][0], templates, []), [])

        result = suggest_layout(plan)
        validate(result)
        items = result["floors"][0]["items"]
        beds = [
            item
            for item in items
            if item["kind"] in ("bed", "single") and contains(BEDROOM, centre(item["rect"]))
        ]
        self.assertEqual(len(beds), 1)
        self.assertEqual(beds[0]["kind"], "bed")
        limit = 5 - THICK / 2 * math.sqrt(2) + 1e-6
        for item in items:
            for x, y in corners(item["rect"]):
                self.assertLessEqual(abs(x - 5) + abs(y - 5), limit, item)
            for wall in result["floors"][0]["walls"]:
                self.assertFalse(oblique_layout.crosses_wall(item["rect"], wall), item)
        self.assertFalse(any(contains(UNKNOWN, centre(item["rect"])) for item in items))
        self.assertEqual(plan, diamond())

    def test_bed_keeps_the_connection_walkable(self):
        result = suggest_layout(diamond())
        items = result["floors"][0]["items"]
        bed = next(item for item in items if item["kind"] in ("bed", "single"))
        # Furniture keeps clear of the open edge to the hall ...
        for item in items:
            if item["kind"] != "rug":
                for x in (4.5, 5.0, 5.5):
                    self.assertGreaterEqual(gap(item["rect"], [x, 7.33, 0, 0]), 0.45 - 1e-9)
        # ... and a 0.6 m strip along a long side of the bed stays inside the room.
        x, y, w, d = bed["rect"]
        strips = (
            [[x - 0.6, y, 0.6, d], [x + w, y, 0.6, d]]
            if d > w
            else [[x, y - 0.6, w, 0.6], [x, y + d, w, 0.6]]
        )
        inner = [
            r
            for r in strips
            if contains(BEDROOM, r[:2]) and contains(BEDROOM, (r[0] + r[2], r[1] + r[3]))
        ]
        self.assertTrue(inner)

    def test_manual_items_are_never_added_to(self):
        plant = {"kind": "plant", "rotation": 0, "rect": [4.8, 4.8, 0.4, 0.4]}
        result = suggest_layout(diamond(items=[plant]))
        inside = [
            item for item in result["floors"][0]["items"] if contains(BEDROOM, centre(item["rect"]))
        ]
        self.assertEqual(inside, [plant])

    def test_unconnected_room_stays_empty_for_review(self):
        result = suggest_layout(diamond(hall=False))
        validate(result)
        self.assertEqual(result["floors"][0]["items"], [])

    def test_uncertain_floor_is_untouched(self):
        plan = diamond(approximate=True)
        result = suggest_layout(plan)
        self.assertEqual(result["floors"][0], plan["floors"][0])

    def test_rectilinear_plans_never_use_the_oblique_placer(self):
        plan = {
            "version": 1,
            "name": "Daire",
            "floors": [
                {
                    "name": "Zemin",
                    "height": 2.8,
                    "walls": [
                        [0, 0, 8, 0, 0.18],
                        [8, 0, 8, 6, 0.18],
                        [8, 6, 0, 6, 0.18],
                        [0, 6, 0, 0, 0.18],
                        [4, 0, 4, 6, 0.18],
                    ],
                    "rooms": [
                        {"kind": "bedroom", "name": "Yatak odası", "rect": [0, 0, 4, 6]},
                        {"kind": "living", "name": "Salon", "rect": [4, 0, 4, 6]},
                    ],
                    "openings": [
                        {"kind": "door", "wall": 2, "offset": 2, "width": 1.0},
                        {"kind": "door", "wall": 4, "offset": 3, "width": 0.9},
                    ],
                    "items": [],
                }
            ],
        }
        stop = AssertionError("oblique placer used on a rectilinear plan")
        with (
            patch.object(oblique_layout, "furnish_bedroom", side_effect=stop),
            patch.object(oblique_layout, "side_dining", side_effect=stop),
        ):
            validate(suggest_layout(plan))


def octagon_room(items):
    walls = [
        [2, 0, 8, 0, THICK],
        [8, 0, 10, 2, THICK],
        [10, 2, 10, 8, THICK],
        [10, 8, 0, 8, THICK],
        [0, 8, 0, 2, THICK],
        [0, 2, 2, 0, THICK],
    ]
    return {
        "name": "Zemin",
        "height": 2.8,
        "oblique": True,
        "walls": walls,
        "rooms": [{"kind": "living", "name": "Salon", "rect": [0.1, 0.1, 9.8, 7.8]}],
        "openings": [],
        "items": deepcopy(items),
    }


SEATING = [
    {"kind": "sofa", "rotation": 0, "rect": [3.9, 3.0, 2.2, 0.86]},
    {"kind": "rug", "rotation": 0, "rect": [3.9, 3.9, 2.25, 1.2]},
    {"kind": "tv", "rotation": 180, "rect": [4.25, 5.3, 1.5, 0.35]},
]


class SideDiningTests(unittest.TestCase):
    def test_dining_group_beside_central_seating(self):
        level = octagon_room(SEATING)
        door = (5.0, 7.7)
        group = oblique_layout.side_dining(level, [level["rooms"][0]["rect"]], [], [(1, door)])
        kinds = [item["kind"] for item in group]
        self.assertEqual(kinds.count("table"), 1)
        self.assertGreaterEqual(kinds.count("chair"), 4)
        self.assertEqual(level["items"], SEATING)
        slope = THICK / 2 * math.sqrt(2)
        for item in group:
            self.assertIn(item["rotation"], (0, 90, 180, 270))
            for other in SEATING:
                self.assertGreaterEqual(gap(item["rect"], other["rect"]), 0.75 - 1e-9)
            self.assertGreaterEqual(gap(item["rect"], [*door, 0, 0]), 0.6 - 1e-9)
            for x, y in corners(item["rect"]):
                self.assertTrue(THICK / 2 <= x <= 10 - THICK / 2)
                self.assertTrue(THICK / 2 <= y <= 8 - THICK / 2)
                self.assertGreaterEqual(x + y, 2 + slope)
                self.assertLessEqual(x - y, 8 - slope)
            for wall in level["walls"]:
                self.assertFalse(oblique_layout.crosses_wall(item["rect"], wall), item)
        plan = {"version": 1, "name": "Salon", "floors": [dict(level, items=SEATING + group)]}
        validate(plan)

    def test_no_dining_without_living_seating(self):
        level = octagon_room(SEATING[1:])
        rect = level["rooms"][0]["rect"]
        self.assertEqual(oblique_layout.side_dining(level, [rect], [], [(1, (5.0, 7.7))]), [])


@unittest.skipUnless(REFERENCE.exists(), "reference upload is not available")
class ReferenceUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bare = json.loads(REFERENCE.read_text(encoding="utf-8"))["barePlan"]
        cls.result = suggest_layout(cls.bare)

    def test_declared_bedrooms_on_the_slanted_floor_get_beds(self):
        validate(self.result)
        level = self.result["floors"][0]
        names = {room["name"] for room in level["rooms"] if room["kind"] == "bedroom"}
        self.assertGreaterEqual(len(names), 3)
        for name in names:
            cells = [room["rect"] for room in level["rooms"] if room["name"] == name]
            beds = [
                item
                for item in level["items"]
                if item["kind"] in ("bed", "single")
                and any(contains(cell, centre(item["rect"])) for cell in cells)
            ]
            self.assertTrue(beds, name)

    def test_nothing_crosses_walls_or_enters_the_garage(self):
        level = self.result["floors"][0]
        garage = [room["rect"] for room in level["rooms"] if room["name"] == "Garaj"]
        for item in level["items"]:
            self.assertFalse(any(contains(cell, centre(item["rect"])) for cell in garage))
            for wall in level["walls"]:
                self.assertFalse(oblique_layout.crosses_wall(item["rect"], wall), item)

    def test_walk_stays_valid(self):
        if "tour" in self.result:
            validate_tour(self.result)
            validate_walk(self.result)


if __name__ == "__main__":
    unittest.main()
