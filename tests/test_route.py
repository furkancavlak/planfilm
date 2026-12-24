"""Ground-floor routes drawn on the example and on a freshly traced JPEG."""

import math
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from PIL import Image, ImageDraw

from planfilm.agents.contract import ROOT, read_plan
from planfilm.reader.vision import trace
from planfilm.camera import walk
from planfilm.engine import tour_options
from planfilm.agents.route import build_route


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(ROOT / "examples" / "avlu.json")

    def test_avlu_visits_every_click_and_pins_rooms_only_on_arrival(self):
        before = deepcopy(self.plan)
        points = [
            [7.95, 6.45],
            [6.42, 6.45],
            [6.42, 4.24],
            [5.55, 4.24],
            [5.55, 2.12],
            [5.55, 4.24],
            [6.73, 4.2],
            [7.35, 3.83],
            [8.32, 3.23],
        ]
        result = build_route(self.plan, 4, points)
        self.assertEqual(self.plan, before)
        self.assertEqual(result["floors"], before["floors"])
        self.assertIsNot(result["floors"][0]["openings"], self.plan["floors"][0]["openings"])
        self.assertEqual(result, build_route(self.plan, 4, points))
        tour_options(result, quality="final", presentation=True, walk=True)
        tour = result["tour"]
        self.assertGreater(tour["path"][0][1], 8)
        self.assertAlmostEqual(tour["path"][-1][0], 7.95)  # reversed entrance wall
        self.assertLess(tour["path"][-1][1], 8)
        self.assertEqual(tour["path"][-1], tour["walk"][0]["eye"])
        poses = list(walk.poses(result))
        timeline = walk.events(result)
        self.assertEqual(len(poses), timeline[-1]["end"])
        current = walk.JOIN
        for point in points:
            current = next(
                i
                for i in range(current + 1, len(poses))
                if math.dist(poses[i].eye[:2], point) < 1e-6
            )
        pins = [e for e in timeline if "room" in e]
        self.assertEqual([e["room"] for e in pins], [3, 1, 0, 1, 2])
        for event, idx in zip(pins, [0, 1, 4, 5, 7]):
            self.assertEqual(event["floor"], 0)
            self.assertEqual(event["label"], result["floors"][0]["rooms"][event["room"]]["name"])
            # The chapter holds the arrival at the clicked point; it may start earlier,
            # as soon as the camera is inside that room (walk.events follows the room).
            arrival = [
                i for i in range(event["start"] - 1, event["end"])
                if math.dist(poses[i].eye[:2], points[idx]) < 1e-6
            ]
            self.assertTrue(arrival, event)
            x, y, w, d = result["floors"][0]["rooms"][event["room"]]["rect"]
            ex, ey = poses[event["start"] - 1].eye[:2]
            self.assertTrue(x - 0.12 < ex < x + w + 0.12 and y - 0.12 < ey < y + d + 0.12)

    def test_traced_jpeg_adds_two_doors_and_crosses_the_interior_opening(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "plan.jpg"
            image = Image.new("L", (640, 400), 255)
            draw = ImageDraw.Draw(image)
            draw.rectangle((65, 45, 575, 355), outline=0, width=11)
            draw.line((320, 50, 320, 350), fill=0, width=9)
            image.save(source, quality=90)
            draft = trace(source, 10)
        ground = draft["floors"][0]
        walls = ground["walls"]
        front = next(i for i, w in enumerate(walls) if w[1] == w[3] and w[1] > 5.9)
        middle = next(i for i, w in enumerate(walls) if w[0] == w[2] and abs(w[0] - 5) < 0.1)
        doors = [dict(wall=middle, offset=3), dict(wall=front, offset=2.5)]
        points = [[2.5, 3], [walls[middle][0], 3], [7.5, 3]]
        with self.assertRaisesRegex(ValueError, "2. durak"):
            build_route(draft, 0, points, doors[1:])
        result = build_route(draft, 1, points, doors)
        self.assertEqual(ground["openings"], [])
        self.assertNotIn("tour", draft)
        self.assertEqual(result["tour"]["entry"], 1)
        self.assertEqual(
            result["floors"][0]["openings"],
            [dict(d, kind="door", width=0.95) for d in doors],
        )
        pins = [e for e in walk.events(result) if "room" in e]
        self.assertEqual([e["label"] for e in pins], ["Oda 1", "Oda 2"])
        self.assertEqual(tour_options(result, walk=True), (960, 12))

    def test_existing_plan_accepts_new_entry_after_previous_openings(self):
        result = build_route(self.plan, 10, [[10.3, 6.7]], [dict(wall=2, offset=1.7)])
        self.assertEqual(result["tour"]["entry"], 10)
        self.assertEqual(walk.events(result)[-1]["label"], "Banyo")
        self.assertEqual(len(self.plan["floors"][0]["openings"]), 10)

    def test_final_look_prefers_visible_local_furniture_then_a_window_then_a_corner(self):
        level = self.plan["floors"][0]
        level["items"] = [dict(kind="sofa", rect=[1.5, 1.5, 2, 0.8])]  # adjacent kitchen
        level["openings"] = [level["openings"][4], level["openings"][8]]

        def route():
            return build_route(self.plan, 0, [[7.95, 6.5], [3.5, 5.4]])["tour"]["walk"]

        empty = route()
        self.assertNotAlmostEqual(empty[-1]["yaw"] % 90, 0)
        level["openings"].append(dict(kind="window", wall=3, offset=2.6, width=2))
        window = route()
        self.assertAlmostEqual(window[-1]["yaw"], -90)
        level["items"].append(dict(kind="sofa", rect=[2.5, 3, 2, 0.8]))
        furnished = route()
        self.assertAlmostEqual(furnished[-1]["yaw"], 0)
        self.assertAlmostEqual(furnished[-1]["focus"], math.hypot(2, 1.5 - 0.88))
        self.assertEqual(empty[:-1], window[:-1])
        self.assertEqual(window[:-1], furnished[:-1])
        level["items"].append(dict(kind="cabinet", rect=[3, 4.1, 1, 0.4]))
        self.assertEqual(route()[-1], window[-1])

    def test_rejects_window_vertical_or_internal_entrance_and_invalid_indices(self):
        for entry in (True, None, -1, 10, 4.0, 0, 7, 8):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                build_route(self.plan, entry, [[7.95, 6.5]])
        with self.assertRaisesRegex(ValueError, "Alt cephede"):
            build_route(self.plan, 10, [[7.95, 4]], [dict(wall=5, offset=0.95)])

    def test_rejects_invalid_or_overlapping_doors_without_modifying_the_plan(self):
        before = deepcopy(self.plan)
        door = dict(wall=2, offset=1.7)
        for doors in (
            {},
            [None],
            [{}],
            [dict(door, wall=True)],
            [dict(door, wall=-1)],
            [dict(door, offset=math.inf)],
            [dict(door, offset=0.2)],
            [dict(door, offset=4.05)],
            [door, door],
            [door] * 601,
        ):
            with self.subTest(doors=len(doors)), self.assertRaises(ValueError):
                build_route(self.plan, 4, [[7.95, 6.5]], doors)
        self.assertEqual(self.plan, before)

    def test_rejects_bad_clicks_and_reports_the_destination_of_a_blocked_leg(self):
        before = deepcopy(self.plan)
        for points in (None, {}, [], [[7.95, 6.5]] * 100):
            with self.subTest(points=points), self.assertRaises(ValueError):
                build_route(self.plan, 4, points)
        for bad in (None, {}, [0], [True, 1], [1, math.nan], [-2, -2], [7.95, 6.45], [7.95, 3]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "2. durak"):
                build_route(self.plan, 4, [[7.95, 6.45], bad])
        with self.assertRaisesRegex(ValueError, "2. durak") as blocked:
            build_route(self.plan, 4, [[6.4, 6.7], [6.4, 3.8]])
        self.assertIn("eşya", str(blocked.exception))
        with self.assertRaisesRegex(ValueError, "4. durak .*dolap"):
            build_route(self.plan, 4, [[6.4, 6.7], [5.55, 4.24], [5.55, 2.1], [6.3, 0.44]])
        self.assertEqual(before, self.plan)

    def test_long_corridor_splits_steps_but_never_exceeds_the_walk_budget(self):
        level = self.plan["floors"][0]
        level.update(
            walls=[[0, 50, 10, 50, 0.2]],
            openings=[dict(wall=0, kind="passage", offset=5, width=1.2)],
            rooms=[dict(kind="hall", name="Hol", rect=[0, 0, 10, 50])],
            items=[],
        )
        straight = build_route(self.plan, 0, [[5, 1]])
        self.assertTrue(all(4 <= s["frames"] <= 480 for s in straight["tour"]["walk"]))
        with self.assertRaisesRegex(ValueError, "durak") as limit:
            build_route(self.plan, 0, [[5, 1], [5, 48]] * 3)
        self.assertIn("dört dakika", str(limit.exception))
