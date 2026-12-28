import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from planfilm import film_style
from planfilm.agents.contract import read_plan
from planfilm.camera import edit
from tools import benchmark_render as bench

LOG = """Blender 4.5.14 LTS
PlanFilm: OPTIX
PlanFilm: meter meter.png 1.5
PlanFilm: meter meter.png 0.5
PlanFilm: render seconds 2.5
PlanFilm: meter base.exr 0.5
PlanFilm: meter full.exr 0.75
PlanFilm: meter meter.png 0.25
PlanFilm: render seconds 9.0
"""


class RenderBenchmark(unittest.TestCase):
    def test_one_process_two_raw_frames_and_separate_colour_pass(self):
        hashes = {}

        def blender(cmd, folder, log, timeout):
            def arg(key):
                return cmd[cmd.index(key) + 1]

            self.assertIn("--edit", cmd)
            scripts = [Path(cmd[i + 1]).name for i, arg in enumerate(cmd) if arg == "--python"]
            self.assertEqual(scripts, ["benchmark_meter.py", "blend_tour.py"])
            self.assertEqual(arg("--seed"), "1")
            self.assertEqual((arg("--width"), arg("--samples")), ("1280", str(film_style.SAMPLES)))
            cuts = edit.from_json(json.loads(Path(arg("--cuts")).read_text(encoding="utf-8")))
            for n in map(int, arg("--frames").split(",")):
                shot, index = edit.locate(cuts, n)
                self.assertEqual(index, shot.frames // 2)
                image = Image.new("RGB", (1280, 720), (shot.number, 90, 100))
                image.putpixel((0, 0), (10, 20, 30))
                image.save(Path(arg("--out")).with_suffix(f".{n:03}.png"))
                hashes[shot.subject] = hashlib.sha256(image.tobytes()).hexdigest()
            log.write_text(LOG, encoding="utf-8")

        plan = film_style.apply(read_plan(bench.ROOT / "examples/avlu.json"))
        runner = patch.object(bench.engine, "_blender_run", side_effect=blender)
        with tempfile.TemporaryDirectory() as tmp, runner as run:
            folder = Path(tmp) / "trial"
            result = bench.render_once(Path("blender"), plan, folder)
            run.assert_called_once()
            self.assertEqual(result["render/exterior"], (2.5, hashes["exterior"]))
            self.assertEqual(result["render/room"], (9, hashes["room"]))
            self.assertEqual(result["meter/exterior"][0], 2.0)
            self.assertEqual(result["meter/room"][0], 1.5)
            with patch.dict(os.environ, PLANFILM_DENOISE="CPU"):
                actual = bench.conditions(folder)
            self.assertEqual(actual["denoise"], "CPU")
            self.assertEqual(actual["backend"], "OPTIX")
            self.assertEqual(actual["sampling"]["room"], [128, 0.012, 16])
            self.assertEqual(actual["sampling"]["exterior"], [28, 0.024, 8])
            with patch.dict(os.environ, PLANFILM_DENOISE=""):
                self.assertEqual(bench.conditions(folder)["denoise"], "GPU")
            self.assertNotEqual(result["render/process"][1], result["grading"][1])
            self.assertEqual(len(list(folder.glob("*.png"))), 4)
            with self.assertRaises(FileExistsError):
                bench.render_once(Path("blender"), plan, folder)
            run.assert_called_once()

    def test_meter_digest_tracks_panel_pass_but_not_render_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "blender.log"
            log.write_text(LOG, encoding="utf-8")
            _, (seconds, (_, digest)) = bench._times(log)
            log.write_text(LOG.replace("0.75", "1.75"), encoding="utf-8")
            self.assertEqual(bench._times(log)[1], (seconds, (2.5, digest)))
            log.write_text(LOG.replace("PlanFilm: meter full.exr 0.75\n", ""), encoding="utf-8")
            _, (_, (total, no_panel)) = bench._times(log)
            self.assertEqual(total, 0.75)
            self.assertNotEqual(no_panel, digest)

    def test_incomplete_or_invalid_times_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "blender.log"
            for text in (
                "", LOG + LOG, LOG.replace("PlanFilm: meter base.exr 0.5\n", ""),
                LOG.replace("0.75", "NaN"), LOG.replace("2.5", "bad"), LOG.replace("9.0", "0"),
                LOG.replace("PlanFilm: render seconds 9.0\n", ""),
            ):
                log.write_text(text, encoding="utf-8")
                with self.subTest(text=text), self.assertRaises(ValueError):
                    bench._times(log)

    def test_incorrect_size_or_blank_pixels_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frame.png"
            Image.new("RGB", (64, 36)).save(path)
            with self.assertRaisesRegex(ValueError, "size"):
                bench._digest(path, 1280)
            with self.assertRaisesRegex(ValueError, "Blank"):
                bench._digest(path, 64)
