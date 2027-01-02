"""Furniture packs: format, opt-in switch, slot mapping and the fit that keeps models in their rect."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm.agents import contract as agents
from planfilm.furniture import packs
from planfilm.agents.contract import read_plan
from planfilm.studio.server import EXAMPLE

ROOT = Path(__file__).resolve().parents[1]


class Format(unittest.TestCase):
    def test_shipped_packs_are_valid_and_named_after_their_file(self):
        names = packs.shipped()
        self.assertEqual(set(names), {"iskandinav", "klasik", "endustriyel", "akdeniz", "tasev"})
        for name in names:
            pack = packs.load({"pack": name})
            self.assertEqual(pack["id"], name)
            self.assertIn(pack["code_style"], agents.FURNISHINGS)
            for spec in pack["assets"].values():
                self.assertFalse(Path(spec["file"]).is_absolute())

    def test_check_rejects_unsafe_or_malformed_entries(self):
        good = packs.load({"pack": "klasik"})
        for mutate in (
            lambda p: p["assets"]["Sofa_01"].update(file="../../etc/x.gltf"),
            lambda p: p["assets"]["Sofa_01"].update(file="C:/x.gltf"),
            lambda p: p["assets"]["Sofa_01"].update(yaw_deg=45),
            lambda p: p["assets"]["Sofa_01"].update(mount="roof"),
            lambda p: p["slots"].update(sofa=["nope"]),
            lambda p: p["slots"].update(toaster=["Sofa_01"]),
            lambda p: p["palette"].update(walnut="red"),
            lambda p: p["palette"].update(nonsense="ffffff"),
            lambda p: p["finishes"].update(wall={"scan": "velvet"}),
            lambda p: p.update(format=2),
        ):
            broken = copy.deepcopy(good)
            mutate(broken)
            with self.assertRaises(ValueError):
                packs.check(broken)


class Records(unittest.TestCase):
    """A new piece is one new file; the user's own pieces stay in the user's folder."""

    def own(self, folder, key="kanepe", **change):
        record = dict(id=key, name="Kanepem", types=["sofa"], packs=["klasik"], file="kanepe.glb",
                      size_m=[2.0, 0.9, 0.8], source="own", licence="own") | change
        (Path(folder) / "models").mkdir(exist_ok=True)
        (Path(folder) / "models" / f"{key}.json").write_text(json.dumps(record), encoding="utf-8")

    def folder(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, PLANFILM_FURNITURE=tmp, PLANFILM_ASSETS=tmp + "/none"))
        return tmp

    def test_every_shipped_record_is_complete_and_free(self):
        self.folder()
        known = packs.models()
        self.assertGreater(len(known), 30)
        for name, record in known.items():
            with self.subTest(model=name):
                self.assertIn(record["licence"], ("CC0-1.0", "MIT"))
                # The stone house's own set has no thumbnails: Studio shows it as one choice.
                self.assertTrue(record["page"] and (record.get("preview") or record["packs"] == ["tasev"]))
                self.assertIn(record["file"], [row["path"] for row in record["files"]])
                self.assertTrue(set(record["packs"]) <= set(packs.shipped()))

    def test_one_new_record_joins_its_pack(self):
        folder = self.folder()
        before = packs.load({"pack": "klasik"})["slots"]["sofa"]
        self.own(folder)
        pack = packs.load({"pack": "klasik"})
        self.assertEqual(pack["slots"]["sofa"], [*before, "kanepe"])
        self.assertNotIn("kanepe", packs.load({"pack": "akdeniz"})["assets"])
        (Path(folder) / "kanepe.glb").write_bytes(b"x")
        self.assertEqual(packs.asset_path("kanepe.glb"), Path(folder).resolve() / "kanepe.glb")

    def test_an_own_pack_is_a_choice_and_cannot_replace_a_shipped_one(self):
        folder = self.folder()
        self.own(folder, packs=["evim"])
        self.own(folder, "Sofa_01", name="Sahte")
        (Path(folder) / "packs").mkdir()
        for name in ("evim", "klasik"):
            (Path(folder) / "packs" / f"{name}.json").write_text(
                json.dumps(dict(format=1, id=name, name="Benim", code_style="iskandinav")), encoding="utf-8")
        self.assertIn("evim", packs.available())
        self.assertNotIn("evim", packs.shipped())
        self.assertEqual(packs.load({"pack": "evim"})["slots"], {"sofa": ["kanepe"]})
        self.assertNotEqual(packs.load({"pack": "klasik"})["name"], "Benim")
        self.assertEqual(packs.models()["Sofa_01"]["licence"], "CC0-1.0")

    def test_a_broken_record_is_named(self):
        for change in (dict(types=["toaster"]), dict(file="../x.glb"), dict(licence=""), dict(id="baska"),
                       dict(files=[dict(path="a", url="http://x", size=1, sha256="0" * 64)])):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                self.own(tmp, **change)
                with patch.dict(os.environ, PLANFILM_FURNITURE=tmp), self.assertRaisesRegex(ValueError, "kanepe"):
                    packs.load({"pack": "klasik"})

    def test_every_dining_table_tells_how_high_things_stand_on_it(self):
        for name, record in packs.models().items():
            if "dining_table" in record.get("types", ()):
                with self.subTest(name):
                    self.assertIsNotNone(record.get("top"))
                    self.assertLessEqual(record["top"], record["size_m"][2])


class Switch(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(EXAMPLE)

    def test_without_the_key_nothing_is_loaded(self):
        self.assertNotIn("pack", self.plan)
        self.assertIsNone(packs.load(self.plan))
        agents.validate(self.plan)

    def test_validation_accepts_known_and_rejects_unknown_packs(self):
        for name in packs.available():
            agents.validate(dict(self.plan, pack=name))
        for bad in ("modern", "", None, 3, ["klasik"], "../klasik"):
            with self.assertRaises(ValueError):
                agents.validate(dict(self.plan, pack=bad))

    def test_load_reads_only_a_shipped_file_whatever_the_value(self):
        """JSON values were already refused by the old membership test; this pins the explicit
        str check and the stem lookup. Only Sneaky (not producible from JSON) told old from new."""
        class Sneaky(str):
            """A str that claims to equal every name (not reachable from JSON, but cheap to rule out)."""

            def __eq__(self, other):
                return True

            __hash__ = str.__hash__

        for bad in ("../klasik", "packs/klasik", "klasik\x00", "klasik.json", "KLASIK ",
                    None, 3, 3.0, True, ["klasik"], {"klasik": 1}, ("klasik",), Sneaky("../../x")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Mobilya paketi bulunamadı"):
                packs.load({"pack": bad})

    def test_named_styles_keep_their_code_palette(self):
        # The pack switch reads brass and ceramic from overrides; no style may set them.
        from planfilm.furniture.furnishings import palette_overrides

        for style in agents.FURNISHINGS:
            self.assertFalse({"brass", "ceramic"} & set(palette_overrides(style)), style)

    def test_contract_documents_the_key(self):
        text = (ROOT / "docs" / "contract.txt").read_text(encoding="utf-8")
        self.assertIn("plan-level pack value", text)


class Slots(unittest.TestCase):
    def setUp(self):
        self.level = read_plan(EXAMPLE)["floors"][0]

    def slots(self):
        return [packs.slot(self.level, i) for i in range(len(self.level["items"]))]

    def test_example_items_map_like_the_code_builder(self):
        kinds = [it["kind"] for it in self.level["items"]]
        slots = self.slots()
        self.assertEqual(slots[kinds.index("sofa")], "sofa")
        # The three chairs at the island are bar stools; the bedroom chair is a desk chair.
        self.assertEqual(slots[4:7], ["bar_stool"] * 3)
        self.assertEqual(slots[19], "desk_chair")
        self.assertEqual(slots[11], "coffee_table")
        # Kitchen runs, the sink, the wardrobe and wet rooms stay code-built.
        for i, kind in enumerate(kinds):
            if kind in ("counter", "sink", "toilet", "shower", "rug", "island"):
                self.assertIsNone(slots[i], kind)
        self.assertIsNone(slots[2])  # tall kitchen cabinet
        self.assertIsNone(slots[16])  # bedroom wardrobe

    def test_small_bedroom_cabinet_is_a_nightstand_and_lounge_chairs_are_armchairs(self):
        level = copy.deepcopy(self.level)
        level["items"].append(dict(kind="cabinet", rect=[11.2, 0.3, 0.45, 0.42], rotation=0))
        level["items"].append(dict(kind="chair", rect=[0.5, 5.5, 0.8, 0.8], rotation=0))
        level["items"].append(dict(kind="counter", rect=[8.0, 3.9, 1.2, 0.45], rotation=0))
        n = len(level["items"])
        self.assertEqual(packs.slot(level, n - 3), "nightstand")
        self.assertEqual(packs.slot(level, n - 2), "armchair")
        self.assertEqual(packs.slot(level, n - 1), "dresser")

    def test_desk_chair_and_kitchen_table_fall_back_to_their_neighbour_slot(self):
        pack = {"slots": {"dining_chair": ["a"], "dining_table": ["b"]}}
        self.assertEqual(packs.candidates(pack, "desk_chair"), ["a"])
        self.assertEqual(packs.candidates(pack, "kitchen_table"), ["b"])
        self.assertEqual(packs.candidates(pack, "sofa"), [])


class Fit(unittest.TestCase):
    def test_scale_stays_in_range_and_never_overruns(self):
        self.assertAlmostEqual(packs.fit((1.0, 0.5, 0.8), 1.1, 0.6), 1.1)
        self.assertAlmostEqual(packs.fit((1.0, 0.5, 0.8), 2.0, 0.55), 1.1)
        self.assertEqual(packs.fit((1.0, 0.5, 0.8), 3.0, 0.9), None)  # far too small
        self.assertEqual(packs.fit((1.0, 0.5, 0.8), 0.8, 0.5), None)  # needs 0.8 < 0.85
        self.assertAlmostEqual(packs.fit((1.0, 0.5, 0.8), 0.9, 0.5), 0.9)

    def test_height_limits(self):
        # A 0.64 m table may shrink to 0.55 m only if the shrink stays within range.
        self.assertIsNone(packs.fit((0.78, 0.76, 0.64), 1.23, 0.92, height=(0.3, 0.55)))
        self.assertAlmostEqual(packs.fit((1.0, 0.6, 0.6), 1.0, 0.6, height=(0.3, 0.55)), 0.55 / 0.6)
        self.assertIsNone(packs.fit((1.0, 0.6, 0.2), 1.0, 0.6, height=(0.3, 0.55)))

    def test_turnable_pieces_may_rotate_to_fit(self):
        level = {
            "rooms": [{"kind": "living", "rect": [0, 0, 5, 5]}],
            "items": [{"kind": "coffee", "rect": [1, 1, 0.6, 1.2], "rotation": 0}],
        }
        pack = {"slots": {"coffee_table": ["t"]}, "assets": {"t": {"size_m": [1.2, 0.6, 0.4]}}}
        choice = packs.choose(pack, level, 0)
        self.assertEqual(choice["asset"], "t")
        self.assertTrue(choice["turn"])
        level["items"][0]["kind"] = "tv"  # a TV unit has a front: no quarter turn
        pack["slots"] = {"tv_unit": ["t"]}
        self.assertIsNone(packs.choose(pack, level, 0)["asset"])

    def test_every_chosen_model_stays_inside_its_rect(self):
        plans = [read_plan(EXAMPLE)]
        villa = ROOT / "local/opus-qa-1217/checks/revfinal/villa/model.json"
        if villa.is_file():
            plans.append(json.loads(villa.read_text(encoding="utf-8-sig")))
        placed = 0
        for name in packs.available():
            pack = packs.load({"pack": name})
            for plan in plans:
                for level in plan["floors"]:
                    for i, item in enumerate(level["items"]):
                        choice = packs.choose(pack, level, i)
                        if choice["asset"] is None:
                            continue
                        placed += 1
                        x, y, w, d = item["rect"]
                        if item.get("rotation", 0) % 180:
                            w, d = d, w
                        if choice["turn"]:
                            w, d = d, w
                        sx, sy, sz = pack["assets"][choice["asset"]]["size_m"]
                        s = choice["scale"]
                        self.assertTrue(packs.LOW <= s <= packs.HIGH)
                        self.assertLessEqual(sx * s, w + 1e-9)
                        self.assertLessEqual(sy * s, d + 1e-9)
                        lo, hi = packs.HEIGHTS[choice["slot"]]
                        self.assertTrue(lo - 1e-9 <= sz * s <= hi + 1e-9)
        self.assertGreater(placed, 20)


if __name__ == "__main__":
    unittest.main()
