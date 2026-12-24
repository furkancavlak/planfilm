"""The continuous walk keeps the original opening and one frame clock through delivery."""

import contextlib
import copy
import io
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm.__main__ import cli
from planfilm.agents.contract import ROOT, digest, read_plan
from planfilm.camera import showcase_camera, walk
from planfilm.camera.tour import validate_tour
from planfilm.engine import render_tour

SOURCE = ROOT / "examples" / "avlu.json"


def walking_plan():
    """A short two-stop walk for testing timing and malformed routes."""
    plan = read_plan(SOURCE)
    plan["tour"]["walk"] = [
        dict(
            frames=72,
            eye=plan["tour"]["path"][-1].copy(),
            yaw=-58,
            pitch=-4,
            label="Salon",
            floor=0,
            room=1,
        ),
        dict(frames=60, eye=[6.4, 5.8, 1.46], yaw=-65, pitch=-7),
    ]
    return plan


class AvluWalkTests(unittest.TestCase):
    def test_example_map_seeks_directly_inside_each_labelled_room(self):
        plan = read_plan(SOURCE)
        walk.validate_walk(plan)
        poses = list(walk.poses(plan))
        shots = walk.events(plan)
        self.assertEqual(len(poses), 50 * 24)
        self.assertEqual(shots[-1]["end"], len(poses))
        pins = [(i, s) for i, s in enumerate(shots, 1) if "room" in s]
        self.assertEqual(
            [(i, s["label"], s["start"]) for i, s in pins],
            [(7, "Salon", 685), (8, "Açık mutfak", 853), (9, "Yatak odası", 1089)],
        )
        for _, shot in pins:
            with self.subTest(room=shot["label"]):
                room = plan["floors"][shot["floor"]]["rooms"][shot["room"]]
                self.assertEqual(room["name"], shot["label"])
                x, y, width, depth = room["rect"]
                # The chapter starts once the camera is in the room or its doorway.
                eye = poses[shot["start"] - 1].eye
                g = 0.12
                self.assertTrue(x - g < eye[0] < x + width + g and y - g < eye[1] < y + depth + g, eye)


class WalkTests(unittest.TestCase):
    def setUp(self):
        self.plan = walking_plan()
        self.route = self.plan["tour"]["walk"]

    def test_opening_matches_showcase_then_reaches_the_same_endpoint(self):
        original = copy.deepcopy(self.plan)
        poses = list(walk.poses(self.plan))
        self.assertEqual(len(poses), walk.JOIN + 72 + 60)
        entry = validate_tour(self.plan)
        height = sum(f["height"] for f in self.plan["floors"])
        reference = list(showcase_camera.camera_path(self.plan, entry, height))
        for frame in range(1, 289):
            shot, p = reference[frame - 1], poses[frame - 1]
            self.assertEqual(p.eye, shot.eye, frame)
            self.assertAlmostEqual(p.yaw, -math.degrees(shot.yaw), msg=frame)
            self.assertAlmostEqual(p.pitch, math.degrees(shot.pitch) - 90, msg=frame)
            self.assertEqual((p.lens, p.focus), (shot.lens, shot.focus), frame)
        self.assertEqual((poses[287].exposure, poses[287].west), (0.255, 7.35))
        for frame, source in walk.ARRIVAL:
            self.assertEqual(poses[frame - 1].eye, reference[source - 1].eye, frame)
        self.assertEqual(poses[walk.JOIN - 1].eye, tuple(self.plan["tour"]["path"][-1]))
        self.assertEqual(self.plan, original)

    def test_turn_in_place_at_join_then_walk_to_the_second_stop(self):
        poses = list(walk.poses(self.plan))
        hold = poses[walk.JOIN - 1 : walk.JOIN + 72]
        self.assertTrue(all(math.dist(p.eye, hold[0].eye) < 1e-9 for p in hold))
        self.assertAlmostEqual(hold[-1].yaw, -58)
        self.assertAlmostEqual(hold[-1].pitch, -4)
        self.assertLess(max(abs(a.yaw - b.yaw) for a, b in zip(hold, hold[1:])), 1)
        tail = poses[walk.JOIN + 72 :]
        self.assertLess(math.dist(tail[-1].eye, self.route[1]["eye"]), 0.001)
        self.assertEqual((tail[-1].yaw, tail[-1].pitch), (-65, -7))
        self.assertTrue(all(b.eye[1] <= a.eye[1] for a, b in zip(tail, tail[1:])))
        self.assertEqual(poses, list(walk.poses(self.plan)))

    def test_yaw_wrap_takes_the_short_arc_and_preserves_lens_and_lights(self):
        self.route[0].update(yaw=-179)
        self.route[1].update(yaw=179, lens=28, focus=2.5, exposure=0.9, sun=1.75)
        poses = list(walk.poses(self.plan))
        yaw = [p.yaw for p in poses[walk.JOIN + 71 :]]
        self.assertAlmostEqual(sum(abs(b - a) for a, b in zip(yaw, yaw[1:])), 2)
        self.assertEqual(poses[-1][3:], (28, 2.5, 0.9, 1.75))

    def test_events_cover_each_frame_once_and_fold_unlabelled_stops_into_their_chapter(self):
        self.route.append(dict(self.route[1], frames=24, label="Son bakış", pitch=-3))
        events = walk.events(self.plan)
        self.assertEqual([e["start"] for e in events[:6]], [1, 49, 145, 193, 289, 468])
        self.assertEqual(events[5]["end"], walk.JOIN)
        salon, last = events[6:]
        self.assertEqual((salon["label"], salon["floor"], salon["room"]), ("Salon", 0, 1))
        self.assertEqual((salon["start"], salon["end"]), (walk.JOIN + 1, walk.JOIN + 132))
        self.assertEqual((last["label"], last["end"]), ("Son bakış", walk.JOIN + 156))
        self.assertNotIn("floor", last)
        self.assertNotIn("room", last)
        self.assertTrue(all(e["object"] == "shot" for e in events))
        self.assertEqual(len({e["name"] for e in events}), len(events))
        frames = [f for e in events for f in range(e["start"], e["end"] + 1)]
        self.assertEqual(frames, list(range(1, len(list(walk.poses(self.plan))) + 1)))

    def test_invalid_controls_rejected_by_both_events_and_camera(self):
        first, second = self.route
        for changes in (
            dict(frames=True),
            dict(frames=3),
            dict(frames=481),
            dict(eye=[6, 7]),
            dict(eye=[6, 7, math.nan]),
            dict(eye=[6, 7, True]),
            dict(yaw=math.inf),
            dict(pitch=66),
            dict(focus=0),
            dict(lens=13),
            dict(exposure=0),
            dict(sun=-1),
            dict(label="  "),
            dict(label="A\nB"),
            dict(floor=True),
            dict(room=999),
            dict(eye=[6.35, 6.76, 1.5]),
        ):
            with self.subTest(changes=changes):
                self.plan["tour"]["walk"] = [dict(first, **changes), second]
                with self.assertRaises(ValueError):
                    walk.events(self.plan)
                with self.assertRaises(ValueError):
                    next(walk.poses(self.plan))

    def test_invalid_routes_never_launch_blender(self):
        first, second = self.route
        invalid = (
            None,
            [],
            [first],
            [first, None],
            [first, dict(second, room=1, floor=0)],
            [dict(first, frames=480)] * 13,
            [dict(first, frames=4)] * 201,
        )
        with patch("planfilm.engine.subprocess.run") as run:
            for route in invalid:
                with self.subTest(count=len(route) if route else 0):
                    self.plan["tour"]["walk"] = route
                    with self.assertRaises(ValueError):
                        render_tour(self.plan, "unused", walk=True, blender="fake")
            run.assert_not_called()

    def test_engine_checks_the_dynamic_frame_count_and_publishes_the_chapters(self):
        with (
            patch.object(Path, "mkdir"),
            patch.object(Path, "open"),
            patch("planfilm.engine.tempfile.TemporaryDirectory") as temp,
            patch("planfilm.engine.write"),
            patch("planfilm.engine.subprocess.run") as run,
            patch("planfilm.engine.check_motion", return_value=[960, 540]) as verify,
            patch("planfilm.engine.os.replace") as install,
        ):
            temp.return_value.__enter__.return_value = "work"
            run.return_value.returncode = 0
            result = render_tour(self.plan, "unused", walk=True, blender="fake")
        cmd = run.call_args.args[0]
        self.assertIn("--walk", cmd[cmd.index("--") + 1 :])
        self.assertTrue({"--explore", "--showcase", "--exterior"}.isdisjoint(cmd))
        self.assertTrue(result["file"].startswith("kat-1-walk-"))
        source, target = install.call_args.args
        self.assertEqual(target.name, result["file"])
        verify.assert_called_once_with(source, 960, frames=walk.JOIN + 132)
        self.assertEqual((result["frames"], result["fps"]), (walk.JOIN + 132, 24))
        self.assertEqual(result["events"], walk.events(self.plan))
        self.assertEqual(result["revision"], digest(self.plan))

    def test_cli_forwards_walk_and_rejects_conflicting_modes(self):
        argv = ["planfilm", "tour", str(SOURCE), "--out", "unused", "--walk"]
        with (
            patch("planfilm.__main__.read_plan", return_value=self.plan),
            patch("planfilm.__main__.render_tour") as render,
            patch.object(sys, "argv", argv),
        ):
            cli()
            render.assert_called_once_with(
                self.plan,
                Path("unused"),
                "draft",
                exterior=False,
                showcase=False,
                explore=False,
                walk=True,
            )
            for option in ("--exterior", "--showcase", "--explore"):
                with (
                    self.subTest(option=option),
                    patch.object(sys, "argv", [*argv, option]),
                    contextlib.redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    cli()
                self.assertEqual(error.exception.code, 2)
            self.assertEqual(render.call_count, 1)
