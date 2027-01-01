"""look.facade: the exterior characters, their roofs and the wiring. No Blender needed."""

import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm.agents import brief, director
from planfilm.studio import server as studio
from planfilm.agents.contract import read_plan, validate
from planfilm.building import facades, footprint, laying, roofs
from planfilm.materials import looks

ROOT = Path(__file__).resolve().parents[1]
VILLA = ROOT / "local" / "opus-qa-1217" / "checks" / "revfinal" / "villa" / "model.json"


def avlu():
    return read_plan(ROOT / "examples" / "avlu.json")


def two_storey():
    """A 12 x 8 ground floor under a 7 x 8 upper floor: a 5 x 8 wing needs a lower roof."""
    walls = [[0, 0, 12, 0, 0.22], [12, 0, 12, 8, 0.22], [12, 8, 0, 8, 0.22], [0, 8, 0, 0, 0.22]]
    upper = [[0, 0, 7, 0, 0.22], [7, 0, 7, 8, 0.22], [7, 8, 0, 8, 0.22], [0, 8, 0, 0, 0.22]]
    return [
        dict(name="Zemin", height=3.0, walls=walls, openings=[],
             rooms=[dict(name="Salon", kind="living", rect=[0, 0, 12, 8])], items=[]),
        dict(name="Üst", height=3.0, walls=upper, openings=[],
             rooms=[dict(name="Oda", kind="bedroom", rect=[0, 0, 7, 8])], items=[]),
    ]


class LookTests(unittest.TestCase):
    def test_ten_characters_with_turkish_labels(self):
        self.assertEqual(set(looks.FACADES), {"modern", "ege", "bodrum", "iskandinav", "villa",
                                              "tasvilla", "japon", "ciftlik", "beton", "konak"})
        labels = {k: v["label"] for k, v in looks.catalog()["facade"].items()}
        self.assertEqual(labels, {"modern": "Modern", "ege": "Ege taş ev", "bodrum": "Bodrum",
                                  "iskandinav": "İskandinav", "villa": "Lüks villa", "tasvilla": "Taş villa",
                                  "japon": "Japon esintili villa", "ciftlik": "Modern çiftlik evi",
                                  "beton": "Beton villa", "konak": "Klasik konak"})
        for value in looks.catalog()["facade"].values():
            self.assertTrue(value["detail"].strip())
        self.assertEqual(set(facades.CHARACTERS), set(looks.FACADES))
        self.assertEqual(set(facades.SWATCHES), set(looks.FACADES))

    def test_clean_accepts_and_rejects(self):
        self.assertEqual(looks.clean({"facade": "ege", "light": "dusk"}), {"facade": "ege", "light": "dusk"})
        for bad in ("gotik", 3, None, ""):
            with self.assertRaises(ValueError):
                looks.clean({"facade": bad})

    def test_plan_validation(self):
        plan = avlu()
        plan["look"] = {"facade": "bodrum"}
        validate(plan)
        plan["look"] = {"facade": "barok"}
        with self.assertRaises(ValueError):
            validate(plan)

    def test_terrace_railings_and_piers_follow_the_character(self):
        rails = {k: sp["balustrade"] for k, sp in facades.CHARACTERS.items()}
        self.assertEqual(rails, {"modern": "glass", "ege": "iron", "bodrum": "solid", "iskandinav": "slats",
                                 "villa": "glass", "tasvilla": "solid", "japon": "slats", "ciftlik": "slats",
                                 "beton": "glass", "konak": "iron"})
        self.assertTrue(all(sp["pier"] in ("frame", "wall") for sp in facades.CHARACTERS.values()))
        self.assertGreater(facades.CHARACTERS["bodrum"].get("soft", 0), 0.02)
        self.assertNotIn("soft", facades.CHARACTERS["modern"])

    def test_character_lookup(self):
        self.assertIsNone(facades.character({}))
        self.assertIsNone(facades.character(None))
        self.assertIs(facades.character({"facade": "ege"}), facades.CHARACTERS["ege"])

    def test_every_character_names_known_materials(self):
        try:
            from planfilm.materials import blend_cladding
        except ImportError:
            blend_cladding = None
        names = set()
        for sp in facades.CHARACTERS.values():
            for value in [*sp.values(), *(sp.get("kit") or {}).values()]:
                if isinstance(value, str) and value.startswith("fx_"):
                    names.add(value.split("@")[0])
        self.assertTrue(names)
        if blend_cladding:
            self.assertTrue(names <= set(blend_cladding.RECIPES))
        else:
            source = (ROOT / "planfilm/materials/blend_cladding.py").read_text(encoding="utf-8")
            for name in names:
                self.assertIn(f'"{name}"', source)


class RoofTests(unittest.TestCase):
    def test_avlu_roofs(self):
        level = avlu()["floors"][0]
        kinds = {k: [(role, r.kind, r.ok) for role, r in facades.plan_roofs(level, sp)]
                 for k, sp in facades.CHARACTERS.items()}
        self.assertEqual(kinds["modern"], [("main", "flat", True)])
        self.assertEqual(kinds["ege"], [("main", "hip", True)])
        self.assertEqual(kinds["bodrum"], [("main", "flat", True)])
        self.assertEqual(kinds["iskandinav"], [("main", "gable", True)])

    def test_outline_reaches_the_outer_wall_face(self):
        outer, holes = facades.outline(avlu()["floors"][0])
        xs, ys = [p[0] for p in outer], [p[1] for p in outer]
        self.assertAlmostEqual(min(xs), -0.11, places=3)
        self.assertAlmostEqual(max(xs), 12.11, places=3)
        self.assertAlmostEqual(max(ys), 8.11, places=3)
        self.assertEqual(holes, [])

    def test_roof_heights_follow_the_storey(self):
        level = avlu()["floors"][0]
        _, roof = facades.plan_roofs(level, facades.CHARACTERS["ege"])[0]
        self.assertAlmostEqual(min(z for _, _, z in roof.vertices), level["height"] - 0.0, delta=0.4)
        self.assertGreater(roof.ridge_z, level["height"] + 1.0)
        pitch = [roofs.face_pitch([roof.vertices[i] for i in f])
                 for f, t in zip(roof.faces, roof.tags) if t == "slope"]
        self.assertTrue(all(abs(p - 24) < 0.5 for p in pitch))
        # Every sloped face has a downhill direction for the tile courses.
        self.assertTrue(all(d is not None for d, t in zip(roof.downhill, roof.tags) if t == "slope"))

    def test_the_slab_stays_behind_the_parapet_of_a_flat_roof(self):
        def reach(points):
            return [f(p[k] for p in points) for k in (0, 1) for f in (min, max)]

        for level in two_storey():
            outer, holes = facades.outline(level)
            for name in ("modern", "bodrum"):
                spec = facades.CHARACTERS[name]
                wall = reach(facades.roof_for(spec, outer, holes, level["height"]).vertices)
                slab = reach(facades.slab_rings(outer, holes, True)[0])
                for side, sign in enumerate((1, -1, 1, -1)):
                    inside = sign * (slab[side] - wall[side]) - spec["coping"]
                    self.assertAlmostEqual(inside, facades.SLAB_INSET, places=4)
            self.assertEqual(facades.slab_rings(outer, holes, False), [outer, *holes])

    def test_flat_parapet_heights(self):
        level = avlu()["floors"][0]
        for key in ("modern", "bodrum"):
            sp = facades.CHARACTERS[key]
            _, roof = facades.plan_roofs(level, sp)[0]
            self.assertAlmostEqual(roof.ridge_z, level["height"] + sp["parapet"] + sp["coping_thickness"])
            self.assertIn("parapet", roof.tags)

    def test_gable_falls_back_to_hip_then_flat(self):
        level = avlu()["floors"][0]
        sp = facades.CHARACTERS["iskandinav"]
        failed = roofs.Roof(ok=False, kind="gable", reason="test")
        with patch.object(facades.roofs, "gable", return_value=failed):
            self.assertEqual(facades.plan_roofs(level, sp)[0][1].kind, "hip")
            with patch.object(facades.roofs, "hip", return_value=roofs.Roof(ok=False, kind="hip")):
                roof = facades.plan_roofs(level, sp)[0][1]
        self.assertEqual(roof.kind, "flat")
        self.assertTrue(roof.ok)

    def test_lower_storey_outside_the_upper_gets_its_own_roof(self):
        ground, upper = two_storey()
        self.assertEqual(facades.plan_roofs(upper, facades.CHARACTERS["ege"])[0][0], "main")
        for key, kind in (("modern", "flat"), ("bodrum", "flat"), ("ege", "shed"), ("iskandinav", "shed")):
            found = facades.plan_roofs(ground, facades.CHARACTERS[key], upper)
            self.assertEqual([(role, r.kind, r.ok) for role, r in found], [("lower", kind, True)], key)
        _, shed = facades.plan_roofs(ground, facades.CHARACTERS["ege"], upper)[0]
        # The lean-to rises towards the upper storey (smaller x) and drains away from it.
        high = max(shed.vertices, key=lambda v: v[2])
        low = min(shed.vertices, key=lambda v: v[2])
        self.assertLess(high[0], low[0])
        xs = [v[0] for v in shed.vertices]
        # It ends in the upper storey's wall, whose faces are at 6.89 and 7.11: no part of it, and
        # no tile, is inside the upper rooms.
        self.assertAlmostEqual(min(xs), 7.05, places=2)
        self.assertGreater(max(xs), 12.5)
        # The slope stays under the sills of the upper windows.
        self.assertLessEqual(shed.ridge_z, 3.0 + 0.86)

    def test_a_lower_roof_in_a_corner_of_the_house_stays_out_of_it(self):
        ground, upper = two_storey()
        upper = dict(upper, rooms=[dict(name="Oda", kind="bedroom", rect=[0, 0, 7, 5])],
                     walls=[[0, 0, 7, 0, 0.22], [7, 0, 7, 5, 0.22], [7, 5, 0, 5, 0.22], [0, 5, 0, 0, 0.22]])
        for role, roof in facades.plan_roofs(ground, facades.CHARACTERS["ege"], upper):
            self.assertTrue(roof.ok)
            for x, y in [(3, 3), (0.2, 0.2), (6.8, 0.2), (6.8, 4.8), (0.2, 4.8)]:
                self.assertFalse(footprint.inside(roof.eave, x, y), (x, y))

    def test_a_storey_set_back_on_every_side_has_a_terrace_round_it(self):
        ground, upper = two_storey()
        box = [[2, 2, 8, 2, 0.22], [8, 2, 8, 6, 0.22], [8, 6, 2, 6, 0.22], [2, 6, 2, 2, 0.22]]
        corner = [[2, 2, 8, 2, 0.22], [8, 2, 8, 4, 0.22], [8, 4, 5, 4, 0.22], [5, 4, 5, 6, 0.22],
                  [5, 6, 2, 6, 0.22], [2, 6, 2, 2, 0.22]]
        for walls, rects in ((box, [[2, 2, 6, 4]]), (corner, [[2, 2, 6, 2], [2, 4, 3, 2]])):
            rooms = [dict(name=f"Oda {i}", kind="bedroom", rect=rect) for i, rect in enumerate(rects)]
            for name, spec in facades.CHARACTERS.items():
                with self.subTest(name=name, rooms=len(rects)):
                    found = facades.plan_roofs(ground, spec, dict(upper, rooms=rooms, walls=walls))
                    self.assertEqual([(role, roof.kind, roof.ok) for role, roof in found], [("lower", "flat", True)])
                    roof = found[0][1]
                    rings = roof.footprint
                    # The parapet stands along the outside only, not at the walls of the storey above.
                    raised = [v for v in roof.vertices if v[2] > 3.01]
                    self.assertTrue(raised)
                    self.assertFalse([v for v in raised if 1 < v[0] < 9 and 1 < v[1] < 7])
                    for x, y in [(3, 3), (2.2, 2.2), (4.8, 5.8), (7.8, 2.2)]:
                        self.assertFalse(footprint.inside(rings, x, y), (x, y))
                    for x, y in [(1, 1), (11, 4), (6, 7), *([(6.5, 5)] if walls is corner else [])]:
                        self.assertTrue(footprint.inside(rings, x, y), (x, y))
        self.assertEqual(facades.flat_spec(facades.CHARACTERS["ege"], "lower")["parapet_material"], "fx_stone")

    def test_tiles_end_at_the_wall_above(self):
        slope = [(0.0, 0.0), (4.0, 0.0), (4.0, 2.5), (0.0, 2.5)]
        free, walled = laying.tiles(slope), laying.tiles(slope, walled=True)
        self.assertEqual(len(free), len(walled))
        self.assertGreater(max(v for _, v in free) + laying.TILE_LENGTH, 2.6)
        self.assertLessEqual(max(v for _, v in walled) + laying.TILE_LENGTH, 2.54)

    def test_storey_fully_under_the_next_needs_no_roof(self):
        ground, upper = two_storey()
        ground = dict(ground, rooms=[dict(name="Salon", kind="living", rect=[0, 0, 7, 8])])
        self.assertEqual(facades.plan_roofs(ground, facades.CHARACTERS["ege"], upper), [])

    def test_terraces_stay_open(self):
        level = avlu()["floors"][0]
        level = copy.deepcopy(level)
        level["rooms"].append(dict(name="Teras", kind="terrace", rect=[12, 0, 3, 8]))
        outer, _ = facades.outline(level)
        self.assertLess(max(p[0] for p in outer), 12.2)

    @unittest.skipUnless(VILLA.exists(), "villa test plan not present")
    def test_villa_two_storeys(self):
        plan = json.loads(VILLA.read_text(encoding="utf-8-sig"))
        ground, upper = plan["floors"]
        for key, sp in facades.CHARACTERS.items():
            top = facades.plan_roofs(upper, sp)
            self.assertEqual(len(top), 1, key)
            self.assertTrue(top[0][1].ok, key)
            self.assertEqual(top[0][1].kind, {"modern": "flat", "bodrum": "flat", "ege": "hip",
                                              "iskandinav": "gable"}[key])
            # The ground floor lies under the upper floor: no lower roof.
            self.assertEqual(facades.plan_roofs(ground, sp, upper), [], key)
        # The open side terraces are not roofed.
        outer, holes = facades.outline(upper)
        self.assertLess(max(p[0] for p in outer), 19.9)
        self.assertEqual(holes, [])


class WiringTests(unittest.TestCase):
    def test_director_applies_a_facade_in_turkish(self):
        plan = avlu()
        out, applied, dropped, changes = director.apply(plan, {"look": {"facade": "ege"}}, plan)
        self.assertEqual(out["look"], {"facade": "ege"})
        self.assertIn("Cephe: Ege taş ev", applied)
        self.assertEqual(changes[0], dict(type="look", key="facade", before=None, after="ege"))
        out, applied, dropped, changes = director.apply(plan, {"look": {"facade": "gotik"}}, plan)
        self.assertNotIn("look", out)
        self.assertTrue(any("Cephe" in line for line in dropped))

    def test_studio_option_reaches_the_plan(self):
        plan = avlu()
        prepared = brief.prepare(plan, "Bahçeden yürüyüş", {"kind": "walk",
                                                            "look": {"facade": "iskandinav"}})
        self.assertEqual(prepared["plan"]["look"], {"facade": "iskandinav"})
        with self.assertRaises(ValueError):
            brief.prepare(plan, "Bahçeden yürüyüş", {"kind": "walk", "look": {"facade": "x"}})

    def test_no_gravel_roof_under_a_pitched_one(self):
        for name in facades.CHARACTERS:
            for roof in ("hip", "gable"):
                self.assertFalse(facades.terraced(facades.character(dict(facade=name, parts=dict(roof=roof)))), name)
            self.assertFalse(facades.terraced(facades.character(dict(facade=name, parts=dict(wall="brick"))))
                             and facades.character(dict(facade=name))["roof"] != "flat", name)
        self.assertTrue(facades.terraced(facades.character(dict(facade="modern"))))
        self.assertTrue(facades.terraced(facades.character(dict(facade="ege", parts=dict(roof="flat")))))

    def test_swatches(self):
        swatches = studio.look_swatches()["facade"]
        self.assertEqual(set(swatches), set(looks.FACADES))
        for tones in swatches.values():
            self.assertEqual(len(tones), 3)
            self.assertTrue(all(t.startswith("#") and len(t) == 7 for t in tones))


if __name__ == "__main__":
    unittest.main()
