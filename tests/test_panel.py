"""What the Studio offers: the stone house, the garden switches and the sizes of the film."""

import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm import film_style
from planfilm.agents import brief
from planfilm.agents.contract import ROOT, read_plan, validate
from planfilm.camera import edit
from planfilm.furniture import packs
from planfilm.engine import EDIT_QUALITIES, TOUR_QUALITIES, tour_options
from planfilm.landscape import yard
from planfilm.studio.server import EXAMPLE, STATIC

from web_source import read
FILM = {"film": "tasev", "kind": "edit", "quality": "360p"}
# A small set for whole rooms: {model: (kind, size)}.
MODELS = {
    "kanepe": ("sofa", [2.0, 0.9, 0.8]), "yatak": ("double_bed", [1.6, 2.0, 1.0]), "masa": ("dining_table", [1.6, 0.9, 0.75]),
}


class Own(unittest.TestCase):
    """The furniture of the person who runs the tests does not count."""

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PLANFILM_FURNITURE=str(self.folder / "furniture"),
                                     PLANFILM_ASSETS=str(self.folder / "assets")))
        # The shipped set for whole rooms has its own test; these write a smaller one.
        for kind, source in (("packs", packs.FOLDER), ("models", packs.MODELS)):
            target = self.folder / "shipped" / kind
            target.mkdir(parents=True)
            for path in source.glob("*.json"):
                if path.stem != "tasev" and '"tasev"' not in path.read_text(encoding="utf-8"):
                    shutil.copyfile(path, target / path.name)
            self.enterContext(patch.object(packs, "FOLDER" if kind == "packs" else "MODELS", target))
        self.plan = read_plan(EXAMPLE)

    def full_set(self):
        sets, models, files = (self.folder / n for n in ("furniture/packs", "furniture/models", "assets/x"))
        for folder in (sets, models, files):
            folder.mkdir(parents=True)
        (sets / "tasev.json").write_text(json.dumps(
            dict(format=1, id="tasev", name="Taş ev", code_style="akdeniz", rooms="full")), encoding="utf-8")
        for name, (kind, size) in MODELS.items():
            (files / f"{name}.glb").write_bytes(b"glb")
            (models / f"{name}.json").write_text(json.dumps(
                dict(id=name, name=name, types=[kind], packs=["tasev"], file=f"x/{name}.glb", size_m=size,
                     source="own", licence="own")), encoding="utf-8")


class StoneHouse(Own):
    def test_the_set_for_whole_rooms_is_used_only_when_it_is_complete(self):
        self.assertEqual(film_style.pack("tasev"), "akdeniz")
        self.full_set()
        self.assertEqual(film_style.pack("tasev"), "tasev")
        self.assertEqual(film_style.apply(self.plan)["pack"], "tasev")
        self.assertEqual(brief.prepare(self.plan, "", FILM)["plan"]["pack"], "tasev")
        (self.folder / "assets/x/yatak.glb").unlink()
        self.assertEqual(film_style.pack("tasev"), "akdeniz")
        (self.folder / "furniture/packs/tasev.json").write_text("{", encoding="utf-8")
        self.assertEqual(film_style.pack("tasev"), "akdeniz")

    def test_a_set_the_plan_names_is_not_replaced(self):
        self.full_set()
        for name in ("akdeniz", "klasik"):
            self.assertEqual(brief.prepare({**self.plan, "pack": name}, "", FILM)["plan"]["pack"], name)

    def test_the_saved_plan_keeps_its_own_furniture(self):
        self.full_set()
        result = brief.prepare(self.plan, "", FILM)
        plan = result["plan"]
        self.assertIsNone(result["issue"])
        validate(plan)
        self.assertNotIn("yard", plan)
        self.assertEqual(plan["floors"], self.plan["floors"])
        film = film_style.dress(plan)
        self.assertNotEqual(film["floors"], self.plan["floors"])
        self.assertEqual(result["settings"]["frames"], edit.frames(film))
        self.assertIn("yard", film)

    def test_the_film_is_checked_without_the_pieces_of_the_set(self):
        # A set may lay kinds that are no plan furniture; validate() refuses those in a plan.
        self.full_set()
        plan = film_style.apply(self.plan)
        film = film_style.dress(plan)
        film["floors"][0]["items"].append({"type": "piano", "x": 1, "y": 1, "w": 1, "h": 1})
        with self.assertRaises(ValueError):
            validate(film)
        with patch.object(film_style, "dress", return_value=film), patch.object(edit, "validate_edit") as checked:
            self.assertEqual(tour_options(plan, "360p", presentation=True, edit=True), (640, 12))
        self.assertIs(checked.call_args.args[0], film)

    def test_kept_names_what_differs_from_the_stone_house(self):
        self.assertEqual(brief.kept(self.plan), [])
        self.assertEqual(brief.kept(film_style.apply(self.plan)), [])
        saved = {**self.plan, "film": "sade", "look": {"facade": "bodrum", "floor": "oak", "light": "dusk"},
                 "furnishing": "japandi", "environment": "koru"}
        self.assertEqual([k["key"] for k in brief.kept(saved)], ["film", "facade", "light", "furnishing", "environment"])
        self.assertEqual([k["key"] for k in brief.kept({**saved, "pack": "klasik"})][-2:], ["pack", "environment"])
        for row in brief.kept({**saved, "pack": "klasik"}):
            self.assertTrue(row["name"] and row["value"] and row["value"] != row["key"], row)

    def test_offer_tells_the_page_what_to_write_and_what_stays(self):
        offer = brief.film_offer(self.plan)
        self.assertEqual((offer["kept"], offer["own"], offer["garden"]), ([], None, False))
        self.assertEqual(offer["choices"], {"film": "tasev", "look": film_style.PRESETS["tasev"]["look"],
                                            "opening": "staged", "pack": "akdeniz"})
        validate({**self.plan, **offer["choices"]})
        self.assertEqual(brief.film_offer({**self.plan, "look": {"facade": "bodrum"}})["own"]["garden"], False)
        # A plan without an entrance has no film yet; the page still opens.
        shut = {k: v for k, v in self.plan.items() if k != "tour"}
        self.assertIsNone(brief.film_offer(shut)["time"])
        self.full_set()
        self.assertTrue(brief.film_offer(self.plan)["garden"])
        self.assertTrue(brief.film_offer({**self.plan, "site": {"garden": False}})["garden"])

    def test_every_ready_made_look_has_an_offer(self):
        offer = brief.film_offer(self.plan)
        self.assertEqual(list(offer["offers"]), list(film_style.PRESETS))
        self.assertEqual({k: v for k, v in offer.items() if k != "offers"}, offer["offers"]["tasev"])
        self.assertEqual(offer["offers"]["villa"]["choices"]["look"]["facade"], "villa")
        for one in offer["offers"].values():
            validate({**self.plan, **one["choices"]})

    def test_a_plan_with_the_villa_opens_on_it_and_may_change_to_the_stone_house(self):
        plan = film_style.apply(self.plan, "villa")
        offer = brief.film_offer(plan)
        self.assertEqual((offer["style"], offer["kept"], offer["own"]), ("villa", [], None))
        self.assertEqual(offer["offers"]["tasev"]["choices"]["look"]["facade"], "ege")
        rows = brief.kept({**plan, "environment": "koru"})
        self.assertEqual([k["key"] for k in rows], ["environment"])
        # Changing to the other look leaves no "current look" beside the two.
        self.assertIsNone(brief.film_offer({**plan, "environment": "koru"})["own"])

    def test_a_saved_plan_keeps_its_choices_when_sent_as_the_page_sends_them(self):
        saved = {**self.plan, "look": {"facade": "bodrum"}, "pack": "klasik", "environment": "koru"}
        sent = {"kind": "edit", "quality": "720p", **{k: saved[k] for k in ("look", "pack", "environment")}}
        plan = brief.prepare(saved, "", sent)["plan"]
        for key in ("look", "pack", "environment"):
            self.assertEqual(plan[key], saved[key])
        self.assertNotIn("film", plan)


class Garden(Own):
    def site(self, plan, **options):
        return brief.prepare(plan, "", {**FILM, **options})["plan"].get("site")

    def test_every_part_has_one_switch(self):
        parts = [p for _, group in film_style.GARDEN.values() for p in group]
        self.assertEqual(sorted(parts), sorted(yard.PARTS))
        self.assertEqual(set(brief.garden_catalog()), set(film_style.GARDEN))

    def test_everything_is_on_until_the_user_says_otherwise(self):
        self.assertEqual(self.site(self.plan), {"pool": True})
        self.assertEqual(self.site(self.plan, pool=False), {"pool": False})
        self.assertEqual(self.site(self.plan, without=["cat", "dog"]), {"pool": True, "without": ["dog", "cat"]})
        self.assertEqual(self.site(self.plan, garden=False, pool=True), {"pool": False, "garden": False})

    def test_the_plans_own_garden_stays_and_can_be_switched_on_again(self):
        plan = {**self.plan, "site": {"pool": False, "garden": False, "without": ["lights"]}}
        self.assertEqual(self.site(plan), plan["site"])
        self.assertEqual(self.site(plan, garden=True, pool=True, without=[]), {"pool": True})
        self.assertEqual(brief.prepare(plan, "", {"kind": "edit"})["plan"]["site"], plan["site"])

    def test_wrong_answers_are_refused(self):
        for bad in ({"garden": "no"}, {"pool": 1}, {"without": "dog"}, {"without": ["horse"]}, {"without": [["dog"]]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.site(self.plan, **bad)

    def test_the_preview_says_what_is_in_the_garden(self):
        self.full_set()

        def told(**options):
            return brief.prepare(self.plan, "", {**FILM, **options})["settings"]

        self.assertEqual(told()["garden"], {"planned": True, "off": []})
        self.assertTrue(told()["pool"])
        less = told(pool=False, without=["dog", "cat", "boots"])
        self.assertEqual(less["garden"], {"planned": True, "off": ["Havuz", "Köpek ve kedi"]})
        self.assertFalse(less["pool"])
        self.assertFalse(told(garden=False)["garden"]["planned"])


class Sizes(Own):
    def test_the_film_has_four_sizes_and_the_older_names(self):
        self.assertEqual({k: v[0] for k, v in film_style.SIZES.items()},
                         {"360p": 640, "720p": 1280, "1080p": 1920, "4k": 3840})
        for size, (width, samples) in film_style.SIZES.items():
            self.assertEqual(tour_options(self.plan, size, presentation=True, edit=True), (width, samples))
            with self.assertRaises(ValueError):
                tour_options(self.plan, size, walk=True)
        self.assertEqual(set(EDIT_QUALITIES), {*TOUR_QUALITIES, *film_style.SIZES})
        self.assertEqual(set(film_style.SPEED), set(EDIT_QUALITIES))
        for bad in ("8k", "cinema", None):
            with self.assertRaises(ValueError):
                tour_options(self.plan, bad, edit=True)

    def test_request_takes_a_size_for_the_film_only(self):
        ready = brief.prepare(self.plan, "", {**FILM, "quality": "4k"})
        self.assertEqual((ready["settings"]["quality"], ready["settings"]["width"]), ("4k", 3840))
        self.assertEqual(brief.request(ready)[0]["quality"], "4k")
        self.assertEqual(set(ready["settings"]["time"]), set(EDIT_QUALITIES))
        with self.assertRaises(ValueError):
            brief.prepare(self.plan, "", {"kind": "walk", "quality": "720p"})
        asked = brief.prepare(self.plan, "4K film olsun", {"kind": "edit"})
        self.assertEqual(asked["settings"]["quality"], "4k")
        self.assertFalse([w for w in asked["warnings"] if w.startswith("Özel ışık")])
        self.assertEqual(brief.prepare(self.plan, "", {"kind": "edit"})["settings"]["quality"], "draft")

    def test_time_comes_from_this_computer_as_soon_as_it_can(self):
        path, card = self.folder / "speed.json", film_style.SPEED
        self.assertEqual({b for _, b in film_style.speeds(path).values()}, {film_style.CARD})
        film_style.note_speed("360p", 2 * card["360p"] * 1000, 1000, path)
        known = film_style.speeds(path)
        self.assertEqual(known["360p"], (round(2 * card["360p"], 3), film_style.HERE))
        # Twice as slow at one size: twice as slow at the others until they are known.
        self.assertEqual(known["4k"], (round(2 * card["4k"], 3), film_style.SCALED))
        film_style.note_speed("4k", card["4k"] * 1000, 1000, path)
        self.assertEqual(film_style.speeds(path)["4k"], (card["4k"], film_style.HERE))
        self.assertEqual(film_style.speeds(path)["360p"], known["360p"])
        film_style.note_speed("8k", 100, 1000, path)
        self.assertNotIn("8k", film_style.speeds(path))
        path.write_text('{"4k": "fast", "360p": 0.001, "x": 3}', encoding="utf-8")
        self.assertEqual({b for _, b in film_style.speeds(path).values()}, {film_style.CARD})
        row = film_style.estimate(1200, {"4k": (6.0, film_style.SCALED)})["4k"]
        self.assertEqual(row, {"minutes": 120, "basis": "scaled", "measured": False})

    def test_room_frames_add_time_and_measured_films_pay_for_them_once(self):
        path = self.folder / "speed.json"
        path.write_text('{"720p": 3.2}', encoding="utf-8")
        table = film_style.speeds(path)
        self.assertEqual(table["720p"], (3.2, film_style.HERE))
        outside, mixed, inside = [film_style.estimate(1200, table, n) for n in (0, 480, 1200)]
        for size in table:
            self.assertLess(outside[size]["minutes"], mixed[size]["minutes"])
            self.assertLess(mixed[size]["minutes"], inside[size]["minutes"])
        self.assertEqual(outside["720p"]["minutes"], 64)
        film_style.note_speed("720p", 7200, 1200, path, rooms=480)
        again = film_style.estimate(1200, film_style.speeds(path), 480)
        self.assertEqual(again["720p"], dict(minutes=120, basis="here", measured=True))

    def test_offer_and_preview_count_the_actual_room_frames(self):
        preview = brief.prepare(self.plan, "", FILM)
        offer = brief.film_offer(self.plan)
        cuts = edit.setups(film_style.dress(preview["plan"]))
        rooms = sum(s.frames for s in cuts if s.room is not None and not s.outside)
        self.assertGreater(rooms, 0)
        times = film_style.estimate(sum(s.frames for s in cuts), film_style.speeds(), rooms)
        self.assertEqual(preview["settings"]["time"], times)
        self.assertEqual(offer["time"], times)

    def test_a_larger_film_never_looks_quicker(self):
        times = [film_style.SPEED[size] for size in film_style.SIZES]
        self.assertEqual(times, sorted(times))


class Page(unittest.TestCase):
    def test_only_the_stone_house_is_offered(self):
        flow = read("flow.js")
        self.assertIn("const ownStyles=false", flow)
        self.assertIn("if(!ownStyles)return [1,8,7]", flow)
        self.assertIn("if(!ownStyles)return styled()", read("scene.js"))
        editor = read("index.html")
        for tab in ("furnishing", "environment"):
            self.assertRegex(editor, rf'data-category="{tab}" hidden')
        for tab in ("look", "garden", "groups"):
            self.assertRegex(editor, rf'data-category="{tab}">')
        # The page names what a saved plan keeps.
        self.assertIn("Bu plan kayıtlı seçimlerini koruyor: ", flow)
        self.assertIn("Bu plan kayıtlı seçimlerini koruyor: ", read("design.js"))

    def test_sizes_and_their_source_are_named(self):
        flow = read("flow.js")
        listed = re.search(r"const sizes=labels\(\{(.*?)\}\)", flow, re.S)[1]
        self.assertEqual(re.findall(r"'(\w+)':", listed), list(film_style.SIZES))
        basis = re.search(r"const timeBasis=labels\(\{(.*?)\}\)\n", flow, re.S)[1]
        for name in (film_style.HERE, film_style.SCALED, film_style.CARD):
            self.assertRegex(basis, rf"\b{name}:'")

    def test_the_garden_module_is_served_and_shared(self):
        self.assertEqual(STATIC["/garden.js"], "garden.js")
        for page in ("scene.js", "design.js"):
            self.assertIn("from './garden.js'", read(page))
        self.assertNotIn("innerHTML", read("garden.js"))


if __name__ == "__main__":
    unittest.main()
