"""The cloth of a model is found by its colour, piece by piece."""

import json
import unittest
from pathlib import Path

import numpy as np

from planfilm.furniture import packs, upholstery

SPEC = {"key": "velvet", "like": ["b0a898"], "unlike": ["301408"]}
CLOTH, WOOD, CREASE = (0.69, 0.66, 0.6), (0.19, 0.08, 0.03), (0.1, 0.1, 0.1)


class Upholstery(unittest.TestCase):
    def judge(self, triangles, colours):
        triangles = np.array(triangles)
        return upholstery.fabric(
            triangles, triangles.max() + 1, np.ones(len(triangles)), np.array(colours), SPEC
        ).tolist()

    def test_pieces_follow_shared_corners(self):
        piece = upholstery.pieces(np.array([[4, 5, 6], [0, 1, 2], [2, 3, 1], [6, 7, 5]]), 8)
        self.assertEqual(piece.tolist(), [4, 0, 0, 4])

    def test_a_cushion_is_cloth_and_a_leg_is_not(self):
        found = self.judge([[0, 1, 2], [3, 4, 5]], [CLOTH, WOOD])
        self.assertEqual(found, [True, False])

    def test_a_dark_crease_stays_with_its_cushion(self):
        found = self.judge([[0, 1, 2], [1, 2, 3], [2, 3, 4]], [CLOTH, CREASE, CLOTH])
        self.assertEqual(found, [True, True, True])

    def test_the_dye_skips_wood_but_not_shadow(self):
        picture = np.zeros((30, 90, 3))
        picture[:, :30], picture[:, 30:60], picture[:, 60:] = CLOTH, CREASE, WOOD
        dye = upholstery.mask(picture, SPEC)
        self.assertEqual(dye.shape, (30, 90))
        self.assertEqual((dye[15, 15], dye[15, 45], dye[15, 75]), (1, 1, 0))

    def test_a_leg_in_one_piece_with_the_cushion_is_left_to_the_mask(self):
        found = self.judge([[0, 1, 2], [1, 2, 3], [2, 3, 4], [3, 4, 5]], [CLOTH, WOOD, WOOD, WOOD])
        self.assertEqual(found, [True] * 4)

    def test_a_picture_is_read_from_the_bottom(self):
        picture = np.zeros((2, 2, 3))
        picture[0, 0] = 1
        low = np.full((1, 3, 2), 0.2)
        self.assertEqual(upholstery.read(picture, low).tolist(), [[1, 1, 1]])
        self.assertEqual(upholstery.read(picture, low + 0.6).tolist(), [[0, 0, 0]])

    def test_records_name_a_palette_colour_and_both_sides(self):
        dyed = {k: r["fabric"] for k, r in packs.models().items() if "fabric" in r}
        self.assertIn("Sofa_01", dyed)
        record = json.loads((Path(packs.MODELS) / "Sofa_01.json").read_text(encoding="utf-8"))
        for wrong in ({}, {"key": "bordo", "like": ["ffffff"], "unlike": ["000000"]},
                      {"key": "velvet", "like": [], "unlike": ["000000"]},
                      {"key": "velvet", "like": ["white"], "unlike": ["000000"]}):
            with self.subTest(fabric=wrong), self.assertRaisesRegex(ValueError, "fabric"):
                packs.check_model(record | {"fabric": wrong}, "Sofa_01")


if __name__ == "__main__":
    unittest.main()
