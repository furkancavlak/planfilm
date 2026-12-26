import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from planfilm.reader.vision import analyze


class TraceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "örnek plan.png"

    def draw_plan(self, layers=1, transparent=False):
        image = Image.new("RGBA", (640, 400 * layers), (255, 255, 255, 0 if transparent else 255))
        draw = ImageDraw.Draw(image)
        for n in range(layers):
            y = 400 * n + 50
            draw.rectangle((65, y - 5, 575, y + 305), outline="black", width=11)
            draw.line((270, y, 270, y + 300), fill="black", width=9)
            draw.line((270, y + 150, 570, y + 150), fill="black", width=9)
            draw.line((30, y - 30, 610, y - 30), fill="black", width=1)
            draw.text((120, y + 45), "SALON", fill="black")
        image.save(self.path)
        return image

    def test_two_floors(self):
        self.draw_plan(2)
        result = analyze(self.path, 10)
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["floors"]), 2)
        for i, floor in enumerate(result["floors"]):
            self.assertEqual(len(floor["walls"]), 6)
            self.assertEqual(len(floor["rooms"]), 3)
            self.assertEqual(floor["items"], [])
            self.assertEqual(floor["openings"], [])
            for real, expected in zip(floor["source_box"], [70, 50 + i * 400, 500, 300]):
                self.assertAlmostEqual(real, expected, delta=1)
            self.assertAlmostEqual(floor["px_per_m"], 50, delta=0.1)
            self.assertAlmostEqual(
                sum(r["rect"][2] * r["rect"][3] for r in floor["rooms"]), 60, delta=0.2
            )

    def test_transparent_and_jpeg(self):
        image = self.draw_plan(transparent=True)
        self.assertEqual(len(analyze(self.path)["floors"][0]["rooms"]), 3)
        image.convert("RGB").save(self.path, "JPEG", quality=80)
        self.assertEqual(len(analyze(self.path)["floors"][0]["rooms"]), 3)

    def test_setback_keeps_the_same_origin(self):
        image = Image.new("L", (640, 800), 255)
        draw = ImageDraw.Draw(image)
        draw.rectangle((65, 45, 575, 355), outline=0, width=11)
        draw.rectangle((165, 445, 575, 755), outline=0, width=11)
        image.save(self.path)
        lower, upper = analyze(self.path, 10)["floors"]
        self.assertEqual(upper["source_box"][0], lower["source_box"][0])
        self.assertEqual(upper["rooms"][0]["rect"], [2, 0, 8, 6])

    def test_l_shaped_floor(self):
        image = Image.new("L", (560, 360), 255)
        draw = ImageDraw.Draw(image)
        draw.line(
            [(30, 30), (530, 30), (530, 90), (130, 90), (130, 330), (30, 330), (30, 30)],
            fill=0,
            width=7,
        )
        image.save(self.path)
        (floor,) = analyze(self.path, 10)["floors"]
        self.assertEqual(len(set(room["name"] for room in floor["rooms"])), 1)
        self.assertAlmostEqual(sum(r["rect"][2] * r["rect"][3] for r in floor["rooms"]), 21.6)

    def test_gap_in_a_wall_is_a_passage(self):
        image = Image.new("L", (560, 360), 0)
        draw = ImageDraw.Draw(image)
        draw.rectangle((30, 30, 530, 330), outline=255)
        draw.line((250, 30, 250, 130), fill=255)
        draw.line((250, 180, 250, 330), fill=255)
        image.save(self.path)
        (floor,) = analyze(self.path, 10)["floors"]
        self.assertEqual(len(floor["walls"]), 5)
        self.assertEqual(len(floor["rooms"]), 2)
        (gap,) = floor["openings"]
        self.assertEqual(gap["kind"], "passage")
        self.assertAlmostEqual(gap["width"], 1.0, delta=0.05)

    def test_invalid_input(self):
        self.path.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "PNG"):
            analyze(self.path)
        Image.new("L", (500, 500), 255).save(self.path)
        with self.assertRaisesRegex(ValueError, "Duvar"):
            analyze(self.path)
        for width in [0, -1, 101, True, float("inf"), float("nan"), "10", None]:
            with self.assertRaisesRegex(ValueError, "genişli"):
                analyze(self.path, width)

    def test_narrow_building_and_angle(self):
        image = Image.new("L", (800, 140), 255)
        ImageDraw.Draw(image).rectangle((20, 20, 780, 120), outline=0, width=10)
        image.save(self.path)
        (floor,) = analyze(self.path)["floors"]
        self.assertEqual(len(floor["walls"]), 4)
        self.assertEqual(len(floor["rooms"]), 1)
        image.rotate(10, expand=True, fillcolor=255).save(self.path)
        with self.assertRaisesRegex(ValueError, "Duvarlar"):
            analyze(self.path)

    def test_tiny_truncated_and_oversized(self):
        from unittest.mock import patch

        Image.new("L", (30, 40), 255).save(self.path)
        with self.assertRaisesRegex(ValueError, "çözünür"):
            analyze(self.path)
        self.draw_plan()
        self.path.write_bytes(self.path.read_bytes()[:100])
        with self.assertRaisesRegex(ValueError, "PNG"):
            analyze(self.path)
        with patch("planfilm.shared.image.Image.open") as source:
            source.return_value.__enter__.return_value.size = (20000, 10000)
            source.return_value.__enter__.return_value.width = 20000
            source.return_value.__enter__.return_value.height = 10000
            with self.assertRaisesRegex(ValueError, "160 milyon"):
                analyze(self.path)
