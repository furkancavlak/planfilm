"""The edited film: setup list, motion limits, build clock, explicit list, render and join."""

import contextlib
import copy
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm.agents import brief
from planfilm.__main__ import cli
from planfilm.agents.contract import ROOT, digest, read_plan, validate
from planfilm.building import showcase
from planfilm.camera import edit, explore, walk
from planfilm.engine import edit_selection, find_blender, render_edit, tour_options
from planfilm.shared import orient

SOURCE = ROOT / "examples" / "avlu.json"


def ege_plan():
    """The example house dressed like the owner's Ege film."""
    plan = read_plan(SOURCE)
    plan["look"] = {"facade": "ege", "floor": "walnut", "walls": "warm", "light": "golden"}
    plan["pack"] = "klasik"
    plan["opening"] = {"build": "staged", "camera": "auto"}
    return plan


class DefaultListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = ege_plan()
        cls.cuts = edit.setups(cls.plan)
        cls.turned = orient.canonical(cls.plan)[0]

    def test_count_and_length_fit_a_one_storey_house(self):
        self.assertTrue(10 <= len(self.cuts) <= 14, len(self.cuts))
        seconds = sum(s.frames for s in self.cuts) / edit.FPS
        self.assertTrue(40 <= seconds <= 56, seconds)  # with the way in and the evening at the end
        for s in self.cuts[:-1]:
            self.assertTrue(3 * 24 <= s.frames <= 6 * 24, (s.number, s.frames))
        self.assertEqual(self.cuts[-1].frames, 8 * 24)  # day turns into evening
        self.assertEqual([s.number for s in self.cuts], list(range(1, len(self.cuts) + 1)))

    def test_order_plan_build_finished_and_closing_exterior(self):
        subjects = [s.subject for s in self.cuts]
        self.assertEqual(subjects[0], "plan")
        builds = [i for i, k in enumerate(subjects) if k == "build"]
        self.assertTrue(3 <= len(builds) <= 5)
        self.assertEqual(builds, list(range(1, 1 + len(builds))))
        self.assertIn("exterior", subjects[len(builds) + 1 :])
        self.assertEqual(subjects[-1], "exterior")
        self.assertTrue(any(k == "room" for k in subjects))

    def test_titles_name_the_room_or_subject(self):
        rooms = self.plan["floors"][0]["rooms"]
        for s in self.cuts:
            self.assertTrue(s.title.strip() and s.title.isprintable())
            if s.subject == "room":
                self.assertEqual(s.title, rooms[s.room]["name"])
        self.assertEqual(self.cuts[0].title, "Kat planı")
        self.assertEqual(len({s.title for s in self.cuts}), len(self.cuts))

    def test_speed_turn_and_lens_limits(self):
        for s in self.cuts:
            speed, turn = edit.roughness(s)
            limit_speed, limit_turn = edit.LIMITS[s.outside]
            self.assertLessEqual(speed, limit_speed, s.title)
            self.assertLessEqual(turn, limit_turn, s.title)
            self.assertEqual({edit.pose(s, i).lens for i in range(s.frames)}, {s.lens})
            self.assertIn(s.move, edit.MOVES)
            # Eased: the first and last steps are far slower than the middle.
            first = math.dist(edit.pose(s, 0).eye, edit.pose(s, 1).eye)
            middle = math.dist(edit.pose(s, s.frames // 2).eye, edit.pose(s, s.frames // 2 + 1).eye)
            if middle > 1e-6:
                self.assertLess(first, middle * 0.05)

    def test_interiors_stay_in_their_room_and_never_cross_a_wall(self):
        level = self.turned["floors"][0]
        for s in self.cuts:
            if s.subject not in ("room", "detail"):
                continue
            self.assertFalse(s.outside)
            self.assertFalse(edit._crosses_wall(level, s.eye0, s.eye1, 0.05), s.title)
            if s.subject == "room":
                rects = edit._room_rects(level, level["rooms"][s.room])
                for i in range(s.frames):
                    self.assertTrue(edit._interior_free(level, rects, edit.pose(s, i).eye, 0.25, 0.25))

    def test_exteriors_clear_the_standing_house_and_trees(self):
        site = edit.Site(self.turned)
        for s in self.cuts:
            if s.subject not in ("build", "exterior"):
                continue
            for i in range(s.frames):
                frame = math.floor(edit.scene_time(s, i)) if s.subject == "build" else 10**6
                self.assertTrue(site.clear(frame, edit.pose(s, i).eye), (s.title, i))

    def test_the_whole_list_passes_its_own_checks(self):
        self.assertEqual(edit.problems(self.turned, self.cuts), [])
        edit.validate_edit(self.plan)

    def test_build_clock_runs_on_through_the_cuts(self):
        build = [s for s in self.cuts if s.subject in ("plan", "build")]
        self.assertEqual(build[0].scene0, 1)
        self.assertEqual(build[-1].scene1, edit.BUILD_END)
        times = []
        for a, b in zip(build, build[1:]):
            self.assertEqual(a.scene1, b.scene0)
        for s in build:
            rate = (s.scene1 - s.scene0) / s.frames
            self.assertTrue(edit.RATE[0] <= rate <= edit.RATE[1], rate)
            times.extend(edit.scene_time(s, i) for i in range(s.frames))
        self.assertTrue(all(b > a for a, b in zip(times, times[1:])))
        # Finished setups each own a static window after the whole build.
        finished = [s for s in self.cuts if s.subject not in ("plan", "build")]
        windows = [(s.scene0, s.scene1) for s in finished]
        self.assertTrue(all(a >= showcase.FRAMES for a, _ in windows))
        for (a, b), (c, _) in zip(windows, windows[1:]):
            self.assertLess(b, c)

    def test_no_jump_cuts_and_no_crossed_axis(self):
        for a, b in zip(self.cuts, self.cuts[1:]):
            self.assertFalse(edit._same_framing(a, b), (a.title, b.title))
            self.assertFalse(edit._crossed(a, b), (a.title, b.title))

    def test_events_partition_the_film(self):
        rows = edit.events(self.plan)
        self.assertEqual(rows[0]["start"], 1)
        for a, b in zip(rows, rows[1:]):
            self.assertEqual(b["start"], a["end"] + 1)
        self.assertEqual(rows[-1]["end"], edit.frames(self.plan))
        self.assertEqual([r["label"] for r in rows], [s.title for s in self.cuts])
        self.assertTrue(all(r["object"] == "shot" and r["move"] in edit.MOVES for r in rows))
        rooms = [r for r in rows if "room" in r]
        self.assertTrue(rooms)
        self.assertEqual(brief.film_length(self.plan, "edit"), rows[-1]["end"])

    def test_locate_and_middles(self):
        starts = edit.starts(self.cuts)
        for s, start, middle in zip(self.cuts, starts, edit.middles(self.cuts)):
            self.assertEqual(edit.locate(self.cuts, start), (s, 0))
            self.assertEqual(edit.locate(self.cuts, middle)[0], s)
        with self.assertRaises(ValueError):
            edit.locate(self.cuts, edit.frames(self.plan) + 1)

    def test_json_round_trip_keeps_every_setup(self):
        rows = json.loads(json.dumps(edit.to_json(self.cuts)))
        self.assertEqual(edit.from_json(rows), self.cuts)

    def test_the_uploaded_plan_is_not_modified(self):
        plan = ege_plan()
        before = copy.deepcopy(plan)
        edit.setups(plan)
        edit.events(plan)
        self.assertEqual(plan, before)

    def test_classic_build_names_its_beats_without_plaster(self):
        plan = ege_plan()
        del plan["opening"]
        titles = [s.title for s in edit.setups(plan)]
        self.assertNotIn("Sıva ve boya", titles)
        self.assertIn("Sıva ve boya", [s.title for s in self.cuts])


def explicit_plan(setups):
    plan = ege_plan()
    plan["edit"] = {"setups": setups}
    return plan


GOOD = [
    {"subject": "plan", "seconds": 3},
    {"subject": "build", "seconds": 4, "eye": [20, 17, 5.5], "target": [6, 4, 0.6],
     "move": "slide", "amount": -2, "title": "Duvarlar"},
    {"subject": "build", "seconds": 5, "eye": [6, 19, 2.3], "target": [6, 6, 1.1],
     "move": "pull", "amount": 2},
    {"subject": "exterior", "seconds": 4, "eye": [5.4, 15.5, 1.65], "target": [7.5, 8, 1.45],
     "move": "push", "amount": 2},
    {"subject": "room", "seconds": 5, "floor": 0, "room": 1, "move": "push", "amount": 0.5},
    {"subject": "room", "seconds": 4, "floor": 0, "room": 2},
]


class ExplicitListTests(unittest.TestCase):
    def test_a_given_list_is_resolved_in_order_with_defaults(self):
        plan = explicit_plan(copy.deepcopy(GOOD))
        validate(plan)
        cuts = edit.validate_edit(plan)
        self.assertEqual([s.subject for s in cuts], [g["subject"] for g in GOOD])
        self.assertEqual([s.frames for s in cuts], [72, 96, 120, 96, 120, 96])
        self.assertEqual(cuts[1].title, "Duvarlar")
        self.assertEqual(cuts[2].title, "İnşaat")
        self.assertEqual(cuts[4].title, "Salon")
        self.assertEqual(cuts[5].move, "static")
        # The plan settles the paper, the two builds share the rest of the build.
        self.assertEqual((cuts[0].scene0, cuts[0].scene1), (1, edit.PLAN_SETTLE))
        self.assertEqual(cuts[1].scene0, edit.PLAN_SETTLE)
        self.assertAlmostEqual(cuts[2].scene1, edit.BUILD_END)
        self.assertEqual([r["label"] for r in edit.events(plan)][4], "Salon")

    def test_structural_errors_are_named(self):
        cases = [
            ({"subject": "drone", "seconds": 3}, "subject"),
            ({"subject": "room", "seconds": 1, "floor": 0, "room": 1}, "süre"),
            ({"subject": "room", "seconds": 11, "floor": 0, "room": 1}, "süre"),
            ({"subject": "exterior", "seconds": 3, "eye": [1, 2, 3]}, "target gerekli"),
            ({"subject": "exterior", "seconds": 3, "eye": [1, 2], "target": [1, 2, 3]}, "eye"),
            ({"subject": "room", "seconds": 3, "floor": 0, "room": 99}, "oda"),
            ({"subject": "exterior", "seconds": 3, "eye": [1, 20, 2], "target": [1, 2, 1],
              "floor": 0}, "kat ve oda yalnız"),
            ({"subject": "room", "seconds": 3, "floor": 0, "room": 1, "move": "zoom"}, "hareket"),
            ({"subject": "room", "seconds": 3, "floor": 0, "room": 1, "lens": 200}, "objektif"),
            ({"subject": "room", "seconds": 3, "floor": 0, "room": 1, "title": ""}, "başlık"),
        ]
        for bad, words in cases:
            with self.subTest(bad=bad):
                plan = explicit_plan([GOOD[0], bad])
                with self.assertRaises(ValueError) as error:
                    validate(plan)
                self.assertIn("Kurgu çekimi 2", str(error.exception))
                self.assertIn(words, str(error.exception))

    def test_order_and_size_rules(self):
        with self.assertRaisesRegex(ValueError, "plan çekimi yalnız ilk"):
            validate(explicit_plan([GOOD[4], GOOD[0]]))
        with self.assertRaisesRegex(ValueError, "inşaat çekimleri bitmiş ev"):
            validate(explicit_plan([GOOD[0], GOOD[4], GOOD[1]]))
        with self.assertRaisesRegex(ValueError, "2–30 çekim"):
            validate(explicit_plan([GOOD[4]]))
        with self.assertRaisesRegex(ValueError, "240 saniye"):
            validate(explicit_plan([dict(GOOD[5], seconds=10)] * 25))
        with self.assertRaisesRegex(ValueError, "setups"):
            plan = ege_plan()
            plan["edit"] = ["Salon"]
            validate(plan)

    def test_a_build_too_short_for_the_clock_is_refused(self):
        plan = explicit_plan([GOOD[0], dict(GOOD[1], seconds=2), GOOD[4]])
        with self.assertRaisesRegex(ValueError, "inşaatın hızına"):
            edit.setups(plan)

    def test_motion_and_geometry_checks_refuse_the_job(self):
        fast = dict(GOOD[4], move="push", amount=8)
        with self.assertRaisesRegex(ValueError, "çok hızlı|duvar"):
            edit.validate_edit(explicit_plan([GOOD[0], fast]))
        # A camera pushed from the living room through the kitchen wall line.
        through = {"subject": "detail", "seconds": 8, "floor": 0, "room": 2,
                   "eye": [5.5, 5.0, 1.4], "target": [11, 5.0, 1.2], "move": "push", "amount": 3}
        with self.assertRaisesRegex(ValueError, "duvar"):
            edit.validate_edit(explicit_plan([GOOD[0], through]))
        inside = dict(GOOD[3], eye=[6, 4, 1.6], target=[6, 12, 1.4])
        with self.assertRaisesRegex(ValueError, "binanın içinden"):
            edit.validate_edit(explicit_plan([GOOD[0], inside, GOOD[4]]))
        same = [GOOD[0], GOOD[4], dict(GOOD[4], move="static", title="Salon 2")]
        with self.assertRaisesRegex(ValueError, "neredeyse aynı"):
            edit.validate_edit(explicit_plan(same))
        with self.assertRaises(ValueError):
            tour_options(explicit_plan([GOOD[0], fast]), "draft", presentation=True, edit=True)


class RenderAndJoinTests(unittest.TestCase):
    def setUp(self):
        # The plain film: grading, titles and music are tested in test_film_flow.py.
        self.plan = {**ege_plan(), "film": "sade"}
        self.cuts = edit.setups(self.plan)

    def fake_blender(self, work_seen):
        def run(cmd, cwd, log_path, timeout):
            script = Path(cmd[cmd.index("--python") + 1]).name
            args = cmd[cmd.index("--") + 1 :]
            work = Path(args[args.index("--work") + 1])
            work_seen.append((script, args))
            if script == "blend_tour.py":
                chosen = args[args.index("--setups") + 1].split(",") if "--setups" in args else None
                for s in self.cuts:
                    if chosen is None or str(s.number) in chosen:
                        folder = work / f"setup-{s.number:02}"
                        folder.mkdir(parents=True, exist_ok=True)
                        (folder / "done.json").write_text(json.dumps({"seconds": 1.5}))
            else:
                Path(args[args.index("--out") + 1]).write_bytes(b"mp4")
            return None

        return run

    def test_render_then_join_then_rerender_one_setup(self):
        seen = []
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("planfilm.engine.find_blender", return_value=Path("C:/blender/blender.exe")),
            patch("planfilm.engine._blender_run", side_effect=self.fake_blender(seen)),
            patch("planfilm.engine.check_motion", return_value=[960, 540]) as verify,
            # A film nobody rendered says nothing about this computer.
            patch("planfilm.film_style.SPEED_FILE", Path(tmp) / "film-speed.json"),
        ):
            result = render_edit(self.plan, tmp, "draft")
            self.assertEqual([script for script, _ in seen], ["blend_tour.py", "blend_join.py"])
            tour_args = seen[0][1]
            self.assertIn("--edit", tour_args)
            self.assertNotIn("--setups", tour_args)
            self.assertEqual(tour_args[tour_args.index("--width") + 1], "960")
            verify.assert_called_with(
                Path(result["work"]) / "film.mp4", 960, frames=result["frames"], fade=0
            )
            self.assertEqual(result["frames"], edit.frames(self.plan))
            self.assertEqual(result["events"], edit.events(self.plan))
            self.assertEqual(result["rendered"], [s.number for s in self.cuts])
            self.assertEqual(set(result["setupSeconds"].values()), {1.5})
            self.assertTrue((Path(tmp) / result["file"]).is_file())
            work = Path(result["work"])
            saved = edit.from_json(json.loads((work / "cuts.json").read_text(encoding="utf-8")))
            self.assertEqual(saved, self.cuts)
            # Only setup 4 is drawn again; every clip is joined again.
            seen.clear()
            again = render_edit(self.plan, tmp, "draft", work=work, setups=[4])
            self.assertEqual([script for script, _ in seen], ["blend_tour.py", "blend_join.py"])
            self.assertEqual(seen[0][1][seen[0][1].index("--setups") + 1], "4")
            self.assertEqual(again["rendered"], [4])
            self.assertNotEqual(again["file"], result["file"])
            # A changed plan or another quality may not reuse the work folder.
            changed = copy.deepcopy(self.plan)
            changed["name"] = "Başka"
            with self.assertRaisesRegex(ValueError, "plan sürümüne"):
                render_edit(changed, tmp, "draft", work=work, setups=[4])
            with self.assertRaisesRegex(ValueError, "plan sürümüne"):
                render_edit(self.plan, tmp, "final", work=work, setups=[4])
            with self.assertRaisesRegex(ValueError, "çalışma klasörünü"):
                render_edit(self.plan, tmp, "draft", setups=[4])

    def test_a_film_with_titles_does_not_start_without_their_font(self):
        seen = []
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("planfilm.engine._blender_run", side_effect=self.fake_blender(seen)),
        ):
            out, exe = Path(tmp) / "out", Path(tmp) / "blender.exe"
            with self.assertRaisesRegex(ValueError, "Inter yazı tipi"):
                render_edit(ege_plan(), out, "draft", blender=exe)
            self.assertEqual(seen, [])
            self.assertFalse(out.exists())
            # The plain film has no titles and needs no font.
            with (
                patch("planfilm.engine.check_motion", return_value=[960, 540]),
                patch("planfilm.film_style.SPEED_FILE", Path(tmp) / "film-speed.json"),
            ):
                render_edit(self.plan, out, "draft", blender=exe)
            self.assertEqual([script for script, _ in seen], ["blend_tour.py", "blend_join.py"])

    def test_quiet_log_keeps_progress_and_errors(self):
        from planfilm.engine import _blender_run

        script = (
            "import sys\n"
            "print('Fra:1 Mem:1M | Building BVH')\n"
            "print('PlanFilm kare 7')\n"
            "print('Time: 00:01')\n"
            "print('Hata: bir şey')\n"
            "sys.exit(3)\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            log.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "başarısız"):
                _blender_run([sys.executable, "-c", script], tmp, log, 60)
            self.assertEqual(log.read_text(encoding="utf-8").split("\n")[:2], ["PlanFilm kare 7", "Hata: bir şey"])
            with self.assertRaisesRegex(ValueError, "zaman aşımı"):
                _blender_run([sys.executable, "-c", "import time; time.sleep(30)"], tmp, log, 0.5)

    def test_setup_selection(self):
        self.assertIsNone(edit_selection(None, self.cuts))
        self.assertEqual(edit_selection([5, 2, 5], self.cuts), [2, 5])
        for bad in ([], [0], [len(self.cuts) + 1], ["3"], [True and 2.0]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                edit_selection(bad, self.cuts)

    def test_cli_rerender_needs_the_work_folder(self):
        argv = ["planfilm", "tour", str(SOURCE), "--out", "unused", "--edit"]
        with (
            patch("planfilm.__main__.read_plan", return_value=self.plan),
            patch("planfilm.engine.render_edit") as render,
        ):
            with patch.object(sys, "argv", [*argv, "--setup", "4"]), self.assertRaisesRegex(
                ValueError, "--work"
            ):
                cli()
            with patch.object(sys, "argv", [*argv, "--setup", "4", "--setup", "6", "--work", "w"]):
                cli()
            render.assert_called_once_with(self.plan, Path("unused"), "draft", work=Path("w"), setups=[4, 6])
            with (
                patch.object(sys, "argv", [*argv, "--walk"]),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                cli()

    @unittest.skipUnless(find_blender(), "Blender is not installed")
    def test_blender_encodes_each_setup_and_joins_the_clips_in_order(self):
        from PIL import Image

        import cv2

        colours = [(220, 40, 40), (40, 200, 60), (40, 60, 220)]
        lengths = [6, 4, 5]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            rows = []
            for n, (colour, frames) in enumerate(zip(colours, lengths), 1):
                folder = work / f"setup-{n:02}"
                folder.mkdir()
                for i in range(frames):
                    Image.new("RGB", (320, 180), colour).save(folder / f"{i + 1:04}.png")
                (folder / "done.json").write_text("{}")
                rows.append({"number": n, "frames": frames})
            (work / "cuts.json").write_text(json.dumps(rows))

            def join():
                subprocess.run(
                    [str(find_blender()), "--background", "--factory-startup", "--python-exit-code",
                     "1", "--python", str(ROOT / "planfilm/editing/blend_join.py"), "--", "--work", str(work),
                     "--cuts", str(work / "cuts.json"), "--out", str(work / "film.mp4"),
                     "--width", "320"],
                    check=True, capture_output=True, timeout=300,
                )

            def read(path):
                clip = cv2.VideoCapture(str(path))
                out = []
                while True:
                    ok, frame = clip.read()
                    if not ok:
                        clip.release()
                        return out
                    out.append(frame[90, 160][::-1].astype(int))

            join()
            for n, frames in enumerate(lengths, 1):
                self.assertEqual(len(read(work / f"setup-{n:02}.mp4")), frames)
                self.assertTrue((work / f"setup-{n:02}" / "middle.png").is_file())
                self.assertFalse((work / f"setup-{n:02}" / "0001.png").exists())
            film = read(work / "film.mp4")
            self.assertEqual(len(film), sum(lengths))
            expected = [c for c, k in zip(colours, lengths) for _ in range(k)]
            for got, want in zip(film, expected):
                self.assertEqual(int(max(range(3), key=lambda j: got[j])), max(range(3), key=lambda j: want[j]))
            # Re-render setup 2 only: its clip is re-encoded, the others are reused.
            first = (work / "setup-01.mp4").stat().st_mtime_ns
            folder = work / "setup-02"
            for i in range(4):
                Image.new("RGB", (320, 180), (230, 230, 40)).save(folder / f"{i + 1:04}.png")
            (folder / "done.json").write_text("{}")
            join()
            self.assertEqual((work / "setup-01.mp4").stat().st_mtime_ns, first)
            film = read(work / "film.mp4")
            self.assertEqual(len(film), sum(lengths))
            self.assertTrue(all(c[0] > 150 and c[1] > 150 for c in film[6:10]))


class LegacyGuardTests(unittest.TestCase):
    def test_plans_without_the_new_kind_keep_every_film(self):
        plan = read_plan(SOURCE)
        self.assertNotIn("edit", plan)
        validate(plan)
        self.assertEqual(walk.events(plan)[-1]["end"], brief.film_length(plan, "walk"))
        self.assertEqual(brief.film_length(plan, "walk"), 1200)
        self.assertEqual(brief.film_length(plan, "showcase"), showcase.FRAMES)
        self.assertEqual(brief.film_length(plan, "explore"), explore.events(plan)[-1]["end"])
        catalog = brief.opening_catalog()
        self.assertEqual(sorted(catalog["films"]), ["edit", "explore", "showcase", "walk"])
        self.assertEqual(catalog["cameraFilms"], ["explore", "showcase", "walk"])
        self.assertEqual(digest(plan), digest(read_plan(SOURCE)))

    def test_studio_request_and_brief_kind(self):
        from planfilm.studio.server import TOUR_VARIANTS, tour_mode

        self.assertIn("edit", TOUR_VARIANTS)
        self.assertEqual(tour_mode({"tour": True, "edit": True}), "edit")
        self.assertEqual(tour_mode({"tour": True, "walk": True}), "walk")
        self.assertEqual(brief.output_kind(brief.fold("Evi kurgu filmi olarak çek")), "edit")
        self.assertEqual(brief.output_kind(brief.fold("Plandan başlayıp evi gezdir")), "walk")

    def test_brief_prepares_the_edit_film_with_its_length(self):
        plan = ege_plan()
        result = brief.prepare(plan, "", {"kind": "edit"})
        settings = result["settings"]
        self.assertIsNone(result["issue"])
        self.assertEqual(settings["kind"], "edit")
        self.assertEqual(settings["frames"], edit.frames(plan))
        # The edited film has no opening camera: only the build is reported.
        self.assertEqual(settings["opening"], "staged")
        body, movie = brief.request(result)
        self.assertTrue(movie and body["tour"] and body["edit"])
        # The walk keeps its opening camera choice.
        plan["opening"] = {"build": "staged", "camera": "corner"}
        walk_settings = brief.prepare(plan, "", {"kind": "walk"})["settings"]
        self.assertIsInstance(walk_settings["opening"], dict)

    def test_draft_samples_fall_inside_the_film(self):
        from planfilm.agents import drafts

        plan = ege_plan()
        frames = drafts.samples({"kind": "edit", "frames": edit.frames(plan)}, plan)
        self.assertEqual(len(frames), 5)  # build, front, two rooms and the closing
        plain = {**plan, "film": "sade"}
        self.assertEqual(len(drafts.samples({"kind": "edit", "frames": edit.frames(plain)}, plain)), 3)
        self.assertTrue(all(1 <= f <= edit.frames(plan) for f in frames))


if __name__ == "__main__":
    unittest.main()
