"""The outside windows in the rhythm of another house (``look.windows``)."""

import copy
import unittest

from planfilm import film_style
from planfilm.agents import house_photo
from planfilm.agents.contract import validate
from planfilm.building import facades, villa, windows
from planfilm.materials import looks
from tests import houses
from tests.test_villa import AVLU, two_storeys

ROW = {"every": 2.6, "width": 1.0, "height": 1.6, "sill": 0.7}
WIDE = {"every": 6.0, "width": 5.0, "height": 2.3, "sill": 0.1}


def styled(plan, ground=ROW, upper=ROW, **parts):
    look = {"facade": "konak", "parts": {"roof": "hip", **parts}, "windows": {"ground": ground, "upper": upper}}
    return {**copy.deepcopy(plan), "look": looks.clean(look)}


def faces(level):
    rings = villa._rings(level)
    return villa.faces(level, rings, villa._solid(rings))


def lit(level):
    """Rooms with a window, by their place along each outside wall."""
    return {(face.along, face.at, windows._room_at(windows._rooms(level, face), (h[0] + h[1]) / 2)[:2])
            for face in faces(level) for h in face.holes if h[4] == "window"}


class Rows(unittest.TestCase):
    def test_any_house_keeps_its_doors_and_its_light(self):
        for seed in range(14):
            for size in (ROW, WIDE):
                plan = styled(houses.house(seed), size, size)
                made = windows.laid(plan)
                with self.subTest(seed=seed, wide=size is WIDE):
                    validate(made)
                    for old, new in zip(plan["floors"], made["floors"]):
                        self.assertEqual([o for o in old["openings"] if o["kind"] != "window"],
                                         [o for o in new["openings"] if o["kind"] != "window"])
                        self.assertLessEqual(lit(old), lit(new))
                        for face in faces(new):
                            for a, b in zip(face.holes, face.holes[1:]):
                                self.assertLess(a[1], b[0])

    def test_the_front_has_an_even_row_of_the_size_asked_for(self):
        plan = {"floors": [{"height": 3.0, "rooms": [{"name": "Salon", "kind": "living", "rect": [0, 0, 12, 6]}],
                            "walls": [[0, 0, 12, 0, 0.2], [12, 0, 12, 6, 0.2], [12, 6, 0, 6, 0.2], [0, 6, 0, 0, 0.2]],
                            "openings": [dict(wall=2, offset=4.0, width=5.0, kind="window", sill=0.1, height=2.3)]}]}
        level = windows.laid(styled(plan))["floors"][0]
        self.assertEqual([(o["width"], o["sill"], o["height"]) for o in level["openings"]], [(1.0, 0.7, 1.6)] * 5)
        middles = sorted(o["offset"] for o in level["openings"])
        for a, b in zip(middles, middles[1:]):
            self.assertAlmostEqual(b - a, 12.2 / 5, places=2)

    def test_the_front_door_keeps_its_number(self):
        plan = styled(two_storeys())
        level = plan["floors"][0]
        entry = plan["tour"]["entry"]
        level["openings"].insert(0, dict(wall=next(o["wall"] for o in level["openings"] if o["kind"] == "window"),
                                         offset=level["openings"][entry]["offset"], width=0.5, kind="window"))
        level["openings"].pop(0)
        made = windows.laid(plan)
        self.assertEqual(made["floors"][0]["openings"][made["tour"]["entry"]], level["openings"][entry])

    def test_only_the_film_has_the_new_windows(self):
        plan = film_style.apply(AVLU, "konak")
        plan["look"] = styled(AVLU)["look"]
        before = copy.deepcopy(plan)
        self.assertEqual([f["openings"] for f in film_style.settled(plan)["floors"]], [f["openings"] for f in AVLU["floors"]])
        self.assertNotEqual([f["openings"] for f in film_style.dress(plan)["floors"]], [f["openings"] for f in AVLU["floors"]])
        self.assertEqual(plan, before)
        del plan["look"]["windows"]
        self.assertIs(windows.laid(plan), plan)

    def test_bars_stay_inside_the_glass(self):
        for panes in ("halves", "cross", "grid"):
            for wide, high in ((0.6, 1.0), (1.0, 1.7), (4.0, 2.4)):
                rows = windows.bars(panes, wide, high)
                self.assertTrue(rows)
                for middle, foot, w, h in rows:
                    self.assertTrue(0 <= middle - w / 2 and middle + w / 2 <= wide and 0 < foot and foot + h < high)


class Look(unittest.TestCase):
    def test_a_layout_is_checked(self):
        good = {"facade": "konak", "windows": {"ground": ROW}}
        self.assertEqual(looks.clean(good)["windows"], {"ground": ROW})
        for windows_ in ({"attic": ROW}, {"ground": {**ROW, "width": 9}}, {"ground": {"every": 3}}, {"ground": {**ROW, "every": 0.9}},
                         {"ground": {**ROW, "sill": True}}, [], {"ground": {**ROW, "sill": float("nan")}}):
            with self.subTest(windows=windows_), self.assertRaises(ValueError):
                looks.clean({"facade": "konak", "windows": windows_})
        with self.assertRaises(ValueError):
            looks.clean({"windows": {"ground": ROW}})
        self.assertNotIn("windows", looks.merge(looks.clean(good), {"facade": "ege"}))
        self.assertIn("windows", looks.merge(looks.clean(good), {"light": "dusk"}))

    def test_the_count_of_a_photo_becomes_a_distance(self):
        read = {"front_width": 12, "ground": {"count": 3, "width": 1, "height": 1.7, "sill": 0.7},
                "upper": {"count": 4, "width": 1, "height": 1.6, "sill": 0.7}}
        found = house_photo.windows(read, door=True)
        self.assertEqual((found["ground"]["every"], found["upper"]["every"]), (3.0, 3.0))
        self.assertEqual(house_photo.windows(read)["ground"]["every"], 4.0)
        self.assertEqual(set(house_photo.windows({**read, "upper": None})), {"ground"})
        for wrong in (None, [], {}, {**read, "front_width": "wide"}, {**read, "front_width": 0}):
            self.assertEqual(house_photo.windows(wrong), {})
        looks.clean({"facade": "konak", "windows": house_photo.windows({**read, "ground": {"count": 1, "width": 90, "height": 9, "sill": -2}})})


class Front(unittest.TestCase):
    def test_columns_reach_the_roof_and_leave_the_door_free(self):
        plan = styled(two_storeys(), front="portico", gable="front")
        house = villa.house(plan)
        face, a, b, depth, piers = house.run
        lo, hi = house.door[:2]
        self.assertFalse([x for x in piers[1:-1] if lo < x < hi])
        high = sum(level["height"] for level in plan["floors"])
        columns = [p for p in house.shapes(0) if p[0] == "column"]
        self.assertEqual(len(columns), len(piers))
        for p in columns:
            self.assertGreater(p[5], high - 1)
        self.assertEqual(max(v[5] for v in house.volumes()) > high, True)

    def test_the_gable_ends_under_the_main_roof(self):
        from math import radians, tan

        for name, plan in (("avlu", AVLU), ("two", two_storeys())):
            for front in ("none", "portico"):
                with self.subTest(plan=name, front=front):
                    house = villa.house(styled(plan, front=front, gable="front", slope="low"))
                    self.assertTrue(house.crown)
                    x0, back, x1, _ = house.crown
                    main = facades.plan_roofs(house.floors[-1], house.roof)[0][1]
                    self.assertTrue(main.ok)
                    ridge = house.front_roof().ridge_z
                    planes = [face for face, tag in zip(main.faces, main.tags) if tag == "slope"]
                    height = max(self._at(main, f, (x0 + x1) / 2, back) for f in planes)
                    self.assertGreaterEqual(height + 1e-6, ridge)
                    self.assertLess((x1 - x0) / 2 * tan(radians(17)), 3.2)

    @staticmethod
    def _at(roof, face, x, y):
        """Height of a slope over a point of the plan, or 0 outside it."""
        from planfilm.building import roofs

        points = [roof.vertices[k] for k in face]
        if not roofs._in_face(x, y, [p[:2] for p in points]):
            return 0.0
        (nx, ny, nz), d = roofs.face_plane(points)
        return (d - nx * x - ny * y) / nz

    def test_a_portico_without_room_becomes_a_porch(self):
        for seed in range(12):
            for gable in ("none", "front"):
                house = villa.house(styled(houses.house(seed), front="portico", gable=gable))
                with self.subTest(seed=seed, gable=gable):
                    if not house:
                        continue
                    self.assertFalse(house.run and house.porch)
                    self.assertEqual(bool(house.run or house.porch), any(p[0] == "column" for p in house.shapes(0)))
                    if house.run and house.crown:
                        self.assertEqual((house.crown[0], house.crown[2]), house.run[1:3])
        house = villa.house(styled(AVLU, front="portico"))
        self.assertTrue(house.run)
        columns = [p for p in house.shapes(0) if p[0] == "column"]
        self.assertGreater(min(p[5] for p in columns), house.door[3])

    def test_a_flat_roof_has_no_gable(self):
        plan = styled(two_storeys(), gable="front")
        plan["look"]["parts"]["roof"] = "flat"
        self.assertIsNone(villa.house(plan).front_roof())


if __name__ == "__main__":
    unittest.main()
