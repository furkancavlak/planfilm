"""The finished film from the Studio side: shots, titles, music, request and pack."""

import ast
import hashlib
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import scene_plans

from planfilm.agents import contract as agents, brief
from planfilm import film_style, grading
from planfilm.furniture import film_pack, packs
from planfilm.camera import edit, film_shots
from planfilm.editing import music as film_music
from planfilm.building import facades, opened, staging
from planfilm.materials import looks, surfaces

ROOT = Path(__file__).resolve().parents[1]
AVLU = json.loads((ROOT / "examples/avlu.json").read_text(encoding="utf-8"))


def styled(plan=AVLU):
    return film_style.apply(plan)


class Shots(unittest.TestCase):
    def test_only_matching_floors_share_the_interior_search(self):
        plan = film_style.dress(AVLU)
        other = {**plan, "opening": "classic"}
        changed = json.loads(json.dumps(other))
        changed["floors"][0]["rooms"][1]["name"] += " A"
        expected = [edit.generated(p) for p in (plan, other, changed)]
        interiors = {}
        with patch.object(film_shots, "_interiors", wraps=film_shots._interiors) as search, \
                patch.object(edit, "Site", wraps=edit.Site) as site:
            actual = [edit.generated(p, interiors=interiors) for p in (plan, other, changed)]
        self.assertEqual(actual, expected)
        self.assertEqual(search.call_count, 2)
        self.assertEqual(site.call_count, 3)

    def test_every_plan_gets_the_finished_film_unless_it_asks_for_the_plain_one(self):
        plain = {**AVLU, "film": "sade"}
        self.assertNotEqual(edit.generated(AVLU), edit.generated(plain))
        self.assertEqual(
            [s.title for s in edit.generated(film_style.dress(AVLU))],
            [s.title for s in edit.generated(styled())],
        )
        self.assertNotIn(film_style.KEY, AVLU)

    def test_film_has_no_camera_problem_and_a_sensible_length(self):
        plan = styled()
        edit.validate_edit(plan)
        seconds = edit.frames(plan) / 24
        self.assertTrue(35 <= seconds <= 65, seconds)
        self.assertEqual(edit.setups(plan), edit.setups(styled()))

    def test_no_wood_tree_stands_between_a_camera_and_the_house(self):
        cuts = edit.setups(styled())
        site = edit.Site(styled())
        house = site.house
        front = [(x, house.front, 1.2) for x in (house.left, (house.left + house.right) / 2, house.right)]
        self.assertTrue(film_shots.blockers(site.trees, front, cuts), "the wood is all around")
        hidden = {tuple(p) for p in film_shots.hidden_trees(styled(), cuts)}
        left = [t for t in site.trees if tuple(t[:2]) not in hidden]
        self.assertEqual(film_shots.blockers(left, front, cuts), set())
        self.assertEqual(film_shots.hidden_trees({**AVLU, "film": "sade"}, cuts), [])

    def test_the_house_opens_once_between_the_outside_and_the_rooms(self):
        cuts = edit.setups(styled())
        found = [k for k, s in enumerate(cuts) if s.subject == "opened"]
        self.assertEqual(len(found), 1)
        k = found[0]
        self.assertEqual(cuts[k].frames, opened.frames(1))
        self.assertTrue(all(s.outside for s in cuts[:k]))
        self.assertNotIn("exterior", [s.subject for s in cuts[k:-1]])

    def test_a_classic_build_keeps_its_four_shots(self):
        cuts = edit.setups({**styled(), "opening": "classic"})
        build = [(s.title, s.frames, round(s.scene0)) for s in cuts if s.subject == "build"]
        self.assertNotIn("İlk tuğlalar", [title for title, _, _ in build])
        self.assertEqual(build[0], ("Duvarlar yükseliyor", 96, 62))

    def test_the_first_courses_are_seen_from_close_by(self):
        cuts = edit.setups(styled())
        close = next(s for s in cuts if s.title == "İlk tuğlalar")
        wide = cuts[cuts.index(close) + 1]
        self.assertEqual((close.scene0, close.scene1), staging.VIEWS[:2])
        self.assertEqual(wide.title, "Duvarlar yükseliyor")
        self.assertEqual(wide.scene0, close.scene1)
        self.assertLess(math.dist(close.eye0, close.target0), 0.5 * math.dist(wide.eye0, wide.target0))
        self.assertGreater(close.eye1[2], close.eye0[2])

    def test_closing_view_shows_the_planting_that_names_the_garden(self):
        for garden in ("lavanta", "vaha", "sonbahar"):
            plan = film_style.dress({**AVLU, "environment": garden, "site": {"pool": True}})
            site, last = edit.Site(plan), edit.setups(plan)[-1]
            near, _ = film_shots.signature(plan, site)
            seen = film_shots.spread(last.eye0, last.target0, last.lens, near + film_shots.box(site))
            with self.subTest(garden=garden):
                self.assertTrue(near)
                self.assertLess(max(-seen[0], seen[1], -seen[2], seen[3]), 1.0)

    def test_the_front_tree_leaves_the_house_open_in_every_view(self):
        for garden in ("lavanta", "vaha", "sonbahar", "koru", "avlu"):
            plan = film_style.dress({**AVLU, "environment": garden, "site": {"pool": True}})
            cuts, house = edit.setups(plan), edit.Site(plan).house
            spot = film_shots.tree_place(plan, cuts)
            shape = film_shots.environments.GARDENS[garden].trees[0]
            walls = [(house.left + (house.right - house.left) * i / 12, house.front, z)
                     for i in range(13) for z in (0.5, 1.5, 2.5)]
            for s in (s for s in cuts if s.subject == "exterior"):
                with self.subTest(garden=garden, shot=s.title):
                    share = film_shots.covered(s.eye0, (*spot, 4.6, shape), walls)
                    self.assertLessEqual(share, 0.10)

    def test_crowns_stay_outside_the_walls(self):
        outside, box = film_shots.environments.outside, (0, 0, 12, 8)
        self.assertEqual(outside((20, 4), box, 2.5), (20, 4))
        x, y = outside((13.5, -1.0), box, 2.5)
        self.assertAlmostEqual(math.hypot(x - 12, y), 2.5)
        self.assertGreater(x, 13.5)
        self.assertLess(y, -1.0)
        for garden, g in film_shots.environments.GARDENS.items():
            self.assertLessEqual(set(g.trees), set(film_shots.environments.CROWNS), garden)

    def test_a_tree_before_the_door_counts_as_covering(self):
        walls = [(x, 8.0, 1.5) for x in range(13)]
        self.assertGreater(film_shots.covered((6, 20, 1.6), (6, 14, 4.6, "broadleaf"), walls), 0.4)
        self.assertEqual(film_shots.covered((6, 20, 1.6), (30, 14, 4.6, "broadleaf"), walls), 0)

    def test_a_wardrobe_never_stands_before_the_room(self):
        plan = json.loads(json.dumps(AVLU))
        level = plan["floors"][0]
        room = next(i for i, r in enumerate(level["rooms"]) if r["kind"] == "bedroom")
        u, v, w, d = level["rooms"][room]["rect"]
        shot = next(s for s in edit.setups(film_style.dress(plan)) if s.subject == "room" and s.room == room)
        x, y, z = shot.eye0
        # A wardrobe halfway between the camera and the bed moves the camera.
        tx, ty = shot.target0[0], shot.target0[1]
        far = math.dist((x, y), (tx, ty))
        at = (x + (tx - x) * 1.1 / far, y + (ty - y) * 1.1 / far)
        level["items"].append(dict(kind="cabinet", rect=[at[0] - 0.3, at[1] - 0.3, 0.6, 0.6], rotation=0))
        blocked = film_shots.cinematography.blocked
        self.assertGreater(blocked(level, (x, y, z), edit.pose(shot, 0).yaw, shot.lens), 0.3)
        for s in edit.setups(film_style.dress(plan)):
            if s.subject == "room" and s.room == room:
                for i in (0, s.frames - 1):
                    p = edit.pose(s, i)
                    self.assertLess(blocked(level, p.eye, p.yaw, s.lens), 0.31)

    def test_an_upper_space_without_a_name_stays_part_of_the_house(self):
        from planfilm.building import facades, footprint

        two = scene_plans.two_storeys(AVLU)
        upper = two["floors"][1]
        self.assertEqual(footprint.unnamed(upper), [])
        gone = next(r for r in upper["rooms"] if r["kind"] == "bath")
        upper["rooms"].remove(gone)
        self.assertEqual(len(footprint.unnamed(upper)), 1)
        for got, want in zip(footprint.unnamed(upper)[0], gone["rect"]):
            self.assertAlmostEqual(got, want, delta=0.2)
        self.assertTrue(facades.lower_rooms(two["floors"][0], upper))
        dressed = film_style.dress(two)
        self.assertEqual(facades.lower_rooms(dressed["floors"][0], dressed["floors"][1]), [])
        self.assertEqual(len(upper["rooms"]), len(dressed["floors"][1]["rooms"]) - 1)
        self.assertEqual(film_style.dress(dressed), dressed)
        self.assertTrue(any("oda adı yok" in note for note in agents.inspect(two)["review"]))

    def test_a_real_setback_and_a_court_stay_open(self):
        from planfilm.building import facades, footprint

        walls = [[0, 0, 9, 0, 0.2], [9, 0, 9, 9, 0.2], [9, 9, 0, 9, 0.2], [0, 9, 0, 0, 0.2],
                 [3, 3, 6, 3, 0.2], [6, 3, 6, 6, 0.2], [6, 6, 3, 6, 0.2], [3, 6, 3, 3, 0.2]]
        rects = [[0, 0, 9, 3], [0, 6, 9, 3], [0, 3, 3, 3], [6, 3, 3, 3]]
        court = dict(walls=walls, openings=[], rooms=[dict(kind="living", name="A", rect=r) for r in rects])
        self.assertEqual(footprint.unnamed(court), [])
        # The upper storey ends at x = 7: beyond it there is neither room nor wall.
        upper = dict(scene_plans.two_storeys(AVLU)["floors"][1])
        upper["rooms"] = [r for r in upper["rooms"] if r["rect"][0] < 7]
        upper["walls"] = [[0, 0, 7, 0, 0.22], [7, 0, 7, 8, 0.22], [7, 8, 0, 8, 0.22], [0, 8, 0, 0, 0.22]]
        upper["openings"] = []
        self.assertEqual(footprint.unnamed(upper), [])
        self.assertTrue(facades.lower_rooms(AVLU["floors"][0], upper))

    def test_furniture_of_a_house_with_storeys_waits_for_the_roof(self):
        from planfilm.building import staging

        for count in (2, 3):
            clock = staging.timeline(count)
            self.assertGreater(staging.furnished(count), max(clock["roof"][1], clock["paint"][1]))

    def test_a_short_kitchen_run_between_bare_walls_is_left_out(self):
        plan = json.loads(json.dumps(AVLU))
        level = plan["floors"][0]
        for shot in edit.setups(film_style.dress(plan)):
            if shot.subject in ("room", "detail"):
                self.assertFalse(film_shots.poor(plan, shot), shot.title)
        x, y, w, d = next(r["rect"] for r in level["rooms"] if r["kind"] == "kitchen")
        level["items"] = [dict(kind="cabinet", rect=[x + 0.2, y + 0.2, 0.6, 0.6], rotation=0)]
        shot = film_shots.kitchen(plan, 72, (500, 572))
        self.assertTrue(shot is None or not film_shots.poor(plan, shot))

    def test_a_house_with_a_stair_shows_it_once_between_its_storeys(self):
        rooms = [
            dict(name="Merdiven", kind="stairs", rect=[0, 0, 2.4, 4]),
            dict(name="Hol", kind="hall", rect=[0, 4, 5, 4]),
        ]
        walls = [[0, 0, 2.4, 0, 0.2], [2.4, 0, 2.4, 4, 0.1], [0, 4, 5, 4, 0.1], [5, 4, 5, 8, 0.2],
                 [5, 8, 0, 8, 0.2], [0, 8, 0, 0, 0.2]]
        gap = [dict(wall=2, kind="passage", offset=0.9, width=1.4)]
        for turn, front in ((0, True), (180, False)):
            item = dict(kind="stairs", rect=[0.3, 0.4, 0.92, 3.16], rotation=turn)
            level = dict(name="Kat", height=3, walls=walls, openings=gap, rooms=rooms, items=[item])
            plan = dict(floors=[level, dict(level)])
            shot = film_shots.stair(plan, 72, (500, 572))
            # A flight whose foot is at the far wall cannot be entered from the hall.
            self.assertEqual(shot is not None, front)
        level["items"] = [dict(item, rotation=0)]
        shot = film_shots.stair(plan, 72, (500, 572))
        self.assertEqual((shot.floor, plan["floors"][0]["rooms"][shot.room]["name"]), (0, "Hol"))
        self.assertGreater(shot.eye0[1], 4)
        level["openings"] = []
        self.assertIsNone(film_shots.stair(dict(floors=[level, level]), 72, (500, 572)))
        self.assertIsNone(film_shots.stair(dict(floors=[dict(level, openings=gap)]), 72, (500, 572)))
        two = film_style.dress(scene_plans.two_storeys(AVLU))
        self.assertNotIn("Merdiven", [s.title for s in edit.setups(two)])

    def test_twin_storeys_are_not_shown_twice(self):
        two = scene_plans.two_storeys(AVLU)
        rooms = film_shots.chosen_rooms(two)
        kinds = [two["floors"][f]["rooms"][r]["kind"] for f, r in rooms]
        self.assertEqual(len(kinds), len(set(kinds)))
        self.assertEqual({f for f, _ in rooms}, {0, 1})
        floors = [s.floor for s in edit.setups(film_style.dress(two)) if s.floor is not None]
        self.assertEqual(floors, sorted(floors), "the film climbs the stairs once")
        self.assertNotIn("Pencereden bahçe", [s.title for s in edit.generated(styled())])


class Titles(unittest.TestCase):
    def test_titles_name_the_plan_and_end_in_the_closing(self):
        plan = styled()
        cuts = edit.setups(plan)
        rows = grading.titles(plan, cuts)
        text = json.dumps(rows, ensure_ascii=False, default=str)
        self.assertIn(grading.OPENING, text)
        self.assertIn(plan["name"].replace("•", "·"), text)

    def test_font_of_a_linked_blender(self):
        with tempfile.TemporaryDirectory() as tmp:
            fonts = Path(tmp) / "blender-4.5" / "4.5" / "datafiles" / "fonts"
            fonts.mkdir(parents=True)
            (fonts / "Inter.woff2").write_bytes(b"x")
            program = Path(tmp) / "blender-4.5" / "blender"
            program.write_bytes(b"x")
            link = Path(tmp) / "bin" / "blender"
            link.parent.mkdir()
            try:
                link.symlink_to(program)
            except OSError:
                self.skipTest("Windows allows links only with a special right")
            self.assertTrue(grading.font_file(link).endswith("Inter.woff2"))

    def test_font_comes_with_blender_or_not_at_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(grading.font_file(Path(tmp) / "blender.exe"))


class Music(unittest.TestCase):
    def test_music_is_as_long_as_the_cut_and_does_not_clip(self):
        total, reveal, closing, paper = film_music.times(edit.setups(styled()))
        self.assertTrue(0 < paper < reveal < closing < total)
        self.assertAlmostEqual(total, edit.frames(styled()) / 24, places=3)

    @unittest.skipUnless(os.getenv("PLANFILM_SLOW_TESTS"), "takes half a minute")
    def test_composed_track(self):
        times = film_music.times(edit.setups(styled()))
        track = np.asarray(film_music.compose(*times))
        self.assertLessEqual(float(np.abs(track).max()), 1.0)
        self.assertGreater(float(np.abs(track).mean()), 0.005)


class Request(unittest.TestCase):
    def test_style_answers_shot_look_light_and_garden(self):
        plan = brief.prepare(AVLU, "", {"film": "tasev"})["plan"]
        self.assertEqual(plan["film"], "tasev")
        self.assertEqual(plan["look"]["facade"], "ege")
        self.assertTrue(plan["site"]["pool"])
        agents.validate(plan)
        settings = brief.prepare(AVLU, "", {"film": "tasev"})["settings"]
        self.assertEqual(settings["kind"], "edit")
        self.assertEqual(set(settings["time"]), set(film_style.SPEED))

    def test_own_choices_get_the_same_film(self):
        result = brief.prepare(AVLU, "", {"kind": "edit"})
        self.assertNotIn("film", result["plan"])
        self.assertIsNone(result["settings"]["film"])
        self.assertEqual(result["plan"]["opening"], "staged")
        self.assertEqual(set(result["settings"]["time"]), set(film_style.SPEED))
        own = {**AVLU, "furnishing": "japandi"}
        self.assertNotIn("pack", brief.prepare(own, "", {"kind": "edit"})["plan"])
        self.assertNotIn("opening", brief.prepare(AVLU, "", {"kind": "walk"})["plan"])
        # "" takes a style off a plan that carries one.
        off = brief.prepare(styled(), "", {"film": "", "kind": "edit"})
        self.assertNotIn("film", off["plan"])

    def test_every_facade_garden_and_storey_count_is_accepted(self):
        two = scene_plans.two_storeys(AVLU)
        for plan in (AVLU, two, scene_plans.cut_corner(AVLU)):
            for facade in looks.FACADES:
                chosen = {"kind": "edit", "look": {"facade": facade}}
                with self.subTest(name=plan["name"], facade=facade):
                    result = brief.prepare(plan, "", chosen)
                    self.assertIsNone(result["issue"])
                    cuts = edit.validate_edit(result["plan"])
                    self.assertEqual(cuts[-1].subject, "exterior")
        self.assertEqual({s.floor for s in edit.setups(two) if s.subject == "room"}, {0, 1})
        with self.assertRaises(ValueError):
            brief.prepare(AVLU, "", {"film": "saray"})

    def test_the_villa_is_a_ready_made_film_like_the_stone_house(self):
        plan = brief.prepare(AVLU, "", {"film": "villa", "kind": "edit"})["plan"]
        self.assertEqual((plan["film"], plan["look"]["facade"], plan["opening"]), ("villa", "villa", "staged"))
        self.assertEqual(plan["site"]["pool"], True)
        edit.validate_edit(film_style.dress(plan))

    def test_offer(self):
        offer = brief.film_offer(AVLU)
        self.assertEqual(offer["frames"], edit.frames(film_style.dress(styled())))
        self.assertGreater(offer["time"]["final"]["minutes"], offer["time"]["draft"]["minutes"])
        self.assertNotIn("sade", brief.film_catalog())

    def test_offer_shares_interiors_only_within_one_request(self):
        with patch.object(edit, "_MEMO", {}), patch.object(film_style, "dress", side_effect=lambda p: p), \
                patch.object(film_shots, "_interiors", wraps=film_shots._interiors) as search:
            offer = brief.film_offer(AVLU)
            self.assertEqual(search.call_count, 1)
            edit._MEMO.clear()
            self.assertEqual(brief.film_offer(AVLU), offer)
            self.assertEqual(search.call_count, 2)


class Speed(unittest.TestCase):
    def test_own_films_replace_the_usual_speed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local" / "speed.json"
            self.assertEqual(film_style.speeds(path)["draft"], (film_style.SPEED["draft"], film_style.CARD))
            film_style.note_speed("draft", 480, 240, path)
            self.assertEqual(film_style.speeds(path)["draft"], (2.0, film_style.HERE))
            film_style.note_speed("draft", 5, 10, path)  # a test clip says nothing about a film
            self.assertEqual(film_style.speeds(path)["draft"], (2.0, film_style.HERE))
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(film_style.speeds(path)["draft"][1], film_style.CARD)


class Pack(unittest.TestCase):
    def test_every_facade_surface_comes_with_the_pack(self):
        # A texture that lies only on the maintainer's disk makes a film nobody else gets.
        source = (ROOT / "planfilm/materials/blend_cladding.py").read_text(encoding="utf-8")
        scans = next(
            ast.literal_eval(node.value) for node in ast.parse(source).body
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "SCANS"
        )
        used = {}
        for facade, choices in facades.CHARACTERS.items():
            kit = choices.get("kit") or {}
            behind = ["fx_dark_cladding"] if kit.get("slats") else []  # the boards behind the slats
            for value in [*choices.values(), *kit.values(), *behind]:
                name = value.split("@")[0] if isinstance(value, str) else None
                if name in scans:
                    used.setdefault(scans[name][0], set()).add(facade)
        records = surfaces.defaults()
        self.assertEqual({name: set(record["facades"]) for name, record in records.items()}, used)
        listed = {f["path"] for f in film_pack.listing()["files"]}
        for name, record in records.items():
            self.assertEqual(set(record["maps"]), set(surfaces.MAPS), name)
            self.assertEqual({f["path"] for f in record["files"]}, set(record["maps"].values()), name)
            self.assertLessEqual({"assets/" + f["path"] for f in record["files"]}, listed)

    def test_a_new_surface_is_only_a_new_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = dict(surfaces.records()["dark_planks"], id="tahta", kind="floor", facades=[], files=[])
            record["maps"] = {"color": "tahta/renk.jpg"}
            path = Path(tmp) / "tahta.json"
            path.write_text(json.dumps(record), encoding="utf-8")
            with patch.dict(os.environ, PLANFILM_SURFACES=tmp):
                self.assertIn("tahta", surfaces.records())
                self.assertNotIn("tahta", surfaces.defaults())
                self.assertEqual(film_pack.listing(surface="tahta")["files"], [])
                self.assertIsNone(surfaces.maps("tahta"))
                (Path(tmp) / "tahta").mkdir()
                (Path(tmp) / "tahta/renk.jpg").write_bytes(b"x")
                self.assertEqual(surfaces.maps("tahta"), ({"color": (Path(tmp) / "tahta/renk.jpg").resolve()}, 2.0))
                for key, bad in (("maps", {"color": "../x.jpg"}), ("kind", "ceiling"), ("size_m", [2])):
                    path.write_text(json.dumps({**record, key: bad}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "tahta"):
                        surfaces.records()
        with self.assertRaises(ValueError):
            film_pack.listing(surface="../x")

    def test_list_is_free_pinned_and_stays_in_its_folders(self):
        data = film_pack.listing()
        self.assertEqual(data["licence"], "CC0-1.0")
        self.assertEqual(len({f["path"] for f in data["files"]}), len(data["files"]))
        for row in data["files"]:
            film_pack._check(row["url"])
            film_pack.target(row["path"])
            self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
            theirs, ours = "https://polyhaven.com/a/", "https://github.com/furkancavlak/planfilm/releases/tag/"
            self.assertTrue(row["page"].startswith((theirs, ours)), row["page"])

    def test_one_download_serves_every_choice_and_one_model_is_its_own(self):
        every = {f["path"] for f in film_pack.listing()["files"]}
        for name in packs.shipped():
            self.assertLess({f["path"] for f in film_pack.listing(pack=name)["files"]}, every)
        sofa = film_pack.listing(model="Sofa_01")["files"]
        self.assertTrue(sofa and all("/Sofa_01/" in f["path"] for f in sofa))
        with self.assertRaises(ValueError):
            film_pack.listing(model="../x")

    def test_paths_and_addresses_outside_the_list_are_refused(self):
        for path in ("assets/../x", "other/x", "assets/", "assets//x", "x"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                film_pack.target(path)
        releases = "github.com/furkancavlak/planfilm/releases/download/"
        film_pack._check(f"https://{releases}v1/a.glb")
        for url in ("http://dl.polyhaven.org/a", "https://example.com/a", "file:///c:/a", f"http://{releases}v1/a",
                    "https://github.com/someone/planfilm/releases/download/v1/a", f"https://{releases}../../a",
                    "https://release-assets.githubusercontent.com/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                film_pack._check(url)

    def test_a_redirect_stays_with_the_two_sources(self):
        from urllib.request import Request

        start = Request("https://github.com/furkancavlak/planfilm/releases/download/v1/a.glb")
        follow = lambda url: film_pack._SameHost().redirect_request(start, None, 302, "Found", {}, url)
        self.assertEqual(follow("https://release-assets.githubusercontent.com/a?x=1").host,
                         "release-assets.githubusercontent.com")
        for url in ("http://release-assets.githubusercontent.com/a", "https://example.com/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                follow(url)

    def test_the_stone_house_set_comes_with_the_download(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                os.environ, PLANFILM_FURNITURE=tmp + "/own", PLANFILM_ASSETS=tmp + "/a"):
            self.assertEqual(film_style.pack("tasev"), "akdeniz")
            pack = packs.load({"pack": "tasev"})
            listed = {f["path"] for f in film_pack.listing()["files"]}
            needed = {spec["file"] for spec in pack["assets"].values()} | set(pack["images"].values())
            self.assertLessEqual({"assets/" + name for name in needed}, listed)
            for spec in pack["assets"].values():
                path = Path(tmp, "a", spec["file"])
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x")
            self.assertEqual(film_style.pack("tasev"), "tasev")

    def fake(self, tmp, raw, digest=None):
        data = dict(
            files=[dict(path="assets/polyhaven/x/x.jpg", url="https://dl.polyhaven.org/x.jpg",
                        size=4, sha256=digest or hashlib.sha256(b"good").hexdigest(), page="p")],
            meta={},
        )

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, _n):
                return raw

        return (
            patch.dict(os.environ, PLANFILM_ASSETS=str(Path(tmp) / "a"), PLANFILM_MATERIALS=str(Path(tmp) / "m")),
            patch.object(film_pack, "listing", return_value=data),
            patch.object(film_pack._OPENER, "open", return_value=Reply()),
        )

    def test_download_is_checked_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, c = self.fake(tmp, b"good")
            with a, b, c:
                self.assertFalse(film_pack.status()["ready"])
                self.assertTrue(film_pack.install()["ready"])
                own = film_pack.target("assets/polyhaven/x/x.jpg")
                own.write_bytes(b"mine, longer")
                with self.assertRaises(ValueError):
                    film_pack.install()
                self.assertEqual(own.read_bytes(), b"mine, longer")

    def test_a_changed_file_is_not_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, c = self.fake(tmp, b"evil")
            with a, b, c:
                with self.assertRaisesRegex(ValueError, "doğrulanamadı"):
                    film_pack.install()
                self.assertFalse(film_pack.target("assets/polyhaven/x/x.jpg").exists())


class Board(unittest.TestCase):
    def test_seventeen_frames_cover_every_facade_and_pack(self):
        import sys

        sys.path.insert(0, str(ROOT / "tools"))
        import quality_board
        from planfilm.building import facades

        rows = quality_board.cases()
        self.assertEqual(len({r[0] for r in rows}), 17)
        self.assertEqual({r[2] for r in rows}, set(facades.CHARACTERS))
        self.assertEqual({r[3] for r in rows}, set(packs.shipped()) - {"tasev"})
        for _, _, facade, pack, garden, subject in rows:
            plan = quality_board.dressed(AVLU, facade, pack, garden)
            agents.validate(plan)
            self.assertGreater(quality_board.frame_of(edit.setups(plan), subject), 0)


if __name__ == "__main__":
    unittest.main()
