"""Plans printed among paragraphs are found; an ordinary drawing is left alone."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

from planfilm.reader import page, room_reader, vision
from planfilm.reader.vision import analyze

SCALE = 40  # pixels per metre of the printed plan


def plan(wide=8.0, high=6.0):
    """Ink of a house with two rooms above one, with an opening in each inner wall."""
    ink = np.zeros((round(high * SCALE) + 12, round(wide * SCALE) + 12), np.uint8)

    def wall(x0, y0, x1, y1):
        a, b, c, d = (round(v * SCALE) + 6 for v in (x0, y0, x1, y1))
        ink[b - 4 : d + 4, a - 4 : c + 4] = 240

    wall(0, 0, wide, 0)
    wall(0, high, wide, high)
    wall(0, 0, 0, high)
    wall(wide, 0, wide, high)
    wall(0, high / 2, wide / 4, high / 2)
    wall(wide / 4 + 1, high / 2, wide, high / 2)
    wall(wide / 2, 0, wide / 2, high / 3)

    return ink


def writing(ink, x, y, wide, rows):
    """Rows of small letters, as in a paragraph."""
    rng = np.random.default_rng(x + y)
    for row in range(rows):
        at = x
        while at < x + wide - 60:
            for _ in range(rng.integers(3, 9)):
                cv2.putText(
                    ink,
                    "aenhdlr"[rng.integers(7)],
                    (at, y + 14 * row),
                    0,
                    0.38,
                    230,
                    1,
                    cv2.LINE_AA,
                )
                at += 9
            at += 7


def sheet(*houses, frame=True):
    """A page with a frame, a picture, paragraphs and the houses side by side."""
    ink = np.zeros((1100, 420 * len(houses) + 420), np.uint8)
    if frame:
        cv2.rectangle(ink, (15, 15), (ink.shape[1] - 16, 1084), 240, 4)
    picture = np.random.default_rng(3).integers(0, 255, (240, 500), np.uint8)
    ink[60:300, 60:560] = picture
    writing(ink, 50, 350, ink.shape[1] - 100, 6)
    places = []
    for i, house in enumerate(houses):
        x, y = 50 + 420 * i, 500
        ink[y : y + house.shape[0], x : x + house.shape[1]] = house
        places.append((x, y, x + house.shape[1], y + house.shape[0]))
    writing(ink, 50 + 420 * len(houses), 510, 330, 15)
    writing(ink, 50, 860, ink.shape[1] - 100, 14)
    return ink, places


class PageTests(unittest.TestCase):
    def test_only_the_plan_is_kept(self):
        house = plan()
        ink, ((x0, y0, x1, y1),) = sheet(house)
        kept = page.plans(ink)
        np.testing.assert_array_equal(kept[y0:y1, x0:x1], house)
        kept[y0:y1, x0:x1] = 0
        self.assertEqual(int(kept.max()), 0)

    def test_two_storeys_are_kept(self):
        kept = page.plans(sheet(plan(), plan())[0])
        count, *_ = cv2.connectedComponents((kept > 110).astype(np.uint8))
        self.assertEqual(count - 1, 2)

    def test_a_storey_with_its_rooms_in_a_row_is_kept(self):
        row = np.zeros_like(plan())
        cv2.rectangle(row, (6, 6), (row.shape[1] - 7, row.shape[0] - 7), 240, 8)
        cv2.line(row, (150, 6), (150, row.shape[0] - 7), 240, 8)
        ink, places = sheet(plan(), row)
        x0, y0, x1, y1 = places[1]
        np.testing.assert_array_equal(page.plans(ink)[y0:y1, x0:x1], row)
        # Alone it could as well be a table.
        self.assertIsNone(page.plans(sheet(row)[0]))

    def test_a_porch_beside_the_plan_is_kept(self):
        house = np.zeros((290, 340), np.uint8)
        house[:252, :332] = plan()
        cv2.rectangle(house, (60, 257), (240, 285), 240, 2)
        ink, ((x0, y0, x1, y1),) = sheet(house)
        np.testing.assert_array_equal(page.plans(ink)[y0:y1, x0:x1], house)

    def test_words_in_a_room_are_kept_and_words_beside_the_house_are_not(self):
        house = plan()
        writing(house, 20, 150, 290, 6)
        ink, ((x0, y0, x1, y1),) = sheet(house)
        for row in range(3):
            cv2.putText(ink, "See page 3", (x1 + 8, y0 + 60 + 40 * row), 0, 0.5, 240, 1)
        kept = page.plans(ink)
        np.testing.assert_array_equal(kept[y0:y1, x0:x1], house)
        kept[y0:y1, x0:x1] = 0
        self.assertEqual(int(kept.max()), 0)

    def test_a_storey_drawn_larger_is_as_wide_as_the_one_under_it(self):
        def floor(wide, deep, left):
            return {
                "walls": [[0, 0, wide, 0, 0.2], [0, 0, 0, deep, 0.2], [0, deep, wide, deep, 0.2]],
                "rooms": [{"name": "Oda 1", "kind": "other", "rect": [0, 0, wide, deep]}],
                "openings": [{"wall": 0, "kind": "window", "offset": wide / 2, "width": 1}],
                "px_per_m": 40,
                "source_box": [left, 10, wide * 40, deep * 40],
            }

        larger = {"floors": [floor(6, 7, 20), floor(7.2, 8.4, 500)]}
        vision._same_size(larger)
        ground = larger["floors"][0]
        np.testing.assert_allclose(ground["rooms"][0]["rect"], [0, 0, 7.2, 8.4])
        self.assertAlmostEqual(ground["openings"][0]["offset"], 3.6)
        self.assertAlmostEqual(ground["px_per_m"] * 7.2, 240, places=3)
        # A storey that is only wider hangs over, and a smaller one is set back.
        for upper in (floor(7.2, 7, 500), floor(5, 6, 500)):
            other = {"floors": [floor(6, 7, 20), upper]}
            vision._same_size(other)
            self.assertEqual(other["floors"][0], floor(6, 7, 20))

    def test_a_drawing_without_paragraphs_is_left_alone(self):
        ink = np.pad(plan(), 60)
        cv2.putText(ink, "LIVING ROOM", (90, 250), 0, 0.5, 240, 1)
        writing(ink, 70, 330, 300, 2)
        self.assertIsNone(page.plans(ink))

    def test_a_page_without_a_plan_is_left_alone(self):
        ink = np.zeros((900, 800), np.uint8)
        writing(ink, 50, 60, 700, 40)
        self.assertIsNone(page.plans(ink))

    def test_the_reader_measures_the_printed_plan_not_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "page.png"
            ink, ((x0, y0, x1, y1),) = sheet(plan())
            Image.fromarray(255 - ink).save(path)
            with patch.object(room_reader, "_scan", return_value=[]):
                (floor,) = analyze(path, 8.2)["floors"]
        self.assertEqual(len(floor["rooms"]), 3)
        across = [v for wall in floor["walls"] for v in (wall[0], wall[2])]
        down = [v for wall in floor["walls"] for v in (wall[1], wall[3])]
        self.assertAlmostEqual(max(across) - min(across), 8.0, delta=0.2)
        self.assertAlmostEqual(max(down) - min(down), 6.0, delta=0.2)
        # The outline is stored in pixels of the page, so the drawing lies under it.
        x, y, w, h = floor["source_box"]
        for got, wanted in zip((x, y, x + w, y + h), (x0, y0, x1, y1), strict=True):
            self.assertAlmostEqual(got, wanted, delta=8)


if __name__ == "__main__":
    unittest.main()
