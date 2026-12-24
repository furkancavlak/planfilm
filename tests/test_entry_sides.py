"""Exterior entrances on every facade, checked and filmed in a turned copy."""

import math
import unittest
from copy import deepcopy

from planfilm.agents import drafts
from planfilm.building import showcase
from planfilm.camera import walk
from planfilm.camera.showcase_camera import camera_path
from planfilm.camera.tour import _check_cabinets, validate_tour
from planfilm.engine import tour_options
from planfilm.agents.route import build_route
from planfilm.shared import orient

WALLS = [[0, 5, 6, 5, 0.2], [6, 5, 6, 0, 0.2], [6, 0, 0, 0, 0.2], [0, 0, 0, 5, 0.2]]
# Wall index, door offset, door centre and outward normal of each facade.
SIDES = {
    "bottom": (0, 3, (3, 5), (0, 1)),
    "right": (1, 2.5, (6, 2.5), (1, 0)),
    "top": (2, 3, (3, 0), (0, -1)),
    "left": (3, 2.5, (0, 2.5), (-1, 0)),
}
POINTS = [[3, 2.5], [1.5, 1.5]]


def house(side, *, storeys=1):
    wall, offset, _, _ = SIDES[side]
    ground = dict(
        name="Zemin",
        height=3.0,
        walls=deepcopy(WALLS),
        rooms=[dict(name="Salon", kind="living", rect=[0, 0, 6, 5])],
        items=[],
        openings=[
            dict(kind="door", wall=wall, offset=offset, width=1.0),
            dict(kind="window", wall=(wall + 2) % 4, offset=2.5, width=1.2),
        ],
    )
    upper = dict(
        name="Üst kat",
        height=2.8,
        walls=deepcopy(WALLS),
        rooms=[dict(name="Yatak odası", kind="bedroom", rect=[0, 0, 6, 5])],
        items=[],
        openings=[],
    )
    return dict(version=1, name="Yan giriş", floors=[ground] + [deepcopy(upper)] * (storeys - 1))


def steps(poses):
    return max(math.dist(a.eye, b.eye) for a, b in zip(poses, poses[1:]))


class EntrySideTests(unittest.TestCase):
    def test_bad_walk_on_side_entrance_reaches_the_validator(self):
        plan = build_route(house("left"), 0, POINTS)
        plan["tour"]["walk"] = 12
        turned, _ = orient.canonical(plan)
        with self.assertRaisesRegex(ValueError, "kamera noktası"):
            walk.validate_walk(turned)

    def test_preview_chooses_a_real_frame_with_room_to_look_ahead(self):
        plan = build_route(house("right"), 0, [[0.6, 2.5], [0.4, 2.5]])
        poses = list(walk.poses(plan))
        settings = dict(kind="walk", frames=len(poses))
        first, second, last = drafts.samples(settings, plan)
        self.assertEqual([first, second], [155, 362])
        self.assertGreater(last, walk.JOIN)
        self.assertLessEqual(last, len(poses))
        pose = poses[last - 1]
        ahead = pose.eye[0] + 1.2 * math.sin(math.radians(pose.yaw))
        self.assertTrue(0.2 < ahead < 5.8)

    def test_every_facade_builds_a_validated_walk_without_touching_the_plan(self):
        for side, (_, _, centre, normal) in SIDES.items():
            with self.subTest(side=side):
                plan = house(side, storeys=2)
                before = deepcopy(plan)
                result = build_route(plan, 0, POINTS)
                self.assertEqual(plan, before)
                self.assertEqual(result["floors"], before["floors"])
                tour_options(result, presentation=True, walk=True)
                path = result["tour"]["path"]
                # Start 2.7 m outside the door axis and stop 0.65 m inside it.
                for point, distance in ((path[0], 2.7), (path[-1], -0.65)):
                    for value, c, n in zip(point, centre, normal):
                        self.assertAlmostEqual(value, c + n * distance)
                x, y, width, _ = validate_tour(result)
                self.assertAlmostEqual(x, centre[0])
                self.assertAlmostEqual(y, centre[1])
                self.assertEqual(width, 1.0)
                snapshot = deepcopy(result)
                poses = list(walk.poses(result))
                self.assertEqual(result, snapshot)
                self.assertEqual(len(poses), walk.events(result)[-1]["end"])

    def test_bottom_entrance_is_not_turned(self):
        result = build_route(house("bottom"), 0, POINTS)
        turned, frame = orient.canonical(result)
        self.assertIs(turned, result)
        self.assertIsNone(frame)
        self.assertEqual(result["tour"]["path"][0][1], 5 + 0.1 + 2.6)
        self.assertEqual(result["tour"]["walk"][0]["frames"], 12)

    def test_turned_copy_has_a_front_entrance_and_keeps_indices(self):
        result = build_route(house("right", storeys=2), 0, POINTS)
        before = deepcopy(result)
        turned, frame = orient.canonical(result)
        self.assertEqual(result, before)
        self.assertEqual(frame.quarter, 1)
        self.assertEqual(orient.entry_quarter(turned), 0)
        ground = turned["floors"][0]
        self.assertEqual(ground["openings"], result["floors"][0]["openings"])
        wall = ground["walls"][ground["openings"][0]["wall"]]
        self.assertTrue(orient.horizontal(wall))
        self.assertAlmostEqual(wall[1], max(w[1] for w in ground["walls"]))
        self.assertEqual(ground["rooms"][0]["rect"][2:], [5, 6])
        x, y, _, _ = validate_tour(turned)
        self.assertAlmostEqual(y, wall[1])
        back = frame.inverse().point((x, y))
        self.assertAlmostEqual(back[0], 6)
        self.assertAlmostEqual(back[1], 2.5)

    def test_turned_plans_film_the_same_walk_frame_by_frame(self):
        base = build_route(house("bottom"), 0, POINTS)
        reference = list(walk.poses(base))
        for quarter in (1, 2, 3):
            with self.subTest(quarter=quarter):
                frame = orient.Frame.of(base, quarter)
                turned = frame.plan(base)
                self.assertEqual(orient.entry_quarter(turned), -quarter % 4)
                tour_options(turned, presentation=True, walk=True)
                x, y, _, _ = validate_tour(turned)
                expected = frame.point(validate_tour(base))
                self.assertAlmostEqual(x, expected[0])
                self.assertAlmostEqual(y, expected[1])
                poses = list(walk.poses(turned))
                self.assertEqual(len(poses), len(reference))
                for a, b in zip(poses, reference):
                    ex, ey = frame.point(b.eye)
                    self.assertAlmostEqual(a.eye[0], ex, places=6)
                    self.assertAlmostEqual(a.eye[1], ey, places=6)
                    self.assertAlmostEqual(a.eye[2], b.eye[2], places=6)
                    turn = math.remainder(a.yaw - b.yaw - 90 * quarter, 360)
                    self.assertAlmostEqual(turn, 0, places=6)
                    self.assertAlmostEqual(a.pitch, b.pitch, places=6)
                self.assertAlmostEqual(steps(poses), steps(reference), places=6)

    def test_crane_and_approach_face_the_facade_with_the_door(self):
        result = build_route(house("right", storeys=2), 0, POINTS)
        height = sum(f["height"] for f in result["floors"])
        shots = list(camera_path(result, validate_tour(result), height))
        self.assertEqual(len(shots), showcase.FRAMES)
        # The crane settles in front of the right facade, on the door axis.
        self.assertGreater(shots[showcase.GARDEN_END - 1].eye[0], 6)
        self.assertAlmostEqual(shots[showcase.GARDEN_END - 1].eye[1], 2.5)
        approach = shots[showcase.APPROACH_END : showcase.HOLD_START]
        self.assertAlmostEqual(approach[0].eye[0], 8.7)
        self.assertLess(approach[-1].eye[0], 6)
        for a, b in zip(approach, approach[1:]):
            self.assertLessEqual(b.eye[0], a.eye[0] + 1e-9)
            self.assertAlmostEqual(b.eye[1], 2.5)
        # Looking towards -X once inside: Shot yaw pi/2, walk yaw -90 degrees.
        self.assertLess(abs(math.remainder(approach[-1].yaw - math.pi / 2, math.tau)), 0.02)
        poses = list(walk.poses(result))
        self.assertLess(abs(math.remainder(poses[walk.JOIN - 1].yaw + 90, 360)), 1)

    def test_rejects_interior_rail_window_inverted_and_off_door_entrances(self):
        plan = house("right")
        ground = plan["floors"][0]
        ground["walls"].append([3, 0, 3, 5, 0.12])
        ground["rooms"] = [
            dict(name="Salon", kind="living", rect=[0, 0, 3, 5]),
            dict(name="Mutfak", kind="kitchen", rect=[3, 0, 3, 5]),
        ]
        ground["openings"].append(dict(kind="door", wall=4, offset=2.5, width=1.0))
        with self.assertRaisesRegex(ValueError, "Alt cephede"):
            build_route(plan, 2, [[1.5, 2.5]])
        with self.assertRaises(ValueError):
            build_route(plan, 1, [[1.5, 2.5]])
        railed = house("right")
        railed["floors"][0]["parapets"] = [1]
        with self.assertRaises(ValueError):
            build_route(railed, 0, POINTS)

        result = build_route(house("right"), 0, POINTS)
        inverted = deepcopy(result)
        inverted["tour"]["path"].reverse()
        with self.assertRaises(ValueError):
            validate_tour(inverted)
        off = deepcopy(result)
        for point in off["tour"]["path"]:
            point[1] += 1.2
        with self.assertRaises(ValueError):
            validate_tour(off)

    def test_cabinets_still_block_a_side_entrance(self):
        plan = house("right")
        plan["floors"][0]["items"] = [dict(kind="cabinet", rect=[4.6, 2.1, 0.5, 0.8])]
        with self.assertRaisesRegex(ValueError, "dolap"):
            build_route(plan, 0, POINTS)

    def test_frame_maps_rects_and_turns_cabinet_fronts(self):
        frame = orient.Frame(1, 0, 0, 6, 5)
        self.assertEqual(frame.rect([1, 2, 3, 4]), [-1, 1, 4, 3])
        back = frame.inverse()
        for point in ((0, 0), (1.25, 4.5), (6, 5)):
            x, y = back.point(frame.point(point))
            self.assertAlmostEqual(x, point[0])
            self.assertAlmostEqual(y, point[1])
        level = dict(
            name="Zemin",
            height=3.0,
            walls=deepcopy(WALLS),
            rooms=[dict(name="Salon", kind="living", rect=[0, 0, 6, 5])],
            items=[dict(kind="cabinet", rect=[2, 1, 1, 0.6])],
            openings=[],
        )
        plan = dict(version=1, name="Dolap", floors=[level])
        # Handles protrude from the front (+Y for rotation 0), not from the back.
        front = [(1.5, 1.62, 1.7), (3.5, 1.62, 1.7)]
        rear = [(1.5, 0.98, 1.7), (3.5, 0.98, 1.7)]
        for quarter in range(4):
            with self.subTest(quarter=quarter):
                frame = orient.Frame.of(plan, quarter)
                turned = frame.plan(plan)["floors"][0]
                self.assertEqual(turned["items"][0]["rotation"], 90 * quarter)

                def move(path):
                    return [(*frame.point(p), p[2]) for p in path]

                with self.assertRaisesRegex(ValueError, "dolap"):
                    _check_cabinets(turned, move(front))
                _check_cabinets(turned, move(rear))


if __name__ == "__main__":
    unittest.main()
