"""Window and wall sections, without Blender."""

import copy
import hashlib
import json
import math
import unittest

from planfilm.agents import house_photo
from planfilm.building import facades, facing, heads, laying, parts, roofs, villa, windows
from planfilm.materials import looks
from tests import houses
from tests.test_footprint import _chamfered
from tests.test_villa import AVLU, two_storeys


def legacy():
    tables, pieces = [], []
    for name, raw in sorted(facades.CHARACTERS.items()):
        for picked in ({}, {"wall": "brick", "panes": "grid", "front": "columns"}):
            tables.append(parts.compose(raw, picked))
            for plan in (AVLU, two_storeys()):
                plan = facades.glaze({**plan, "look": {"facade": name, "parts": picked}})
                house = villa.house(plan)
                for i, level in enumerate(plan["floors"]):
                    if house:
                        pieces.append((house.front_parts(i), house.shapes(i)))
                    for op in level["openings"]:
                        if op["kind"] == "window":
                            pieces.append(windows.bars("grid", op["width"], op.get("height", 1.38)))
                    outer, holes = facades.outline(level)
                    pieces.append(laying.stones(laying.faces(outer, holes), 0, level["height"]))
    return [hashlib.sha256(json.dumps(rounded(data), sort_keys=True).encode()).hexdigest() for data in (tables, pieces)]


def rounded(data):
    """The last digits of a sine differ between operating systems."""
    if isinstance(data, float):
        return round(data, 6) + 0.0
    if isinstance(data, dict):
        return {k: rounded(v) for k, v in data.items()}
    return [rounded(v) for v in data] if isinstance(data, (list, tuple)) else data


def area(shape):
    return sum(x * v - z * u for (x, z), (u, v) in zip(shape, shape[1:] + shape[:1])) / 2


class Sections(unittest.TestCase):
    def test_before_new_parts(self):
        # Captured before changing compose, joinery or the villa slab cuts.
        self.assertEqual(legacy(), [
            "64d2cd00aab06edce455ccd2fba343ee6ad8d0fd284800cf1c527e3f8452c817",
            "87b0e6ac04eb891a326ecfe2c40c457cb72ca9bd9454762989b9f770b2d3e22b",
        ])

    def test_sizes(self):
        for w, h, kind in [(1.8, 1.8, "arched"), (1.801, 2, "segment"), (1.2, 1.49, "segment"),
                           (1.2, 1.5, "arched"), (2.6, 2.1, "segment"), (0.6, 0.7, "segment")]:
            self.assertEqual(heads.section("arched", w, h).kind, kind)
            self.assertEqual(heads.section("segment", w, h).kind, "segment")
        for choice in ("segment", "arched"):
            self.assertIsNone(heads.section(choice, 2.601, 3))
            self.assertIsNone(heads.section(choice, 1, 0.699))
            self.assertIsNone(heads.at({"head": choice}, dict(kind="door", width=1, height=2.1)))

    def check_window(self, spec, op):
        w, h = op["width"], op.get("height", 1.38)
        head = heads.at(spec, op)
        if op["kind"] != "window" or spec["head"] == "straight" or w > 2.6 or h < 0.7:
            self.assertIsNone(head)
            return
        half = spec["head"] == "arched" and w <= 1.8 and h - w / 2 >= 0.9 - 1e-8
        self.assertEqual(head.kind, "arched" if half else "segment")
        self.assertLessEqual(head.rise, w / 2)
        self.assertGreater(head.spring, 0)
        self.assertEqual(head.curve()[len(head.curve()) // 2], (0, h))
        glass = area(head.glass())
        self.assertGreater(glass, w * h * 0.65)
        self.assertAlmostEqual(glass + sum(map(area, head.corners())), w * h)
        for sign in (-1, 1):
            for points, faces, outer in heads.reveals(head, 0.24, sign):
                self.assertTrue(all(abs(x) <= w / 2 and 0 <= z <= h and abs(y) <= 0.12 for x, y, z in points))
                self.assertTrue(all(sign * points[i][1] >= 0 for j in outer for i in faces[j]))
        trim = head.surround(spec, 0.3, 0.45)
        self.assertEqual(trim, heads.at(spec, op).surround(spec, 0.3, 0.45))
        self.assertTrue(all(area(p) > 0 and a < b for mat, p, a, b in trim[0]))

    def test_all_houses(self):
        plans = [AVLU, two_storeys(), *(houses.house(k) for k in range(8))]
        before = copy.deepcopy(plans)
        for name in looks.FACADES:
            for choice in looks.PARTS["head"]:
                look = dict(facade=name, parts=dict(head=choice, upper="brick"))
                spec = facades.character(look)
                for plan in plans:
                    dressed = facades.glaze({**plan, "look": look})
                    for level in dressed["floors"]:
                        for op in level["openings"]:
                            self.check_window(spec, op)
                    house = villa.house(dressed)
                    if house:
                        for i in range(len(house.floors)):
                            self.assertEqual(house.arch_cladding(i), house.arch_cladding(i))
        self.assertEqual(plans, before)

    def test_bars_end_at_curve(self):
        for choice in ("arched", "segment"):
            for w in (0.6, 1.1, 1.8, 2.5):
                head = heads.section(choice, w, 2.2)
                edges = list(zip(head.curve(), head.curve()[1:]))
                for panes in looks.PARTS["panes"]:
                    pieces = head.joinery(panes)
                    self.assertEqual(pieces, head.joinery(panes))
                    for polygon, depth in pieces:
                        self.assertGreater(area(polygon), 0)
                        for x, z in polygon:
                            self.assertLessEqual(abs(x), w / 2 + 1e-8)
                            self.assertTrue(all((x - a) * (v - u) >= (z - u) * (b - a) - 1e-8
                                                for (a, u), (b, v) in edges))

    def test_liner_clears_the_room(self):
        spec = facades.character(dict(facade="modern", parts=dict(head="arched", trim="classic")))
        head = heads.section("arched", 1.2, 1.8)
        trim, jamb = head.surround(spec, 0.1, 0.4, 0.07)
        self.assertEqual(jamb, 0)
        self.assertTrue(all(back >= -0.07 for _, _, back, _ in trim))
        self.assertGreater(max(z for _, shape, _, _ in trim for x, z in shape), head.height)

    def test_bands(self):
        ground, upper = two_storeys()["floors"]
        for name in looks.FACADES:
            for finish in looks.PARTS["upper"]:
                spec = facades.character(dict(facade=name, parts=dict(upper=finish)))
                bands = facing.bands(spec, ground, upper)
                self.assertEqual(bool(bands), spec["wall"] != spec["upper"])
                self.assertEqual(bands, facing.bands(spec, ground, upper))
                self.assertFalse(facing.bands(spec, ground, None))
                self.assertFalse(facing.bands(parts.storey(spec, False), upper, upper))
                self.assertEqual(parts.storey(spec, False)["wall"], spec["upper"])
        sp = facades.character(dict(facade="ege", parts=dict(upper_colour="bbccdd")))
        self.assertEqual(parts.storey(sp, False)["wall"], "fx_stone@bbccdd")
        self.assertTrue(facing.bands(sp, ground, upper))

    def test_gable_and_stone_courses(self):
        sp = facades.character(dict(facade="ege", parts=dict(roof="gable", upper="boards")))
        level = AVLU["floors"][0]
        roof = roofs.to_blender(facades.plan_roofs(level, sp)[0][1])
        pieces = list(facing.gable_meshes(roof, sp, facades.SLAB))
        self.assertEqual([p[0] for p in pieces], ["fx_boards", sp["surround"]] * 2)
        wall = laying.Face(0, 0, 0.6, 0.8, 5)
        opening = (1.12, -1.66, 0.6, -0.8, 1.6, 0.6, 2.5)
        wall.openings = (laying._seen(wall, opening),)
        head = heads.section("arched", 1.6, 1.9)
        stones = list(facing.cut_stones([wall], 0, 3, [(opening, head)]))
        self.assertTrue(stones)
        rows = laying.rows([wall], 0, 3, laying.STONE_ROW)
        for _, shape in stones:
            self.assertGreater(area(shape), 0)
            self.assertFalse(any(min(z for x, z in shape) < row < max(z for x, z in shape) for row in rows))
            for u, z in shape:
                self.assertGreaterEqual(math.hypot(u - 2, z - 1.7), 0.799)

    def test_course_above_the_lintel(self):
        wall = laying.Face(0, 0, 1, 0, 5)
        for height in (1.9, 1.95, 2.0, 2.05, 2.1):
            opening = (2.5, 0, 1, 0, 1.6, 0.6, 0.6 + height)
            wall.openings = (laying._seen(wall, opening),)
            head = heads.section("segment", 1.6, height)
            rows = laying.rows([wall], 0, 3, laying.STONE_ROW)
            laid = [s for s in laying.stones([wall], 0, 3) if abs(s[1] - 2.5) < 0.6 and s[2] > 2]
            cut = [shape for _, shape in facing.cut_stones([wall], 0, 3, [(opening, head)])]
            # The cut stones end where the whole courses above the window begin.
            self.assertAlmostEqual(max(z for shape in cut for x, z in shape) + laying.STONE_JOINT,
                                   min(z - h / 2 for _, _, z, _, h, _ in laid), places=5)
            self.assertTrue(any(abs(r - max(z for s in cut for x, z in s) - laying.STONE_JOINT) < 1e-6 for r in rows))

    def test_cut_corner(self):
        level = _chamfered()
        spec = facades.character(dict(facade="ege", parts=dict(head="arched", upper="brick")))
        inside = facing.interior(spec, level)
        d = math.sqrt(0.5)
        self.assertEqual(facing.outward(inside, 10, 3, -d, d, 6 * d, 0.2), (d, d))
        bands = facing.bands(spec, level, level)
        self.assertEqual(len(bands), 5)
        for (vertices, _), (following, _) in zip(bands, bands[1:] + bands[:1]):
            self.assertLess(math.dist(vertices[1], following[0]), 1e-6)
        self.assertEqual(bands, facing.bands(spec, level, level))

    def test_sidelight(self):
        spec = dict(head="arched")
        door = dict(kind="door", offset=1, width=1)
        light = dict(kind="window", offset=1.85, width=0.6)
        self.assertTrue(heads.near_light(spec, door, [door, light]))
        self.assertFalse(heads.near_light({}, door, [door, light]))
        self.assertFalse(heads.near_light(spec, door, [door, dict(light, offset=3)]))

    def test_photo(self):
        given = dict(head="arched", upper="boards")
        result = house_photo.checked(dict(base="konak", parts=given, colours=dict(upper_colour="ccaa88")))
        self.assertEqual(result["look"]["parts"], dict(given, upper_colour="ccaa88"))
        self.assertIn(dict(label="Üst kat duvarı", detail="Çıtalı boyalı ahşap", colour="ccaa88"), result["rows"])
        self.assertIn("Yarım kemer", [row["detail"] for row in result["rows"]])
