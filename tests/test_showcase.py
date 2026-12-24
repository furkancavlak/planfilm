"""The longer, single-take presentation is opt-in at every entry point."""

import contextlib
import copy
import io
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.__main__ import cli
from planfilm.agents.contract import ROOT, digest, read_plan
from planfilm.building.showcase import (
    ENTRY_END,
    FPS,
    FRAMES,
    PHASES,
    SETTLE_END,
    events,
    placements,
)
from planfilm.engine import render_tour

SOURCE = ROOT / "examples" / "avlu.json"


class ShowcaseTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(SOURCE)

    def test_storyboard_covers_each_frame_once(self):
        self.assertEqual((FPS, FRAMES, len(PHASES)), (24, 600, 8))
        frames = [frame for _, first, last in PHASES for frame in range(first, last + 1)]
        self.assertEqual(frames, list(range(1, FRAMES + 1)))
        self.assertEqual(PHASES[-1], ("living", 481, 600))

    def test_cues_match_scheduled_motion_and_omit_leaf_for_passage(self):
        rows = events(self.plan)
        self.assertEqual(rows, sorted(rows, key=lambda row: row["start"]))
        self.assertEqual([r["name"] for r in rows if r["object"] == "shot"], [t[0] for t in PHASES])
        self.assertEqual(rows[-1], dict(name="hold", start=529, end=600, object="camera"))
        for i, (first, last, _, _) in placements(self.plan).items():
            event = next(r for r in rows if r["object"] == f"item:{i}")
            self.assertEqual((event["start"], event["end"]), (first, last))
        opening = self.plan["floors"][0]["openings"][self.plan["tour"]["entry"]]
        opening["kind"] = "door"
        self.assertTrue(any(r["name"] == "open" and r["end"] == 383 for r in events(self.plan)))
        opening["kind"] = "passage"
        self.assertFalse(any(r["name"] == "open" for r in events(self.plan)))

    def test_full_size_placements_leave_the_plan_unchanged(self):
        original = copy.deepcopy(self.plan)
        moves = placements(self.plan)
        self.assertEqual(self.plan, original)
        self.assertEqual(moves, placements(original))
        items = original["floors"][0]["items"]
        starts = {}
        sweeps = []
        for i, item in enumerate(items):
            if item["kind"] == "rug":
                continue
            x, y, w, d = item["rect"]
            dx = dy = 0
            if i in moves:
                start, end, dx, dy = moves[i]
                self.assertTrue(ENTRY_END < start < end <= SETTLE_END)
                self.assertIn(math.hypot(dx, dy), (0.06, 0.085, 0.12))
                starts.setdefault(item["kind"], []).append(start)
            sweeps.append(
                (i, x + min(dx, 0), y + min(dy, 0), x + w + max(dx, 0), y + d + max(dy, 0))
            )
        for a, b in zip(("sofa", "chair", "coffee"), ("chair", "coffee", "plant")):
            self.assertLess(max(starts[a]), min(starts[b]))
        for i, left, rear, right, front in sweeps:
            if i not in moves:
                continue
            for j, x, y, u, v in sweeps:
                if i != j:
                    self.assertTrue(right <= x or u <= left or front <= y or v <= rear, (i, j))

    def test_reduces_travel_then_leaves_a_boxed_in_sofa_still(self):
        floor = self.plan["floors"][0]
        floor["rooms"] = [{"kind": "living", "rect": [0, 0, 4, 4]}]
        self.plan["tour"]["path"] = [[3, 4, 1.6], [3, 2, 1.6]]
        floor["items"] = [{"kind": "sofa", "rect": [1, 1, 1, 1]}]
        floor["walls"] = [
            [0.9, 0, 0.9, 3, 0.1],
            [0, 2.1, 3, 2.1, 0.1],
            [2.1, 0, 2.1, 3, 0.1],
            [0, 0.85, 3, 0.85, 0.1],
        ]
        self.assertEqual(placements(self.plan)[0][2:], (0, -0.06))
        floor["walls"][-1] = [0, 0.9, 3, 0.9, 0.1]
        self.assertEqual(placements(self.plan), {})

    def test_camera_corridor_can_veto_a_move(self):
        floor = self.plan["floors"][0]
        floor["rooms"] = [{"kind": "living", "rect": [0, 0, 4, 4]}]
        floor["items"] = [{"kind": "chair", "rect": [1, 1, 1, 1]}]
        floor["walls"] = []
        self.plan["tour"]["path"] = [[2.07, 3, 1.6], [2.07, 0, 1.6]]
        self.assertEqual(placements(self.plan), {})

    def test_tour_validates_all_600_frames_before_installing(self):
        def launch(cmd, **kwargs):
            self.assertIn("--showcase", cmd)
            self.assertNotIn("--exterior", cmd)
            Path(cmd[cmd.index("--out") + 1]).write_bytes(b"mp4")
            return SimpleNamespace(returncode=0)

        def verify(path, width, *, frames):
            self.assertEqual((width, frames), (960, 600))
            self.assertEqual(path.read_bytes(), b"mp4")
            self.assertFalse(list(folder.glob("*.mp4")))
            return [960, 540]

        with (
            tempfile.TemporaryDirectory() as td,
            patch("planfilm.engine.subprocess.run", side_effect=launch),
            patch("planfilm.engine.check_motion", side_effect=verify),
        ):
            folder = Path(td)
            result = render_tour(self.plan, folder, blender="fake", showcase=True)
            self.assertEqual(result["revision"], digest(self.plan))
            self.assertEqual(result["events"], events(self.plan))
            self.assertEqual((result["frames"], result["fps"]), (600, 24))
            self.assertTrue(result["file"].startswith("kat-1-showcase-"))
            self.assertEqual((folder / result["file"]).read_bytes(), b"mp4")

    def test_film_keeps_its_blender_scene_next_to_the_mp4(self):
        def launch(cmd, **kwargs):
            Path(cmd[cmd.index("--out") + 1]).write_bytes(b"mp4")
            Path(cmd[cmd.index("--blend") + 1]).write_bytes(b"blend")
            return SimpleNamespace(returncode=0)

        with (
            tempfile.TemporaryDirectory() as td,
            patch("planfilm.engine.subprocess.run", side_effect=launch),
            patch("planfilm.engine.check_motion", return_value=[960, 540]),
        ):
            folder = Path(td)
            result = render_tour(self.plan, folder, blender="fake", showcase=True)
            scene = (folder / result["file"]).with_suffix(".blend")
            self.assertEqual(scene.read_bytes(), b"blend")
            self.assertTrue(result["blend"])

    def test_bad_combination_or_type_never_launches_blender(self):
        with patch("planfilm.engine.subprocess.run") as run:
            for options in ({"showcase": 1}, {"showcase": True, "exterior": True}):
                with self.assertRaises(ValueError):
                    render_tour(self.plan, "unused", blender="fake", **options)
            run.assert_not_called()

    def test_cli_rejects_old_revision_and_conflicting_shots(self):
        argv = ["planfilm", "tour", str(SOURCE), "--out", "unused", "--showcase"]
        with patch("planfilm.__main__.render_tour") as render:
            with (
                patch.object(sys, "argv", argv + ["--revision", "0" * 64]),
                self.assertRaises(ValueError),
            ):
                cli()
            with (
                patch.object(sys, "argv", argv + ["--exterior"]),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as err,
            ):
                cli()
            self.assertEqual(err.exception.code, 2)
            render.assert_not_called()
            with patch.object(sys, "argv", argv + ["--revision", digest(self.plan)]):
                cli()
            render.assert_called_once_with(
                self.plan,
                Path("unused"),
                "draft",
                exterior=False,
                showcase=True,
                explore=False,
                walk=False,
            )
