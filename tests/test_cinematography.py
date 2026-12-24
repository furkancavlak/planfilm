"""Automatic composition keeps validated eyes and authored views, and avoids blank walls."""

import math
import unittest
from copy import deepcopy

from planfilm.agents.contract import ROOT, read_plan
from planfilm.camera import cinematography, walk
from planfilm.agents.route import build_route
from planfilm.shared import orient

WALLS = [[0, 4, 6, 4, 0.2], [6, 4, 6, 0, 0.2], [6, 0, 0, 0, 0.2], [0, 0, 0, 4, 0.2]]
POINTS = [[3, 2.6], [5.1, 1.0]]


def lounge():
    """A furnished living room with glazing on the far wall and a plain wall at the right."""
    level = dict(
        name="Zemin",
        height=3.0,
        walls=deepcopy(WALLS),
        rooms=[dict(name="Salon", kind="living", rect=[0, 0, 6, 4])],
        openings=[
            dict(kind="door", wall=0, offset=3, width=1.0),
            dict(kind="window", wall=2, offset=4.2, width=1.8),
        ],
        items=[
            dict(kind="rug", rect=[0.7, 1.0, 2.4, 2.2]),
            dict(kind="sofa", rect=[0.35, 1.1, 0.9, 2.0], rotation=270),
            dict(kind="coffee", rect=[1.6, 1.6, 0.6, 1.0]),
            dict(kind="chair", rect=[2.4, 0.4, 0.8, 0.8]),
            dict(kind="plant", rect=[0.3, 0.3, 0.5, 0.5]),
        ],
    )
    return dict(version=1, name="Salon", floors=[level])


def bearing(eye, target):
    return math.degrees(math.atan2(target[0] - eye[0], eye[1] - target[1]))


class FinalWalkViewTests(unittest.TestCase):
    def setUp(self):
        self.plan = build_route(lounge(), 0, POINTS)
        self.stops = self.plan["tour"]["walk"]

    def test_only_the_plan_derived_final_turn_is_recomposed(self):
        self.assertTrue(walk.automatic_final(self.stops))
        avlu = read_plan(ROOT / "examples" / "avlu.json")["tour"]["walk"]
        self.assertFalse(walk.automatic_final(avlu))
        self.assertTrue(walk.automatic_final(avlu[:-1] + [dict(avlu[-1], compose=True)]))
        for change in (dict(lens=22), dict(exposure=1.0), dict(sun=1), dict(compose=False)):
            with self.subTest(change=change):
                stops = self.stops[:-1] + [dict(self.stops[-1], **change)]
                self.assertFalse(walk.automatic_final(stops))
        x, y, z = self.stops[-1]["eye"]
        moved = self.stops[:-1] + [dict(self.stops[-1], eye=[x - 0.2, y, z])]
        self.assertFalse(walk.automatic_final(moved))

    def test_path_frame_clock_and_plan_are_unchanged(self):
        before = deepcopy(self.plan)
        composed = list(walk.poses(self.plan))
        self.assertEqual(self.plan, before)
        manual = deepcopy(self.plan)
        manual["tour"]["walk"][-1]["compose"] = False
        planned = list(walk.poses(manual))
        self.assertEqual(len(composed), len(planned))
        self.assertEqual(len(composed), walk.events(self.plan)[-1]["end"])
        for a, b in zip(composed, planned):
            for u, v in zip(a.eye, b.eye):
                self.assertAlmostEqual(u, v, places=9)
        final = self.stops[-1]["frames"]
        self.assertEqual(composed[:-final], planned[:-final])
        walk.validate_walk(self.plan)

    def test_turn_is_unhurried_then_holds_a_level_composed_view(self):
        poses = list(walk.poses(self.plan))
        frames = self.stops[-1]["frames"]
        hold = cinematography.settle(frames)
        final = poses[-1]
        for pose in poses[-hold - 1 :]:
            self.assertAlmostEqual(pose.yaw, final.yaw, places=9)
            self.assertAlmostEqual(pose.pitch, final.pitch, places=9)
        self.assertTrue(-9 <= final.pitch <= -2.5)
        self.assertIn(final.lens, cinematography.WALK_LENSES)
        turn = poses[-frames - 1 :]
        steps = [abs(b.yaw - a.yaw) for a, b in zip(turn, turn[1:])]
        planned = abs(math.remainder(self.stops[-1]["yaw"] - turn[0].yaw, 360))
        average = max(planned, cinematography.MAX_PAN * (frames - hold)) / (frames - hold)
        self.assertLessEqual(max(steps), 1.5 * average + 0.05)

    def test_turned_plans_compose_the_same_final_view(self):
        reference = list(walk.poses(self.plan))[walk.JOIN :]
        for quarter in (1, 2, 3):
            with self.subTest(quarter=quarter):
                turned = orient.Frame.of(self.plan, quarter).plan(self.plan)
                poses = list(walk.poses(turned))[walk.JOIN :]
                self.assertEqual(len(poses), len(reference))
                for a, b in zip(poses, reference):
                    turn = math.remainder(a.yaw - b.yaw - 90 * quarter, 360)
                    self.assertAlmostEqual(turn, 0, places=6)
                    self.assertAlmostEqual(a.pitch, b.pitch, places=6)
                    self.assertEqual(a.lens, b.lens)


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.level = lounge()["floors"][0]

    def test_turns_away_from_a_plain_wall_towards_the_furnished_room(self):
        eye = (5.5, 2.0, 1.5)
        facing_wall = cinematography.assess(self.level, eye, 90)
        self.assertGreater(facing_wall["blank"], 0.9)
        shot = cinematography.final_shot(self.level, eye, 90, 90, 120)
        self.assertLess(abs(math.remainder(shot.yaw + 90, 360)), 60)
        composed = cinematography.assess(self.level, eye, shot.yaw, shot.lens)
        self.assertLess(composed["blank"], 0.3)
        self.assertGreater(composed["subjects"], 0.5)
        self.assertGreater(composed["score"], facing_wall["score"] + 1)
        self.assertEqual(shot, cinematography.final_shot(self.level, eye, 90, 90, 120))

    def test_pan_budget_limits_a_short_final_turn(self):
        eye = (5.5, 2.0, 1.5)
        shot = cinematography.final_shot(self.level, eye, 90, 90, 20)
        budget = cinematography.MAX_PAN * (20 - cinematography.settle(20))
        self.assertLessEqual(abs(shot.yaw - 90), budget + 1e-9)

    def test_tall_furniture_at_the_lens_counts_as_clipping_but_low_pieces_do_not(self):
        eye = (3.1, 2.0, 1.5)
        for kind, clipped in (("cabinet", True), ("coffee", False)):
            with self.subTest(kind=kind):
                level = dict(self.level, items=[dict(kind=kind, rect=[2.8, 1.2, 0.6, 0.4])])
                metrics = cinematography.assess(level, eye, 0)
                self.assertEqual(metrics["clipping"] > 0, clipped)

    def test_still_stands_clear_and_frames_the_room(self):
        shot = cinematography.still(self.level)
        x, y, z = shot.eye
        self.assertTrue(0.4 <= x <= 5.6 and 0.4 <= y <= 3.6)
        for item in self.level["items"]:
            if item["kind"] == "rug":
                continue
            a, b, w, d = item["rect"]
            gap = math.hypot(max(a - x, 0, x - a - w), max(b - y, 0, y - b - d))
            self.assertGreaterEqual(gap, 0.45)
        self.assertIn(shot.lens, cinematography.STILL_LENSES)
        self.assertLess(shot.target[2], z)
        yaw = bearing(shot.eye, shot.target)
        metrics = cinematography.assess(self.level, shot.eye, yaw, shot.lens)
        self.assertLess(metrics["blank"], 0.35)
        self.assertGreater(metrics["subjects"], 0)

    def test_rooms_without_space_fall_back_to_the_caller(self):
        level = dict(self.level, rooms=[dict(name="WC", kind="bath", rect=[0, 0, 0.7, 0.7])])
        self.assertIsNone(cinematography.still(level))
        self.assertIsNone(cinematography.still(dict(self.level, rooms=[])))
        self.assertIsNone(cinematography.final_shot(self.level, (3, 2, 0.1), 0, 0, 40))


if __name__ == "__main__":
    unittest.main()
