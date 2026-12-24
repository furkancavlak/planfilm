"""The "Taş ev filmi" from the Studio side: shots, titles, music, request and pack."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from planfilm import agents, brief, edit, film_music, film_pack, film_shots, film_style, film_titles

ROOT = Path(__file__).resolve().parents[1]
AVLU = json.loads((ROOT / "examples/avlu.json").read_text(encoding="utf-8"))


def styled(plan=AVLU):
    return film_style.apply(plan)


class Shots(unittest.TestCase):
    def test_plain_edited_film_is_unchanged_by_the_style(self):
        self.assertNotEqual(edit.generated(AVLU), edit.generated(styled()))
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
        self.assertEqual(film_shots.hidden_trees(AVLU, cuts), [])


class Titles(unittest.TestCase):
    def test_titles_name_the_plan_and_end_in_the_closing(self):
        plan = styled()
        cuts = edit.setups(plan)
        rows = film_titles.titles(plan, cuts)
        text = json.dumps(rows, ensure_ascii=False, default=str)
        self.assertIn(film_titles.OPENING, text)
        self.assertIn(plan["name"].replace("•", "·"), text)

    def test_font_comes_with_blender_or_not_at_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(film_titles.font_file(Path(tmp) / "blender.exe"))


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
        self.assertEqual(set(settings["time"]), {"draft", "final"})

    def test_no_style_leaves_the_request_as_it_was(self):
        result = brief.prepare(AVLU, "", {"kind": "edit"})
        self.assertNotIn("film", result["plan"])
        self.assertIsNone(result["settings"]["film"])
        # "" takes a style off a plan that carries one.
        off = brief.prepare(styled(), "", {"film": "", "kind": "edit"})
        self.assertNotIn("film", off["plan"])

    def test_a_house_that_does_not_fit_is_told_why(self):
        two = json.loads(json.dumps(AVLU))
        two["floors"].append(json.loads(json.dumps(two["floors"][0])))
        reason = film_style.suitable(two)
        self.assertTrue(reason)
        with self.assertRaises(ValueError) as caught:
            brief.prepare(two, "", {"film": "tasev"})
        self.assertEqual(str(caught.exception), reason)
        with self.assertRaises(ValueError):
            brief.prepare(AVLU, "", {"film": "villa"})

    def test_offer(self):
        offer = brief.film_offer(AVLU)
        self.assertTrue(offer["suitable"])
        self.assertEqual(offer["frames"], edit.frames(styled()))
        self.assertGreater(offer["time"]["final"]["minutes"], offer["time"]["draft"]["minutes"])


class Speed(unittest.TestCase):
    def test_own_films_replace_the_usual_speed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local" / "speed.json"
            self.assertEqual(film_style.speeds(path)["draft"], (film_style.SPEED["draft"], False))
            film_style.note_speed("draft", 480, 240, path)
            self.assertEqual(film_style.speeds(path)["draft"], (2.0, True))
            film_style.note_speed("draft", 5, 10, path)  # a test clip says nothing about a film
            self.assertEqual(film_style.speeds(path)["draft"], (2.0, True))
            path.write_text("{broken", encoding="utf-8")
            self.assertFalse(film_style.speeds(path)["draft"][1])


class Pack(unittest.TestCase):
    def test_list_is_free_pinned_and_stays_in_its_folders(self):
        data = film_pack.listing()
        self.assertEqual(data["licence"], "CC0-1.0")
        self.assertEqual(len({f["path"] for f in data["files"]}), len(data["files"]))
        for row in data["files"]:
            film_pack._check(row["url"])
            film_pack.target(row["path"])
            self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(row["page"].startswith("https://polyhaven.com/a/"), row["page"])

    def test_paths_and_addresses_outside_the_list_are_refused(self):
        for path in ("assets/../x", "other/x", "assets/", "assets//x", "x"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                film_pack.target(path)
        for url in ("http://dl.polyhaven.org/a", "https://example.com/a", "file:///c:/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                film_pack._check(url)

    def fake(self, tmp, raw, digest=None):
        data = dict(
            files=[dict(path="assets/polyhaven/x/x.jpg", url="https://dl.polyhaven.org/x.jpg",
                        size=4, sha256=digest or hashlib.sha256(b"good").hexdigest(), page="p")],
            textures=[dict(id="x")], meta={},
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
                index = json.loads((Path(tmp) / "a" / film_pack.INDEX).read_text(encoding="utf-8"))
                self.assertEqual(index["sets"], [{"id": "x"}])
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
    def test_twelve_frames_cover_every_facade_and_pack(self):
        import sys

        sys.path.insert(0, str(ROOT / "tools"))
        import quality_board
        from planfilm import facades, packs

        rows = quality_board.cases()
        self.assertEqual(len({r[0] for r in rows}), 12)
        self.assertEqual({r[2] for r in rows}, set(facades.CHARACTERS))
        self.assertEqual({r[3] for r in rows}, set(packs.available()))
        for _, _, facade, pack, garden, subject in rows:
            plan = quality_board.dressed(AVLU, facade, pack, garden)
            agents.validate(plan)
            self.assertGreater(quality_board.frame_of(edit.setups(plan), subject), 0)


if __name__ == "__main__":
    unittest.main()
