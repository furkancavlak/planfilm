import json
import math
import unittest
from copy import deepcopy
from pathlib import Path

from planfilm.agents.contract import validate
from planfilm.building import showcase, staging
from planfilm.camera import opening_camera, showcase_camera, walk
from planfilm.camera.tour import validate_tour
from planfilm.landscape import site_layout
from planfilm.shared import orient

ROOT = Path(__file__).resolve().parents[1]


def _plan(**opening):
    plan = json.loads((ROOT / "examples" / "avlu.json").read_text(encoding="utf-8-sig"))
    if opening:
        plan["opening"] = opening.get("value", opening)
    return plan


def _path(plan):
    entry = validate_tour(plan)
    height = sum(f["height"] for f in plan["floors"])
    return list(showcase_camera.camera_path(plan, entry, height))


def _house(plan):
    turned, _ = orient.canonical(plan)
    entry = validate_tour(turned)
    height = sum(f["height"] for f in turned["floors"])
    site = site_layout.bounds(turned["floors"])
    return (
        opening_camera.House(turned, entry, height),
        lambda frame: showcase_camera._orbit(frame, site, height, entry),
    )


class OpeningKeyTests(unittest.TestCase):
    def test_object_form_is_validated(self):
        plan = _plan()
        for value in (
            {"build": "staged"},
            {"camera": "corner"},
            {"build": "staged", "camera": "auto", "seed": 0},
            {"camera": "overhead", "seed": 2147483647, "note": "ignored"},
            {"build": "classic"},
        ):
            with self.subTest(value=value):
                validate(dict(plan, opening=value))
        for value in (
            {"build": "staged", "camera": "drone"},
            {"camera": "Corner"},
            {"seed": -1},
            {"seed": 1.5},
            {"seed": True},
            {"seed": 2**31},
            {"build": "classic", "camera": "corner"},
            {"build": "classic", "seed": 3},
            {"build": None},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(dict(plan, opening=value))

    def test_short_and_object_forms_agree(self):
        self.assertEqual(
            staging.settings({"opening": "staged"}),
            staging.settings({"opening": {"build": "staged"}}),
        )
        self.assertTrue(staging.enabled({"opening": {"camera": "facade"}}))
        self.assertFalse(staging.enabled({"opening": {"build": "classic"}}))
        self.assertEqual(staging.settings({})["build"], "classic")

    def test_contract_names_every_sequence(self):
        contract = (ROOT / "docs" / "contract.txt").read_text(encoding="utf-8")
        for name in opening_camera.SEQUENCES:
            self.assertIn(name, contract)
        self.assertIn('The string staged is the same as {"build": "staged"}', contract)
        self.assertEqual(set(staging.CAMERAS), {"auto", *opening_camera.SEQUENCES})


class ChoreographyTests(unittest.TestCase):
    def test_classic_path_is_untouched(self):
        legacy = _path(_plan())
        self.assertEqual(legacy, _path(_plan(value="classic")))
        self.assertEqual(len(legacy), showcase.FRAMES)

    def test_same_plan_gives_the_same_opening(self):
        self.assertEqual(_path(_plan(value="staged")), _path(_plan(value="staged")))
        self.assertEqual(
            opening_camera.choice(_plan(value="staged")), opening_camera.choice(_plan(value="staged"))
        )

    def test_every_sequence_differs_and_hands_over_exactly(self):
        legacy = _path(_plan())
        paths = {}
        for name in opening_camera.SEQUENCES:
            path = _path(_plan(camera=name))
            paths[name] = path
            self.assertEqual(len(path), showcase.FRAMES)
            # The plan shot frames the same flat plan from closer with a wider lens,
            # and everything from the hand-over on is the classic film.
            for staged, classic in zip(path[: opening_camera.START], legacy):
                self.assertEqual(staged.eye[:2], classic.eye[:2])
                self.assertEqual((staged.pitch, staged.yaw), (classic.pitch, classic.yaw))
                self.assertAlmostEqual(staged.eye[2] / staged.lens, classic.eye[2] / classic.lens)
            self.assertEqual(path[showcase.GARDEN_END - 1 :], legacy[showcase.GARDEN_END - 1 :])
            self.assertNotEqual(path[100], legacy[100])
        eyes = {name: tuple(round(v, 1) for v in p[90].eye) for name, p in paths.items()}
        self.assertEqual(len(set(eyes.values())), len(opening_camera.SEQUENCES), eyes)

    def test_motion_is_calm(self):
        # Classic crane level: at most 0.30 m, 2.5 degrees of heading, 2 degrees of
        # pitch and a quarter millimetre of focal length per frame.
        for name in opening_camera.SEQUENCES:
            path = _path(_plan(camera=name))
            speeds = []
            for a, b in zip(path, path[1:]):
                speeds.append(math.dist(a.eye, b.eye))
                turn = abs(math.remainder(b.yaw - a.yaw, math.tau))
                self.assertLessEqual(turn, math.radians(2.5), name)
                self.assertLessEqual(abs(b.pitch - a.pitch), math.radians(2.0), name)
                self.assertLessEqual(abs(b.lens - a.lens), 0.25, name)
            self.assertLessEqual(max(speeds), 0.30, name)
            self.assertLess(sum(speeds) / len(speeds), 0.2, name)

    def test_no_stop_and_go(self):
        # Velocity changes smoothly: no frame-to-frame jerk in eye speed.
        for name in opening_camera.SEQUENCES:
            path = _path(_plan(camera=name))[: showcase.GARDEN_END]
            v = [tuple(b - a for a, b in zip(p.eye, q.eye)) for p, q in zip(path, path[1:])]
            for a, b in zip(v[opening_camera.START :], v[opening_camera.START + 1 :]):
                self.assertLess(math.dist(a, b), 0.02, name)

    def test_auto_prefers_the_strong_sequences(self):
        for width in range(12):
            plan = _plan(value="staged")
            plan["floors"][0]["rooms"][0]["rect"][2] += 0.1 * width
            self.assertIn(opening_camera.choice(plan)[0], opening_camera.STRONG)

    def test_camera_stays_clear_of_standing_walls(self):
        for name in opening_camera.SEQUENCES:
            plan = _plan(camera=name)
            house, orbit = _house(plan)
            chosen, track = opening_camera.plan_track(*_args(plan), orbit)
            self.assertEqual(chosen, name)
            self.assertIsNone(opening_camera.collision(house, track, orbit))

    def test_collision_check_sees_walls(self):
        house, _ = _house(_plan(value="staged"))
        self.assertFalse(house.clear(120, (6.0, 0.0, 1.5)))  # inside the rear wall
        self.assertFalse(house.clear(120, (3.0, 3.0, 1.5)))  # inside a room
        self.assertTrue(house.clear(120, (6.0, -4.0, 1.5)))  # outside the rear wall
        self.assertTrue(house.clear(30, (3.0, 3.0, 1.5)))  # before anything stands
        self.assertFalse(house.clear(186, (3.0, 3.0, house.height + 2.0)))  # under a pitched roof

    def test_different_plans_get_different_seeds(self):
        plan = _plan(value="staged")
        other = deepcopy(plan)
        other["floors"][0]["rooms"][0]["rect"][2] += 0.5
        self.assertNotEqual(opening_camera.plan_seed(plan), opening_camera.plan_seed(other))
        names = set()
        for width in range(12):
            other = deepcopy(plan)
            other["floors"][0]["rooms"][0]["rect"][2] += 0.1 * width
            names.add(opening_camera.choice(other)[0])
        self.assertGreater(len(names), 1)

    def test_seed_changes_the_variation(self):
        paths = [_path(_plan(camera="corner", seed=seed)) for seed in range(6)]
        self.assertTrue(all(p[showcase.GARDEN_END - 1] == paths[0][showcase.GARDEN_END - 1] for p in paths))
        self.assertGreater(len({p[120].eye for p in paths}), 1)

    def test_walk_opening_keeps_its_length_and_join(self):
        legacy = list(walk.poses(_plan()))
        staged = list(walk.poses(_plan(value="staged")))
        self.assertEqual(len(legacy), len(staged))
        for frame in range(showcase.GARDEN_END - 1, len(legacy)):
            self.assertEqual(legacy[frame], staged[frame])

    def test_turned_entrance_still_works(self):
        plan = _plan(value="staged")
        house, orbit = _house(plan)
        self.assertGreaterEqual(len(house.facades), 4)
        self.assertGreater(len(house.windows), 0)


def _args(plan):
    turned, _ = orient.canonical(plan)
    entry = validate_tour(turned)
    return turned, entry, sum(f["height"] for f in turned["floors"])


if __name__ == "__main__":
    unittest.main()
