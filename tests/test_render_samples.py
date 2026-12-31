"""Film sampling, the opening's keys and repeatable noise measurements without Blender."""

import io
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import scene_stubs
from planfilm import film_style, lighting
from planfilm.engine import EDIT_QUALITIES
from tools import noise_check


def shot(subject, number=1, room=None, outside=False):
    return SimpleNamespace(subject=subject, room=room, outside=outside, number=number, frames=2, scene0=62, scene1=86)


class Sampling(unittest.TestCase):
    def test_rooms_and_indoor_details(self):
        for setup in (shot("room", room=0), shot("detail", room=3)):
            for size, (width, samples) in EDIT_QUALITIES.items():
                if size == "final":
                    samples = film_style.SAMPLES
                expected = (64 if size == "4k" else 128, 0.012, 16)
                if size in ("360p", "draft"):
                    expected = (16, 0.042, 8)
                self.assertEqual(film_style.sampling(setup, width, samples), expected)

    def test_opening_exterior_and_previews_keep_their_budgets(self):
        for setup in (shot("plan"), shot("build"), shot("exterior", outside=True),
                      shot("detail", room=0, outside=True), shot("detail")):
            self.assertEqual(film_style.sampling(setup, 1280, 28), (28, 0.024, 8))
            self.assertEqual(film_style.sampling(setup, 640, 12), (12, 0.042, 8))
        room = shot("room", room=0)
        self.assertEqual(film_style.sampling(room, 768, 5), (5, 0.042, 5))
        self.assertEqual(film_style.sampling(room, 960, 24), (24, 0.024, 8))


class Placement(unittest.TestCase):
    def setUp(self):
        scene_stubs.isolate(self)
        self.module = scene_stubs.load("editing.blend_setups")
        self.module.FILM = SimpleNamespace(plan={})
        self.base = film_style.base_sampling(28)
        render = SimpleNamespace(resolution_x=1280)
        self.scene = SimpleNamespace(cycles=SimpleNamespace(seed=0), render=render)
        self.keys = [SimpleNamespace(data_path="cycles." + field, mute=False)
                     for field in ("samples", "use_denoising", "film_exposure")]
        self.module.curves = lambda scene: self.keys
        self.placed, self.rendered = [], []
        self.enterContext(patch.object(lighting, "blend", SimpleNamespace(place=self.place), create=True))
        self.module._still = self.still
        self.enterContext(redirect_stdout(io.StringIO()))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def place(self, scene, film, setup, i):
        # A frame change evaluates both keys, even between two frames of the same shot.
        paper = setup.subject == "plan" or (setup.subject == "build" and i == 0)
        if not self.keys[0].mute:
            scene.cycles.samples = 32 if paper else 28
        if not self.keys[1].mute:
            scene.cycles.use_denoising = not paper
        self.assertFalse(self.keys[2].mute)
        self.placed.append((scene.cycles.samples, scene.cycles.seed))

    def still(self, scene, path):
        c = scene.cycles
        self.rendered.append((c.samples, c.use_denoising, c.adaptive_threshold, c.seed))

    def test_meter_then_room_then_outside_and_back_to_the_build_clock(self):
        cuts = [shot("build"), shot("room", 2, room=0), shot("exterior", 3, outside=True)]
        self.module.frames(self.scene, cuts, [4, 6, 1, 2], self.folder / "still.png", self.base, seed=2)
        self.assertEqual(self.placed, [(28, 0), (28, 0), (32, 0), (28, 0)])
        self.assertEqual(self.rendered, [(128, True, 0.012, 2), (28, True, 0.024, 2),
                                         (32, False, 0.024, 2), (28, True, 0.024, 2)])
        self.assertEqual(self.scene.cycles.seed, 0)

    def test_every_frame_of_a_selected_setup_keeps_its_samples(self):
        cuts = [shot("plan"), shot("room", 2, room=0), shot("detail", 3, room=1)]
        self.module.complete_png = lambda path: True
        self.module.render(self.scene, cuts, self.folder, self.base, chosen={2, 3})
        self.assertEqual(self.placed, [(28, 0), (128, 0)] * 2)
        self.assertEqual(self.rendered, [(128, True, 0.012, 0)] * 4)


class Noise(unittest.TestCase):
    def test_rgb_difference_counts_channels_and_the_99th_percentile(self):
        first = Image.new("RGB", (100, 1))
        second = Image.new("RGB", first.size, (0, 3, 4))
        second.putpixel((0, 0), (255, 255, 255))
        rms, p99 = noise_check.difference(first, second)
        self.assertAlmostEqual(rms, math.sqrt((99 * 25 + 3 * 255 ** 2) / 300))
        self.assertEqual(p99, 4)

    def test_commands_differ_only_in_seed_and_output(self):
        def fake(args, folder, log, timeout):
            target = Path(args[args.index("--out") + 1])
            frame = int(args[args.index("--frames") + 1])
            seed = int(args[args.index("--seed") + 1])
            Image.new("RGB", (1, 1), (seed,) * 3).save(target.with_suffix(f".{frame:03}.png"))
            log.write_text(f"PlanFilm: render seconds {seed}.5\n", encoding="utf-8")

        with (
            patch.object(sys, "argv", ["noise_check.py"]),
            patch.object(noise_check.engine, "find_blender", return_value="blender"),
            patch.object(noise_check.engine, "_blender_run", side_effect=fake) as run,
            redirect_stdout(io.StringIO()) as output,
        ):
            noise_check.main()
        a, b = [call.args[0] for call in run.call_args_list]
        self.assertEqual(a[a.index("--frames") + 1], b[b.index("--frames") + 1])
        self.assertIn("RMS 1.00", output.getvalue())
        self.assertIn("1.500 s, 2.500 s", output.getvalue())
