"""The film's trees keep the size the garden and the cameras count on."""

import unittest

import numpy as np

from planfilm.landscape import environments, tree_form
from planfilm.landscape.tree_form import Habit


class TreeForm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.habit = Habit()
        cls.tree = tree_form.grow(82, cls.habit)

    def test_wood_grows_from_one_root_and_thins_outwards(self):
        tree = self.tree
        self.assertEqual(int((tree.parent < 0).sum()), 1)
        self.assertTrue(np.allclose(tree.nodes[0], 0, atol=0.05))
        self.assertTrue((tree.parent[1:] < np.arange(1, len(tree.parent))).all())
        self.assertGreater(tree.radius[0], 0.12)
        limbs = tree.nodes[tree.parent[1:], 2] > 1.0  # above the root flare
        self.assertTrue((tree.radius[1:] <= tree.radius[tree.parent[1:]] + 1e-9)[limbs].all())

    def test_leaves_stay_in_the_crown_the_cameras_know(self):
        reach, low = environments.CROWNS["broadleaf"]
        for seed, habit in ((82, self.habit), (317, Habit(fork=3.0, radius=4.1))):
            points, faces, puff = tree_form.leaves(tree_form.grow(seed, habit), seed, habit)
            self.assertLess(np.quantile(np.hypot(points[:, 0], points[:, 1]), 0.99), reach * 10 + 0.35)
            self.assertLess(points[:, 2].max(), 10.8)
            self.assertGreater(np.quantile(points[:, 2], 0.02), low * 10 - 1.6)
            self.assertEqual(int(faces.max()), len(points) - 1)
            self.assertEqual(puff.shape, points.shape)

    def test_the_same_seed_gives_the_same_tree(self):
        again = tree_form.grow(82, self.habit)
        self.assertTrue(np.array_equal(self.tree.nodes, again.nodes))
        self.assertFalse(np.array_equal(self.tree.nodes[:50], tree_form.grow(83, self.habit).nodes[:50]))

    def test_conifers_keep_their_width_and_stand_on_the_ground(self):
        for shape in ("cypress", "spruce"):
            wood, quads, points, faces, puff = getattr(tree_form, shape)(5)
            reach = environments.CROWNS[shape][0] * 10
            self.assertLess(np.quantile(np.hypot(points[:, 0], points[:, 1]), 0.99), reach + 0.1, shape)
            self.assertGreater(points[:, 2].min(), -0.25, shape)
            self.assertLess(max(map(max, quads)), len(wood))
            self.assertEqual(int(faces.max()), len(points) - 1)


if __name__ == "__main__":
    unittest.main()
