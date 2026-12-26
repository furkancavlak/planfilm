"""The walking draft sample is the best composed real frame, not the deepest corridor."""

import unittest
from unittest.mock import patch

from planfilm.agents import drafts
from planfilm.camera import cinematography, walk
from planfilm.camera.walk import JOIN, Pose

# A living room with a partition stub on the right, like a hall wall seen from a doorway.
LEVEL = dict(
    name="Zemin",
    height=3.0,
    walls=[
        [0, 5, 6, 5, 0.2],
        [6, 5, 6, 0, 0.2],
        [6, 0, 0, 0, 0.2],
        [0, 0, 0, 5, 0.2],
        [4.4, 2.6, 6, 2.6, 0.1],
    ],
    rooms=[dict(name="Salon", kind="living", rect=[0, 0, 6, 5])],
    openings=[dict(kind="window", wall=2, offset=1.5, width=1.4)],
    items=[
        dict(kind="sofa", rotation=0, rect=[1.5, 0.4, 2.0, 0.9]),
        dict(kind="rug", rotation=0, rect=[1.4, 1.4, 2.2, 1.6]),
        dict(kind="coffee", rotation=0, rect=[2.1, 1.6, 0.8, 0.5]),
        dict(kind="tv", rotation=180, rect=[2.0, 4.5, 1.2, 0.35]),
        dict(kind="plant", rotation=0, rect=[3.4, 4.45, 0.4, 0.4]),
    ],
)
PLAN = dict(version=1, name="Kompozisyon", floors=[LEVEL])

# Sofa behind a near wall on the right, the sofa from the front, a lone screen.
SLIVER = Pose((4.6, 3.1, 1.5), -45.0, -5.0, 22, 3.0, 1.1, 0.0)
SOFA = Pose((2.9, 3.6, 1.5), 0.0, -5.0, 22, 3.0, 1.1, 0.0)
SCREEN = Pose((2.6, 2.7, 1.5), 180.0, -5.0, 22, 2.0, 1.1, 0.0)
END = JOIN + 36


def track(*legs):
    """Opening frames, then each pose held for an equal share of the walk."""
    poses = [SLIVER] * JOIN
    share = (END - JOIN) // len(legs)
    for pose in legs:
        poses += [pose] * share
    return poses


def choose(poses, plan=PLAN):
    with patch.object(walk, "poses", side_effect=lambda _plan: iter(poses)):
        return drafts._interior_frame(plan, len(poses))


class DraftCompositionTests(unittest.TestCase):
    def test_front_of_the_sofa_beats_a_wall_sliver_and_a_lone_screen(self):
        poses = track(SLIVER, SOFA, SCREEN)
        frame = choose(poses)
        self.assertIs(poses[frame - 1], SOFA)
        self.assertTrue(JOIN < frame <= END)

    def test_order_of_the_walk_does_not_change_the_choice(self):
        for legs in ((SCREEN, SLIVER, SOFA), (SOFA, SCREEN, SLIVER), (SCREEN, SOFA, SLIVER)):
            with self.subTest(legs=legs):
                poses = track(*legs)
                self.assertIs(poses[choose(poses) - 1], SOFA)

    def test_near_wall_at_the_frame_edge_is_a_sliver(self):
        self.assertGreater(drafts._sliver(LEVEL, SLIVER.eye, SLIVER.yaw, SLIVER.lens), 0.8)
        self.assertLess(drafts._sliver(LEVEL, SOFA.eye, SOFA.yaw, SOFA.lens), 0.05)

    def test_lone_screen_and_seat_facing(self):
        sofa = drafts._composition(LEVEL, SOFA.eye, SOFA.yaw, SOFA.lens)
        screen = drafts._composition(LEVEL, SCREEN.eye, SCREEN.yaw, SCREEN.lens)
        self.assertGreater(sofa, screen + 1.0)
        self.assertTrue(drafts._lonely_screen(LEVEL, LEVEL["rooms"][0], SCREEN.eye, 180, 22))
        self.assertFalse(drafts._lonely_screen(LEVEL, LEVEL["rooms"][0], SOFA.eye, 0, 22))
        index = cinematography.lead_item(LEVEL, LEVEL["rooms"][0])
        self.assertEqual(LEVEL["items"][index]["kind"], "sofa")
        self.assertGreater(drafts._toward(LEVEL, index, SOFA.eye), 0.9)

    def test_eye_against_a_wall_is_penalised(self):
        self.assertEqual(drafts._hug(LEVEL, 3.0, 2.5), 0.0)
        self.assertGreater(drafts._hug(LEVEL, 0.12, 2.5), 0.5)

    def test_choice_is_a_real_frame_and_repeatable(self):
        poses = track(SLIVER, SOFA, SCREEN)
        first = choose(poses)
        self.assertEqual(first, choose(poses))
        self.assertIsInstance(first, int)
        self.assertTrue(1 <= first <= len(poses))

    def test_without_plan_or_usable_poses_keeps_the_middle_sample(self):
        middle = round(JOIN + 0.55 * (END - JOIN))
        self.assertEqual(drafts._interior_frame(None, END), middle)
        self.assertEqual(drafts._interior_frame(dict(floors=[]), END), middle)
        high = Pose((2.9, 3.6, 40.0), 0.0, -5.0, 22, 3.0, 1.1, 0.0)
        self.assertEqual(choose([high] * END), middle)

    def test_search_stays_bounded(self):
        poses = track(SLIVER, SOFA, SCREEN)
        with patch.object(cinematography, "assess", wraps=cinematography.assess) as spy:
            choose(poses)
        # At most two rooms per candidate, then two edge checks while still competitive.
        self.assertLessEqual(spy.call_count, 4 * 38)

    def test_samples_keep_three_walk_frames(self):
        poses = track(SLIVER, SOFA, SCREEN)
        with patch.object(walk, "poses", side_effect=lambda _plan: iter(poses)):
            frames = drafts.samples(dict(kind="walk", frames=END), PLAN)
        self.assertEqual(frames[:2], [155, 362])
        self.assertIs(poses[frames[2] - 1], SOFA)


if __name__ == "__main__":
    unittest.main()
