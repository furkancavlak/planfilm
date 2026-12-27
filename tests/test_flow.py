"""Offline coverage for the guided brief and the approval boundary."""

import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from planfilm.agents import brief, drafts
from planfilm.studio import reuse
from planfilm.agents.contract import digest, read_plan
from planfilm.studio.server import EXAMPLE, RevisionConflict, UploadPreview, Workspace


class Brief(unittest.TestCase):
    def setUp(self):
        self.plan = read_plan(EXAMPLE)

    def test_turkish_brief_and_matching_camera(self):
        original = copy.deepcopy(self.plan)
        result = brief.prepare(
            self.plan, "Japandi mobilyalar, EGE bahçesi. Plandan başlayıp gezdir.", {}
        )
        self.assertEqual(result["plan"]["furnishing"], "japandi")
        self.assertEqual(result["plan"]["environment"], "ege")
        self.assertEqual(result["settings"]["kind"], "walk")
        self.assertIsNone(result["issue"])
        job, movie = brief.request(result)
        self.assertTrue(job["walk"] and job["tour"] and movie)
        shot = brief.prepare(self.plan, "İskandinav tarzında mutfağı göster.", {})
        self.assertEqual(shot["settings"]["room"], "Açık mutfak")
        self.assertEqual(shot["settings"]["furnishing"], "iskandinav")
        self.assertNotEqual(shot["plan"]["floors"][0]["camera"], self.plan["floors"][0]["camera"])
        self.assertEqual(self.plan, original)

    def test_manual_options_and_unsupported_requests(self):
        result = brief.prepare(
            self.plan, "Japandi istemiyorum, gece olsun.", {"kind": "top", "furnishing": "retro"}
        )
        self.assertEqual(result["settings"]["kind"], "top")
        self.assertEqual(result["plan"]["furnishing"], "retro")
        self.assertTrue(result["warnings"])
        self.assertTrue(brief.prepare(self.plan, "30 saniyelik tanıtım videosu", {})["warnings"])
        self.assertTrue(brief.prepare(self.plan, "gezdir", {"quality": "cinema"})["issue"])
        with self.assertRaises(ValueError):
            brief.prepare(self.plan, "üstten görünüm", {"floor": 73})
        with self.assertRaises(ValueError):
            brief.prepare(self.plan, "  ", {})

    def test_picker_and_preview_use_identical_matches(self):
        for text, options in [
            ("Japandi, Ege bahçesi, sinematik salon", {}),
            ("Endüstriyel, İskandinav tarzda salon videosu", {"furnishing": "retro"}),
            ("Evi gezdir", {"environment": "avlu"}),
            ("", {"furnishing": "art-deco", "quality": "cinema"}),
            ("Lavanta bahçesi", {}),
            ("sinema kalitesinde çekim", {}),
            ("Ege bahçesi istemiyorum", {"furnishing": "minimal"}),
        ]:
            with self.subTest(text=text):
                matched = brief.suggest(dict(prompt=text, options=options))
                result = brief.prepare(self.plan, text, options)
                self.assertEqual(matched, {k: result["settings"][k] for k in matched})

    def test_style_without_text_is_a_real_interior(self):
        options = {"furnishing": "endustriyel", "environment": "ege", "quality": "cinema"}
        result = brief.prepare(self.plan, "", options)
        self.assertEqual(result["settings"]["kind"], "interior")
        self.assertEqual(result["settings"]["width"], 2304)
        self.assertEqual(result["plan"]["environment"], "ege")
        self.assertEqual(result["plan"]["furnishing"], "endustriyel")
        self.assertNotIn("environment", self.plan)
        self.assertEqual(brief.prepare(self.plan, "Japandi", {})["settings"]["kind"], "interior")

    def test_turkish_positive_and_negative_garden_instructions(self):
        result = brief.prepare(
            self.plan, "Lavanta eklemeni istiyorum, sessiz iç mekân klibi olsun", {}
        )
        self.assertEqual(result["settings"]["kind"], "clip")
        self.assertEqual(result["settings"]["environment"], "lavanta")
        self.assertFalse(result["warnings"])
        for verb in ("ekleme", "eklemeyin"):
            result = brief.prepare(self.plan, "Lavanta " + verb, {})
            self.assertNotEqual(result["settings"]["environment"], "lavanta")
            self.assertTrue(result["warnings"])

    def test_overrides_do_not_modify_text_or_geometry(self):
        result = brief.prepare(
            self.plan,
            "Japandi, Ege, sinematik salon",
            {"furnishing": "endustriyel", "environment": "lavanta", "quality": "draft"},
        )
        self.assertEqual(result["settings"]["furnishing"], "endustriyel")
        self.assertEqual(result["settings"]["environment"], "lavanta")
        self.assertEqual(result["settings"]["quality"], "draft")
        self.assertFalse(result["warnings"])
        for k in ["walls", "items", "openings", "rooms"]:
            self.assertEqual(self.plan["floors"][0][k], result["plan"]["floors"][0][k])

    def test_modes_match_engine(self):
        for kind in brief.TOURS | brief.CLIPS | brief.STILLS:
            with self.subTest(kind=kind):
                result = brief.prepare(self.plan, "film", {"kind": kind})
                self.assertIsNone(result["issue"])
                body, movie = brief.request(result)
                self.assertEqual(movie, kind not in brief.STILLS)
                self.assertEqual(bool(body.get("assembly")), kind == "assembly")
                self.assertEqual(bool(body.get("tour")), kind in brief.TOURS)
                samples = drafts.samples(result["settings"])
                self.assertEqual(len(samples), 3 if movie else 0)
                self.assertTrue(all(1 <= n <= result["settings"]["frames"] for n in samples))

    def test_full_house_and_explicit_override(self):
        r = brief.prepare(self.plan, "Retro veya Japandi mobilyalarla tüm odaları gezdir", {})
        self.assertEqual(r["settings"]["kind"], "explore")
        self.assertEqual(r["plan"]["furnishing"], "retro")
        self.assertTrue(r["warnings"])
        r = brief.prepare(self.plan, "Üst katta mutfağı göster", {"environment": "avlu"})
        self.assertEqual(r["plan"]["environment"], "avlu")
        self.assertTrue(r["warnings"])

    def test_look_option_is_validated_merged_and_reported(self):
        result = brief.prepare(self.plan, "Salonu göster", {"look": {"floor": "walnut"}})
        self.assertEqual(result["plan"]["look"], {"floor": "walnut"})
        self.assertEqual(result["settings"]["look"], {"floor": "walnut"})
        self.assertNotIn("look", self.plan)
        # Merged key by key over a look the plan already has.
        styled = dict(copy.deepcopy(self.plan), look={"floor": "oak", "walls": "sage"})
        choice = {"look": {"floor": "ash", "light": "dusk"}}
        result = brief.prepare(styled, "Salonu göster", choice)
        self.assertEqual(result["plan"]["look"], {"floor": "ash", "walls": "sage", "light": "dusk"})
        self.assertEqual(result["settings"]["look"], result["plan"]["look"])
        kept = brief.prepare(styled, "Salonu göster", {})["settings"]["look"]
        self.assertEqual(kept, styled["look"])
        self.assertEqual(brief.prepare(self.plan, "Salonu göster", {})["settings"]["look"], {})
        self.assertNotIn("look", brief.prepare(self.plan, "Salonu göster", {})["plan"])
        for bad in ({"light": "moon"}, {"floor": 1}, "walnut"):
            with self.subTest(look=bad), self.assertRaises(ValueError):
                brief.prepare(self.plan, "Salonu göster", {"look": bad})
        # Unknown keys are ignored, as in looks.clean.
        self.assertEqual(
            brief.prepare(self.plan, "Salon", {"look": {"sky": "x"}})["settings"]["look"], {}
        )
        # The suggest picker validates the same choice and keeps its own reply shape.
        picked = brief.suggest(dict(prompt="Salon", options={"look": {"floor": "oak"}}))
        self.assertNotIn("look", picked)
        with self.assertRaises(ValueError):
            brief.suggest(dict(prompt="Salon", options={"look": {"walls": "pink"}}))

    def test_chosen_light_drops_only_the_light_warning(self):
        special = "Özel ışık"
        night = brief.prepare(self.plan, "Gece salonu göster", {})
        self.assertTrue(any(special in w for w in night["warnings"]))
        lit = brief.prepare(self.plan, "Gece salonu göster", {"look": {"light": "night"}})
        self.assertFalse(any(special in w for w in lit["warnings"]))
        self.assertEqual(lit["plan"]["look"], {"light": "night"})
        sunset = brief.prepare(self.plan, "Güneş batarken salon", {"look": {"light": "golden"}})
        self.assertFalse(any(special in w for w in sunset["warnings"]))
        # Other unsupported requests still warn, and a floor choice alone keeps the warning.
        music = brief.prepare(self.plan, "Gece müzikli salon", {"look": {"light": "night"}})
        self.assertTrue(any(special in w for w in music["warnings"]))
        floor = brief.prepare(self.plan, "Gece salonu göster", {"look": {"floor": "oak"}})
        self.assertTrue(any(special in w for w in floor["warnings"]))

    def test_facade_option_reaches_the_plan_for_stills_and_films(self):
        for kind in ("iso", "showcase", "walk"):
            with self.subTest(kind=kind):
                result = brief.prepare(self.plan, "", {"kind": kind, "look": {"facade": "ege"}})
                self.assertEqual(result["plan"]["look"], {"facade": "ege"})
                self.assertEqual(result["settings"]["look"], {"facade": "ege"})
        with self.assertRaises(ValueError):
            brief.prepare(self.plan, "", {"kind": "iso", "look": {"facade": "gotik"}})

    def test_opening_option_reaches_only_its_films(self):
        staged = {"build": "staged", "camera": "corner"}
        for kind in sorted(brief.OPENING_FILMS):
            with self.subTest(kind=kind):
                result = brief.prepare(self.plan, "", {"kind": kind, "opening": staged})
                self.assertEqual(result["plan"]["opening"], staged)
                # The edited film has no opening camera: only its build is reported.
                shown = staged if kind in brief.OPENING_CAMERA_FILMS else "staged"
                self.assertEqual(result["settings"]["opening"], shown)
                self.assertIsNone(result["issue"])
                body, movie = brief.request(result)
                self.assertTrue(movie)
                self.assertEqual(body["plan"]["opening"], staged)
                short = brief.prepare(self.plan, "", {"kind": kind, "opening": "staged"})
                self.assertEqual(short["plan"]["opening"], "staged")
                # The default object form is stored compactly.
                compact = {"kind": kind, "opening": {"build": "staged", "camera": "auto"}}
                self.assertEqual(brief.prepare(self.plan, "", compact)["plan"]["opening"], "staged")
                plain = brief.prepare(self.plan, "", {"kind": kind})
                if kind == "edit":  # the finished film shows the house being built
                    self.assertEqual(plain["settings"]["opening"], "staged")
                    continue
                self.assertNotIn("opening", plain["plan"])
                self.assertEqual(plain["settings"]["opening"], "classic")
        for kind in ("iso", "interior", "top", "orbit", "clip", "assembly", "tour", "exterior"):
            with self.subTest(kind=kind):
                result = brief.prepare(self.plan, "", {"kind": kind, "opening": "staged"})
                self.assertNotIn("opening", result["plan"])
                self.assertIsNone(result["settings"]["opening"])
        for bad in ("slow", {"build": "classic", "camera": "corner"},
                    {"camera": "drone"}, {"seed": -1}, 7):
            with self.subTest(opening=bad), self.assertRaises(ValueError):
                brief.prepare(self.plan, "", {"kind": "walk", "opening": bad})
        picked = brief.suggest(dict(prompt="", options={"kind": "walk", "opening": "staged"}))
        self.assertNotIn("opening", picked)
        with self.assertRaises(ValueError):
            brief.suggest(dict(prompt="", options={"kind": "walk", "opening": "fast"}))

    def test_pack_option_reaches_stills_and_films(self):
        for kind in ("interior", "iso", "clip", "walk", "showcase"):
            with self.subTest(kind=kind):
                result = brief.prepare(self.plan, "", {"kind": kind, "pack": "klasik"})
                self.assertEqual(result["plan"]["pack"], "klasik")
                self.assertEqual(result["settings"]["pack"], "klasik")
                self.assertIsNone(result["issue"])
                self.assertEqual(brief.request(result)[0]["plan"]["pack"], "klasik")
        plain = brief.prepare(self.plan, "", {"kind": "iso"})
        self.assertNotIn("pack", plain["plan"])
        self.assertIsNone(plain["settings"]["pack"])
        # A pack the plan already carries is kept and reported; the user's choice wins.
        carried = dict(copy.deepcopy(self.plan), pack="akdeniz")
        self.assertEqual(brief.prepare(carried, "", {"kind": "iso"})["settings"]["pack"], "akdeniz")
        chosen = brief.prepare(carried, "", {"kind": "iso", "pack": "endustriyel"})
        self.assertEqual(chosen["plan"]["pack"], "endustriyel")
        for bad in ("modern", 3, {}, "../klasik"):
            with self.subTest(pack=bad), self.assertRaises(ValueError):
                brief.prepare(self.plan, "", {"kind": "iso", "pack": bad})
        picked = brief.suggest(dict(prompt="", options={"pack": "klasik"}))
        self.assertNotIn("pack", picked)
        with self.assertRaises(ValueError):
            brief.suggest(dict(prompt="", options={"pack": "x"}))

    def test_pack_catalog_marks_missing_models(self):
        from planfilm.furniture import packs

        # Packs of the person who runs the tests do not count.
        own = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, PLANFILM_FURNITURE=own))
        cat = brief.pack_catalog()
        self.assertEqual(set(cat), set(packs.available()))
        self.assertEqual(
            {k: v["label"] for k, v in cat.items()},
            {"iskandinav": "Sıcak modern", "klasik": "Klasik takım",
             "endustriyel": "Endüstriyel loft", "akdeniz": "Akdeniz yazlık", "tasev": "Taş ev"},
        )
        for value in cat.values():
            self.assertTrue(value["detail"].endswith("."))
            self.assertGreater(value["models"], 0)
        with tempfile.TemporaryDirectory() as empty, \
                patch.object(packs, "asset_root", lambda: __import__("pathlib").Path(empty)):
            bare = brief.pack_catalog()
        for value in bare.values():
            self.assertEqual(value["present"], 0)
            self.assertIs(value["downloaded"], False)

    def test_opening_catalog_and_labels(self):
        cat = brief.opening_catalog()
        self.assertEqual(cat["films"], ["edit", "explore", "showcase", "walk"])
        self.assertEqual(cat["cameraFilms"], ["explore", "showcase", "walk"])
        self.assertEqual([v["label"] for v in cat["builds"].values()], ["Klasik", "Kademeli inşa"])
        self.assertEqual([v["label"] for v in cat["cameras"].values()],
                         ["Otomatik", "Cephe", "Giriş", "Köşe", "Kuşbakışı"])
        self.assertEqual(list(cat["cameras"]), ["auto", "facade", "entrance", "corner", "overhead"])
        for group in ("builds", "cameras"):
            for value in cat[group].values():
                self.assertTrue(value["detail"].endswith("."))
        self.assertEqual(brief.opening_label({"build": "staged", "camera": "corner"}),
                         "Kademeli inşa · Köşe kamerası")
        self.assertEqual(brief.opening_label("staged"), "Kademeli inşa")
        self.assertEqual(brief.opening_label("classic"), "Klasik")

    def test_film_length_and_samples_follow_a_longer_opening(self):
        """A retimed staged opening that lengthens the film moves length and samples."""
        from planfilm.building import showcase
        from planfilm.camera import walk

        extra = 96
        real_showcase, real_walk = showcase.events, walk.events

        def longer(rows):
            out = []
            for row in rows:
                row = dict(row)
                if row["start"] > 48:
                    row["start"] += extra
                if row["end"] >= 48:
                    row["end"] += extra
                out.append(row)
            return out

        for kind, module, real in (("showcase", showcase, real_showcase),
                                   ("walk", walk, real_walk)):
            with self.subTest(kind=kind):
                before = brief.prepare(self.plan, "", {"kind": kind})
                first = drafts.samples(before["settings"], before["plan"])
                with patch.object(module, "events", lambda plan, real=real: longer(real(plan))):
                    after = brief.prepare(self.plan, "", {"kind": kind, "opening": "staged"})
                    moved = drafts.samples(after["settings"], after["plan"])
                self.assertEqual(after["settings"]["frames"], before["settings"]["frames"] + extra)
                fixed = 2 if kind == "showcase" else 1
                if kind == "showcase":
                    # The furnished first frame depends on the opening: compare it with
                    # the same staged opening on the unchanged timeline.
                    staged = brief.prepare(self.plan, "", {"kind": kind, "opening": "staged"})
                    first = drafts.samples(staged["settings"], staged["plan"])
                self.assertEqual(moved[:fixed], [n + extra for n in first[:fixed]])
        # Today's numbers are unchanged.
        showcase_now = brief.prepare(self.plan, "", {"kind": "showcase"})
        self.assertEqual(showcase_now["settings"]["frames"], showcase.FRAMES)
        self.assertEqual(drafts.samples(showcase_now["settings"], showcase_now["plan"]),
                         [133, 332, 530])
        walk_now = brief.prepare(self.plan, "", {"kind": "walk"})
        self.assertEqual(drafts.samples(walk_now["settings"], walk_now["plan"])[:2], [155, 362])

    def test_without_route_can_still_edit(self):
        self.plan.pop("tour")
        self.assertTrue(brief.prepare(self.plan, "yürüyüş", {})["issue"])
        self.assertIsNone(brief.prepare(self.plan, "üstten görsel", {})["issue"])


class Approval(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        with patch("planfilm.studio.server.local_models", return_value=[]):
            self.ws = Workspace(folder)
        self.ws.exe = "blender"
        self.flow = self.ws.flow
        self.rev = digest(self.ws.data["plan"])
        self.body = {"source": "example", "prompt": "Minimal mobilyalarla kurulum animasyonu"}

    def ticket(self):
        return self.flow.preview(self.body, self.rev)["ticket"]

    def test_preview_does_not_commit_and_finish_uses_exact_plan_once(self):
        preview = self.flow.preview(self.body, self.rev)
        ticket = preview["ticket"]
        preview["plan"]["name"] = "Don't trust browser"
        with patch("planfilm.agents.drafts.render", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                self.flow.frames(ticket, self.rev)
        self.assertFalse(self.ws.busy)
        self.assertFalse(self.ws.state_file.exists())
        self.assertEqual(digest(self.ws.data["plan"]), self.rev)
        with patch.object(self.ws, "submit") as submit:
            self.flow.finish(ticket, b"{}", self.rev)
            job, movie = submit.call_args.args
            self.assertTrue(job["assembly"] and movie)
            self.assertEqual(job["plan"]["furnishing"], "minimal")
            self.assertNotEqual(job["plan"]["name"], preview["plan"]["name"])
            self.assertEqual(
                job["plan"], json.loads(self.ws.state_file.read_text(encoding="utf-8"))["plan"]
            )
        with self.assertRaises(ValueError):
            self.flow.finish(ticket, b"{}", digest(self.ws.data["plan"]))

    def test_stale_busy_and_expired(self):
        with self.assertRaises(ValueError):
            self.flow.preview(self.body, None)
        ticket = self.ticket()
        self.ws.busy = True
        with self.assertRaises(ValueError):
            self.flow.finish(ticket, b"{}", self.rev, edit=True)
        self.ws.busy = False
        self.flow.previews[ticket].expires = 0
        with self.assertRaises(ValueError):
            self.flow.finish(ticket, b"{}", self.rev, edit=True)
        ticket = self.ticket()
        self.ws.data["plan"]["name"] = "Other edit"
        with self.assertRaises(RevisionConflict):
            self.flow.finish(ticket, b"{}", digest(self.ws.data["plan"]), edit=True)
        self.assertFalse(self.ws.state_file.exists())

    def test_source_change_same_revision_is_rejected(self):
        ticket = self.ticket()
        self.ws.data["source"] = "different.jpg"
        with self.assertRaises(ValueError):
            self.flow.finish(ticket, b"{}", self.rev, edit=True)

    def test_only_active_frame_counts_are_exposed(self):
        log = self.ws.root / "progress.log"
        self.ws.stage = "render"
        self.ws.frame_log = (log, 120, 360)
        self.assertIsNone(self.ws._progress())
        log.write_bytes(b"not an output" * 4096 + b"\nFra:361 Mem:1\nFra:478 Mem:1")
        self.assertEqual(self.ws._progress(), {"frame": 118, "total": 120})
        self.ws.stage = "idle"
        self.assertIsNone(self.ws._progress())

    def test_upload_hash_and_identical_source_preserve_outputs(self):
        plan = self.ws.data["plan"]
        raw = b"dummy bytes"
        self.ws._install_upload(raw, plan, 12, ".jpg", expected=self.rev)
        name = self.ws.data["source"]
        self.assertTrue(
            self.flow.preview({"source": "example", "prompt": "izometrik"}, self.rev)["replaces"]
        )
        self.ws.data["outputs"] = [dict(file="previous", floor=0, view="iso", quality="draft")]
        self.ws.upload_previews["token"] = UploadPreview(
            self.rev, name, reuse.source_key(raw), ".jpg", 12, 12, plan, plan, [], [], float("inf")
        )
        preview = self.flow.preview(
            {"source": "upload", "token": "token", "prompt": "üstten görünüm"}, self.rev
        )
        self.assertFalse(preview["replaces"])
        with self.assertRaises(ValueError):
            self.flow.finish(preview["ticket"], b"other", self.rev, edit=True)
        state = self.flow.finish(preview["ticket"], raw, self.rev, edit=True)
        self.assertEqual(state["outputs"][0]["url"], "/files/previous.png")
        self.assertEqual(state["source"], "/files/" + name)

    def test_invalid_render_or_missing_blender_does_not_install(self):
        plan = read_plan(EXAMPLE)
        del plan["tour"]
        p = self.flow.preview(dict(source="json", plan=plan, prompt="gezdir"), self.rev)
        with self.assertRaises(ValueError):
            self.flow.finish(p["ticket"], b"{}", self.rev)
        self.ws.exe = None
        ticket = self.ticket()
        with self.assertRaises(ValueError):
            self.flow.finish(ticket, b"{}", self.rev)
        self.assertFalse(self.ws.state_file.exists())
