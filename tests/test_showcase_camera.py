"""The long shot must stay on the authorised route all the way to the final hold."""

import json
import math
import unittest
from pathlib import Path

from planfilm.building import showcase as timing
from planfilm.camera.showcase_camera import camera_path
from planfilm.camera.tour import validate_tour
from planfilm.landscape.site_layout import bounds, planting


def sample(plan):
    entry = validate_tour(plan)
    height = sum(level["height"] for level in plan["floors"])
    return dict(enumerate(camera_path(plan, entry, height), 1))


class ShowcaseCameraTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
        self.plan = json.loads(source.read_text(encoding="utf-8-sig"))
        self.path = self.plan["tour"]["path"]
        self.shots = sample(self.plan)

    def test_timing_optics_and_final_hold(self):
        shots = self.shots
        self.assertEqual(len(shots), 600)
        self.assertEqual(len({shots[i].eye[:2] for i in range(1, 49)}), 1)
        self.assertTrue(all(shots[i].eye[2] > shots[i + 1].eye[2] for i in range(1, 48)))
        self.assertEqual((shots[1].pitch, shots[1].lens), (0, 36))
        self.assertEqual(shots[timing.ROOF_END].lens, 30)
        self.assertEqual({shots[i].lens for i in range(385, 601)}, {23})
        self.assertEqual(len({shots[i] for i in range(529, 601)}), 1)
        for shot in shots.values():
            self.assertGreater(shot.focus, 0)
            self.assertGreater(shot.aperture, 0)
        last = shots[600]
        self.assertEqual(last.eye, tuple(self.path[-1]))
        target = self.plan["tour"]["target"]
        self.assertAlmostEqual(last.focus, math.dist(last.eye, target))
        horizontal = math.sin(last.pitch)
        forward = (
            -horizontal * math.sin(last.yaw),
            -horizontal * math.cos(last.yaw),
            -math.cos(last.pitch),
        )
        aim = [a + last.focus * d for a, d in zip(last.eye, forward)]
        self.assertLess(math.dist(aim, target), 1e-8)

    def test_join_and_doorway(self):
        shots = self.shots
        self.assertEqual(shots[385].eye, tuple(self.path[0]))
        before, start, after = (shots[i].eye for i in (384, 385, 386))
        self.assertLess(abs(math.dist(before, start) / math.dist(start, after) - 1), 0.03)
        for pos in (before, after):
            self.assertAlmostEqual(pos[0], start[0])
            # The crane is still descending a fraction of a millimetre on frame 384.
            self.assertLess(abs(pos[2] - start[2]), 0.001)
        x, y, width, height = validate_tour(self.plan)
        self.assertGreater(shots[383].eye[1], y + 0.30)
        self.assertLess(shots[432].eye[1], y)
        for i in range(385, 433):
            u, v, z = shots[i].eye
            if abs(v - y) < 0.18:
                self.assertLess(abs(u - x), width / 2 - 0.1)
                self.assertLess(z, height - 0.1)

    def test_no_corner_cutting_and_ten_centimetre_finish(self):
        segments = list(zip(self.path, self.path[1:]))
        for i in range(385, 601):
            p = self.shots[i].eye
            error = min(math.dist(a, p) + math.dist(p, b) - math.dist(a, b) for a, b in segments)
            self.assertLess(error, 1e-8, i)
        distances = [math.dist(self.shots[i].eye, self.path[-1]) for i in range(480, 529)]
        self.assertAlmostEqual(distances[0], 0.1)
        self.assertEqual(distances[-1], 0)
        self.assertTrue(all(a > b for a, b in zip(distances, distances[1:])))

    def test_short_last_leg_and_repeated_waypoint(self):
        self.path.insert(2, self.path[1][:])
        end = self.path[-1]
        self.path.insert(-1, [end[0] + 0.03, *end[1:]])
        shots = sample(self.plan)
        self.assertAlmostEqual(math.dist(shots[480].eye, end), 0.03)
        self.assertEqual(shots[528].eye, tuple(end))
        self.assertTrue(all(shots[i].eye[0] >= end[0] for i in range(480, 601)))

    def test_crane_clears_roof_and_tree_crowns(self):
        levels = self.plan["floors"]
        levels.append({"height": 3.1, "rooms": levels[0]["rooms"]})
        shots = sample(self.plan)
        site = bounds(levels)
        height = sum(level["height"] for level in levels)
        trees = planting(site)
        for i in range(1, 385):
            x, y, z = shots[i].eye
            self.assertTrue(z > height + 0.5 or y > site[3] + 0.5, i)
            if i > timing.ROOF_END:
                clearance = min(math.hypot(x - a, y - b) - 0.42 * w for a, b, _, w, *_ in trees)
                self.assertGreater(clearance, 0.4, i)
