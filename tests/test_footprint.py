"""Synthetic tests for exact floor outlines. No user plans or imagery required."""

import math
import unittest

from planfilm.building import footprint

ROOT2 = math.sqrt(2)
# Outer face of the inclined wall x + y = 13 (thickness 0.2).
FACE = 13 + 0.1 * ROOT2


def _chamfered(partition=False):
    """10 x 6 m house with a 45° corner; stepped room cells overshoot and undershoot it."""
    walls = [
        [0, 0, 10, 0, 0.2],
        [10, 0, 10, 3, 0.2],
        [10, 3, 7, 6, 0.2],
        [7, 6, 0, 6, 0.2],
        [0, 6, 0, 0, 0.2],
    ]
    rooms = [dict(name="Salon", kind="living", rect=[0, 0, 10, 3])]
    for k in range(6):
        right = 10 - 0.5 * (k + k % 2)
        rooms.append(dict(name="Yatak odası", kind="bedroom", rect=[0, 3 + 0.5 * k, right, 0.5]))
    if partition:
        # Parallel partition 0.7 m inside the facade: a corridor, not a stair step.
        walls.append([9.0, 3.01, 7.01, 5.0, 0.1])
    return dict(name="Zemin", height=3, walls=walls, rooms=rooms, openings=[], items=[])


def _contains(poly, x, y):
    sign = 1 if footprint.area(poly) > 0 else -1
    return all(
        sign * ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) >= -1e-9
        for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1])
    )


def _owner(pieces, x, y):
    return next((kind for kind, _, poly in pieces if _contains(poly, x, y)), None)


class FootprintTest(unittest.TestCase):
    def test_inclined_facade_is_straight_and_closed(self):
        level = _chamfered()
        self.assertTrue(footprint.applies(level))
        shape = footprint.outline(level)
        self.assertEqual(len(shape["rings"]), 1)
        ring = shape["rings"][0]
        expected = 10.2 * 6.2 - (10.1 - (FACE - 6.1)) ** 2 / 2
        self.assertAlmostEqual(abs(footprint.area(ring)), expected, delta=0.6)
        # No stair step survives outside the inclined face.
        self.assertTrue(all(x + y <= FACE + 0.08 for x, y in ring))
        # One outline edge runs along the whole face.
        self.assertTrue(
            any(
                abs(a[0] + a[1] - FACE) < 0.03
                and abs(b[0] + b[1] - FACE) < 0.03
                and math.dist(a, b) > 3.8
                for a, b in zip(ring, ring[1:] + ring[:1])
            )
        )
        self.assertEqual(shape["voids"], 0)
        self.assertEqual(shape["free"], 0)

    def test_cover_tiles_outline_and_keeps_room_finish(self):
        level = _chamfered()
        shape = footprint.outline(level)
        pieces = footprint.cover(level, (), shape)
        total = sum(abs(footprint.area(p)) for _, _, p in pieces)
        self.assertAlmostEqual(total, abs(footprint.area(shape["rings"][0])), delta=1e-4)
        for _, _, poly in pieces:
            self.assertTrue(all(x + y <= FACE + 0.08 for x, y in poly))
        # Gap between a short cell and the inclined wall takes that room's finish.
        self.assertEqual(_owner(pieces, 9.3, 3.55), "bedroom")
        # Stair step beyond the wall face is gone.
        self.assertIsNone(_owner(pieces, 9.9, 3.4))
        self.assertEqual(_owner(pieces, 5, 1), "living")
        # Room cells inside the outline are never clipped.
        self.assertEqual(_owner(pieces, 0.2, 5.8), "bedroom")
        self.assertEqual(_owner(pieces, 9.8, 0.2), "living")

    def test_stair_void_left_open(self):
        level = _chamfered()
        pieces = footprint.cover(level, [(2, 1, 1.2, 1.5)])
        self.assertIsNone(_owner(pieces, 2.6, 1.7))
        self.assertEqual(_owner(pieces, 1.5, 1.7), "living")

    def test_corridor_beside_parallel_partition_is_kept(self):
        level = _chamfered(partition=True)
        shape = footprint.outline(level)
        self.assertTrue(footprint.inside(shape["rings"], 8.3, 4.2))
        self.assertEqual(_owner(footprint.cover(level, (), shape), 8.3, 4.2), "bedroom")

    def test_courtyard_stays_open_and_pockets_close(self):
        walls = [
            [0, 0, 12, 0, 0.2],
            [12, 0, 12, 12, 0.2],
            [12, 12, 0, 12, 0.2],
            [0, 12, 0, 0, 0.2],
            [4, 4, 8, 4, 0.2],
            [8, 4, 8, 8, 0.2],
            [8, 8, 4, 8, 0.2],
            [4, 8, 4, 4, 0.2],
            [0, 10, 2, 8, 0.15],
        ]
        rooms = [
            dict(kind="living", rect=[0, 0, 12, 4]),
            dict(kind="bedroom", rect=[0, 8, 12, 4]),
            dict(kind="hall", rect=[0, 4, 4, 1.5]),
            dict(kind="hall", rect=[0, 6, 4, 2]),
            dict(kind="kitchen", rect=[8, 4, 4, 4]),
        ]
        level = dict(walls=walls, rooms=rooms)
        shape = footprint.outline(level)
        self.assertEqual(shape["voids"], 1)
        self.assertTrue(shape["notes"])
        rings = shape["rings"]
        self.assertFalse(footprint.inside(rings, 6, 6))
        self.assertTrue(footprint.inside(rings, 2, 2))
        # The 0.5 m strip between two cells is closed.
        self.assertTrue(footprint.inside(rings, 2, 5.75))
        pieces = footprint.cover(level, (), shape)
        self.assertIsNone(_owner(pieces, 6, 6))
        self.assertIn(_owner(pieces, 2, 5.75), ("hall",))

    def test_orthogonal_rooms_are_not_clipped(self):
        level = dict(
            walls=[
                [0, 0, 8, 0, 0.2],
                [8, 0, 8, 4, 0.2],
                [8, 4, 4, 4, 0.2],
                [4, 4, 4, 9, 0.2],
                [4, 9, 0, 9, 0.2],
                [0, 9, 0, 0, 0.2],
            ],
            rooms=[dict(kind="living", rect=[0, 0, 8, 4]), dict(kind="bedroom", rect=[0, 4, 4, 5])],
        )
        self.assertFalse(footprint.applies(level))
        rings = footprint.outline(level)["rings"]
        self.assertEqual(len(rings), 1)
        for x, y in [(0.05, 0.05), (7.95, 0.05), (7.95, 3.95), (3.95, 8.95), (0.05, 8.95)]:
            self.assertTrue(footprint.inside(rings, x, y))
        self.assertFalse(footprint.inside(rings, 6, 6))
        self.assertAlmostEqual(abs(footprint.area(rings[0])), 8.2 * 4.2 + 4.2 * 5, delta=0.3)

    def test_malformed_geometry_is_rejected(self):
        with self.assertRaises(ValueError):
            footprint.outline(dict(walls=[[0, 0, 1, 1, float("nan")]], rooms=[]))
        with self.assertRaises(ValueError):
            footprint.outline(dict(walls=[], rooms=[dict(kind="other", rect=[0, 0, -1, 2])]))
        with self.assertRaises(ValueError):
            footprint.outline(dict(walls=[[0, 0, 4, 3, 0.2]], rooms=[]))

    def test_boards_follow_global_courses(self):
        level = _chamfered()
        pieces = footprint.cover(level)
        boards = footprint.finish(pieces)
        floor = sum(abs(footprint.area(p)) for _, _, p in pieces)
        laid = sum(abs(footprint.area(p)) for _, parts in boards.values() for p in parts)
        self.assertLessEqual(laid, floor + 1e-6)
        self.assertGreater(laid, 0.97 * floor)
        materials = {material for material, _ in boards.values()}
        self.assertTrue(materials <= {"plank0", "plank1", "plank2", "plank3"})
        # A board crossing several room cells stays one board.
        self.assertTrue(any(len(parts) > 1 for _, parts in boards.values()))
        tiled = footprint.finish([("bath", 0, [(0, 0), (1.6, 0), (1.6, 1.6), (0, 1.6)])])
        self.assertEqual({m for m, _ in tiled.values()}, {"tile"})
        self.assertEqual(len(tiled), 9)

    def test_prisms_face_up_and_out(self):
        verts, faces = footprint.prisms([[(0, 0), (2, 0), (2, 1), (0, 1)]], -0.2, 0)
        self.assertEqual(len(faces), 5)
        self.assertIn((2.0, -1.0, 0), verts)

        def normal(face):
            pts = [verts[i] for i in face]
            n = [0.0, 0.0, 0.0]
            for (x0, y0, z0), (x1, y1, z1) in zip(pts, pts[1:] + pts[:1]):
                n[0] += (y0 - y1) * (z0 + z1)
                n[1] += (z0 - z1) * (x0 + x1)
                n[2] += (x0 - x1) * (y0 + y1)
            return n

        self.assertGreater(normal(faces[0])[2], 0)
        centre = (1, -0.5)
        for face in faces[1:]:
            n = normal(face)
            mx = sum(verts[i][0] for i in face) / 4 - centre[0]
            my = sum(verts[i][1] for i in face) / 4 - centre[1]
            self.assertGreater(n[0] * mx + n[1] * my, 0)


if __name__ == "__main__":
    unittest.main()
