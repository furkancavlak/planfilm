"""Offline coverage for the bounded art-direction pipeline and its Studio integration."""

import copy
import json
import tempfile
import time
import unittest
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from planfilm.agents import art_direction as ad
from planfilm.agents.contract import digest, read_plan
from planfilm.studio.server import EXAMPLE, Workspace


def simple(items=()):
    return {
        "version": 1,
        "name": "Test evi",
        "floors": [
            {
                "name": "Zemin",
                "height": 3.0,
                "walls": [
                    [0, 0, 6, 0, 0.2],
                    [6, 0, 6, 5, 0.2],
                    [6, 5, 0, 5, 0.2],
                    [0, 5, 0, 0, 0.2],
                ],
                "openings": [{"kind": "door", "wall": 0, "offset": 3, "width": 0.9}],
                "rooms": [{"kind": "living", "name": "Salon", "rect": [0, 0, 6, 5]}],
                "items": [copy.deepcopy(i) for i in items],
            }
        ],
    }


SOFA = {"kind": "sofa", "rect": [1, 1, 2, 0.9]}
TABLE = {"kind": "table", "rect": [3.5, 3, 1.2, 0.8]}


def by_items(plan, review=False, base=60):
    n = sum(len(f["items"]) for f in plan["floors"])
    return {"score": base + 5 * n, "issues": [], "review": review, "metrics": {"items": n}}


def assess(raw, plan):
    return by_items(plan)


def png():
    stream = BytesIO()
    Image.new("RGB", (64, 48), "white").save(stream, format="PNG")
    return stream.getvalue()


def partners(**fns):
    table = {
        ("art_critic", "assess"): fns.get("assess"),
        ("art_critic", "review_frames"): fns.get("review_frames"),
        ("interior_agent", "proposals"): fns.get("proposals"),
    }
    return patch("planfilm.agents.art_direction.partner", side_effect=lambda m, n: table.get((m, n)))


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.bare = simple()
        self.baseline = simple([SOFA])
        self.proposal = simple([SOFA, TABLE])

    def test_selects_better_safe_proposal_without_mutating_inputs(self):
        bare, baseline = copy.deepcopy(self.bare), copy.deepcopy(self.baseline)
        report, plans = ad.direct(
            b"raw", bare, baseline, assess=assess, proposals=lambda b, s: [self.proposal]
        )
        self.assertEqual((bare, baseline), (self.bare, self.baseline))
        self.assertEqual(report["selected"], "oneri-1")
        self.assertTrue(report["changed"])
        self.assertFalse(report["review"])
        self.assertEqual(plans["oneri-1"], self.proposal)
        self.assertEqual(plans[ad.BASELINE], self.baseline)
        self.assertEqual(report["order"][0], "oneri-1")
        self.assertEqual(
            [s["agent"] for s in report["steps"]],
            ["architect", "designer", "correction", "route", "critic", "director"],
        )
        self.assertEqual(report["visual"]["status"], "pending")
        json.dumps(report, allow_nan=False)

    def test_small_gain_keeps_baseline_deterministically(self):
        def close(raw, plan):
            return dict(by_items(plan, base=60), score=70 + len(plan["floors"][0]["items"]))

        def offer(bare, baseline):
            return [self.proposal]

        first = ad.direct(None, self.bare, self.baseline, assess=close, proposals=offer)
        again = ad.direct(None, self.bare, self.baseline, assess=close, proposals=offer)
        self.assertEqual(first[0]["selected"], ad.BASELINE)
        self.assertFalse(first[0]["changed"])
        self.assertEqual(
            {k: v for k, v in first[0].items() if k != "budget"},
            {k: v for k, v in again[0].items() if k != "budget"},
        )

    def test_structural_changes_are_rejected_and_bad_items_corrected(self):
        moved = copy.deepcopy(self.proposal)
        moved["floors"][0]["walls"][0][4] = 0.3
        outside = simple([SOFA, TABLE, {"kind": "bed", "rect": [10, 10, 2, 2]}])
        report, plans = ad.direct(
            None, self.bare, self.baseline, assess=assess, proposals=lambda b, s: [moved, outside]
        )
        first, second = report["candidates"][1:]
        self.assertEqual(first["status"], "rejected")
        self.assertIn("duvar", first["issues"][0])
        self.assertNotIn("oneri-1", plans)
        self.assertTrue(second["corrections"])
        self.assertEqual(plans["oneri-2"], self.proposal)
        self.assertEqual(report["selected"], "oneri-2")
        self.assertTrue(any("reddedildi" in i for i in report["issues"]))

    def test_clashing_furniture_is_removed_once(self):
        clash = simple([SOFA, {"kind": "sofa", "rect": [1.2, 1.1, 2, 0.9]}, TABLE])
        report, plans = ad.direct(
            None, self.bare, self.baseline, assess=assess, proposals=lambda b, s: [clash]
        )
        self.assertEqual(plans["oneri-1"]["floors"][0]["items"], [SOFA, TABLE])
        self.assertEqual(report["budget"]["corrections"], 1)

    def test_uncertain_floor_keeps_its_items(self):
        bare = simple()
        bare["floors"][0]["approximate"] = True
        furnished = copy.deepcopy(bare)
        furnished["floors"][0]["items"] = [TABLE]
        report, plans = ad.direct(
            None, bare, bare, assess=assess, proposals=lambda b, s: [furnished]
        )
        self.assertEqual(report["candidates"][1]["status"], "rejected")
        self.assertEqual(list(plans), [ad.BASELINE])
        self.assertTrue(report["review"])
        self.assertIn("Kat sınırı", report["reasons"][0])

    def test_oblique_and_source_review_come_first(self):
        bare = simple()
        bare["floors"][0]["oblique"] = True

        def flagged(raw, plan):
            return {"score": 40, "issues": ["Kaynakta eğik bir kanat var."], "review": True}

        report, _ = ad.direct(b"x", bare, bare, assess=flagged, proposals=None)
        self.assertTrue(report["review"])
        self.assertIn("Eğik", report["reasons"][0])
        self.assertTrue(any("Kaynakta eğik" in r for r in report["reasons"]))
        self.assertEqual(report["status"], "review")

    def test_missing_or_broken_partners_never_fake_success(self):
        report, plans = ad.direct(b"x", self.bare, self.baseline, assess=None, proposals=None)
        self.assertTrue(report["review"])
        self.assertIn("karşılaştırılamadı", report["reasons"][0])
        self.assertEqual(report["selected"], ad.BASELINE)
        self.assertEqual(list(plans), [ad.BASELINE])

        def boom(*args):
            raise RuntimeError("çöktü")

        for bad in (
            boom,
            lambda r, p: {"score": 101, "issues": [], "review": False},
            lambda r, p: None,
        ):
            with self.subTest(bad=bad):
                report, _ = ad.direct(b"x", self.bare, self.baseline, assess=bad, proposals=boom)
                self.assertTrue(report["review"])
                self.assertEqual(report["selected"], ad.BASELINE)
                designer = next(s for s in report["steps"] if s["agent"] == "designer")
                self.assertEqual(designer["status"], "error")
                json.dumps(report, allow_nan=False)

    def test_budgets_are_enforced_and_reported(self):
        offers = [simple([SOFA, TABLE]), simple([TABLE]), simple([SOFA, TABLE, TABLE])]
        calls = []

        def counted(raw, plan):
            calls.append(1)
            return by_items(plan)

        def offer(bare, baseline):
            return offers

        report, _ = ad.direct(None, self.bare, self.baseline, assess=counted, proposals=offer)
        self.assertEqual(report["budget"]["proposals"], ad.PROPOSALS)
        self.assertLessEqual(len(calls), ad.ASSESSMENTS)
        designer = next(s for s in report["steps"] if s["agent"] == "designer")
        self.assertIn("1 öneri incelenmedi", designer["detail"])
        ticks = iter([0])
        late, plans = ad.direct(
            None,
            self.bare,
            self.baseline,
            assess=counted,
            proposals=offer,
            clock=lambda: next(ticks, 100),
        )
        designer = next(s for s in late["steps"] if s["agent"] == "designer")
        self.assertEqual(designer["status"], "skipped")
        self.assertEqual(late["selected"], ad.BASELINE)
        self.assertEqual(list(plans), [ad.BASELINE])

    def test_valid_walk_is_not_visual_success(self):
        plan = read_plan(EXAMPLE)
        bare = copy.deepcopy(plan)
        bare.pop("tour", None)
        for level in bare["floors"]:
            level["items"] = []
        report, _ = ad.direct(None, bare, plan, assess=None, proposals=None)
        route = next(s for s in report["steps"] if s["agent"] == "route")
        self.assertEqual(route["status"], "done")
        self.assertIn("görsel onay değildir", route["detail"])
        self.assertEqual(report["visual"]["status"], "pending")
        draft = ad.review_draft(
            [{"frame": 1, "src": "data:image/png;base64,AA"}], plan, review_frames=None
        )
        self.assertEqual(draft["status"], "unavailable")
        self.assertTrue(draft["review"])

    def test_frame_review_contract(self):
        images = [{"frame": 1, "src": "data:image/png;base64,AA"}]
        ok = ad.review_draft(images, self.baseline, review_frames=lambda i, p: by_items(p))
        self.assertEqual((ok["status"], ok["score"], ok["frames"]), ("passed", 65, 1))
        bad = ad.review_draft(images, self.baseline, review_frames=lambda i, p: by_items(p, True))
        self.assertEqual(bad["status"], "review")
        self.assertEqual(
            ad.review_draft([], self.baseline, review_frames=lambda i, p: by_items(p))["status"],
            "unavailable",
        )
        odd = ad.review_draft(images, self.baseline, review_frames=lambda i, p: {"score": True})
        self.assertEqual(odd["status"], "unavailable")
        self.assertTrue(ad.better(bad, ok))
        self.assertFalse(ad.better(ok, bad))
        self.assertFalse(ad.better(ok, dict(ok, score=ok["score"] + ad.MARGIN - 1)))
        self.assertFalse(ad.better(odd, ok))


def envelope(plan, title="Sohbet ve TV düzeni", review=()):
    """Shape returned by interior_agent.proposals."""
    return {
        "id": "sohbet",
        "title": title,
        "summary": "Kanepe TV'ye bakar, iki berjer karşılıklı durur.",
        "plan": copy.deepcopy(plan),
        "rooms": [{"name": "Salon", "note": "Salon: kanepe."}],
        "review": list(review),
        "status": "pending",
    }


class Revisions(unittest.TestCase):
    def setUp(self):
        self.bare = simple()
        self.baseline = simple([SOFA])
        self.proposal = simple([SOFA, TABLE])

    def test_envelopes_and_plain_plans_are_both_accepted(self):
        offers = [envelope(self.proposal, review=["Hol: not."]), simple([TABLE])]
        report, plans = ad.direct(
            None, self.bare, self.baseline, assess=assess, proposals=lambda b, s: offers
        )
        first, second = report["candidates"][1:]
        self.assertEqual(first["label"], "Sohbet ve TV düzeni")
        self.assertEqual(first["warnings"], ["Hol: not."])
        self.assertEqual(second["label"], "İç mimar önerisi 2")
        self.assertEqual(plans["oneri-1"], self.proposal)
        self.assertNotIn("berjer", json.dumps(report, ensure_ascii=False))
        self.assertNotIn("plan", first)

    def test_real_interior_agent_envelopes_are_wired(self):
        from planfilm.agents import interior_agent
        from planfilm.agents.autolayout import suggest_layout

        baseline = suggest_layout(self.bare)
        report, plans = ad.direct(None, self.bare, baseline, assess=assess)
        summaries = [a["summary"] for a in interior_agent._ALTERNATIVES]
        text = json.dumps(report, ensure_ascii=False, allow_nan=False)
        self.assertFalse(any(s in text for s in summaries))
        for c in report["candidates"][1:]:
            self.assertEqual(c["label"], c["title"])
            self.assertTrue(c["title"])
        for plan in plans.values():
            ad.validate(plan)

    def test_source_is_compared_with_baseline_not_bare(self):
        seen = []

        def picky(raw, plan):
            n = sum(len(f["items"]) for f in plan["floors"])
            seen.append(n)
            return {"score": 70, "issues": ["Eşya yok."] if not n else [], "review": not n}

        report, _ = ad.direct(
            b"x", self.bare, self.baseline, assess=picky, proposals=lambda b, s: []
        )
        self.assertNotIn(0, seen)
        self.assertFalse(report["review"])
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["candidates"][0]["score"], 70)
        self.assertEqual(report["budget"]["assessments"], 1)

    def test_only_structural_critic_lines_block_architecture(self):
        def structural(raw, plan):
            return {
                "score": 80,
                "issues": ["Salon boş görünüyor."],
                "review": False,
                "metrics": {"structural": ["Kuzey duvarı çizimde yok."]},
            }

        report, _ = ad.direct(
            b"x", self.bare, self.baseline, assess=structural, proposals=lambda b, s: []
        )
        architect = report["steps"][0]
        self.assertEqual(architect["status"], "review")
        self.assertIn("Kaynak çizim · Kuzey duvarı çizimde yok.", report["reasons"])
        self.assertFalse(any("boş görünüyor" in r for r in report["reasons"]))
        self.assertTrue(any("boş görünüyor" in i for i in report["issues"]))

    def test_missing_failing_or_late_agents_never_report_ready(self):
        report, _ = ad.direct(b"x", self.bare, self.baseline, assess=assess, proposals=None)
        self.assertEqual(report["status"], "review")
        self.assertTrue(any("İç mimar modülü" in r for r in report["reasons"]))

        def slow(*args):
            time.sleep(1.5)
            return []

        report, plans = ad.direct(
            b"x", self.bare, self.baseline, assess=assess, proposals=slow, seconds=0.3
        )
        designer = next(s for s in report["steps"] if s["agent"] == "designer")
        self.assertEqual(designer["status"], "error")
        self.assertIn("süre", designer["detail"])
        self.assertTrue(report["review"])
        self.assertEqual(list(plans), [ad.BASELINE])

        report, _ = ad.direct(
            b"x", self.bare, self.baseline, assess=slow, proposals=lambda b, s: [], seconds=0.3
        )
        self.assertTrue(report["review"])
        self.assertIn("karşılaştırılamadı", report["reasons"][0])

    def test_unscored_proposal_flags_review_and_is_not_offered(self):
        def fragile(raw, plan):
            if len(plan["floors"][0]["items"]) > 1:
                raise RuntimeError("çöktü")
            return by_items(plan)

        report, plans = ad.direct(
            None, self.bare, self.baseline, assess=fragile, proposals=lambda b, s: [self.proposal]
        )
        self.assertTrue(report["review"])
        self.assertTrue(any("puanlanamadı" in r for r in report["reasons"]))
        self.assertEqual(report["order"], [ad.BASELINE])
        self.assertEqual(list(plans), [ad.BASELINE])

    def flagged_report(self):
        def critic(raw, plan):
            n = len(plan["floors"][0]["items"])
            issue = "Kadraj zayıf." if n == 1 else "Masa sıkışık."
            return {"score": 60 + n, "issues": [issue], "review": True}

        offer = [envelope(self.proposal, review=["Salon: daha iyi bir yerleşim bulunamadı, temel öneri korundu."])]
        return ad.direct(
            None, self.bare, self.baseline, assess=critic, proposals=lambda b, s: offer
        )

    def test_other_variant_carries_its_own_warnings(self):
        report, plans = self.flagged_report()
        self.assertEqual(report["selected"], ad.BASELINE)
        self.assertIn("oneri-1", plans)
        self.assertIn("Temel yerleşim · Kadraj zayıf.", report["reasons"])
        self.assertFalse(any("temel öneri korundu" in r for r in report["reasons"]))

        same = ad.for_variant(report, ad.BASELINE)
        self.assertEqual(same["reasons"], report["reasons"])
        self.assertTrue(same["recommended"])
        self.assertFalse(same["applied"])

        self.assertNotIn("Senin seçtiğin", same["summary"])
        self.assertNotIn("korundu", same["summary"])

        other = ad.for_variant(report, "oneri-1")
        self.assertTrue(other["summary"].startswith("Senin seçtiğin yerleşim uygulanıyor: Sohbet ve TV düzeni."))
        self.assertIn("Otomatik öneri temel yerleşimdi", other["summary"])
        self.assertTrue(other["applied"])
        self.assertFalse(other["recommended"])
        self.assertIn("Sohbet ve TV düzeni · Masa sıkışık.", other["reasons"])
        # "Nothing better found" is a note, not a defect the user could fix.
        self.assertNotIn("Sohbet ve TV düzeni · Salon: daha iyi bir yerleşim bulunamadı, temel öneri korundu.", other["reasons"])
        self.assertNotIn("Temel yerleşim · Kadraj zayıf.", other["reasons"])

        bare = ad.for_variant(report, ad.BARE)
        self.assertFalse(bare["review"])
        self.assertIn(ad.BARE_NOTE, bare["issues"])
        self.assertEqual(report["reasons"], ad.for_variant(report, ad.BASELINE)["reasons"])

    def test_static_reports_pass_through(self):
        report = ad.failed(RuntimeError("bozuk"))
        out = ad.for_variant(report, ad.BARE)
        self.assertEqual(out["reasons"], report["reasons"])
        self.assertEqual(out["variant"], ad.BARE)
        self.assertTrue(out["review"])


class StudioFlow(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        with patch("planfilm.studio.server.local_models", return_value=[]):
            self.ws = Workspace(folder)
        self.ws.exe = "blender"
        self.rev = digest(self.ws.data["plan"])
        self.raw = png()
        self.bare, self.baseline, self.proposal = simple(), simple([SOFA]), simple([SOFA, TABLE])

    def upload(self, **fns):
        fns.setdefault("assess", assess)
        fns.setdefault("proposals", lambda b, s: [self.proposal])
        with (
            patch("planfilm.studio.server.trace", return_value=self.bare),
            patch("planfilm.agents.autolayout.suggest_layout", return_value=self.baseline),
            partners(**fns),
        ):
            return self.ws.preview_upload(self.raw, 6, try_reuse=False, expected=self.rev)

    def preview(self, token, **extra):
        body = dict(source="upload", token=token, prompt="üstten görünüm", **extra)
        return self.ws.flow.preview(body, self.rev)

    def test_upload_offers_direction_without_changing_preview_or_workspace(self):
        result = self.upload()
        self.assertEqual(result["plan"], self.baseline)
        self.assertTrue(result["direction"]["changed"])
        self.assertEqual(digest(self.ws.data["plan"]), self.rev)
        self.assertFalse(self.ws.state_file.exists())
        plain = self.preview(result["token"])
        self.assertEqual(plain["plan"]["floors"][0]["items"], [SOFA])
        self.assertFalse(plain["direction"]["applied"])
        chosen = self.preview(result["token"], direction=True)
        self.assertEqual(chosen["plan"]["floors"][0]["items"], [SOFA, TABLE])
        self.assertTrue(chosen["direction"]["applied"])
        bare = self.preview(result["token"], direction=True, bare=True)
        self.assertEqual(bare["plan"]["floors"][0]["items"], [])
        json.dumps(result, allow_nan=False)

    def test_pipeline_failure_keeps_upload_usable(self):
        with (
            patch("planfilm.agents.art_direction.direct", side_effect=RuntimeError("bozuk")),
            patch("traceback.print_exc"),
        ):
            result = self.upload()
        self.assertEqual(result["plan"], self.baseline)
        self.assertTrue(result["direction"]["review"])
        self.assertIn("tamamlanamadı", result["direction"]["reasons"][0])

    def frames(self, ticket, render, review=None):
        def frames_review(images, plan):
            n = len(plan["floors"][0]["items"])
            return {
                "score": 40 + 20 * n,
                "issues": ["Kadraj boş."] if n < 2 else [],
                "review": n < 2,
            }

        with (
            patch("planfilm.agents.drafts.render", side_effect=render),
            partners(review_frames=review or frames_review),
        ):
            return self.ws.flow.frames(ticket, self.rev)

    def test_failed_frames_offer_second_candidate_under_new_ticket(self):
        token = self.upload()["token"]
        first = self.preview(token)
        calls = []

        def render(exe, root, result):
            calls.append(copy.deepcopy(result["plan"]))
            return {"images": [{"frame": None, "src": "data:image/png;base64,AA"}]}

        out = self.frames(first["ticket"], render)
        self.assertEqual(len(calls), 1 + ad.FRAME_RETRIES)
        self.assertEqual(out["critique"]["status"], "review")
        self.assertEqual(out["retry"]["status"], "better")
        alternative = out["alternative"]
        self.assertNotEqual(alternative["ticket"], first["ticket"])
        self.assertEqual(alternative["plan"]["floors"][0]["items"], [SOFA, TABLE])
        self.assertEqual(alternative["critique"]["status"], "passed")
        self.assertTrue(alternative["candidate"])
        kept = self.ws.flow.previews[first["ticket"]].result["plan"]
        self.assertEqual(kept["floors"][0]["items"], [SOFA])
        self.assertFalse(self.ws.busy)
        self.assertEqual(digest(self.ws.data["plan"]), self.rev)
        self.ws.flow.finish(alternative["ticket"], self.raw, self.rev, edit=True)
        self.assertEqual(self.ws.data["plan"]["floors"][0]["items"], [SOFA, TABLE])

    def test_stale_revision_discards_second_candidate(self):
        token = self.upload()["token"]
        first = self.preview(token)
        count = []

        def render(exe, root, result):
            count.append(1)
            if len(count) == 2:
                self.ws.data["plan"]["name"] = "Başka sekme"
            return {"images": [{"frame": None, "src": "data:image/png;base64,AA"}]}

        out = self.frames(first["ticket"], render)
        self.assertIsNone(out["alternative"])
        self.assertEqual(out["retry"]["status"], "stale")

    def test_manual_sources_get_review_but_no_retry(self):
        body = dict(source="example", prompt="üstten görünüm")
        ticket = self.ws.flow.preview(body, self.rev)["ticket"]
        calls = []

        def render(exe, root, result):
            calls.append(1)
            return {"images": [{"frame": None, "src": "x"}]}

        def flagged(images, plan):
            return {"score": 30, "issues": ["Duvar kadrajı kapatıyor."], "review": True}

        out = self.frames(ticket, render, flagged)
        self.assertEqual(out["critique"]["status"], "review")
        self.assertEqual(out["critique"]["issues"], ["Duvar kadrajı kapatıyor."])
        self.assertIsNone(out["retry"])
        self.assertIsNone(out["alternative"])
        self.assertEqual(len(calls), 1)

    def test_second_candidate_that_is_not_better_is_reported_and_dropped(self):
        token = self.upload()["token"]
        first = self.preview(token)

        def render(exe, root, result):
            return {"images": [{"frame": None, "src": "x"}]}

        def flat(images, plan):
            return {"score": 50, "issues": ["Işık zayıf."], "review": True}

        before = set(self.ws.flow.previews)
        out = self.frames(first["ticket"], render, flat)
        self.assertEqual(out["retry"]["status"], "kept")
        self.assertIsNone(out["alternative"])
        self.assertEqual(set(self.ws.flow.previews), before)

    def items(self, preview):
        return preview["plan"]["floors"][0]["items"]

    def test_any_safe_variant_can_be_previewed_by_name_only(self):
        token = self.upload(proposals=lambda b, s: [envelope(self.proposal)])["token"]
        base = self.preview(token, variant=ad.BASELINE)
        self.assertEqual(self.items(base), [SOFA])
        self.assertFalse(base["direction"]["recommended"])
        chosen = self.preview(token, variant="oneri-1", plan=simple([TABLE, TABLE, TABLE]))
        self.assertEqual(self.items(chosen), [SOFA, TABLE])
        self.assertTrue(chosen["direction"]["applied"])
        self.assertTrue(chosen["direction"]["recommended"])
        self.assertEqual(self.items(self.preview(token, variant=ad.BARE)), [])
        for forged in ("oneri-9", "bareplan", ["oneri-1"], 1):
            with self.subTest(forged=forged), self.assertRaises(ValueError):
                self.preview(token, variant=forged)
        self.assertEqual(digest(self.ws.data["plan"]), self.rev)

    def test_rejected_variant_is_refused(self):
        moved = copy.deepcopy(self.proposal)
        moved["floors"][0]["walls"][0][4] = 0.3
        token = self.upload(proposals=lambda b, s: [moved])["token"]
        with self.assertRaises(ValueError):
            self.preview(token, variant="oneri-1")
        self.assertEqual(self.items(self.preview(token, direction=True)), [SOFA])

    def test_choosing_a_proposal_keeps_baseline_as_retry_candidate(self):
        token = self.upload()["token"]
        chosen = self.preview(token, variant="oneri-1")
        alternative = self.ws.flow.previews[chosen["ticket"]].alternative
        self.assertEqual(alternative["variant"], ad.BASELINE)
        self.assertEqual(alternative["plan"]["floors"][0]["items"], [SOFA])

    def test_non_recommended_variant_is_gated_by_its_warnings(self):
        def even(raw, plan):
            return {"score": 70, "issues": [], "review": False}

        offer = [envelope(self.proposal, review=["Salon: daha iyi bir yerleşim bulunamadı, temel öneri korundu."])]
        token = self.upload(assess=even, proposals=lambda b, s: offer)["token"]
        plain = self.preview(token)
        self.assertEqual(plain["direction"]["variant"], ad.BASELINE)
        self.assertFalse(plain["direction"]["reasons"])
        other = self.preview(token, variant="oneri-1")
        note = "Sohbet ve TV düzeni · Salon: daha iyi bir yerleşim bulunamadı, temel öneri korundu."
        self.assertNotIn(note, other["direction"]["reasons"])
        self.assertFalse(other["direction"]["review"])
        self.assertIn(note, other["direction"]["issues"])

    def test_non_recommended_variant_still_blocks_on_real_findings(self):
        def critic(raw, plan):
            if len(plan["floors"][0]["items"]) == 1:
                return {"score": 70, "issues": [], "review": False}
            return {"score": 70, "issues": ["Masa sıkışık."], "review": True}

        offer = [
            envelope(
                self.proposal,
                review=["Salon: daha iyi bir yerleşim bulunamadı, temel öneri korundu.",
                        "Salon: odanın işlevi belirsiz, boş bırakıldı. Oda türünü seçin."],
            )
        ]
        token = self.upload(assess=critic, proposals=lambda b, s: offer)["token"]
        other = self.preview(token, variant="oneri-1")["direction"]
        self.assertIn("Sohbet ve TV düzeni · Masa sıkışık.", other["reasons"])
        self.assertIn("Sohbet ve TV düzeni · Salon: odanın işlevi belirsiz, boş bırakıldı. Oda türünü seçin.", other["reasons"])
        self.assertTrue(other["review"])


if __name__ == "__main__":
    unittest.main()
