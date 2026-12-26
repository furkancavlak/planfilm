"""Photographed and crooked drawings are made straight before they are read."""

import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from planfilm import __main__ as command
from planfilm.reader import straight, vision
from planfilm.studio import server

WALL, DOOR = 22, 90


def drawing():
    """A flat of three rooms, 10 x 7 m at 100 pixels a metre, with a front door, two inner doors and two windows."""
    sheet = Image.new("RGB", (1160, 860), "white")
    pen = ImageDraw.Draw(sheet)

    def wall(x0, y0, x1, y1):
        pen.rectangle([80 + x0, 80 + y0, 80 + x1, 80 + y1], fill=(20, 20, 20))

    wall(0, 0, 1000, WALL)
    wall(0, 700 - WALL, 1000, 700)
    wall(0, 0, WALL, 700)
    wall(1000 - WALL, 0, 1000, 700)
    wall(500, 0, 500 + WALL, 700)
    wall(500, 340, 1000, 340 + WALL)
    for y in (150, 480):  # doors in the middle wall, with leaf and swing
        pen.rectangle([580, 80 + y, 580 + WALL, 80 + y + DOOR], fill="white")
        pen.line([580, 80 + y, 580 - DOOR, 80 + y], fill=(20, 20, 20), width=3)
        pen.arc([580 - DOOR, 80 + y - DOOR, 580 + DOOR, 80 + y + DOOR], 90, 180, fill=(60, 60, 60), width=2)
    pen.rectangle([200, 781 - WALL, 200 + DOOR, 781], fill="white")  # the front door
    pen.line([200, 780 - WALL, 200, 780 - WALL - DOOR], fill=(20, 20, 20), width=3)
    pen.arc([200 - DOOR, 780 - WALL - DOOR, 200 + DOOR, 780 - WALL + DOOR], 270, 360, fill=(60, 60, 60), width=2)
    for x in (180, 680):  # windows in the upper wall
        pen.rectangle([80 + x, 80, 80 + x + 160, 80 + WALL], fill="white", outline=(20, 20, 20), width=2)
        pen.line([80 + x, 80 + WALL // 2, 80 + x + 160, 80 + WALL // 2], fill=(20, 20, 20), width=2)
    return sheet


def raw(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def turned(image, degrees):
    return image.rotate(degrees, expand=True, fillcolor="white", resample=Image.Resampling.BICUBIC)


def tipped(image, share):
    """As seen a little from the side: the upper edge is shorter."""
    w, h = image.size
    corners = [(share * w, 0), (w - share * w, 0), (w, h), (0, h)]
    rows, goal = [], []
    for (x, y), (u, v) in zip(corners, [(0, 0), (w, 0), (w, h), (0, h)]):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        goal += [u, v]
    return image.transform((w, h), Image.Transform.PERSPECTIVE, np.linalg.solve(rows, goal), Image.Resampling.BICUBIC, fillcolor="white")


def shaded(image):
    pixels = np.asarray(image, float)
    return Image.fromarray((pixels * np.linspace(0.6, 1, pixels.shape[1])[None, :, None]).astype(np.uint8))


def on_table(image, colour):
    """The sheet on a table of this colour, a little of which shows on every side."""
    grain = np.random.default_rng(1).normal(0, 6, (image.height + 200, image.width + 200, 1))
    table = Image.fromarray(np.clip(np.array(colour) + grain, 0, 255).astype(np.uint8))
    table.paste(image, (100, 100))
    return table


def lean(data):
    """Degrees that half and four fifths of the long lines lean at most."""
    grey = np.asarray(Image.open(io.BytesIO(data)).convert("L"))
    lines = straight._segments(grey)
    flat = np.abs(lines[:, 2] - lines[:, 0]) > np.abs(lines[:, 3] - lines[:, 1])
    return np.degrees(np.percentile(np.abs(straight._lean(np.zeros(4), lines, flat)), [50, 80]))


def read(data, width=10):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "plan.png"
        path.write_bytes(data)
        level = vision.trace(path, width)["floors"][0]
    kinds = [o["kind"] for o in level["openings"]]
    return len(level["rooms"]), kinds.count("door"), kinds.count("window")


class StudioTests(unittest.TestCase):
    def test_the_studio_sends_the_straightened_picture_back(self):
        with tempfile.TemporaryDirectory() as folder:
            studio = server.Workspace(Path(folder))
            self.assertIsNone(studio.straighten(raw(drawing()))["image"])
            data = base64.b64decode(studio.straighten(raw(turned(drawing(), 2)))["image"])
            self.assertLess(lean(data)[0], 0.06)
            with self.assertRaises(ValueError):
                studio.straighten(b"no picture")


class StraightTests(unittest.TestCase):
    def test_a_straight_drawing_stays_the_same_file(self):
        data = raw(drawing())
        self.assertIs(straight.photo(data), data)
        dark = raw(ImageOps.invert(drawing()))
        self.assertIs(straight.photo(dark), dark)
        blank = raw(Image.new("RGB", (400, 300), "white"))
        self.assertIs(straight.photo(blank), blank)

    def test_a_turned_or_tipped_sheet_is_made_straight(self):
        for name, image in (("1", turned(drawing(), 1)), ("-5", turned(drawing(), -5)), ("side", tipped(drawing(), 0.04)), ("both", tipped(turned(drawing(), 3), 0.03))):
            with self.subTest(sheet=name):
                self.assertGreater(lean(raw(image))[1], 0.4)
                half, most = lean(straight.photo(raw(image)))
                self.assertLess(half, 0.06)
                self.assertLess(most, 0.2)

    def test_a_shadow_is_taken_away(self):
        better = np.asarray(Image.open(io.BytesIO(straight.photo(raw(shaded(drawing()))))).convert("L"))
        self.assertGreater(better[:, :40].mean(), 235)
        self.assertLess(better[300, 90], 60)  # the wall stays dark

    def test_the_rooms_are_read_as_in_the_straight_drawing(self):
        usual = read(raw(drawing()))
        self.assertEqual(usual, (3, 3, 2))
        self.assertEqual(read(straight.photo(raw(shaded(tipped(turned(drawing(), -2), 0.03))))), usual)

    def test_the_table_round_a_sheet_is_left_out(self):
        usual = read(raw(drawing()))
        for name, colour in (("dark", (60, 45, 35)), ("oak", (150, 115, 80)), ("light", (205, 200, 195))):
            for change in (lambda image: image, lambda image: shaded(image.rotate(2, fillcolor=colour, resample=Image.Resampling.BICUBIC))):
                with self.subTest(table=name):
                    better = straight.photo(raw(change(on_table(drawing(), colour))))
                    pixels = np.asarray(Image.open(io.BytesIO(better)).convert("L"))
                    self.assertGreater(min(pixels[:40].min(), pixels[:, :40].min(), pixels[-40:].min(), pixels[:, -40:].min()), 200)
                    self.assertEqual(read(better), usual)

    def test_a_house_on_a_coloured_ground_is_no_sheet(self):
        house = drawing().crop((80, 80, 1081, 781))
        thin = Image.new("RGB", (1000, 700), "white")
        ImageDraw.Draw(thin).rectangle((0, 0, 999, 699), outline=(20, 20, 20), width=10)
        for name, image, grain in (("thick", house, 0), ("thin", thin, 0), ("thin, scanned", thin, 6)):
            with self.subTest(walls=name):
                noise = np.random.default_rng(1).normal(0, grain, (860, 1160, 1))
                ground = Image.fromarray(np.clip(np.array((190, 200, 180)) + noise, 0, 255).astype(np.uint8))
                ground.paste(image, (80, 80))
                data = raw(ground)
                self.assertIs(straight.photo(data), data)

    def test_two_storeys_on_cards_side_by_side_both_stay(self):
        for grain in (0, 6):
            with self.subTest(grain=grain):
                card = drawing()
                page = np.random.default_rng(1).normal(0, grain, (card.height + 320, 2 * card.width + 480, 1))
                page = Image.fromarray(np.clip(np.array((150, 140, 130)) + page, 0, 255).astype(np.uint8))
                for x in (160, card.width + 320):
                    page.paste(card, (x, 160))
                data = raw(page)
                self.assertIs(straight.photo(data), data)

    def test_a_slanted_house_is_left_as_it_is(self):
        w, h = drawing().size
        lean = drawing().transform((w, h), Image.Transform.AFFINE, (1, 0.09, -0.045 * h, 0, 1, 0), Image.Resampling.BICUBIC, fillcolor="white")
        data = raw(lean)
        self.assertIs(straight.photo(data), data)

    def test_pale_walls_count_as_drawing(self):
        for tone in (215, 230):
            sheet = drawing()
            pixels = np.asarray(sheet).copy()
            pixels[pixels.max(2) < 40] = tone
            sheet = Image.fromarray(pixels)
            ImageDraw.Draw(sheet).text((250, 420), "SALON", fill="black", font_size=30)
            ink, _ = vision._load(io.BytesIO(raw(sheet)))
            with self.subTest(tone=tone):
                left, top, right, bottom = vision._drawn(ink)
                self.assertLess(max(left, top), 80)
                self.assertGreater(right, 1080)
                self.assertGreater(bottom, 780)

    def test_wide_empty_paper_changes_nothing(self):
        sheet = drawing()
        wide = Image.new("RGB", (2600, 2100), "white")
        wide.paste(sheet, (900, 700))
        self.assertEqual(read(raw(wide)), read(raw(sheet)))
        with tempfile.TemporaryDirectory() as folder:
            boxes = []
            for image in (sheet, wide):
                path = Path(folder) / "plan.png"
                image.save(path)
                boxes.append(vision.trace(path, 10)["floors"][0]["source_box"])
        for a, b, moved in zip(*boxes, (900, 700, 0, 0)):
            self.assertAlmostEqual(b - a, moved, delta=3)

    def test_the_command_keeps_the_picture_the_plan_belongs_to(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for name, image, more in (("ok", drawing(), False), ("askew", turned(drawing(), 2), True)):
                image.save(folder / f"{name}.png")
                words = ["planfilm", "trace", str(folder / f"{name}.png"), "--width", "10", "--out", str(folder / f"{name}.json")]
                with mock.patch("sys.argv", words):
                    command.cli()
                self.assertTrue((folder / f"{name}.json").is_file())
                self.assertEqual((folder / f"{name}-duz.png").is_file(), more)


if __name__ == "__main__":
    unittest.main()
