"""What a furniture model is made of: the record's field and the masks found in its picture."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from planfilm.furniture import film_pack, packs, skin

WOOD, GREEN, WHITE, BLACK = (0.55, 0.35, 0.2), (0.3, 0.5, 0.25), (0.92, 0.91, 0.9), (0.08, 0.08, 0.08)


def quarters(*colours, side=32):
    """A picture of four plain squares, in reading order from the bottom."""
    out = np.zeros((2 * side, 2 * side, 3), np.float32)
    for i, colour in enumerate(colours):
        y, x = divmod(i, 2)
        out[y * side : (y + 1) * side, x * side : (x + 1) * side] = colour
    return out


def middle(mask, index, side=32):
    y, x = divmod(index, 2)
    return float(mask[y * side + side // 2, x * side + side // 2])


class Records(unittest.TestCase):
    def test_both_lists_of_materials_agree(self):
        self.assertEqual(set(packs.SURFACES), set(skin.KINDS))

    def test_the_built_in_values_pass_the_check_a_record_has_to_pass(self):
        for kind, values in skin.KINDS.items():
            row = {"kind": kind, **values}
            if kind in packs.SCANNED:
                row.update(scan="linen", tile_m=0.3)
            with self.subTest(kind=kind):
                self.assertTrue(packs._part(row))

    def test_malformed_parts_are_refused(self):
        good = {"kind": "fabric", "scan": "linen", "tile_m": 0.3}
        self.assertTrue(packs._part(good))
        for bad in ("velcro", "fabric", {"kind": "fabric"}, {"kind": "wood", "scan": "linen", "tile_m": 1},
                    {**good, "sat": [0, 2]}, {**good, "sat": 0.5}, {**good, "depth": 1}, {**good, "colour": "red"},
                    {**good, "tile_m": 0}, {**good, "kind": "timber", "legs": -1}, {"kind": "metal", "metal": 1}, {"kind": "wood", "grain": [60]}, 3, None):
            with self.subTest(part=bad):
                self.assertFalse(packs._part(bad))

    def test_a_broken_field_names_its_record_and_an_unknown_scan_its_pack(self):
        record = dict(id="kanepe", name="Kanepem", types=["sofa"], packs=["klasik"], file="kanepe.glb",
                      size_m=[2.0, 0.9, 0.8], source="own", licence="own")
        for surface, said in ((["velcro"], "kanepe"), ([], "kanepe"),
                              ([{"kind": "fabric", "scan": "yok", "tile_m": 0.3}], "surface scan")):
            with self.subTest(surface=surface), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "models").mkdir()
                file = Path(tmp) / "models" / "kanepe.json"
                file.write_text(json.dumps({**record, "surface": surface}), encoding="utf-8")
                with patch.dict(os.environ, PLANFILM_FURNITURE=tmp), self.assertRaisesRegex(ValueError, said):
                    packs.load({"pack": "klasik"})

    def test_a_scan_without_colour_cannot_finish_a_drawn_piece(self):
        pack = packs.load({"pack": "tasev"})
        self.assertNotIn("color", pack["scans"]["boucle"])
        broken = copy.deepcopy(pack)
        broken["finishes"]["linen"]["scan"] = "boucle"
        with self.assertRaises(ValueError):
            packs.check(broken)

    def test_every_scan_is_in_the_download_list(self):
        for name in packs.shipped():
            pack = packs.load({"pack": name})
            listed = {row["path"] for row in film_pack.listing(pack=name)["files"]}
            for scan in pack["scans"].values():
                for role in ("color", "roughness", "height"):
                    if role in scan:
                        self.assertIn("assets/" + scan[role], listed)


class Masks(unittest.TestCase):
    def test_each_colour_goes_to_its_own_material(self):
        rows = skin.parts(["wood", "paint", "glaze", "dark"])
        found = skin.masks(quarters(WOOD, GREEN, WHITE, BLACK), np.zeros((64, 64), np.float32), rows)
        for i, mask in enumerate(found):
            self.assertEqual([round(middle(mask, k), 3) for k in range(4)], [float(k == i) for k in range(4)])

    def test_the_first_part_wins_and_the_last_takes_the_rest(self):
        rows = skin.parts(["wood", "wicker"])
        wood, rest = skin.masks(quarters(WOOD, GREEN, WHITE, BLACK), np.zeros((64, 64), np.float32), rows)
        self.assertEqual((middle(wood, 0), middle(rest, 0)), (1, 0))
        self.assertTrue(np.allclose(wood + rest, 1, atol=1e-5))

    def test_a_hue_range_may_cross_red(self):
        rows = skin.parts([{"kind": "wicker", "hue": [0.95, 0.05]}])
        (red,) = skin.masks(quarters((0.8, 0.2, 0.22), (0.8, 0.22, 0.2), GREEN, (0.2, 0.2, 0.8)), np.zeros((64, 64)), rows)
        self.assertEqual([round(middle(red, k)) for k in range(4)], [1, 1, 0, 0])

    def test_the_orange_towel_is_cloth_all_over_and_its_ladder_stays_wood(self):
        record = json.loads((packs.PACKAGE / "models" / "havluluk.json").read_text(encoding="utf-8"))
        shades = [(0.75, 0.75 * (0.4 + 3.6 * hue), 0.3) for hue in (0.048, 0.058, 0.068, 0.099)]  # saturation 0.6
        cloth, *_, wood = skin.masks(quarters(*shades), np.zeros((64, 64), np.float32), skin.parts(record["surface"]))
        self.assertEqual([round(middle(cloth, k)) for k in range(4)], [1, 1, 1, 0])
        self.assertEqual([round(middle(wood, k)) for k in range(4)], [0, 0, 0, 1])

    def test_metal_is_read_from_the_metal_map_not_from_the_colour(self):
        metal = np.zeros((64, 64), np.float32)
        metal[:32, :32] = 1
        wood, plate = skin.masks(quarters(WOOD, WOOD, WOOD, WOOD), metal, skin.parts(["wood", "metal"]))
        self.assertEqual([middle(plate, k) for k in range(4)], [1, 0, 0, 0])
        self.assertEqual([middle(wood, k) for k in range(4)], [0, 1, 1, 1])

    def test_shine_follows_the_material(self):
        made = skin.maps(quarters(WOOD, GREEN, WHITE, BLACK), np.zeros((64, 64), np.float32),
                         skin.parts(["wood", "leaf", "glaze", "dark"]))
        rough = [middle(made["roughness"], k) for k in range(4)]
        self.assertGreater(rough[0], rough[1])
        self.assertGreater(rough[1], rough[2])
        self.assertAlmostEqual(middle(made["through"], 1), 0.3, 5)
        self.assertEqual(middle(made["through"], 0), 0)
        for name in ("roughness", "height", "coat"):
            self.assertTrue((made[name] >= 0).all() and (made[name] <= 1).all(), name)

    def test_only_enamel_is_wiped_clean(self):
        self.assertTrue(skin.clean(skin.parts(["enamel", "metal"])))
        self.assertFalse(skin.clean(skin.parts(["glaze", "metal"])))


class Numbers(unittest.TestCase):
    def test_a_large_picture_is_averaged_and_a_small_one_kept(self):
        big = np.arange(64 * 64 * 3, dtype=np.float32).reshape(64, 64, 3)
        small = skin.shrink(big, 16)
        self.assertEqual(small.shape, (16, 16, 3))
        self.assertAlmostEqual(float(small.mean()), float(big.mean()), 0)
        self.assertIs(skin.shrink(big, 64), big)
        self.assertEqual(skin.shrink(np.zeros((50, 70, 3), np.float32), 16).shape, (16, 23, 3))

    def test_a_blur_keeps_the_mean_and_wraps(self):
        dot = np.zeros((16, 16), np.float32)
        dot[0, 0] = 1
        soft = skin.blur(dot, 2)
        self.assertAlmostEqual(float(soft.sum()), 1, 4)
        self.assertGreater(soft[-1, -1], 0)
        self.assertAlmostEqual(float(soft[1, 0]), float(soft[-1, 0]), 6)

    def test_painted_light_is_evened_out_on_cloth_only(self):
        # A strip of cloth 1 m long whose painted light falls from bright to dark.
        side = 40
        points = np.array([(i / side, j / side, 0) for j in range(3) for i in range(side + 1)], np.float32)
        edges = [(j * (side + 1) + i, j * (side + 1) + i + 1) for j in range(3) for i in range(side)]
        edges += [(j * (side + 1) + i, (j + 1) * (side + 1) + i) for j in range(2) for i in range(side + 1)]
        loops, light = np.arange(len(points)), 0.6 - 0.4 * points[:, 0]
        colours = np.stack([light] * 3, 1)
        factor = skin.even(points, loops, np.array(edges), colours, np.ones(len(points)))
        after = colours * factor
        self.assertLess(np.ptp(after[:, 0]), 0.5 * np.ptp(light))
        bare = skin.even(points, loops, np.array(edges), colours, np.zeros(len(points)))
        self.assertTrue((bare == 1).all())

    def test_a_scan_is_centred_on_its_own_middle(self):
        values = np.linspace(0.3, 0.7, 101)
        low, high = skin.centred(values)
        self.assertAlmostEqual((low + high) / 2, 0.5, 5)
        low, high = skin.spread(np.full(9, 0.5))
        self.assertGreater(high, low)


if __name__ == "__main__":
    unittest.main()
