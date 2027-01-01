"""The film's trees keep the size the garden and the cameras count on."""

import math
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

    def test_distances_match_the_xyz_sum_and_keep_the_first_tie(self):
        nodes = self.tree.nodes[:71]
        tips = self.tree.nodes[-37:]
        expected = np.array([np.sum((nodes - tip) ** 2, 1) for tip in tips])
        np.testing.assert_array_equal(tree_form._squared(tips, nodes), expected)
        # Each spray uses its node's nearest lobe, even on the boundary.
        tree = tree_form.Tree(
            np.array([[0., 0., 0.], [0., 0., 0.5], [0., 0., 1.], [1., 0., 1.]]),
            np.array([-1, 0, 1, 1]), np.array([1., 0.1, 0.005, 0.005]),
            np.array([[-1., 0., 1.], [1., 0., 1.]]),
        )
        points, _, puff = tree_form.leaves(tree, 8, twigs=3, each=2, fine=True)
        bases = points[::6]
        centres = tree.lobes[[0] * 6 + [1] * 6]
        expected = tree_form._unit(tree_form._unit(bases - centres) + 0.8 * tree_form._unit(bases - [0, 0, 0.4]))
        np.testing.assert_array_equal(puff, np.repeat(expected, 6, 0))

    def test_bent_branch_keeps_ring_order_and_winding(self):
        line = self.tree.nodes[:7]
        radii = self.tree.radius[:7]
        points, faces = [], []
        tree_form._tube(line, radii, 5, points, faces)
        ways = tree_form._unit(np.gradient(line, axis=0))
        side = tree_form._unit(np.cross(ways[0], (0.31, 0.93, 0.17)))
        expected = []
        for at, way, radius in zip(line, ways, radii):
            side = tree_form._unit(side - way * side.dot(way))
            other = np.cross(way, side)
            for angle in np.arange(5) * math.tau / 5:
                expected.append(at + radius * (np.cos(angle) * side + np.sin(angle) * other))
        np.testing.assert_array_equal(points, expected)
        self.assertEqual(faces[4], (4, 0, 5, 9))
        self.assertEqual(faces[-1], (29, 25, 30, 34))

    def test_conifers_keep_their_width_and_stand_on_the_ground(self):
        for shape in ("cypress", "spruce"):
            wood, quads, points, faces, puff = getattr(tree_form, shape)(5)
            reach = environments.CROWNS[shape][0] * 10
            self.assertLess(np.quantile(np.hypot(points[:, 0], points[:, 1]), 0.99), reach + 0.1, shape)
            self.assertGreater(points[:, 2].min(), -0.25, shape)
            self.assertLess(max(map(max, quads)), len(wood))
            self.assertEqual(int(faces.max()), len(points) - 1)

    def test_olive_scaffold_and_opposite_blades_in_metres(self):
        tree = tree_form.grow(11, tree_form.OLIVE)
        fork = np.flatnonzero(np.bincount(tree.parent[1:]) > 1)[0]
        self.assertTrue(1 <= tree.nodes[fork, 2] <= 1.3)
        self.assertTrue(3 <= (tree.parent == fork).sum() <= 5)
        self.assertTrue(0.35 <= 2 * tree.radius[0] <= 0.5)
        self.assertGreater(tree.radius[0], tree.radius[fork // 2])
        points, _, normals = tree_form.leaves(tree, 11, tree_form.OLIVE)
        base, left, tip, right = points.reshape(-1, 4, 3).transpose(1, 0, 2)
        np.testing.assert_array_equal(base[::2], base[1::2])
        stem = np.repeat(tree.sprays[:, 1] - tree.sprays[:, 0], 16, axis=0)
        across = np.cross(stem, tip - base)
        self.assertTrue(np.all((across[::2] * across[1::2]).sum(1) < 0))
        for vector, low, high in ((tip - base, 0.05, 0.07), (left - right, 0.01, 0.014)):
            sizes = np.linalg.norm(vector, axis=1)
            self.assertTrue(np.all((sizes >= low) & (sizes <= high)))
        # The upper surface carries the green, the back face the silver.
        facing = np.cross(left - right, tip - base)
        self.assertTrue(np.all((facing * normals[::4]).sum(1) > 0))
        self.assertGreater(np.ptp(points[:, 0]), np.ptp(points[:, 2]))

    def test_accents_fit_their_reserved_crowns(self):
        for shape, seed, height in (("olive", 11, 4.8), ("cypress", 22, 6.9),
                                    ("spruce", 11, 6.2), ("broadleaf", 11, 5)):
            wood, bark, green, blades, normals = tree_form.accent(shape, seed, height)
            self.assertLess(len(wood) + len(green), 1000000)
            self.assertEqual(green.shape, normals.shape)
            self.assertEqual(np.max(bark), len(wood) - 1)
            self.assertEqual(blades.max(), len(green) - 1)
            for p in (wood, green):
                self.assertLessEqual(np.hypot(*p[:, :2].T).max(), environments.CROWNS[shape][0] * height + 1e-8)
            self.assertTrue(height - 0.4 < green[:, 2].max() <= height + 1e-8)
            if shape == "cypress":
                self.assertAlmostEqual(np.ptp(green[:, 0]), 1.1, delta=0.1)
                self.assertLess(np.ptp(green[green[:, 2] > height * 0.95, 0]), 0.5)


if __name__ == "__main__":
    unittest.main()
