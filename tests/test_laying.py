"""Tiles, stones and bricks one by one: places only, no Blender needed."""

import json
import unittest
from pathlib import Path

from planfilm.building import facades, laying

ROOT = Path(__file__).resolve().parents[1]
AVLU = json.loads((ROOT / "examples/avlu.json").read_text(encoding="utf-8"))
SQUARE = [(0, 0), (8, 0), (8, 4), (0, 4)]
HIP = [(0, 0), (8, 0), (5, 3), (3, 3)]
YARD = ([(0, 0), (10, 0), (10, 8), (0, 8)], [[(4, 3), (6, 3), (6, 5), (4, 5)]])


class RoofTest(unittest.TestCase):
    def test_tiles_cover_the_slope_and_stay_on_it(self):
        for slope in (SQUARE, HIP):
            tiles = laying.tiles(slope)
            for u in range(1, 80):
                for v in range(1, 40):
                    u_, v_ = u / 10, v / 10
                    if laying.inside(u_, v_, slope) and laying.inside(u_ - 0.2, v_, slope) and laying.inside(u_ + 0.2, v_, slope):
                        self.assertTrue(any(abs(a - u_) < 0.12 and b - 0.01 <= v_ <= b + 0.43 for a, b in tiles), (u_, v_))
            for u, v in tiles:
                self.assertTrue(laying.inside(u, max(v + 0.05, 0.01), slope) or laying.inside(u, v + 0.21, slope))

    def test_slates_are_cut_at_the_hip_and_leave_no_gap(self):
        wing = [(0, 0), (9, 0), (9, 4), (6, 4), (6, 2), (4, 2), (2, 4), (0, 4)]  # a valley cuts into it
        for slope in (SQUARE, HIP, wing):
            slates = laying.slates(slope)
            half = (laying.TILE_WIDTH - 0.005) / 2
            shapes = [
                [(u + p, v + q) for p, q in shape or [(-half, 0), (half, 0), (half, laying.TILE_LENGTH), (-half, laying.TILE_LENGTH)]]
                for u, v, shape in slates
            ]
            for shape in shapes:
                for u, v in shape:
                    near = [(u + a, max(v, 0.002) + b) for a in (-0.01, 0.01) for b in (-0.001, 0.001)]
                    self.assertTrue(any(laying.inside(*p, slope) for p in near) or v < 0, (u, v))
            for i in range(1, 60):
                for j in range(1, 27):
                    u, v = i * 0.1507, j * 0.1493
                    if laying.inside(u, v, slope):
                        close = [s for s in shapes if min(p[0] for p in s) - 0.01 < u < max(p[0] for p in s) + 0.01]
                        self.assertTrue(any(laying.inside(u + d, v, s) for s in close for d in (0, -0.006, 0.006)), (u, v))

    def test_rafters_end_at_the_hip(self):
        rafters, battens = laying.timbers(HIP)
        for u, length in rafters:
            self.assertAlmostEqual(length, min(u, 8 - u, 3), places=6)
        for v, a, b in battens:
            self.assertLess(abs((b - a) - (8 - 2 * v)), 0.01)

    def test_metal_sheets_only_on_plain_slopes(self):
        self.assertAlmostEqual(sum(w for _, w in laying.sheets(SQUARE)), 8)
        self.assertEqual(laying.sheets(HIP), [])


class WallTest(unittest.TestCase):
    def test_faces_look_outwards_also_in_a_courtyard(self):
        walls = laying.faces(*YARD)
        self.assertEqual(len(walls), 8)
        for wall in walls:
            x, y = wall.at(wall.length / 2)
            out = (x + wall.out[0] * 0.1, -(y + wall.out[1] * 0.1))
            in_house = laying.inside(*out, YARD[0]) and not laying.inside(*out, YARD[1][0])
            self.assertFalse(in_house)
        self.assertTrue(all(all(w.corners) for w in walls[:4]))
        self.assertFalse(any(any(w.corners) for w in walls[4:]))

    def test_opening_is_seen_from_its_own_side_only(self):
        walls = laying.faces(*YARD, [(5.0, 7.9, 1, 0, 2.0, 0.0, 2.2)])
        found = [w.openings for w in walls if w.openings]
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0][0][1] - found[0][0][0], 2.0)

    def test_no_piece_covers_an_opening_or_another_piece(self):
        walls = laying.faces(SQUARE, (), [(4.0, 3.9, 1, 0, 2.0, 0.86, 2.24), (1.0, 3.9, 1, 0, 0.9, 0.0, 2.18)])
        for pieces in (laying.stones(walls, -0.1, 3.13),):
            self.assertGreater(len(pieces), 100)
            rows = {}
            for k, u, z, w, h, *_ in pieces:
                self.assertTrue(-1e-6 <= u - w / 2 and u + w / 2 <= walls[k].length + 1e-6)
                for a, b, lo, hi in walls[k].openings:
                    across = min(u + w / 2, b) - max(u - w / 2, a)
                    up = min(z + h / 2, hi) - max(z - h / 2, lo)
                    self.assertFalse(across > 0.001 and up > 0.031, (u, z))
                rows.setdefault((k, round(z, 4)), []).append((u - w / 2, u + w / 2))
            for row in rows.values():
                row.sort()
                self.assertTrue(all(b[0] >= a[1] - 1e-6 for a, b in zip(row, row[1:])))

    def test_example_house_is_covered(self):
        outer, holes = facades.outline(AVLU["floors"][0])
        walls = laying.faces(outer, holes)
        area = sum(w.length for w in walls) * 3
        laid = sum(w * h for _, _, _, w, h, _ in laying.stones(walls, 0, 3))
        self.assertAlmostEqual(laid, area, delta=0.01 * area)


if __name__ == "__main__":
    unittest.main()
