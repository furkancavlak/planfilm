"""Offline coverage for the guided brief and the approval boundary."""

import copy
import json
import tempfile
import unittest
from unittest.mock import patch

from planfilm import brief, drafts, reuse
from planfilm.agents import digest, read_plan
from planfilm.studio import EXAMPLE, RevisionConflict, UploadPreview, Workspace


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

    def test_without_route_can_still_edit(self):
        self.plan.pop("tour")
        self.assertTrue(brief.prepare(self.plan, "yürüyüş", {})["issue"])
        self.assertIsNone(brief.prepare(self.plan, "üstten görsel", {})["issue"])


class Approval(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        with patch("planfilm.studio.local_models", return_value=[]):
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
        with patch("planfilm.drafts.render", side_effect=RuntimeError("failed")):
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
