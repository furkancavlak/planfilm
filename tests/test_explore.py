"""Camera geography, chapter timings and Blender handoff for exploration."""

import copy
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.__main__ import cli
from planfilm.agents.contract import ROOT, digest, read_plan
from planfilm.camera.explore import _clear, events, shots
from planfilm.camera.tour import validate_tour
from planfilm.engine import render_tour
from planfilm.landscape.explore_site import pool_bounds

SOURCE = ROOT / "examples" / "avlu.json"


class ExploreTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(SOURCE)
        self.level = self.plan["floors"][0]

    def test_no_pool_shot_unless_the_plan_asks_for_a_pool(self):
        names = [m.name for m in shots(self.plan)]
        self.assertNotIn("pool", names)
        self.assertEqual(names[:2], ["facade", "entrance"])
        self.plan["site"] = {"pool": False}
        self.assertNotIn("pool", [m.name for m in shots(self.plan)])
        self.plan["site"] = {"pool": True}
        self.assertEqual([m.name for m in shots(self.plan)][:3], ["facade", "pool", "entrance"])

    def test_route_is_a_partition_and_has_motion_in_every_chapter(self):
        self.plan["site"] = {"pool": True}
        original = copy.deepcopy(self.plan)
        moves = shots(self.plan)
        cues = events(self.plan)
        self.assertEqual(moves, shots(self.plan))
        self.assertEqual(self.plan, original)
        self.assertEqual(
            [m.name for m in moves],
            [
                "facade",
                "pool",
                "entrance",
                "living-0",
                "kitchen-0",
                "bedroom-0",
                "rear",
                "east",
                "garden",
            ],
        )
        self.assertEqual(len(set(e["name"] for e in cues)), len(moves))
        self.assertEqual(len(cues), len(moves))
        frame = 1
        for m, e in zip(moves, cues):
            self.assertTrue(e["label"])
            self.assertEqual(
                (e["start"], e["end"], e["object"]), (frame, frame + m.frames - 1, "shot")
            )
            self.assertGreater(math.dist(m.start, m.stop), 0.1)
            for n in range(m.frames):
                eye, aim = m.sample(n / (m.frames - 1))
                self.assertTrue(all(map(math.isfinite, (*eye, *aim))))
                self.assertGreater(math.dist(eye, aim), 0.25)
            frame += m.frames
        self.assertEqual(frame - 1, 612)

    def test_interactive_map_targets_floor_and_room_in_saved_revision(self):
        self.plan["floors"].append(copy.deepcopy(self.level))
        entries = events(self.plan)
        for e in entries:
            if "room" in e:
                r = self.plan["floors"][e["floor"]]["rooms"][e["room"]]
                self.assertTrue(e["label"].endswith(r["name"]))
            else:
                self.assertNotIn("floor", e)
        self.assertEqual({e.get("floor") for e in entries}, {None, 0, 1})
        self.level["items"].append(dict(kind="table", rect=[2, 4, 1, 1]))
        living, dining = [e for e in events(self.plan) if e["label"] in ("Salon", "Yemek alanı")]
        self.assertEqual(living["room"], dining["room"])
        self.assertNotEqual(living["start"], dining["start"])

    def test_pool_tracks_the_built_forecourt_only(self):
        self.plan["site"] = {"pool": True}
        entry = validate_tour(self.plan)
        left, back, right, front = pool_bounds([self.level], entry, True)
        pool = next(m for m in shots(self.plan) if m.name == "pool")
        x, y, z = pool.start
        self.assertTrue(left < x < right and back < y < front and z > 0)
        with patch("planfilm.camera.explore.explore_site.pool_bounds", return_value=None):
            self.assertNotIn("pool", [m.name for m in shots(self.plan)])

    def test_stairs_are_not_reused_on_the_roof_and_upper_rooms_are_elevated(self):
        self.plan["site"] = {"pool": True}
        upstairs = copy.deepcopy(self.level)
        upstairs["rooms"].append(dict(kind="stairs", rect=[13, 0, 3, 5], name="Stairs"))
        upstairs["items"].append(dict(kind="stairs", rect=[14, 0, 1, 4]))
        self.plan["floors"].append(upstairs)
        moves = shots(self.plan)
        self.assertFalse(any(m.name.startswith("stairs") for m in moves))
        names = {m.name: m for m in moves}
        for room in ("bedroom", "living", "kitchen"):
            for key in ("start", "stop", "target"):
                a, b = [getattr(names[f"{room}-{i}"], key) for i in range(2)]
                self.assertEqual(a[:2], b[:2])
                self.assertAlmostEqual(b[2] - a[2], self.level["height"])
        self.assertEqual(sum(m.name == "pool" for m in moves), 1)

    def test_large_plan_preserves_every_level_and_exteriors(self):
        self.plan["floors"] = [self.level] * 12
        moves = shots(self.plan)
        self.assertLessEqual(len(moves), 24)
        self.assertEqual(
            {int(m.name.split("-")[-1]) for m in moves if "-" in m.name}, set(range(12))
        )
        self.assertEqual([m.name for m in moves[-3:]], ["rear", "east", "garden"])

    def test_low_upper_floor_and_split_room(self):
        floor = copy.deepcopy(self.level)
        floor["height"] = 1.6
        floor["rooms"].append(dict(kind="living", name="Salon", rect=[0, 3, 3, 3]))
        self.plan["floors"].append(floor)
        living = [m for m in shots(self.plan) if m.name == "living-1"]
        self.assertEqual(len(living), 1)
        for p in (living[0].start, living[0].stop):
            self.assertLess(p[2], self.level["height"] + 1.6 - 0.21)

    def test_glides_never_cross_walls_or_tall_items(self):
        a, b = (0, 0, 1.4), (3, 2, 1.4)
        level = {"walls": [[2, -1, 2, 3, 0.15]], "items": []}
        self.assertFalse(_clear(level, a, b))
        level["walls"] = []
        for kind in ("cabinet", "plant", "shower", "tv"):
            level["items"] = [dict(kind=kind, rect=[1, 0, 1, 2])]
            self.assertFalse(_clear(level, a, b))
        level["items"] = []
        self.assertTrue(_clear(level, a, b))

    def test_bad_variants_and_missing_upper_room_never_launch(self):
        with patch("planfilm.engine.subprocess.run") as run:
            for params in (
                dict(explore=1),
                dict(explore=True, showcase=True),
                dict(explore=True, exterior=True),
            ):
                with self.assertRaises(ValueError):
                    render_tour(self.plan, "unused", blender="fake", **params)
            self.plan["floors"].append(dict(self.level, rooms=[]))
            for mode in ["explore", "showcase"]:
                with self.assertRaisesRegex(ValueError, "her kata"):
                    render_tour(self.plan, "unused", blender="fake", **{mode: True})
            run.assert_not_called()

    def test_studio_and_blender_import_style_match(self):
        import subprocess

        run = subprocess.run(
            [
                sys.executable,
                "-c",
                # Bytes in, ASCII JSON out: like Blender's read_text(encoding="utf-8-sig"),
                # independent of the console code page (cp1252 on Windows runners).
                "import json,sys; from planfilm.camera import explore; "
                "print(json.dumps(explore.events(json.loads(sys.stdin.buffer.read().decode('utf-8-sig')))))",
            ],
            cwd=ROOT,
            capture_output=True,
            check=True,
            input=SOURCE.read_bytes(),
        )
        import json

        self.assertEqual(json.loads(run.stdout), events(self.plan))

    def test_cli_checks_entire_dynamic_duration_before_publishing(self):
        def launch(cmd, **kw):
            self.assertIn("--explore", cmd)
            self.assertNotIn("--exterior", cmd)
            self.assertNotIn("--showcase", cmd)
            Path(cmd[cmd.index("--out") + 1]).write_bytes(b"test")
            return SimpleNamespace(returncode=0)

        with (
            tempfile.TemporaryDirectory() as td,
            patch("planfilm.engine.find_blender", return_value="fake"),
            patch("planfilm.engine.subprocess.run", side_effect=launch),
            patch("planfilm.engine.check_motion", return_value=[960, 540]) as check,
            patch.object(sys, "argv", ["planfilm", "tour", str(SOURCE), "--out", td, "--explore"]),
        ):
            result = cli()
            self.assertEqual(result["revision"], digest(self.plan))
            self.assertEqual(result["events"], events(self.plan))
            self.assertEqual(result["frames"], events(self.plan)[-1]["end"])
            self.assertEqual(result["fps"], 24)
            self.assertEqual(check.call_args.kwargs, {"frames": result["frames"]})
            self.assertTrue(result["file"].startswith("kat-1-explore-"))
            self.assertEqual((Path(td) / result["file"]).read_bytes(), b"test")
