"""A sheet scanned at 600 dpi or a photo of a new phone is opened, not refused."""

import io
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from planfilm.agents import art_critic, creative
from planfilm.reader.vision import analyze
from planfilm.shared.image import PIXELS, read_image
from planfilm.studio import reuse


def scan(mode="L", size=(9000, 6000)):
    """A house of 14 by 9 metres with one inner wall, as a scan of ``size``."""
    image = Image.new(mode, size, 1 if mode == "1" else 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((1000, 750, 8000, 5250), outline=0, width=125)
    draw.line((4500, 750, 4500, 5250), fill=0, width=75)
    return image


def stored(image, kind="PNG", **options):
    stream = io.BytesIO()
    options = options or {"compress_level": 1}
    image.save(stream, kind, **options)
    return stream.getvalue()


class LargeImageTests(unittest.TestCase):
    def test_a_large_scan_is_read_like_a_small_one(self):
        self.assertGreater(9000 * 6000, 40_000_000)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scan.png"
            path.write_bytes(stored(scan()))
            (floor,) = analyze(path, 14.25)["floors"]
        self.assertEqual((len(floor["walls"]), len(floor["rooms"])), (5, 2))
        self.assertAlmostEqual(floor["source_box"][2], 6875, delta=40)

    def test_every_reader_of_the_upload_accepts_it(self):
        raw = stored(scan())
        self.assertEqual(reuse.image_suffix(raw), ".png")
        self.assertEqual(creative.clean_image(raw)[1:], (1600, 1067))
        pixels, _ = art_critic._decode(raw, art_critic.SOURCE_SIDE, PIXELS)
        self.assertEqual(pixels.shape, (1333, 2000, 3))

    def test_a_phone_photo_held_upright(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        photo = Image.new("RGB", (8064, 6048), "white")
        photo.paste("black", (0, 0, 2000, 1000))
        image, scale = read_image(io.BytesIO(stored(photo, "JPEG", exif=exif)), 3200)
        self.assertEqual(image.size, (2400, 3200))
        self.assertAlmostEqual(scale, 3200 / 8064)
        # Turned a quarter to the right, the top left corner is at the top right.
        pixels = np.asarray(image.convert("L"))
        self.assertLess(pixels[100, 2300], 20)
        self.assertGreater(pixels[100, 100], 235)

    def test_thin_lines_of_a_black_and_white_scan_survive(self):
        sheet = Image.new("1", (9000, 6000), 1)
        draw = ImageDraw.Draw(sheet)
        for x in range(500, 8500, 97):
            draw.line((x, 0, x, 5999), fill=0)
        for picture in (sheet, sheet.convert("P")):
            image, _ = read_image(io.BytesIO(stored(picture)), 3200)
            dark = np.asarray(image.convert("L"))[1000] < 235
            starts = int(np.sum(np.diff(dark.astype(int)) == 1))
            self.assertEqual(starts, len(range(500, 8500, 97)), picture.mode)

    def test_there_is_still_a_limit(self):
        side = round(PIXELS**0.5) + 200
        raw = stored(Image.new("1", (side, side), 1))
        for reader in (reuse.image_suffix, creative.clean_image):
            with self.assertRaisesRegex(ValueError, "160 milyon"):
                reader(raw)
        with self.assertRaisesRegex(ValueError, "160 milyon"):
            read_image(io.BytesIO(raw), 3200)


if __name__ == "__main__":
    unittest.main()
