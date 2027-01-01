"""The dog of the garden: what moves, how far, and how smoothly."""

import unittest

import numpy as np

from planfilm.landscape import pets


def lying(turn=False):
    """Points of a lying animal: a long body on the ground and a head at one end, above it."""
    rng = np.random.default_rng(3)
    body = rng.uniform((-0.25, -0.5, 0.0), (0.25, 0.5, 0.3), (4000, 3))
    neck = rng.uniform((-0.07, 0.3, 0.3), (0.07, 0.42, 0.42), (400, 3))
    skull = rng.uniform((-0.1, 0.28, 0.4), (0.1, 0.5, 0.55), (1000, 3))
    points = np.concatenate((body, neck, skull))
    return points[:, [1, 0, 2]] if turn else points


class Pets(unittest.TestCase):
    def test_only_the_head_turns(self):
        for turn in (False, True):
            points = lying(turn)
            share, _ = pets.head(points)
            self.assertTrue((share[:4000] < 0.01).all())
            self.assertTrue((share[4400:] > 0.95).mean() > 0.9)
            moved = np.linalg.norm(pets.turned(points) - points, axis=1)
            self.assertLess(moved[:4000].max(), 0.002)
            self.assertGreater(moved[4400:].max(), 0.02)
            self.assertTrue(np.allclose(pets.turned(points)[:, 2], points[:, 2]))

    def test_a_breath_lifts_the_back_and_leaves_the_ground(self):
        points = lying()
        full = pets.breathing(points) - points
        self.assertLess(np.abs(full).max(), 0.02)
        self.assertGreater(full[:, 2].max(), 0.004)
        self.assertLess(np.abs(full[points[:, 2] < 0.01]).max(), 0.0002)

    def test_it_moves_calmly_and_comes_back(self):
        before = pets.pose(0.0)
        self.assertEqual(before, (0.0, 0.0))
        turns = []
        for frame in range(1, 24 * 60):
            breath, turn = pets.pose(frame / 24)
            self.assertTrue(0 <= breath <= 1 and -1 <= turn <= 1)
            self.assertLess(abs(breath - before[0]), 0.06)
            self.assertLess(abs(turn - before[1]), 0.15)
            turns.append(turn)
            before = breath, turn
        self.assertGreater(max(turns), 0.95)
        self.assertLess(min(turns), -0.5)
        self.assertGreater(sum(t == 0 for t in turns) / len(turns), 0.3)


if __name__ == "__main__":
    unittest.main()
